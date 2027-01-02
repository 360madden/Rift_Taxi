"""Synthetic coast grids and temporary disk snapshots only.

Run python -B -m unittest tests.test_pack_east. No private inputs required.
"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import pack_east as pack


class EastPackTests(unittest.TestCase):
    def test_fixed_selection_and_legacy_receipt_order(self):
        self.assertEqual(len(set(pack.TILES)), 16)
        self.assertIn((13312,3584), pack.TILES)
        self.assertTrue(all(z >= 3072 for _,z in pack.TILES))
        keys = pack.atlas.SURVEY_KEYS
        self.assertEqual(keys.index("eastSha256"), keys.index("obsidianSha256")+1)
        self.assertEqual(keys.count("eastSha256"), 1)

    def test_missing_corner_must_be_masked(self):
        # Only the first cell uses the origin. A missing corner must never
        # be treated as a measured zero or filled from an adjacent tile.
        tile = (13312,3584)
        grid = dict(xMin=tile[0], zMin=tile[1], step=2, cols=129, rows=129,
                    heights=[None]+[820.]*(129**2-1), invalidCells=[0])
        self.assertEqual(pack._grid(tile, grid)["triangles"], 32766)
        for mask in ([], [1], [0,0], [-1], [128**2]):
            with self.subTest(mask=mask), self.assertRaises(ValueError):
                pack._grid(tile, dict(grid, invalidCells=mask))

    def test_only_a_complete_matching_pack_can_be_published_once(self):
        source = b"synthetic"
        pin = pack.sha(source)
        files = {"terrain/terrain.json": source, "objects/256_256.json": source,
                 "atlas.json": pack.encode(dict(terrainSha256=pin,
                    tiles=[dict(tileXZ=[256,256], objectsSha256=pin)]))}
        # Windows runners can supply TEMP through its 8.3 alias. Match the
        # canonical planner root without changing the installer's redirect check.
        with tempfile.TemporaryDirectory() as temp, patch.object(pack.builder, "LAYERS", Path(temp).resolve()), \
                patch.object(pack, "TILES", ((256,256),)), \
                patch.object(pack.atlas, "EAST_SHA256", pack.sha(files["atlas.json"])):
            for key in (*files, "unexpected"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    pack.publish({**files, key: b"changed"}, install=True)
                self.assertFalse((Path(temp)/"east").exists())
            pack.publish(files, install=True)
            pack.publish(files, install=False)
            with self.assertRaisesRegex(ValueError, "already installed"):
                pack.publish(files, install=True)
            (Path(temp)/"east/objects/256_256.json").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed layer"):
                pack.publish(files, install=False)
