"""Exercise the passage selector on synthetic rows, without assets or writes.

Run python -B -m unittest tests.test_passage_targets. Mock the shared static
reader so the suite also runs without any installed game or sibling tools.
"""
import unittest
from unittest.mock import patch

from scripts import pack_adventure_terrain as terrain, pack_passage_terrain as passage
from scripts import passage_targets as targets


def pins():
    """One artificial marker per exact endpoint, in reverse lookup order."""
    ends = dict.fromkeys(end for a, b, *_ in targets.PASSAGES for end in (a, b))
    return [dict(name=name, zone=zone, zoneId="id-"+zone, kind="questhub", x=200+i, z=400)
            for i, (zone, name) in enumerate(reversed(ends))]


class PassageTargetTests(unittest.TestCase):
    def test_original_rows_order_cross_zone_context_and_no_reverse_duplicates(self):
        rows = pins()
        pairs = targets.pairs(rows)
        self.assertEqual(len(pairs), 17)
        self.assertEqual(len({frozenset((id(a), id(b))) for a, b in pairs}), 17)
        self.assertEqual([(a["name"], b["name"]) for a, b in pairs if a["zoneId"] != b["zoneId"]],
                         [("Gnarlwood Post", "Timbervell"), ("Sandaxle Pit", "Broodwatch Post")])
        grouped = targets.hubs(rows)
        self.assertEqual(len(grouped), 9)
        self.assertEqual(sum(map(len, grouped.values())), 26)
        self.assertEqual({id(p) for group in grouped.values() for p in group}, set(map(id, rows)))
        # A repeated hub is a shared identity across the two source pairs.
        self.assertIs(pairs[0][1], pairs[1][0])

    def test_ambiguous_or_missing_pin_never_resolves_by_nearness(self):
        rows = pins()
        pin = rows.pop()
        for alternatives in ([], [pin, pin], [dict(pin, kind="portal")],
                             [dict(pin, approximate=True)], [dict(pin, mapId="other")],
                             [dict(pin, zone="other", zoneId="another")]):
            with self.subTest(alternatives=alternatives), self.assertRaises(ValueError):
                targets.tiles(rows + alternatives)

    def test_tile_order_and_independent_pack_identity(self):
        survey = targets.tiles(pins())
        self.assertEqual(len(survey), 18)
        self.assertEqual(survey, sorted(set(survey)))
        self.assertTrue(all(v % 256 == 0 for tile in survey for v in tile))
        self.assertIn((6656, 6656), survey)  # Great Lake area needs its own water review.
        self.assertNotIn((4352, 2304), survey)  # Rejected static object source.
        with self.assertRaises(ValueError):
            targets.tiles(pins(), margin=0)
        self.assertEqual(passage.OUTPUT, terrain.LAYERS / "passages/terrain/terrain.json")
        with patch.object(terrain, "pack_survey") as build:
            passage.pack("world", "install", "scratch")
            build.assert_called_once_with("world", "install", "scratch", targets,
                                          "taxi.passage-terrain/1", passage.PAYLOADS, passage.GRIDS)
