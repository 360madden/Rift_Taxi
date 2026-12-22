"""Bounded, observed bypasses across ordinary source bends only."""
from dataclasses import replace
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.corridor_rejoin import RejoinPolicy
from rift_taxi.journey_safety import HealthSample
from rift_taxi.plan_rehearsal import _blocked_sweep


CLEAR = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
VETO = "mapped obstacle rehearsal barrier"
START = (0.,0.,3.6)


def route(bends):
    corners = [(0,0,0), (0,0,7), (3,0,10), (3,0,14), (6,0,17)][:bends+1]
    x, _, z = corners[-1]
    return Corridor([*corners, (x+18*(bends%2),0,z+18)], .5)


def arm(path, *, bridges=(), missing=False, until=None):
    barriers = []
    arc = 4.4
    while arc < (until or path.stations[-2]+2.5):
        x,_,z = path.at(arc)
        barriers.append((x,z,.6))
        arc += .8
    sweep = _blocked_sweep(lambda a,b: None, barriers)
    def height(x,z):
        return None if missing and 8. < z < 9. else 0.
    policy = RejoinPolicy(list, height, sweep, bridge_bounds=bridges)
    f = CorridorFollower(path, "actor", rejoin=policy)
    f.progress = START[2]
    f.update(START, 0., CLEAR)
    return f


class BendTests(unittest.TestCase):
    def test_each_bend_is_walked_before_the_same_measured_route_resumes(self):
        for bends in (1, 2, 3):
            with self.subTest(bends=bends):
                path = route(bends)
                follower = arm(path)
                pause = follower.bypass(VETO)
                self.assertFalse(pause.forward or pause.turn_degrees)
                correction = follower.active
                self.assertEqual(correction.rejoin_bends, bends)
                self.assertLessEqual(correction.path.length, 34.)
                self.assertLessEqual(follower.rejoin_advance, 26.)
                target = START[2]+follower.rejoin_advance
                self.assertEqual(path.at(target), follower.rejoin_anchor)
                xyz, yaw, released = START, 0., True
                observed = []
                for i in range(1, 200):
                    observed.append(xyz)
                    h = replace(CLEAR, tick=i*.05, released=released, attacked=i==38)
                    intent = follower.update(xyz, yaw, h)
                    if intent.reason == "rejoined":
                        break
                    self.assertNotIn(intent.state, ("blocked","stopped","arrived"), intent)
                    if 38 <= i < 79:
                        self.assertEqual(intent.state, "holding")
                        self.assertFalse(intent.forward or intent.turn_degrees)
                    self.assertEqual(follower.rejoin_bends, bends)
                    self.assertEqual(follower.progress, START[2])
                    yaw = (yaw+intent.turn_degrees+180.)%360.-180.
                    step = follower.speed*intent.forward_seconds
                    xyz = (xyz[0]-step*math.sin(math.radians(yaw)), 0.,
                           xyz[2]+step*math.cos(math.radians(yaw)))
                    correction.policy.sweep(observed[-1], xyz)
                    released = not (intent.forward or intent.turn_degrees)
                else:
                    self.fail("bypass did not settle")
                self.assertTrue(released)
                self.assertEqual(follower.rejoin_bends, 0)
                self.assertAlmostEqual(follower.progress, target, delta=.05)
                for corner in correction.path.guides[1:-1]:
                    self.assertLessEqual(min(math.dist(p,corner) for p in observed), .01)

    def test_four_bends_sharp_turn_or_other_branch_cannot_be_bypassed(self):
        sharp = Corridor([(0,0,0),(0,0,7),(12,0,7)], .5)
        crossing = Corridor([(0,0,0),(0,0,7),(3,0,10),(3,0,28),
                             (-3,0,8),(8,0,8)], .5)
        for path, until in ((route(4),19.), (sharp,10.), (crossing,13.)):
            f = arm(path, until=until)
            with self.assertRaises(TraceError):
                f.bypass(VETO)
            self.assertEqual(f.intent.state, "blocked")
            self.assertEqual(f.rejoin_bends, 0)

    def test_missing_ground_and_bridge_bound_inside_bend_remain_vetoes(self):
        for settings in (dict(missing=True), dict(bridges=(((1.,2.),(8.,9.)),))):
            f = arm(route(2), **settings)
            with self.assertRaises(TraceError):
                f.bypass(VETO)
            self.assertEqual(f.progress, START[2])
            self.assertIsNone(f.rejoin_anchor)
