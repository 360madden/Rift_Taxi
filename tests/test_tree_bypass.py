"""Offline tree clearance on tilted ground, with a real rehearsal controller.

Run python -B -m unittest discover -s tests -p test_tree_bypass.py.
The synthetic trunk has a wider face than the actor. Its hillside rises
60 percent sideways, above the grade limit of both parallel approach legs.
"""
from itertools import pairwise
import json
import math
import unittest
from unittest.mock import patch

from rift_taxi.plan_rehearsal import rehearse_bytes
from rift_taxi.route_surface import RouteSurface
from rift_taxi.tree_bypass import TreeSearch
from scripts.check_zone_trees import _travel


def scene(*, extent=.85, holes=False, tilt=.6):
    grid = dict(xMin=-6, zMin=-2, cols=13, rows=18, step=1,
                heights=[((j % 13)-6)*tilt for j in range(13*18)])
    if holes:
        # Leave the centerline supported and both apparent exits intact.
        # Either detour reaching the trunk's outer edge must cross a hole.
        grid["invalidCells"] = [r*12+c for r in range(17) for c in (4,7)]
    tree = dict(id="fir", vertices=[[-extent,-2,6],[extent,-2,6],[-extent,4,6],[extent,4,6]],
                faces=[[0,1,2],[1,2,3]])
    return RouteSurface(dict(terrain=[grid], treeMesh=dict(bodies=[tree])))


def run(surface, markers, *, attack=(), bridges=()):
    def point(i, z):
        kind = "guide" if not i else "destination" if i == len(markers)-1 else "hard_stop"
        return dict(name=str(z), kind=kind, xyz=[0.,0.,z], action="travel", radius=None)

    doc = dict(schema="taxi.route-plan/1", name="Hillside", zone="Synthetic", mapId="test",
               mapSha256=None, intent="travel_and_defend", axisOrder=["x","y","z"], upAxis="y",
               requiresFreshQualification=True, executionEligible=False,
               points=[point(i,z) for i,z in enumerate(markers)])
    return rehearse_bytes(json.dumps(doc).encode(), scenario="recovered", attack_at=attack,
                          height_at=surface.height_at, surface_profile=surface.profile,
                          validate_sweep=surface.validate_sweep, bridge_bounds=bridges)


class HillsideTests(unittest.TestCase):
    def test_intermediate_headings_use_only_the_unused_tree_budget(self):
        # At a 90% cross slope a 45-degree step still climbs too quickly.
        # A two-to-one angle can thread the same narrow corridor instead.
        original = TreeSearch.candidates
        for markers in ([0,12], [12,0]):
            calls = []

            def record(search, start, origin, end, advance, back, *, oblique=False):
                calls.append((search, advance, oblique, search.remaining))
                yield from original(search, start, origin, end, advance, back, oblique=oblique)

            surface = scene(tilt=.9)
            with patch.object(TreeSearch, "candidates", record):
                trace = run(surface, markers)
            self.assertEqual(trace["status"], "arrived")
            self.assertEqual(trace["settledStops"], [1])
            self.assertEqual(len(trace["rejoins"]), 1)
            self.assertFalse(trace["gameInputSent"])
            self.assertTrue(trace["releasedAtEnd"])
            self.assertTrue(any(c[2] for c in calls))
            self.assertEqual([c[2] for c in calls], sorted(c[2] for c in calls))
            self.assertEqual(len({c[0] for c in calls}), 1)
            self.assertTrue(all(n < 4800 for _, _, retry, n in calls if retry))
            self.assertLessEqual({d for _, d, retry, _ in calls if retry},
                                 {d for _, d, retry, _ in calls if not retry})
            for a, b in pairwise(trace["samples"]):
                p, q = a["xyz"], b["xyz"]
                self.assertLessEqual(abs(q[0]), 3.)
                self.assertLessEqual(abs(q[1]-p[1]), .5*math.dist(p[::2], q[::2])+1e-8)
                surface.validate_sweep(p, q)

    def test_longer_edges_cannot_step_across_a_hole_or_bypass_grade_limits(self):
        for surface in (scene(tilt=.9, holes=True), scene(tilt=1.3)):
            trace = run(surface, [0,12])
            self.assertEqual(trace["status"], "blocked")
            self.assertFalse(trace["rejoins"])
            self.assertTrue(trace["releasedAtEnd"])

    def test_diagonal_alternatives_preserve_stops_and_hold_for_a_fight(self):
        for markers in ([0,12,14],[12,0]):
            surface = scene()
            with self.subTest(markers=markers):
                # Without angled guides the original parallel lanes fail.
                with patch.object(TreeSearch, "candidates", return_value=()):
                    self.assertEqual(run(surface, markers)["status"], "blocked")
                trace = run(surface, markers, attack=[1.5])
                self.assertEqual(trace["status"], "arrived")
                self.assertEqual(trace["requiredStops"], list(range(1,len(markers))))
                self.assertEqual(trace["settledStops"], trace["requiredStops"])
                self.assertTrue(trace["releasedAtEnd"])
                self.assertFalse(trace["gameInputSent"])
                self.assertFalse(trace["executionEligible"])
                self.assertEqual(len(trace["rejoins"]), 1)
                route = trace["rejoins"][0]
                self.assertTrue(route["reroute"])
                self.assertLess(route["time"], 1.5)
                self.assertGreater(route["settledAt"], 1.5)
                self.assertEqual(trace["resumes"], 1)
                self.assertEqual([a["binding"] for a in trace["simulatedActions"]], ["4"])
                self.assertGreater(_travel(trace, surface), abs(markers[-1]-markers[0]))
                for first, second in pairwise(trace["samples"]):
                    if first["combat"]:
                        self.assertFalse(first["movement"])
                        self.assertEqual(first["xyz"], second["xyz"])
                    x,y,z = first["xyz"]
                    self.assertAlmostEqual(y, x*.6, places=5)
                    self.assertLessEqual(abs(x), 3.)
                    if abs(z-6) <= .35:
                        self.assertGreater(abs(x), .85+.35)

    def test_never_cross_missing_ground_bridge_reserve_or_a_mandatory_stop(self):
        trials = [(scene(holes=True), [0,12], ()),
                  (scene(extent=2.8), [0,12], ()),
                  (scene(), [0,6.4,12], ()),
                  (scene(), [0,12], [((-.2,.2),(5.7,6.6))])]
        for surface, markers, bounds in trials:
            with self.subTest(markers=markers, bounds=bounds):
                trace = run(surface, markers, bridges=bounds)
                self.assertEqual(trace["status"], "blocked")
                self.assertEqual(trace["reason"], "mapped obstacle tree fir")
                self.assertEqual(trace["settledStops"], [])
                self.assertEqual(trace["rejoins"], [])
                self.assertTrue(trace["releasedAtEnd"])
                self.assertLess(_travel(trace, surface), 6.)

    def test_limit_survives_a_second_attempt_at_a_later_exit(self):
        # A single exhausted obstruction may not restart its budget just
        # because a second opening was found on the same arm.
        surface = scene()
        budget = TreeSearch(surface.profile, surface.height_at, surface.validate_sweep)
        budget.remaining = 1
        start = (0.,0.,5.4)
        for distance in (2.4,4.5):
            self.assertEqual(list(budget.candidates(start,start,(0.,0.,5.4+distance),distance,4)),[])
            self.assertLessEqual(budget.remaining,0)
