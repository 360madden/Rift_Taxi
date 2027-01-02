"""Exercise explicit source exclusions without any private map data.

Run python -B -m unittest tests.test_pack_hub_terrain. Only artificial
receipts and mocked readers are used. No client or filesystem access.
"""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import hub_targets, pack_adventure_terrain as terrain, pack_hub_terrain as hubs


class HubTerrainTests(unittest.TestCase):
    def test_reuse_pinned_authoring_and_supply_reviewed_exclusions(self):
        self.assertEqual(hubs.OUTPUT, terrain.LAYERS / "hubs/terrain/terrain.json")
        self.assertEqual((hubs.MANIFEST, hubs.PLACES), (terrain.MANIFEST, terrain.PLACES))
        with patch.object(terrain, "pack_survey") as build:
            hubs.pack("world", "install", "scratch")
            build.assert_called_once_with("world", "install", "scratch", hub_targets,
                                          "taxi.hub-terrain/1", hubs.PAYLOADS, hubs.GRIDS,
                                          omissions=hub_targets.OMITTED)

    def test_record_omissions_without_inserting_empty_grids(self):
        grid = dict(xMin=0, zMin=256)
        receipt = dict(grid, payloadSha256="a"*64)
        payloads = terrain._digest([[0, 256, receipt["payloadSha256"]]])
        args = ([(grid, receipt)], {"Town": "A"}, hubs.SCHEMA, payloads, terrain._digest([grid]))
        reason = "Rejected source"
        doc = json.loads(terrain._package(*args, omissions={(512, 0): reason}))
        self.assertEqual(doc["terrain"], [grid])
        self.assertEqual(doc["provenance"]["omittedTiles"], [dict(tileXZ=[512, 0], reason=reason)])
        self.assertNotIn("omittedTiles", json.loads(terrain._package(*args))["provenance"])
        with self.assertRaisesRegex(ValueError, "omitted tile"):
            terrain._package(*args, omissions={(0, 256): reason})

    def test_every_omitted_origin_must_have_been_requested(self):
        # Refuse a changed request before loading upstream code or files.
        targets = SimpleNamespace(tiles=lambda p, margin: [(0, 0)],
                                  requested_tiles=lambda p, margin: [(0, 0), (256, 0)])
        with (patch.object(terrain, "_pinned", return_value=b"[]"),
              self.assertRaisesRegex(ValueError, "exclusions differ")):
            terrain.pack_survey("world", "install", "scratch", targets, hubs.SCHEMA,
                                hubs.PAYLOADS, hubs.GRIDS, omissions={(512, 0): "bad"})
