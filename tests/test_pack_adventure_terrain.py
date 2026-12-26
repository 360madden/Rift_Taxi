"""Synthetic offline regressions for the private adventure terrain authoring tool.

Run python -B -m unittest tests.test_pack_adventure_terrain from Taxi.
No game files, sibling readers, subprocesses or persistent outputs required.
The independent real archive replay uses the packer's --verify switch.
"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from rift_taxi.route_surface import RouteSurface
from scripts import pack_adventure_terrain as terrain


def corner(x, z):
    """One complete even cell and one partial odd cell with all corners."""
    vertices = [(x+i*2, 900 + j*10 + i + .00004, z+j*2)
                for j in range(2) for i in range(3)]
    return vertices, [(0, 4, 1), (0, 3, 4), (1, 4, 2)]


class AdventureTerrainTests(unittest.TestCase):
    def test_explicit_faces_mask_partial_and_unrepresented_cells(self):
        # Four available corners in the adjacent cell must not create a floor.
        grid, counts = terrain._grid((256, 512), *corner(256, 512), 32765)
        self.assertEqual((grid["cols"], grid["rows"], grid["step"]), (129, 129, 2))
        self.assertEqual(grid["heights"][:4], [900, 901, 902, None])
        self.assertEqual(grid["heights"][129:132], [910, 911, 912])
        self.assertEqual(grid["invalidCells"], list(range(1, 128**2)))
        self.assertEqual(counts, {"even": 1, "partial": 1, "empty": 16382})
        surface = RouteSurface({"terrain": [grid]})
        self.assertEqual(surface.terrain(257, 513), 905.5)
        self.assertIsNone(surface.terrain(259, 513))
        self.assertIsNone(surface.terrain(257, 515))

    def test_bad_orientation_location_or_triangle_count_refused(self):
        vertices, faces = corner(0, 0)
        with self.assertRaisesRegex(ValueError, "diagonal"):
            terrain._grid((0, 0), vertices, [(0, 3, 1)], 32767)
        for origin, missing in [((256, 0), 32765), ((0, 0), 0)]:
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                terrain._grid(origin, vertices, faces, missing)

    def test_explicit_ember_profile_and_scoped_archive_selection(self):
        # Exercise both profiles using stubbed, already decoded source data.
        # A profile failure must propagate instead of trying the other one.
        with TemporaryDirectory() as temp, patch.object(terrain.subprocess, "run") as run:
            root = Path(temp)
            source = dict(payloadSha256="A"*64, archive="assets.013", archiveEntry=1)
            reader = SimpleNamespace(asset=Mock(), mainland=Mock(), ember=Mock(), crop=Mock())
            reader.asset.find_manifest_entry.return_value = dict(index=55, idPrefix="c"*16)
            reader.asset.read_retained_asset.return_value = b"example", source
            reader.asset.read_bound_nif_probe.return_value = {}, "b"*64
            params = dict(reader=reader, scratch=root, install=root, dotnet="dotnet",
                          manifest={}, table={})
            for origin, profile, mode in [((512, 256), reader.mainland, 1),
                                          ((12288, 2816), reader.ember, 0),
                                          ((13312, 2560), reader.ember, 0),
                                          ((4096, 4096), reader.ember, 0),
                                          ((7168, 7424), reader.ember, 0)]:
                profile.reset_mock()
                profile.return_value = ([], [], {"grid": {"degenerateTriangleCount": 32765}})
                reader.crop.return_value = corner(*origin)
                grid, receipt = terrain._tile(origin, **params)
                profile.assert_called_once_with(b"example", {}, *origin)
                self.assertEqual(receipt["streamCloning"], mode)
                self.assertEqual(receipt["gridSha256"], terrain._digest(grid))
                self.assertEqual(receipt["payloadSha256"], "a"*64)
                commands = [c.args[0] for c in run.call_args_list[-2:]]
                self.assertEqual([c[4] for c in commands], ["probe-nif", "extract-archives"])
                self.assertTrue(all(c[c.index("--id")+1] == "c"*16 for c in commands))
                self.assertEqual(commands[1][commands[1].index("--max-total")+1], "1")
                self.assertEqual(list(root.iterdir()), [])
            reader.ember.side_effect = ValueError("invalid stream")
            with self.assertRaisesRegex(ValueError, "invalid stream"):
                terrain._tile((12288, 2816), **params)
            self.assertEqual(reader.mainland.call_count, 1)

    def test_ordered_source_and_grid_pins_fail_closed(self):
        # Independent identities catch missing sources and edited heights.
        results = [({"heights": [x]}, dict(xMin=x, zMin=0, payloadSha256=str(x)))
                   for x in [0, 256]]
        pins = (terrain.SCHEMA, terrain._digest([[0, 0, "0"], [256, 0, "256"]]),
                terrain._digest([r[0] for r in results]))
        doc = json.loads(terrain._package(results, {}, *pins))
        self.assertEqual(doc["schema"], "taxi.adventure-terrain/1")
        p = doc["provenance"]
        self.assertTrue(p["STOP"] and p["offlineOnly"])
        self.assertFalse(p["worldCollisionVerified"] or p["executionEligible"] or p["navigationQualified"])
        for changed in [results[:1], results[::-1], [({}, results[0][1]), results[1]]]:
            with self.assertRaisesRegex(ValueError, "changed"):
                terrain._package(changed, {}, *pins)

    def test_changed_reader_refused_before_import(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "reader.py"
            path.write_bytes(b"raise AssertionError")
            with self.assertRaisesRegex(ValueError, "changed source"):
                terrain._pinned(path, "0"*64)

    def test_new_output_only_and_verification_preserves_existing_bytes(self):
        with TemporaryDirectory() as temp, redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            output = Path(temp).resolve() / "terrain.json"
            with patch.object(terrain, "OUTPUT", output), patch.object(terrain, "pack") as pack, \
                    patch.object(sys, "argv", ["pack", "WORLD", "INSTALL"]):
                pack.return_value = b"first"
                terrain.main()
                with self.assertRaises(SystemExit):
                    terrain.main()
                self.assertEqual(pack.call_count, 1)
                sys.argv.append("--verify")
                terrain.main()
                pack.return_value = b"second"
                with self.assertRaises(SystemExit):
                    terrain.main()
                self.assertEqual(output.read_bytes(), b"first")
                self.assertEqual(list(output.parent.iterdir()), [output])
