"""Test the optional gallery journey on synthetic terrain and a narrow deck.

Run python -B -m unittest discover -s tests -p test_zone_crossing.py.
All map layers live in memory. No private imagery or game session is used.
"""
from copy import deepcopy
import unittest

from rift_taxi.route_plan import dumps_plan, loads_plan
from rift_taxi.route_surface import RouteSurface
from scripts import zone_crossing


def scene():
    """Keep the authored XZ footprint but supply a flat synthetic surface."""
    deck = [[7224, 10, 3049], [7344, 10, 3048], [7344, 10, 3054], [7224, 10, 3055]]
    silver = dict(zone="Silverwood", zoneId="z0000000CB7B53FD7", kind="questhub")
    city = dict(zone="Sanctum", zoneId="z487C9102D2EA79BE", name="Sanctum")
    return dict(
        mapId="telara-world", mapSha256="a"*64, alternatingTriangles=True,
        places=[dict(silver, name="Silver Landing", x=6965, z=3280),
                dict(silver, name="Sanctum Watch", x=7190, z=3035),
                dict(city, kind="portal", x=7460, z=3050),
                dict(city, kind="zone", x=7455, z=3050, approximate=True),
                dict(city, kind="questhub", x=7385, z=3050)],
        terrain=[dict(xMin=6900, zMin=3000, step=10, cols=52, rows=32, heights=[10]*(52*32))],
        features=[dict(kind="bridge", polygon=[v[::2] for v in deck])],
        deck=dict(center=[[7224, 10, 3052], [7344, 10, 3051]],
                  triangles=[deck[:3], [deck[i] for i in (0, 2, 3)]]),
        bridgeMesh=dict(bodies=[dict(offset=31472, vertices=deck, faces=[[0, 1, 2], [0, 2, 3]])]))


class ZoneCrossingTests(unittest.TestCase):
    def test_trip_uses_real_hubs_and_one_fight_before_the_bridge(self):
        data = scene()
        original = deepcopy(data)
        route = zone_crossing.plan(data, RouteSurface(data))
        self.assertIsNotNone(route)
        self.assertEqual(route, loads_plan(dumps_plan(route)))
        self.assertEqual(data, original)
        self.assertEqual(route["mapSha256"], data["mapSha256"])
        self.assertFalse(route["executionEligible"])
        self.assertTrue(route["requiresFreshQualification"])
        points = route["points"]
        self.assertEqual([p["xyz"][::2] for p in points if p["name"] in
                          ("Silver Landing", "Sanctum Watch", "Sanctum")],
                         [[6965, 3280], [7190, 3035], [7385, 3050]])
        self.assertEqual([p["name"] for p in points[-5:]],
                         ["Sanctum Watch", "West bank", "Guardian arch", "East bank", "Sanctum"])
        self.assertTrue(all(p["xyz"][1] == 10 for p in points))
        self.assertEqual([(p["kind"], p["action"]) for p in points if p["kind"] != "guide"],
                         [("hard_stop", "fight"), ("destination", "travel")])

    def test_missing_ambiguous_or_inexact_pins_never_substitute_the_portal(self):
        for changes in (dict(kind="portal"), dict(approximate=True), dict(zoneId="other"), None):
            data = scene()
            if changes:
                data["places"][-1].update(changes)
            else:
                data["places"].append(dict(data["places"][-1], x=7380))
            with self.subTest(changes=changes):
                self.assertIsNone(zone_crossing.plan(data, RouteSurface(data)))

    def test_decline_partial_coverage_including_an_interior_gap(self):
        for key in ("places", "bridgeMesh", "deck", "alternatingTriangles", "features"):
            data = scene()
            data.pop(key)
            with self.subTest(key=key):
                self.assertIsNone(zone_crossing.plan(data, RouteSurface(data)))
        # Remove a cell between the banks and the destination. Every
        # waypoint still has a height, but the rehearsal cannot arrive.
        data = scene()
        data["terrain"][0]["invalidCells"] = [5*51 + 46]
        self.assertIsNone(zone_crossing.plan(data, RouteSurface(data)))
