"""Linked opposite U turns and independent back-to-back bypasses, offline only."""
import json
import math
import unittest

from rift_taxi.corridor_follow import Corridor
from rift_taxi.plan_rehearsal import rehearse_bytes


GUIDES = [(0,0,0),(0,0,28),(7,0,28),(7,0,12),(14,0,12),(14,0,40)]


def fixture(*, split=False, bridges=(), end=64, points=GUIDES, missing=None, stop=None):
    corridor = Corridor(points, 1.)
    barriers = tuple((*corridor.at(i)[::2],.60) for i in range(22,end+1)
                     if not split or not 41 < i < 45)

    def height(x,z):
        return None if missing and missing(x,z) else 0.

    def point(i, xyz):
        kind = "destination" if i == len(points)-1 else "hard_stop" if i == stop else "guide"
        return dict(name=str(i), kind=kind, xyz=list(xyz), action="travel", radius=None)

    plan = dict(schema="taxi.route-plan/1", name="Switchbacks", zone="Synthetic", mapId="test",
                mapSha256=None, intent="travel_and_defend", axisOrder=["x","y","z"], upAxis="y",
                requiresFreshQualification=True, executionEligible=False,
                points=[point(i,p) for i,p in enumerate(points)])
    return rehearse_bytes(json.dumps(plan).encode(), scenario="recovered", attack_at=[6.],
                          height_at=height, surface_profile=list, validate_sweep=lambda a,b: True,
                          bridge_bounds=bridges, blockers=barriers)


class LinkedTests(unittest.TestCase):
    def test_continuous_or_split_barrier_requires_every_turn_and_release(self):
        for split, counts in ((False,[2]), (True,[1,1])):
            with self.subTest(split=split):
                r = fixture(split=split)
                self.assertEqual(r["status"], "arrived", r["reason"])
                self.assertEqual(r["settledStops"], [5])
                self.assertTrue(r["holds"])
                self.assertEqual([j["switchbacks"] for j in r["rejoins"]], counts)
                rows = {s["time"]:s for s in r["samples"]}
                for j in r["rejoins"]:
                    self.assertTrue(j["tight"])
                    self.assertEqual(j["bends"], 2*j["switchbacks"])
                    self.assertLessEqual(j["advanceXZ"], 26. if split else 48.)
                    self.assertLessEqual(j["missXZ"], .05)
                    self.assertFalse(rows[j["time"]]["movement"])
                    self.assertTrue(rows[j["settledAt"]]["released"])
                    guides = j["guides"]
                    length = sum(math.dist(p,q) for p,q in zip(guides,guides[1:]))
                    self.assertLessEqual(length, 34. if split else 60.)
                    trace = iter(s["xyz"] for t,s in rows.items() if j["time"] <= t <= j["settledAt"])
                    for p in guides[1:-1]:
                        self.assertTrue(any(math.dist(p,xyz) <= .01 for xyz in trace), p)
                if split:
                    self.assertLess(r["rejoins"][0]["settledAt"],r["rejoins"][1]["time"])
                else:
                    self.assertGreater(r["rejoins"][0]["advanceXZ"], 42.)
                for s,t in zip(r["samples"],r["samples"][1:]):
                    if s["combat"] or s["state"] == "holding":
                        self.assertFalse(s["movement"])
                    self.assertAlmostEqual(math.dist(s["xyz"], t["xyz"]), 6*s["forwardSeconds"])

    def test_extension_cannot_skip_a_stop_or_cross_an_unrelated_leg_or_bridge(self):
        for options in (dict(stop=3), dict(end=70), dict(bridges=[((3,6),(18,21))]),
                        dict(points=GUIDES+[(1,0,11),(-5,0,11)]),
                        dict(missing=lambda x,z: 4. < x < 6.)):
            with self.subTest(options=options):
                report = fixture(**options)
                self.assertEqual(report["status"], "blocked")
                self.assertFalse(report["rejoins"])
                self.assertTrue(report["releasedAtEnd"])

    def test_both_inside_lanes_need_independent_ground(self):
        def no_inside(x,z):
            # Both U interiors are unsupported. The centerlines remain known.
            return (0.1 < x < 6.9 and 23 < z < 27.9 or
                    7.1 < x < 13.9 and 12.1 < z < 17)
        report = fixture(missing=no_inside)
        self.assertEqual(report["status"], "blocked")
        self.assertFalse(report["rejoins"])
