"""Offline measured recovery along the same interrupted guide."""
from dataclasses import replace
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.corridor_rejoin import RejoinPolicy
from rift_taxi.journey_safety import HealthSample


CLEAR = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
HIT = replace(CLEAR, combat=True, attacked=True)
ANCHOR, LANDING = (0.,0.,3.), (2.,0.,3.)


def policy(extent=1.86, *, bridges=(), missing=False):
    def sweep(a,b):
        # A finite wall at X=1 separates the landing from the interrupted
        # route. Evaluate the crossing even between successive observations.
        if min(a[0],b[0]) <= 1. <= max(a[0],b[0]):
            t = (1.-a[0])/(b[0]-a[0] or 1.)
            if abs(a[2]+t*(b[2]-a[2])-3.) <= extent:
                raise TraceError("mapped obstacle test wall")
    def height(x,z):
        if missing and abs(x) < .1 and 3.5 < z < 4.:
            return None
        return 0.
    return RejoinPolicy(list, height, sweep, bridge_bounds=bridges)


class ForwardTests(unittest.TestCase):
    def setUp(self):
        self.path = Corridor([(0,0,0), (0,0,16)], .5)

    def test_only_released_settlement_credits_the_measured_station(self):
        for wall, advance, guides in ((1.86,4.,2), (2.99,6.,2), (3.05,3.5,3)):
            with self.subTest(wall=wall):
                f = CorridorFollower(self.path, "actor", rejoin=policy(wall))
                f.progress = 3.
                self.assertTrue(f.update(ANCHOR, 0., CLEAR).forward)
                self.assertEqual(f.update(ANCHOR, 0., replace(HIT,tick=.05)).state, "holding")
                xyz, yaw, released = LANDING, 0., True
                released_count = 0
                for i in range(2,155):
                    sample = replace(HIT if i==2 else CLEAR, tick=i*.05, released=released)
                    before = xyz
                    intent = f.update(xyz, yaw, sample)
                    self.assertNotIn(intent.state, ("blocked","stopped","arrived"), intent)
                    if intent.reason == "rejoined":
                        break
                    self.assertEqual(f.progress, 3.)
                    if intent.state == "holding":
                        self.assertEqual(f.rejoin_advance, 0.)
                        continue
                    self.assertEqual(f.rejoin_anchor, (0.,0.,3.+advance))
                    self.assertEqual(f.active.rejoin_advance, advance)
                    self.assertEqual(f.rejoin_advance, advance)
                    self.assertEqual(len(f.active.path.guides), guides)
                    if released and intent.state == "settling":
                        released_count += 1
                    yaw = (yaw+intent.turn_degrees+180.)%360.-180.
                    step = f.speed*intent.forward_seconds
                    xyz = (xyz[0]-step*math.sin(math.radians(yaw)), 0.,
                           xyz[2]+step*math.cos(math.radians(yaw)))
                    self.assertAlmostEqual(math.dist(before, xyz), step)
                    released = not (intent.forward or intent.turn_degrees)
                else:
                    self.fail("forward correction never settled")
                self.assertGreaterEqual(released_count, 4)
                self.assertAlmostEqual(f.progress, xyz[2])
                self.assertAlmostEqual(f.progress, 3.+advance, delta=.05)
                if guides == 2:
                    self.assertLess(f.progress, 3.+advance)
                self.assertIsNone(f.rejoin_anchor)
                self.assertEqual(f.rejoin_advance, 0.)
                self.assertIs(f.active, f)

    def test_dense_short_return_rechecks_every_skipped_centerline_height(self):
        def path(y):
            return Corridor([(0,0,0), (0,0,3.5), (0,y,4.25), (0,0,5.), (0,0,16)], .5)

        p = policy()
        profiles = []
        def profile(guides):
            profiles.append(guides)
            return guides
        p.profile = profile
        f = p.follower(path(.09), 3., ANCHOR, LANDING, "actor", forward_from=3.)
        self.assertEqual(f.rejoin_advance, 4.)
        self.assertEqual(f.rejoin_bends, 0)
        self.assertTrue(any((0.,.09,4.25) in guides for guides in profiles))
        with self.assertRaisesRegex(TraceError, "mapped obstacle test wall"):
            p.follower(path(.11), 3., ANCHOR, LANDING, "actor", forward_from=3.)

    def test_station_and_nonmapped_veto_never_search_forward(self):
        with self.assertRaisesRegex(TraceError, "mapped obstacle test wall"):
            policy().follower(self.path, 3., ANCHOR, LANDING, "actor")
        unknown = RejoinPolicy(list, lambda x,z: 0., lambda a,b: False)
        with self.assertRaisesRegex(TraceError, "unsafe-rejoin-sweep"):
            unknown.follower(self.path, 3., ANCHOR, LANDING, "actor", forward_from=3.)

    def test_no_advancement_through_a_stop_bend_crossing_gap_bridge_or_sealed_wall(self):
        paths = [
            Corridor([(0,0,0), (0,0,5)], .5),
            Corridor([(0,0,0), (0,0,4.5), (8,0,4.5)], .5),
            Corridor([(0,0,0), (0,0,14), (-4,0,4), (4,0,4), (4,0,18)], .5),
        ]
        for path, p in [*((path, policy()) for path in paths),
                        (self.path, policy(missing=True)),
                        (self.path, policy(bridges=(((2.35,3.), (3.,4.)),))),
                        (self.path, policy(6.1))]:
            with self.assertRaisesRegex(TraceError, "mapped obstacle test wall"):
                p.follower(path, 3., ANCHOR, LANDING, "actor", forward_from=3.)

    def test_invalid_bridge_bounds_and_mutation_cannot_remove_the_veto(self):
        for boxes in (None, [1], [(1,2)], [((0.,2.),(math.nan,4.))], [((2.,1.),(0.,1.))]):
            with self.assertRaisesRegex(TraceError, "invalid-bridge-bounds"):
                policy(bridges=boxes)
        box = [[0.,1.], [4.,5.]]
        p = policy(bridges=[box])
        box[0][:] = [8.,9.]
        with self.assertRaisesRegex(TraceError, "mapped obstacle test wall"):
            p.follower(self.path, 3., ANCHOR, LANDING, "actor", forward_from=3.)

    def test_length_cap_rejects_a_six_forward_three_lateral_bend(self):
        with self.assertRaisesRegex(TraceError, "mapped obstacle test wall"):
            policy(5.75).follower(self.path, 3., ANCHOR, (3.,0.,3.), "actor", forward_from=3.)

    def test_jump_during_a_return_cannot_claim_the_forward_point(self):
        f = CorridorFollower(self.path, "actor", rejoin=policy())
        f.progress = 3.
        f.update(ANCHOR, 0., CLEAR)
        f.update(LANDING, 0., replace(HIT, tick=.05))
        for i in range(2,44):
            f.update(LANDING, 0., replace(CLEAR, tick=.05*i))
        self.assertEqual(f.rejoin_advance, 4.)
        move = f.update(f.rejoin_anchor, 0., replace(CLEAR, tick=2.2))
        self.assertEqual((move.state,move.reason), ("stopped","pose-jump"))
        self.assertEqual(f.progress, 3.)
