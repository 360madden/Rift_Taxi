"""Bounded, observed bypasses across ordinary source bends only."""
from dataclasses import replace
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.corridor_rejoin import RejoinPolicy, _Arms, _ForwardSpan, _leg_distance, _near
from rift_taxi.journey_safety import HealthSample
from rift_taxi.plan_rehearsal import _blocked_sweep


CLEAR = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
VETO = "mapped obstacle rehearsal barrier"
START = (0.,0.,3.6)


def route(bends):
    corners = [(0,0,0), (0,0,7), (3,0,10), (3,0,14), (6,0,17)][:bends+1]
    x, _, z = corners[-1]
    return Corridor([*corners, (x+18*(bends%2),0,z+18)], .5)


def arm(path, *, bridges=(), missing=False, until=None, support=None):
    barriers = []
    arc = 4.4
    while arc < (until or path.stations[-2]+2.5):
        x,_,z = path.at(arc)
        barriers.append((x,z,.6))
        arc += .8
    sweep = _blocked_sweep(lambda a,b: None, barriers)
    def height(x,z):
        return None if missing and 8. < z < 9. else 0.
    policy = RejoinPolicy(list, support or height, sweep, bridge_bounds=bridges)
    f = CorridorFollower(path, "actor", rejoin=policy)
    f.progress = START[2]
    f.update(START, 0., CLEAR)
    return f


class BendTests(unittest.TestCase):
    def test_rounding_onto_corner_keeps_point_clearance_and_exit_limits(self):
        # The station immediately before a bend and the bend itself
        # can map to the same world coordinate on a large source grid.
        path = Corridor([(4096.,0.,4096.),(4096.,0.,4103.),(4110.,0.,4103.)], .5)
        base = math.nextafter(path.stations[1], 0.)
        start, end = path.at(base), path.at(base+4.)
        self.assertEqual(start, path.guides[1])
        span = _ForwardSpan(path, _Arms(path), 0, base, 4., start, [start,end], (), bypass=True)
        self.assertEqual(span.center[0],span.center[1])
        span.check(start)
        span.check(path.at(base+2.))
        with self.assertRaisesRegex(TraceError,"outside-forward-rejoin"):
            span.check((end[0]+.02,0.,end[2]))
        # The collapsed arm remains part of separation checks. Ignoring
        # it could admit a second branch next to the attempted return.
        self.assertEqual(_leg_distance(start,start,(4099.,17.,4107.)),5.)
        self.assertTrue(_near(start,start,(4094.,0.,4104.),(4098.,0.,4104.),1.))
        self.assertFalse(_near(start,start,(4094.,0.,4104.),(4098.,0.,4104.),.99))

    def test_each_bend_is_walked_before_the_same_measured_route_resumes(self):
        right = Corridor([(0,0,0),(0,0,7),(12,0,7)], .5)
        diagonal = Corridor([(0,0,0),(0,0,10),(15,0,-5)], .5)
        switchback = Corridor([(0,0,0),(0,0,10),(6,0,10),(6,0,-12)], .5)
        cases = [(route(b), None, b) for b in (1,2,3)]
        cases.extend([(right,10.,1), (diagonal,14.,1), (switchback,18.,2)])
        for path, until, bends in cases:
            with self.subTest(bends=bends, until=until):
                follower = arm(path, until=until)
                pause = follower.bypass(VETO)
                self.assertFalse(pause.forward or pause.turn_degrees)
                correction = follower.active
                self.assertEqual(correction.rejoin_bends, bends)
                self.assertIs(correction.rejoin_tight, until is not None)
                self.assertIs(follower.rejoin_tight, until is not None)
                if path is switchback:
                    self.assertGreater(follower.rejoin_anchor[2], START[2])
                    self.assertGreater(max(p[2] for p in correction.path.guides), 10.)
                self.assertLessEqual(correction.path.length, 34.)
                self.assertLessEqual(follower.rejoin_advance, 26.)
                target = START[2]+follower.rejoin_advance
                self.assertEqual(path.at(target), follower.rejoin_anchor)
                xyz, yaw, released = START, 0., True
                observed = []
                for i in range(1, 250):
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
                self.assertFalse(follower.rejoin_tight)
                self.assertAlmostEqual(follower.progress, target, delta=.05)
                for corner in correction.path.guides[1:-1]:
                    self.assertLessEqual(min(math.dist(p,corner) for p in observed), .01)

    def test_four_bends_unsafe_reversal_narrow_arms_or_other_branch_cannot_be_bypassed(self):
        sharp = Corridor([(0,0,0),(0,0,9),(2,0,-12)], .5)
        narrow = Corridor([(0,0,0),(0,0,10),(.9,0,10),(.9,0,-12)], .5)
        crossing = Corridor([(0,0,0),(0,0,7),(3,0,10),(3,0,28),
                             (-3,0,8),(8,0,8)], .5)
        for path, until in ((route(4),19.), (sharp,13.), (narrow,14.), (crossing,13.)):
            f = arm(path, until=until)
            with self.assertRaises(TraceError):
                f.bypass(VETO)
            self.assertEqual(f.intent.state, "blocked")
            self.assertEqual(f.rejoin_bends, 0)

    def test_switchback_cannot_jump_to_the_return_arm_or_leave_the_checked_leg(self):
        path = Corridor([(0,0,0),(0,0,10),(6,0,10),(6,0,-12)], .5)
        for xyz,reason in (((6.,0.,6.8),"pose-jump"), ((0.,0.,3.7),"left-switchback-leg")):
            f = arm(path, until=18.)
            f.bypass(VETO)
            self.assertEqual(f.update(START, 0., replace(CLEAR,tick=.05)).state, "aligning")
            failed = f.update(xyz, 0., replace(CLEAR, tick=.1))
            self.assertEqual(failed.reason, reason)
            self.assertFalse(failed.forward or failed.turn_degrees)
            self.assertEqual(f.progress, START[2])

    def test_missing_ground_outside_the_hairpin_cannot_be_filled_by_an_inside_cut(self):
        path = Corridor([(0,0,0),(0,0,10),(6,0,10),(6,0,-12)], .5)
        def support(x,z):
            return None if z > 10. else 0.
        f = arm(path, until=18., support=support)
        with self.assertRaises(TraceError):
            f.bypass(VETO)
        self.assertFalse(f.rejoin_tight)
        self.assertEqual(f.progress, START[2])

    def test_missing_ground_and_bridge_bound_inside_bend_remain_vetoes(self):
        for settings in (dict(missing=True), dict(bridges=(((1.,2.),(8.,9.)),))):
            switchback = Corridor([(0,0,0),(0,0,10),(6,0,10),(6,0,-12)], .5)
            for path in (route(2), switchback):
                f = arm(path, **settings)
                with self.assertRaises(TraceError):
                    f.bypass(VETO)
                self.assertEqual(f.progress, START[2])
                self.assertIsNone(f.rejoin_anchor)
