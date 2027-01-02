"""Safe, released movement around an occupied straight segment in the offline model."""
from dataclasses import replace
import json
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.corridor_rejoin import RejoinPolicy
from rift_taxi.journey_safety import HealthSample
from rift_taxi.plan_rehearsal import rehearse_bytes
from rift_taxi.route_surface import RouteSurface


CLEAR = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
OBSTACLE = "mapped obstacle Fence strip"


def surface(start=4., length=18., width=.4, grade=0.):
    grid = dict(xMin=-6, zMin=-6, cols=13, rows=52, step=1,
                heights=[(i//13-6)*grade for i in range(13*52)])
    fence = dict(kind="other", name="Fence strip", ymin=-1., ymax=20.,
                 polygon=[[-width,start], [width,start], [width,start+length], [-width,start+length]])
    return RouteSurface(dict(terrain=[grid], features=[fence]))


def rehearse(start, length, width, attack):
    grade = .05
    def point(z, kind):
        return dict(name=str(z), kind=kind, xyz=[0., z*grade, z], action="travel", radius=None)
    plan = dict(schema="taxi.route-plan/1", name="Fence", zone="Synthetic", mapId="test",
                mapSha256=None, intent="travel_and_defend", axisOrder=["x","y","z"], upAxis="y",
                requiresFreshQualification=True, executionEligible=False,
                points=[point(0,"guide"), point(34,"hard_stop"), point(38,"destination")])
    s = surface(start, length, width, grade)
    return rehearse_bytes(json.dumps(plan).encode(), scenario="recovered", attack_at=attack,
                          height_at=s.height_at, surface_profile=s.profile, validate_sweep=s.validate_sweep)


class BypassTests(unittest.TestCase):
    def test_long_fence_uses_observations_and_settles_both_stops_after_surprise(self):
        for start, length, width, bends in ((4.2,12.,.4,2), (4.,24.,.8,3)):
            with self.subTest(length=length):
                report = rehearse(start, length, width, [2.8])
                self.assertEqual(report["status"], "arrived", report["reason"])
                self.assertEqual(report["settledStops"], [1,2])
                self.assertTrue(report["releasedAtEnd"])
                bypass, = report["rejoins"]
                self.assertTrue(bypass["reroute"])
                self.assertLessEqual(bypass["advanceXZ"], 26.)
                self.assertGreater(bypass["advanceXZ"], length)
                self.assertLessEqual(bypass["missXZ"], .05)
                guides = bypass["guides"]
                self.assertEqual(len(guides), bends+2)
                if bends == 3:
                    self.assertAlmostEqual(guides[0][2]-guides[1][2], .60)
                self.assertLessEqual(sum(math.dist(a[::2],b[::2]) for a,b in zip(guides,guides[1:])), 34.)
                self.assertLessEqual(max(abs(p[0]) for p in guides), 3.)
                samples = report["samples"]
                pause = next(p for p in samples if p["time"] == bypass["time"])
                self.assertFalse(pause["movement"])
                self.assertTrue(report["holds"])
                for a,b in zip(samples,samples[1:]):
                    if a["state"] == "holding" or a["combat"]:
                        self.assertFalse(a["movement"])
                    self.assertAlmostEqual(math.dist(a["xyz"][::2], b["xyz"][::2]),
                                           6*a["forwardSeconds"])

    def pending(self, path=None, *, walls=(), s=None, height=None):
        s = s or surface()
        p = RejoinPolicy(s.profile, height or s.height_at, s.validate_sweep, bridge_bounds=walls)
        f = CorridorFollower(path or Corridor([(0,0,0), (0,0,34)], 1.), "actor", rejoin=p)
        f.progress = 3.6
        self.assertTrue(f.update((0.,0.,3.6), 0., CLEAR).forward)
        return f

    def test_first_frame_needs_release_and_stable_pose_before_turn_or_step(self):
        for xyz, released, reason in (((0,0,3.6),False,"release-failed"),
                                      ((0,0,3.55),True,"bypass-start-drift")):
            f = self.pending()
            self.assertEqual(f.bypass(OBSTACLE).reason, "obstacle-bypass")
            self.assertTrue(f.rejoin_bypass)
            move = f.update(xyz, 0., replace(CLEAR, tick=.05, released=released))
            self.assertEqual(move.reason, reason)
            self.assertFalse(move.forward or move.turn_degrees)
            self.assertEqual(f.progress, 3.6)
            self.assertIs(f.update(xyz, 0., replace(CLEAR, tick=.1)), move)

    def test_new_obstruction_latches_failure_without_a_recursive_bypass(self):
        f = self.pending()
        f.bypass(OBSTACLE)
        f.active.policy.validate_sweep = lambda a,b: False
        move = f.update((0.,0.,3.6), 0., replace(CLEAR, tick=.05))
        self.assertEqual(move.state, "blocked")
        self.assertFalse(move.forward or move.turn_degrees)
        with self.assertRaises(TraceError):
            f.bypass(OBSTACLE)

    def test_stop_bend_bridge_crossing_terrain_loss_and_wide_or_long_barriers_refuse(self):
        for case in (
                dict(path=Corridor([(0,0,0),(0,0,20)], 1.)),
                dict(path=Corridor([(0,0,0),(0,0,8),(9,0,8)], 1.)),
                dict(path=Corridor([(0,0,0),(0,0,34),(5,0,9),(-5,0,9)], 1.)),
                dict(walls=(((-2,2),(14,15)),)),
                dict(height=lambda x,z: None if 10. < z < 11. else 0.),
                dict(s=surface(width=4.)), dict(s=surface(length=28.))):
            f = self.pending(**case)
            with self.assertRaises(TraceError):
                f.bypass(OBSTACLE)
            self.assertIsNone(f.rejoin_anchor)
            self.assertFalse(f.rejoin_bypass)
            blocked = f.intent
            self.assertEqual(blocked.state, "blocked")
            self.assertIs(f.update((0.,0.,3.6), 0., replace(CLEAR, tick=.05)), blocked)

    def test_knock_can_use_long_bypass_only_when_the_authored_leg_is_obstructed(self):
        def sweep(a,b):
            if (min(a[0],b[0]) <= .35 <= max(a[0],b[0]) and max(a[2],b[2]) < 8.
                    or max(a[0],b[0]) < .1 and 4. < max(a[2],b[2]) < 18.):
                raise TraceError(OBSTACLE)
        p = RejoinPolicy(list, lambda x,z: 0., sweep)
        args = Corridor([(0,0,0),(0,0,34)],1.), 3., (0,0,3), (2,0,3), "actor"
        with self.assertRaisesRegex(TraceError, OBSTACLE):
            p.follower(*args)  # Already settled at a station.
        correction = p.follower(*args, forward_from=3.)
        self.assertTrue(correction.rejoin_bypass)
        self.assertGreater(correction.rejoin_advance, 15.)
        self.assertEqual(correction.path.guides[0], (2.,0.,3.))
