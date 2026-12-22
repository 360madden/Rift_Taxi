"""Short observed knockbacks against inert support and sweep callbacks."""
from dataclasses import replace
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.corridor_rejoin import RejoinPolicy, _ReturnFollower
from rift_taxi.journey_safety import HealthSample


CLEAR = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
HIT = replace(CLEAR, attacked=True, combat=True, current=90)


class RejoinTests(unittest.TestCase):
    def setUp(self):
        self.sweeps = []
        self.clear = True
        self.policy = RejoinPolicy(lambda guide: guide, lambda x,z: 0., self.sweep)
        self.path = Corridor([(0,0,0), (0,0,4), (0,0,8)], 1.)

    def sweep(self, start, end):
        self.sweeps.append((start, end))
        return self.clear

    def begin(self, xyz=(0.,0.,3.)):
        self.tick = 0
        self.f = CorridorFollower(self.path, CLEAR.identity, rejoin=self.policy)
        self.f.progress = 3.
        self.assertTrue(self.step(xyz).forward)
        self.assertEqual(self.step(xyz, HIT).state, "holding")

    def step(self, xyz, health=CLEAR, yaw=0.):
        self.tick += 1
        return self.f.update(xyz, yaw, replace(health, tick=self.tick/20))

    def test_return_requires_actual_movement_to_original_station_before_resuming(self):
        self.begin()
        knocked = (2.,0.,4.5)
        self.assertEqual(self.step(knocked, HIT).state, "holding")
        self.assertEqual(self.f.rejoin_anchor, (0.,0.,3.))
        self.assertGreaterEqual(len(self.sweeps), 9)
        for a,b in self.sweeps:
            self.assertLessEqual(math.dist(a,b), .300001)
        for _ in range(40):
            self.assertEqual(self.step(knocked).state, "holding")
        xyz, yaw = knocked, 90.
        for _ in range(90):
            move = self.step(xyz, yaw=yaw)
            self.assertEqual(self.f.progress, 3.)
            if move.reason == "rejoined":
                break
            self.assertNotIn(move.state, ("blocked","stopped","arrived"), move)
            self.assertIsNot(self.f.active, self.f)
            mid = math.radians(yaw + move.turn_degrees/2)
            advance = move.forward_seconds*self.f.speed
            xyz = (xyz[0]-advance*math.sin(mid), 0., xyz[2]+advance*math.cos(mid))
            yaw += move.turn_degrees
        else:
            self.fail("rejoin never settled")
        self.assertLessEqual(math.dist(xyz, (0.,0.,3.)), .05)
        self.assertIsNone(self.f.rejoin_anchor)
        self.assertIs(self.f.active, self.f)
        self.assertEqual(self.step(xyz, yaw=yaw).state, "aligning")
        self.assertEqual(self.f.progress, 3.)

    def test_detour_splits_short_turn_and_forward_remainders(self):
        # The 18 degree rotation and 0.94 unit leg would leave just
        # 0.8 degrees and 0.04 units after full-sized requests. Neither
        # remainder would be a 10 ms input at the modeled rates.
        xyz, corner, anchor = (.94,0.,2.4), (0.,0.,2.4), (0.,0.,3.)
        driver = _ReturnFollower(Corridor([xyz,corner,anchor],1.), "actor", policy=self.policy,
                                 original=self.path, station=3., anchor=anchor, forward=None)
        yaw, visits, strokes = 72., [], []
        for tick in range(55):
            visits.append(xyz)
            move = driver.update(xyz, yaw, replace(CLEAR, tick=tick/20))
            if move.state in ("arrived", "blocked", "stopped"):
                break
            strokes.extend(d for d in (abs(move.turn_degrees)/driver.rate, move.forward_seconds) if d)
            mid = math.radians(yaw+move.turn_degrees/2)
            length = driver.speed*move.forward_seconds
            xyz = (xyz[0]-length*math.sin(mid), 0., xyz[2]+length*math.cos(mid))
            yaw += move.turn_degrees
        self.assertEqual(move.state, "arrived")
        self.assertLess(min(math.dist(p, corner) for p in visits), 1e-8)
        self.assertLessEqual(math.dist(xyz, anchor), .05)
        self.assertGreaterEqual(min(strokes), .010)
        self.assertLessEqual(max(strokes), .05000001)
        self.assertTrue(self.sweeps)

    def test_knock_on_first_attack_uses_last_verified_pose(self):
        self.tick = 0
        self.f = CorridorFollower(self.path, "actor", rejoin=self.policy)
        self.assertTrue(self.step((0,0,0)).forward)
        move = self.step((3,0,0), replace(HIT,released=False))
        self.assertEqual(move.state, "holding")
        self.assertEqual(self.f.rejoin_anchor, (0.,0.,0.))
        self.assertEqual(self.step((3,0,0), replace(HIT,released=False)).reason, "release-failed")

    def test_cannot_explain_ordinary_jump_as_combat_or_accept_drift_in_quiet(self):
        for bad in (CLEAR, replace(CLEAR,current=95), replace(CLEAR,target=True)):
            self.begin()
            self.assertEqual(self.step((2,0,3), bad).reason, "pose-jump")
        self.begin()
        self.step((1,0,3), HIT)
        self.assertEqual(self.step((1.15,0,3)).state, "blocked")

    def test_unknown_ground_unsafe_sweep_or_wrong_floor_never_rejoins(self):
        for policy in (
                RejoinPolicy(list, lambda x,z: None if .7<x<1.3 else 0., self.sweep),
                RejoinPolicy(list, lambda x,z: 0., lambda a,b: False),
                RejoinPolicy(list, lambda x,z: 2., self.sweep),
                RejoinPolicy(lambda p: [p[0], (1.,1.,3.), p[1]], lambda x,z: 0., self.sweep)):
            with self.assertRaises(TraceError):
                policy.plan(self.path, 3., (0,0,3), (2,0,3))

    def test_cap_stop_plane_and_anchor_must_hold_even_for_valid_terrain(self):
        for arc, anchor, xyz in (
                (3., (0,0,3), (3.01,0,3)), (7., (0,0,7), (0,0,8.)),
                (3., (0,0,7), (1,0,7)), (3., (0,0,3), (1,2,3))):
            with self.assertRaises(TraceError):
                self.policy.plan(self.path, arc, anchor, xyz)

    def test_far_stop_plane_on_a_winding_corridor_is_local_to_final_approach(self):
        path = Corridor([(0,0,0), (0,0,12), (8,0,12), (8,0,7)], 1.)
        anchor, xyz = (0,0,3), (1,0,3)
        self.assertLess(path.end_room(xyz), 0.)
        f = self.policy.follower(path, 3., anchor, xyz, "actor")
        self.assertTrue(f.update(xyz, 90., CLEAR).forward)
        near = Corridor([(0,0,0), (0,0,12), (2,0,12), (2,0,3.5)], 1.)
        with self.assertRaisesRegex(TraceError, "past-stop-plane"):
            self.policy.plan(near, 3., anchor, xyz)

    def test_recheck_a_newly_blocked_sweep_during_return(self):
        f = self.policy.follower(self.path, 3., (0,0,3), (1,0,3), "actor")
        self.assertTrue(f.update((1,0,3), 90., CLEAR).forward)
        self.clear = False
        move = f.update((.7,0,3), 90., replace(CLEAR, tick=.05, released=False))
        self.assertEqual((move.state, move.reason), ("blocked", "unsafe-rejoin-sweep"))
        self.assertFalse(move.forward)
        self.clear = True
        self.assertIs(f.update((.7,0,3), 90., replace(CLEAR, tick=.10)), move)

    def test_revalidate_after_quiet_and_reject_if_obstacle_changed(self):
        self.begin()
        xyz = (1.,0.,3.)
        self.step(xyz, HIT)
        self.clear = False
        for _ in range(42):
            move = self.step(xyz)
        self.assertEqual(move.state, "blocked")
        self.assertFalse(move.forward)
        self.assertEqual(self.step((0,0,3)), move)

    def test_silent_or_stale_pose_cannot_finish_the_correction(self):
        self.begin()
        self.step((1,0,3), HIT)
        self.assertEqual(self.step((1,0,3), replace(CLEAR,fresh=False)).reason, "stale-feed")

    def test_terrain_profile_supports_a_sloping_return_without_flattening_xyz(self):
        def profile(guides):
            return [guides[0], (1., .25, 3.), guides[1]]
        policy = RejoinPolicy(profile, lambda x,z: .25*x, self.sweep)
        f = policy.follower(self.path, 3., (0,.06,3), (2,.54,3), "actor")
        self.assertEqual(f.path.guides, ((2.,.5,3.), (0.,0.,3.)))
        self.assertEqual(f.anchor, (0.,.06,3.))
        self.assertTrue(f.update((2,.54,3), 90., CLEAR).forward)
        self.assertEqual(self.sweeps[-1], ((2.,.54,3.), (1.7,.425,3.)))

    def test_repeated_hits_cannot_chain_a_longer_displacement(self):
        self.begin()
        self.assertEqual(self.step((2,0,3), HIT).state, "holding")
        self.assertEqual(self.step((3.5,0,3), HIT).reason, "rejoin-too-far")

    def test_actor_change_during_active_correction_latches_stop(self):
        self.begin()
        xyz = (1.,0.,3.)
        self.step(xyz, HIT)
        for _ in range(42):
            move = self.step(xyz, yaw=90.)
        self.assertTrue(move.forward)
        move = self.step((.7,0,3), replace(CLEAR, identity="other"), yaw=90.)
        self.assertEqual((move.state, move.reason), ("stopped", "identity-changed"))
        self.assertIs(self.step((0,0,3)), move)

    def test_rejoin_stops_if_actor_does_not_advance(self):
        self.begin()
        xyz = (1.5,0.,3.)
        self.step(xyz, HIT)
        for _ in range(75):
            move = self.step(xyz, yaw=90.)
        self.assertEqual((move.state, move.reason), ("blocked", "no-progress"))
        self.assertEqual(self.f.progress, 3.)
