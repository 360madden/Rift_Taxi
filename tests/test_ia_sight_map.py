"""Round trips through private sight bins using only invented terrain.

Run from a checkout with unittest. Small fixtures cover two tile origins,
a seam, an uncovered cell, a missing pack and modified bytes. The tests
never write to the real installation or use an actual client.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipUnless

from rift_taxi.ia import sight_map as library
from rift_taxi.ia.sight import Cell
from scripts.build_ia_sight import Tile, deposit, install, save


class SightMapTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        tiles = {(0, 0): Tile(), (256, 0): Tile()}
        cell = Cell(8., 8., 8., 8.)
        for x in range(240, 268, 2):
            for z in range(0, 6, 2):
                tiles[x-x%256, 0].ground(x, z, cell)
        # Long face centered on the seam. Its source tile is irrelevant
        # when a ray crosses just the end of the face in the other tile.
        deposit(tiles, "building", ((249., 7., 3.), (263., 7., 3.), (256., 14., 3.)))
        deposit(tiles, "bound", ((243., 7., 2.5), (245., 12., 3.5)))
        self.pin = save(self.root, tiles, {k: [11] for k in tiles}, {"fixture": True})
        self.patch = mock.patch.object(library, "PIN", self.pin)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_world_coverage_and_bins(self):
        m = library.load(11, (248., 8., 1.), root=self.root)
        self.assertEqual(m.pin, self.pin)
        self.assertEqual(m.predict((246., 8., 1.), (264., 8., 1.)).state, "open")
        for x in (253., 256., 258.):
            self.assertEqual(m.predict((x, 8., 1.), (x, 8., 5.)).reason, "building")
        self.assertEqual(m.predict((263., 8., 1.), (270., 8., 1.)).state, "unknown")
        self.assertEqual(m.predict((244., 8., 1.), (244., 8., 5.)).state, "uncertain")
        self.assertEqual(library.load(12, (248., 8., 1.), root=self.root).predict(
            (253., 8., 1.), (253., 8., 5.)).state, "unknown")

    def test_validate_bytes_before_decoding(self):
        with self.assertRaisesRegex(ValueError, "sight"):
            library.load(11, (248., 8., 1.), root=self.root/"missing")
        path = self.root/"256_0.bin"
        raw = path.read_bytes()
        path.write_bytes(raw[:-1]+bytes([raw[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "sight"):
            library.load(11, (248., 8., 1.), root=self.root)
        path.write_bytes(raw)
        index = self.root/"index.json"
        index.write_bytes(index.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "sight"):
            library.load(11, (248., 8., 1.), root=self.root)

    def test_departure_checks_every_tile_with_its_own_size_limit(self):
        records = library.catalog(self.root)["tiles"]
        with (mock.patch.object(library, "location", return_value=self.root),
              mock.patch.object(library, "_pinned", wraps=library._pinned) as reads):
            library.check_installation()
        self.assertCountEqual(
            [(call.args[1], call.args[2]) for call in reads.call_args_list if call.args[0].suffix == ".bin"],
            [(r["sha256"], r["bytes"]) for r in records],
        )

    def test_rejects_bad_tile_bounds_before_read_and_long_or_short_payloads(self):
        record = library.catalog(self.root)["tiles"][0]
        with mock.patch.object(library, "_pinned") as read:
            for size in (-1, library.REFS-1, 32*1024*1024+1, float(record["bytes"]), None):
                with self.subTest(size=size), self.assertRaisesRegex(ValueError, "tile length"):
                    library._tile(self.root, dict(record, bytes=size))
            read.assert_not_called()

        x, z = record["tile"]
        path = self.root/f"{x}_{z}.bin"
        original = path.read_bytes()
        for data in (original[:-1], original+b"extra"):
            path.write_bytes(data)
            with self.subTest(size=len(data)), self.assertRaisesRegex(ValueError, "sight"):
                library._tile(self.root, dict(record, sha256=sha256(data).hexdigest()))

    @skipUnless(os.name == "nt", "Windows short names")
    def test_short_temp_alias_is_still_the_same_local_folder(self):
        # Hosted Windows uses an 8.3 spelling of the runner profile in
        # TEMP. Reproduce it on ordinary machines with long profile paths.
        import ctypes
        with TemporaryDirectory(prefix="Taxi sight aliases ") as folder:
            buf = ctypes.create_unicode_buffer(32768)
            size = ctypes.windll.kernel32.GetShortPathNameW(folder, buf, len(buf))
            if not 0 < size < len(buf) or Path(buf.value) == Path(folder).resolve():
                self.skipTest("short names disabled on this volume")
            alias = Path(buf.value)
            target = alias/"data"/"sight"
            with mock.patch.object(library, "location", return_value=target):
                install(self.root)
                library.check_installation()
                self.assertEqual(library.catalog(target), library.catalog(self.root))
            # A different spelling must not defeat the overlap guard.
            with mock.patch.object(library, "location", return_value=alias/"other"):
                with self.assertRaisesRegex(ValueError, "overlapping"):
                    install(Path(folder).resolve())

    def test_redirected_parent_cannot_supply_or_receive_tiles(self):
        with TemporaryDirectory() as folder:
            redirect = Path(folder)/"link"
            try:
                redirect.symlink_to(self.root, target_is_directory=True)
            except OSError:
                if os.name != "nt":
                    self.skipTest("symlinks unavailable")
                # A junction requires no symlink privilege on Windows.
                # Both paths belong to these isolated temporary fixtures.
                import _winapi
                _winapi.CreateJunction(str(self.root.resolve()), str(redirect))
            with self.assertRaisesRegex(ValueError, "redirected"):
                library.catalog(redirect)
            with mock.patch.object(library, "location", return_value=redirect/"pack"):
                with self.assertRaisesRegex(ValueError, "redirected"):
                    install(Path(folder)/"unrelated")
            self.assertFalse((self.root/"pack").exists())

    def test_install_admits_only_catalogued_files_and_never_overwrites(self):
        with TemporaryDirectory() as other:
            target = Path(other)/"data"/"sight"
            (self.root/"unrelated").write_bytes(b"private")
            with mock.patch.object(library, "location", return_value=target):
                install(self.root)
                library.check_installation()
                self.assertEqual({p.name for p in target.iterdir()},
                                 {"index.json", "0_0.bin", "256_0.bin"})
                with self.assertRaisesRegex(ValueError, "existing"):
                    install(self.root)

    def test_install_cannot_leave_incomplete_or_nested_pack(self):
        with mock.patch.object(library, "location", return_value=self.root/"data"):
            with self.assertRaisesRegex(ValueError, "overlapping"):
                install(self.root)
        with TemporaryDirectory() as other:
            target = Path(other)/"sight"
            (self.root/"256_0.bin").write_bytes(b"damaged")
            with mock.patch.object(library, "location", return_value=target):
                with self.assertRaisesRegex(ValueError, "sight"):
                    install(self.root)
                self.assertFalse(target.exists())

    def test_index_cannot_supply_paths_and_wrong_frame_is_rejected(self):
        path = self.root/"index.json"
        data = json.loads(path.read_bytes())
        data["frame"] = "swapped"
        raw = json.dumps(data).encode()
        path.write_bytes(raw)
        with mock.patch.object(library, "PIN", sha256(raw).hexdigest()):
            with self.assertRaisesRegex(ValueError, "sight"):
                library.load(11, (248., 8., 1.), root=self.root)
