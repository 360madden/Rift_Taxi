"""Offline checks for the extra survey with invented pins and mocked readers.

Run python -B -m unittest tests.test_link_targets. No source assets, file
writes, client, external tools or connection to a running application.
"""
import unittest
from unittest.mock import patch

from scripts import link_targets as links, pack_adventure_terrain as first
from scripts import pack_region_terrain as regions, pack_link_terrain as extra


def places():
    """Supply one synthetic pin per named quest hub in reverse source order."""
    return [dict(zone=zone, zoneId=f"z{i}", name=name, kind="questhub", x=50+j, z=100+i)
            for i, (zone, names) in enumerate(links.LINKS.items())
            for j, name in enumerate(names)][::-1]


class LinkSurveyTests(unittest.TestCase):
    def test_meridian_hub_stays_in_freemarch_and_never_uses_a_portal(self):
        data = places()
        pin = next(p for p in data if p["name"] == "Meridian")
        data.extend((dict(pin, zone="Meridian", zoneId="City"), dict(pin, kind="portal")))
        selected = links.hubs(data)
        self.assertEqual([row["name"] for row in selected["Freemarch"]],
                         ["King's Retreat", "Eliam Fields", "Meridian"])
        self.assertIs(selected["Freemarch"][-1], pin)
        self.assertEqual(sum(map(len, selected.values())), 11)
        self.assertEqual(len(selected), 5)

    def test_missing_ambiguous_or_cross_zone_markers_cannot_select_tiles(self):
        data = places()
        pin = data.pop()
        for invalid in ([], [pin, pin], [dict(pin, approximate=True)], [dict(pin, kind="portal")],
                        [dict(pin, zoneId=None)], [dict(pin, zoneId="other")]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                links.tiles(data + invalid)
        # Each group must have its own ID, even if the rows agree internally.
        with self.assertRaises(ValueError):
            links.tiles([dict(p, zoneId="same") for p in places()])

    def test_reviewed_detours_are_unique_and_keep_the_packed_order(self):
        # Include the southern Shimmersand pair. Its northern counterpart
        # did not bridge the separation in the terrain survey.
        surveyed = links.tiles(places(), margin=24)
        self.assertEqual(surveyed[:5], [(6656, 3072), (6656, 3328), (6912, 3328),
                                       (6400, 7168), (6656, 7168)])
        self.assertNotIn((6656, 6656), surveyed)
        self.assertEqual(len(surveyed), 14)
        self.assertEqual(len(set(surveyed)), 14)
        self.assertTrue(all(v % 256 == 0 for pair in surveyed for v in pair))
        for margin in (0, 24., True, 25):
            with self.assertRaises(ValueError):
                links.tiles(places(), margin=margin)

    def test_same_authoring_reader_but_distinct_inputs_and_destination(self):
        self.assertEqual(extra.OUTPUT, first.LAYERS / "links/terrain/terrain.json")
        self.assertEqual((extra.MANIFEST, extra.PLACES), (first.MANIFEST, first.PLACES))
        for sibling in (first, regions):
            self.assertNotEqual(extra.PAYLOADS, sibling.PAYLOADS)
            self.assertNotEqual(extra.GRIDS, sibling.GRIDS)
        with patch.object(first, "pack_survey") as build:
            extra.pack("world", "install", "scratch")
            build.assert_called_once_with("world", "install", "scratch", links,
                                          "taxi.link-terrain/1", extra.PAYLOADS, extra.GRIDS)
