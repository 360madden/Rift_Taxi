"""Exercise trip-picker connections using a synthetic narrow bridge.

Run python -B -m unittest discover -s tests -p test_zone_trails.py.
All terrain, routes and simulated motion are in memory.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError
from rift_taxi.route_plan import validate_plan
from rift_taxi.route_surface import RouteSurface
from scripts import build_prototype, zone_crossing, zone_trails
if __package__:
    from .test_zone_crossing import scene
else:
    from test_zone_crossing import scene


def endpoints(plan):
    return plan["points"][0]["name"], plan["points"][-1]["name"]


class ZoneTrailsTests(unittest.TestCase):
    def setUp(self):
        self.data = scene()
        self.surface = RouteSurface(self.data)
        self.journey = zone_crossing.plan(self.data, self.surface)

    def test_all_six_pairs_are_detached_and_require_no_fight_or_guide_stop(self):
        starter, _ = build_prototype.examples(self.data, self.surface)
        before = deepcopy((starter, self.journey))
        routes = zone_trails.plans(self.data, self.surface, self.journey, starter=starter)
        self.assertEqual(len(routes), 12)
        self.assertEqual([endpoints(doc) for doc in routes[::2]], [
            ("Silver Landing", "Sanctum Watch"), ("Sanctum Watch", "Sanctum"),
            ("Silver Landing", "Sanctum"), ("Silver Landing", "West trail"),
            ("Guard post", "Sanctum"), ("Lookout", "Sanctum")])
        self.assertNotIn(self.journey["name"], {doc["name"] for doc in routes})
        for doc in routes:
            self.assertEqual(doc, validate_plan(doc))
            self.assertEqual(doc["intent"], "travel")
            self.assertTrue(all(p["kind"] == "guide" for p in doc["points"][:-1]))
            self.assertTrue(all(p["action"] == "travel" and p["radius"] is None for p in doc["points"]))
        for outbound, back in zip(routes[::2], routes[1::2]):
            self.assertEqual([p["xyz"] for p in outbound["points"]],
                             [p["xyz"] for p in reversed(back["points"])])
            # Capturing one result in an editor must not mutate its reverse.
            outbound["points"][0]["xyz"][0] += 9
            self.assertNotEqual(outbound["points"][0]["xyz"], back["points"][-1]["xyz"])
        self.assertEqual((starter, self.journey), before)

    def test_a_westbound_refusal_does_not_disable_the_eastbound_trip(self):
        # Reject only westward motion across the synthetic ridge. A simple
        # reversal of a successful trace would incorrectly expose both links.
        sweep = self.surface.validate_sweep

        def direction_check(a, b):
            if a[0] >= 7284 > b[0]:
                raise TraceError("unsupported movement sweep")
            sweep(a, b)

        with patch.object(self.surface, "validate_sweep", direction_check):
            routes = zone_trails.plans(self.data, self.surface, self.journey)
        self.assertEqual([endpoints(d) for d in routes], [
            ("Silver Landing", "Sanctum Watch"), ("Sanctum Watch", "Silver Landing"),
            ("Sanctum Watch", "Sanctum"), ("Silver Landing", "Sanctum")])

    def test_missing_hub_same_named_portal_or_wrong_map_cannot_supply_trails(self):
        wrong = dict(self.journey, mapSha256="f"*64)
        # Leave both the portal and the approximate center named Sanctum.
        no_hub = dict(self.data, places=self.data["places"][:-1])
        for data, journey in ((self.data, None), (self.data, wrong), (no_hub, self.journey)):
            self.assertEqual(zone_trails.plans(data, self.surface, journey), [])
