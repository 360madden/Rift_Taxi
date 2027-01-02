"""Test the independent terrain pack identities with synthetic in-memory data.

Run python -B -m unittest tests.test_pack_region_terrain from Taxi. Reads
no local maps or sibling code, launches no tools and writes no outputs.
"""
import json
import unittest
from unittest.mock import patch

from scripts import adventure_targets, pack_adventure_terrain as first
from scripts import pack_region_terrain as second, region_targets


class SupplementalTerrainTests(unittest.TestCase):
    def test_same_reader_and_build_use_distinct_targets_pins_and_destinations(self):
        # A branch-specific selector or digest mix-up would change the
        # original adventure pack even though both use the same manifest.
        self.assertEqual((first.MANIFEST, first.PLACES), (second.MANIFEST, second.PLACES))
        self.assertNotEqual(first.PAYLOADS, second.PAYLOADS)
        self.assertNotEqual(first.GRIDS, second.GRIDS)
        for module, targets, folder, schema in (
                (first, adventure_targets, "adventure", "taxi.adventure-terrain/1"),
                (second, region_targets, "regions", "taxi.region-terrain/1")):
            self.assertEqual(module.OUTPUT, first.LAYERS / folder / "terrain/terrain.json")
            with patch.object(first, "pack_survey") as build:
                module.pack("world", "install", "scratch")
                build.assert_called_once_with("world", "install", "scratch", targets,
                                              schema, module.PAYLOADS, module.GRIDS)

    def test_supplement_receipt_tracks_both_zone_identities_and_only_new_grids(self):
        # Existing city coverage contributes no duplicate terrain data.
        grid = dict(xMin=0, zMin=512, heights=[5, 3, 8, 1])
        receipt = dict(xMin=0, zMin=512, payloadSha256="1"*64)
        payloads = first._digest([[0, 512, receipt["payloadSha256"]]])
        grids = first._digest([grid])
        zones = {"Meridian": "A", "Sanctum": "B"}
        doc = json.loads(first._package([(grid, receipt)], zones, second.SCHEMA, payloads, grids))
        self.assertEqual(doc["terrain"], [grid])
        self.assertEqual(doc["provenance"]["zones"], zones)
        self.assertEqual(doc["provenance"]["payloadsSha256"], payloads)
        self.assertEqual(doc["provenance"]["gridsSha256"], grids)
        self.assertFalse(doc["provenance"]["executionEligible"])
