"""Offline checked bends around a mapped obstruction, never a new route entry."""
import math
import unittest
from dataclasses import replace
from rift_taxi.route_surface import RouteSurface
from rift_taxi.saved_route import SavedRoute, CombatFrame
from rift_taxi.journey_safety import HealthSample
from rift_taxi.corridor_follow import Corridor
from rift_taxi.corridor_rejoin import RejoinPolicy
from rift_taxi.contracts import TraceError


CLEAR = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
HIT = replace(CLEAR, attacked=True, combat=True, current=90)

def surface(z):
    # A small mapped fence post on a sloping grid. Neither endpoint touches
    # the object but a direct return cuts through the swept envelope.
    terrain = dict(xMin=-5, zMin=-5, cols=18, rows=18, step=1,
                   heights=[(i%18-5)*.1 for i in range(18*18)])
    fence = dict(kind="other", name="Fence post", ymin=0., ymax=2.,
                 polygon=[[.92,z-.08], [1.08,z-.08], [1.08,z+.08], [.92,z+.08]])
    return RouteSurface(dict(terrain=[terrain], features=[fence]))


def driver(s):
    def point(z, kind, fight=False):
        return dict(name=str(z), kind=kind, xyz=[0.,0.,z],
                    action="fight" if fight else "travel", radius=3 if fight else None)
    plan = dict(schema="taxi.route-plan/1", name="Stops", zone="Synthetic", mapId="test",
                mapSha256=None, intent="travel_and_defend", axisOrder=["x","y","z"], upAxis="y",
                requiresFreshQualification=True, executionEligible=False, points=[
                    point(0, "guide"), point(4, "hard_stop", True), point(8, "destination")])
    return SavedRoute(plan, "actor", surface_profile=s.profile,
                      height_at=s.height_at, validate_sweep=s.validate_sweep)

class DetourTests(unittest.TestCase):
    def test_sloped_fence_return_freezes_the_route_and_never_counts_a_stop_twice(self):
        for station in (False, True):
            with self.subTest(station=station):
                s = surface(3.9 if station else 1.5)
                d = driver(s)
                xyz, yaw, released = (0.,0.,0.), 0., True
                anchor = guides = knock_at = None
                trace = []
                returns = 0
                for i in range(220):
                    if anchor is None and (d.station is not None if station else i == 5):
                        anchor, knock_at = xyz, i+1
                    if i == knock_at:
                        xyz = (2., .2, xyz[2])
                    hit = knock_at is not None and i <= knock_at
                    health = replace(HIT if hit else CLEAR, tick=i/20, released=released)
                    cmd = d.update(xyz, yaw, health, CombatFrame(area_clear=not hit))
                    motion = cmd.motion
                    f = d.station_return or d.follower.active
                    if f is not d.follower:
                        self.assertEqual(d.rejoin_anchor, anchor)
                        self.assertEqual(d.target, 1)
                        self.assertEqual(d.settled, [1] if station else [])
                        self.assertGreaterEqual(d.follower.path.end_room(xyz), .01)
                        self.assertLessEqual(math.dist(anchor[::2],xyz[::2]), 3.)
                        if guides is None:
                            guides, progress = f.path.guides, d.follower.progress
                            self.assertIn(len(guides), (3,4))
                            self.assertLessEqual(f.path.length, 5.)
                            self.assertEqual(guides[-1][::2], anchor[::2])
                        self.assertEqual(guides, f.path.guides)
                        self.assertEqual(progress, d.follower.progress)
                        trace.append(xyz)
                    if motion.reason in ("station-rejoined", "rejoined"):
                        returns += 1
                        self.assertTrue(released)
                        self.assertLessEqual(math.dist(xyz[::2], anchor[::2]), .05)
                        self.assertIsNone(d.rejoin_anchor)
                        self.assertIsNotNone(guides)
                        for bend in guides[1:-1]:
                            self.assertLessEqual(min(math.dist(p,bend) for p in trace), .01)
                    self.assertNotIn(motion.state, ("stopped","blocked"), motion)
                    if motion.state == "arrived":
                        break
                    if motion.forward:
                        s.validate_sweep(xyz, cmd.next_xyz)
                        xyz = cmd.next_xyz
                    yaw = (yaw+motion.turn_degrees+180)%360-180
                    released = not (motion.forward or motion.turn_degrees)
                self.assertEqual(motion.state, "arrived")
                self.assertTrue(trace)
                self.assertEqual(returns, 1)
                self.assertEqual(d.settled, [1,2])

    def setUp(self):
        self.path = Corridor([(0,0,0), (0,0,8)], .25)
        self.anchor = (0.,0.,3.)
        self.landing = (2.,0.,3.)

    def test_finite_search_and_no_escape_through_unknown_ground(self):
        for missing in (False, True):
            attempts = []
            def veto(a, b):
                attempts.append((a,b))
                raise TraceError("mapped obstacle wall")
            def height(x, z):
                return None if missing and z != 3. else 0.
            policy = RejoinPolicy(list, height, veto)
            with self.assertRaisesRegex(TraceError, "mapped obstacle wall"):
                policy.plan(self.path, 3., self.anchor, self.landing)
            self.assertLessEqual(len(attempts), 21)
            self.assertEqual(len(attempts) == 1, missing)

    def test_bridge_unknown_support_and_bad_validator_results_are_not_obstacles(self):
        for reason in ("bridge obstruction 1/3", "unsupported movement sweep", None):
            checks = []
            def veto(a, b):
                checks.append((a,b))
                if reason:
                    raise TraceError(reason)
                return 0
            policy = RejoinPolicy(list, lambda x,z: 0., veto)
            with self.assertRaisesRegex(TraceError, reason or "unsafe-rejoin-sweep"):
                policy.plan(self.path, 3., self.anchor, self.landing)
            self.assertEqual(len(checks), 1)

    def test_no_bypass_if_only_clear_side_crosses_the_stop_plane(self):
        def wall(a,b):
            return not (min(a[0],b[0]) <= 1. <= max(a[0],b[0]) and min(a[2],b[2]) <= 8.05)
        policy = RejoinPolicy(list, lambda x,z: 0., wall)
        with self.assertRaisesRegex(TraceError, "unsafe-rejoin-sweep"):
            policy.plan(self.path, 7.9, (0,0,7.9), (2,0,7.9))

    def test_turns_never_commit_a_previous_clearance_result(self):
        blocked = False
        def check(a, b):
            return not blocked and (a[2] != 3. or b[2] != 3.)
        policy = RejoinPolicy(list, lambda x,z: 0., check)
        f = policy.follower(self.path, 3., self.anchor, self.landing, "actor")
        self.assertEqual(f.path.width, .25)
        self.assertEqual(len(f.path.guides), 3)
        yaw = 0.
        move = f.update(self.landing, yaw, CLEAR)
        self.assertEqual(move.state, "aligning")
        blocked = True
        for i in range(1, 25):
            yaw += move.turn_degrees
            move = f.update(self.landing, yaw, replace(CLEAR,tick=i*.05))
            self.assertFalse(move.forward)
            if move.state == "blocked":
                break
        self.assertEqual(move.reason, "unsafe-rejoin-sweep")
