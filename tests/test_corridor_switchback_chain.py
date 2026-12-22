"""Adversarial straight and skewed chains on a synthetic sloped surface."""
from dataclasses import replace
import json
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.corridor_rejoin import RejoinPolicy
from rift_taxi.journey_safety import HealthSample
from rift_taxi.plan_rehearsal import _blocked_sweep, rehearse_bytes


def height(x,z):
    return .025*x-.04*z


def point(x,z):
    return (x, height(x,z), z)


def road(n, skew=1.3):
    points = [point(0.,0.)]
    for i in range(n):
        z = 12. if i%2 else 28.
        x = 7.*i + skew*(i%2)
        points.extend((point(x,z), point(x+7.,z+skew)))
    points.append(point(x+7., z+(20. if n%2 == 0 else -20.)))
    return Corridor(points, 1.)


def obstacles(path, split=None):
    gap = path.stations[2*split]+8. if split else -100.
    return [(*path.at(i)[::2], .70) for i in range(22, math.ceil(path.stations[-2]+6.)+1)
            if abs(gap-i) > 1.7]


def run_chain(n, *, split=None, bridges=(), support=height, skew=1.3, stop=None):
    path = road(n, skew)
    points = []
    for i,p in enumerate(path.guides):
        kind = "destination" if i == len(path.guides)-1 else "hard_stop" if i == stop else "guide"
        points.append(dict(name=str(i), kind=kind, action="travel", radius=None, xyz=p))
    raw = json.dumps(dict(schema="taxi.route-plan/1", name="Chain", zone="Synthetic",
                          mapId="test", mapSha256=None, intent="travel_and_defend",
                          axisOrder=["x","y","z"], upAxis="y", requiresFreshQualification=True,
                          executionEligible=False, points=points)).encode()
    return rehearse_bytes(raw, scenario="recovered", attack_at=[6.,16.,26.], height_at=support,
                          surface_profile=list, validate_sweep=lambda a,b: None,
                          blockers=obstacles(path, split), bridge_bounds=bridges)


class ChainTests(unittest.TestCase):
    def test_skewed_long_chain_only_counts_observed_exit_vertices(self):
        for n,skew in ((3,.75), (6,1.3), (8,1.9)):
            with self.subTest(switchbacks=n):
                report = run_chain(n, skew=skew)
                self.assertEqual(report["status"], "arrived", report["reason"])
                self.assertEqual(report["settledStops"], [2*n+1])
                correction, = report["rejoins"]
                self.assertEqual(correction["switchbacks"], n)
                self.assertEqual(correction["bends"], 2*n)
                self.assertLessEqual(correction["advanceXZ"], 28*n)
                self.assertLessEqual(correction["missXZ"], .05)
                exits = correction["turnExits"]
                self.assertEqual(len(exits), n)
                self.assertEqual(exits, sorted(set(exits)))
                self.assertEqual(len(correction["passedTurns"]), n)
                trace = iter(report["samples"])
                for index in exits:
                    target = correction["guides"][index]
                    self.assertTrue(any(math.dist(row["xyz"],target) <= .01 for row in trace))
                self.assertGreaterEqual(len(report["holds"]), 2)
                for a,b in zip(report["samples"], report["samples"][1:]):
                    if a["combat"] or a["state"] == "holding":
                        self.assertFalse(a["movement"])
                    self.assertAlmostEqual(math.dist(a["xyz"][::2],b["xyz"][::2]), 6*a["forwardSeconds"])

    def test_real_gaps_settle_first_even_inside_the_chain_bounding_box(self):
        for split in (3,4,6):
            with self.subTest(split=split):
                r = run_chain(8, split=split)
                self.assertEqual(r["status"], "arrived", r["reason"])
                self.assertEqual([j["switchbacks"] for j in r["rejoins"]], [split,8-split])
                a,b = r["rejoins"]
                self.assertLess(a["settledAt"], b["time"])
                self.assertTrue(next(s["released"] for s in r["samples"] if s["time"] == a["settledAt"]))

    def test_combat_and_turn_frames_cannot_walk_the_chain_without_forward_intents(self):
        for attack in (False, True):
            path = road(8)
            policy = RejoinPolicy(list, height, _blocked_sweep(lambda a,b: None, obstacles(path)))
            f = CorridorFollower(path, "actor", rejoin=policy)
            f.progress = 21.2
            xyz = path.at(f.progress)
            clear = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
            self.assertTrue(f.update(xyz, 0., clear).forward)
            f.bypass("mapped obstacle rehearsal barrier")
            self.assertEqual(f.rejoin_switchbacks, 8)
            self.assertEqual(len(f.active.rejoin_turn_exits), 8)
            step = f.update(xyz, 0., replace(clear, tick=.05, attacked=attack))
            self.assertFalse(step.forward)
            self.assertEqual(step.state, "holding" if attack else "aligning")
            sign = math.copysign(1., f.active.path.guides[1][0])
            for i in (1,2):
                pose = point(i*.015*sign, xyz[2])
                step = f.update(pose, 0., replace(clear, tick=(i+1)*.05, attacked=attack))
            self.assertEqual(step.reason, "uncommanded-switchback-motion")
            self.assertFalse(step.forward or step.turn_degrees)
            self.assertEqual(f.progress, 21.2)

    def test_unrelated_fold_crossing_either_center_or_offset_is_rejected(self):
        chain = road(8)
        path = Corridor([*chain.guides, point(30.,13.)], 1.)
        policy = RejoinPolicy(list, height, _blocked_sweep(lambda a,b: None, obstacles(chain)))
        f = CorridorFollower(path, "actor", rejoin=policy)
        f.progress = 21.2
        clear = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
        self.assertTrue(f.update(path.at(f.progress), 0., clear).forward)
        with self.assertRaises(TraceError):
            f.bypass("mapped obstacle rehearsal barrier")
        self.assertFalse(f.intent.forward)
        self.assertIsNone(f.rejoin_anchor)

    def test_no_motion_for_ninth_turn_missing_floor_bridge_or_stop_in_barrier(self):
        for n,settings in ((9,{}), (8,dict(stop=9)),
                           (8,dict(support=lambda x,z: None if 36. < x < 37. else height(x,z))),
                           (8,dict(bridges=[((35,37),(13,14))]))):
            r = run_chain(n, **settings)
            self.assertEqual(r["status"], "blocked")
            self.assertFalse(r["rejoins"])
            self.assertTrue(r["releasedAtEnd"])
