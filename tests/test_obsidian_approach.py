"""Exercise the joined deck trip without private source coordinates."""
import unittest
from unittest.mock import Mock, patch

from rift_taxi import adventure_layers as atlas, route_plan
from rift_taxi.contracts import TraceError
from scripts import obsidian_approach as approach


class ObsidianApproachTests(unittest.TestCase):
    def setUp(self):
        self.path = [[i, 0] for i in range(83)]
        self.data = dict(mapId="telara-world", mapSha256="a"*64, alternatingTriangles=True,
                         obsidianSha256=atlas.DECK_SHA256, approachSha256=atlas.APPROACH_SHA256,
                         obsidian={"guide": self.path[27:41]},
                         deckApproach={"north": {"guide": self.path[:28]},
                                       "south": {"guide": self.path[40:]}})
        self.surface = Mock(strip=True)
        self.surface.matches.return_value = True
        self.surface.height_at.return_value = 5
        self.surface.profile.side_effect = lambda points: points
        rows = [dict(x=i, z=0, kind="questhub", name=name, zone="Ember Isle")
                for i, name in ((-10, "Other"), (0, "Ember Watch"), (82, "Atia"))]
        self.enterContext(patch.object(approach.adventure_trails, "_targets",
                                       return_value={"Ember Isle": rows}))
        self.passed = self.enterContext(patch.object(approach.adventure_links, "_passed",
                                                      return_value=True))

    def test_banks_join_once_and_stops_preserve_all_guides_in_reverse(self):
        docs = approach.plans(self.data, self.surface)
        self.assertEqual(self.surface.validate_motion.call_count, 82*4)
        self.assertEqual(self.passed.call_count, 2)
        for doc, direction, stops in zip(docs, (1, -1), ([25, 27, 40, 61, 63],
                                                        [20, 21, 33, 39, 42, 55, 57]), strict=True):
            self.assertEqual(route_plan.validate_plan(doc), doc)
            self.assertIn("via Obsidian Bridge", doc["name"])
            points = doc["points"]
            self.assertEqual([p["xyz"][::2] for p in points], self.path[::direction])
            self.assertEqual([i for i,p in enumerate(points) if p["kind"] == "hard_stop"], stops)
            self.assertTrue(all(p["action"] == "travel" for p in points))
            self.assertEqual(points[::direction][27]["name"], "North bank")
            self.assertEqual(points[::direction][40]["name"], "South bank")

    def test_missing_layer_or_disconnected_bank_never_supplies_a_partial_pair(self):
        self.assertEqual(approach.plans({}, self.surface), [])
        with self.assertRaises(TraceError):
            approach.plans(dict(self.data, approachSha256="b"*64), self.surface)
        self.data["deckApproach"]["south"]["guide"][0] = [42, 1]
        with self.assertRaises(TraceError):
            approach.plans(self.data, self.surface)
        self.passed.assert_not_called()

    def test_blocked_chord_or_failed_return_rejects_both_directions(self):
        self.surface.validate_motion.side_effect = TraceError("blocked")
        with self.assertRaises(TraceError):
            approach.plans(self.data, self.surface)
        self.passed.assert_not_called()
        self.surface.validate_motion.side_effect = None
        self.passed.side_effect = [True, False]
        with self.assertRaises(TraceError):
            approach.plans(self.data, self.surface)
        self.assertEqual(self.passed.call_count, 2)
