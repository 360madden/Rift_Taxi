"""Offline corridor entry checks. The retained Watch package is optional.

The portable cases exercise measured offsets, terrain and overlapping routes.
The final case replays a saved pose against an exact Taxi-owned package when
present. These tests never consult a client, sibling checkout or input device.
"""
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor
from rift_taxi.journey_entry import entry_station
from rift_taxi.watch_guide import load_watch_guide
if __package__:
    from .watch_fixture import WATCH, synthetic_watch
else:
    from watch_fixture import WATCH, synthetic_watch


WATCH_SHA = "8cb0d7df4c657a3684eac52fda35cde74dd1ba159b79d5d387ee8bfe87859190"


class JourneyEntryTests(unittest.TestCase):
    def station(self, path, xyz, yaw=0.):
        return entry_station(path, xyz, yaw, max_lateral=.30, max_elevation=.10)

    def test_interpolates_profile_and_preserves_measured_offset(self):
        # Endpoints are level, but a raised middle knot defines the floor.
        path = Corridor([(0, 0, 0), (6, 0, 0)], .5,
                        profile=[(0, 0, 0), (3, 1, 0), (6, 0, 0)])
        xyz = [4.5, .53, .25]
        self.assertEqual(self.station(path, xyz, 90.), 4.5)
        self.assertEqual(xyz, [4.5, .53, .25])
        self.assertEqual(path.at(4.5), (4.5, .5, 0.))
        # A pose at endpoint height is on the wrong floor at this station.
        with self.assertRaises(TraceError):
            self.station(path, (4.5, 0, 0))

    def test_shared_corner_and_dense_straight_profile_have_one_station(self):
        path = Corridor([(0, 0, 0), (3, 0, 0), (3, 0, 3)], .5,
                        profile=[(0, 0, 0), (2.9, 0, 0), (2.99, 0, 0),
                                 (3, 0, 0), (3, 0, .01), (3, 0, 3)])
        self.assertEqual(self.station(path, (3, 0, 0)), 3.)
        self.assertEqual(self.station(path, (3.1, 0, -.1)), 3.)
        self.assertAlmostEqual(self.station(path, (2.97, 0, -.15)), 2.97)

    def test_inside_bend_chooses_nearer_leg_only_at_a_shared_local_corner(self):
        # A terrain knot on each side of the guide corner must not turn
        # nearby projections into separate routes. An exact tie between
        # distinct projected stations still has no unique nearest leg.
        path = Corridor([(0, 0, 0), (3, 0, 0), (3, 0, 3)], .5,
                        profile=[(0, 0, 0), (2.99, 0, 0), (3, 0, 0),
                                 (3, 0, .01), (3, 0, 3)])
        self.assertAlmostEqual(self.station(path, (2.9, 0, .05)), 2.9)
        self.assertAlmostEqual(self.station(path, (2.95, 0, .1)), 3.1)
        for xyz in [(2.875, 0, .125), (2.75, 0, .2)]:
            with self.subTest(xyz=xyz), self.assertRaisesRegex(TraceError, "ambiguous"):
                self.station(path, xyz)

    def test_no_entry_past_either_end_plane_even_inside_tolerance(self):
        path = Corridor([(0, 0, 0), (1, 0, 0), (1, 0, -.02)], .5)
        self.assertEqual(self.station(path, (0, 0, 0)), 0.)
        self.assertEqual(self.station(path, (1, 0, -.02)), path.length)
        for xyz in [(-.001, 0, 0), (1, 0, -.021), (.99, 0, -.021), (.5, 0, .301), (.5, .101, 0)]:
            with self.subTest(xyz=xyz), self.assertRaises(TraceError):
                self.station(path, xyz)

    def test_crossing_needs_one_floor_even_if_one_branch_is_closer(self):
        # Both lines run through the origin. Yaw cannot authorize a shortcut.
        def crossing(height):
            return Corridor([(-4, 0, 0), (4, 0, 0), (0, height, -4), (0, height, 4)], .5)

        for xyz in [(0, 0, 0), (.15, 0, 0)]:
            with self.subTest(xyz=xyz), self.assertRaisesRegex(TraceError, "ambiguous"):
                self.station(crossing(0), xyz, -90.)
        path = crossing(2)
        self.assertEqual(self.station(path, (0, 0, 0)), 4.)
        self.assertAlmostEqual(self.station(path, (0, 2, 0)), path.length - 4.)
        with self.assertRaises(TraceError):
            self.station(path, (0, 1, 0))

    def test_parallel_return_and_retraced_leg_cannot_skip_a_turn(self):
        for points in [[(0, 0, 0), (3, 0, 0), (3, 0, .2), (0, 0, .2)],
                       [(0, 0, 0), (3, 0, 0), (0, 0, 0)]]:
            with self.subTest(points=points), self.assertRaisesRegex(TraceError, "ambiguous"):
                self.station(Corridor(points, .5), (1, 0, 0))

    def test_malformed_pose_or_limits(self):
        path = Corridor([(0, 0, 0), (1, 0, 0)], .5)
        for xyz in [None, (0, 0), (0, False, 0), (0, 0, math.nan)]:
            with self.subTest(xyz=xyz), self.assertRaises(TraceError):
                self.station(path, xyz)
        for yaw, lateral, elevation in [(True, .3, .1), (math.inf, .3, .1), (361, .3, .1),
                                         (0, -.1, .1), (0, .51, .1), (0, .3, .11),
                                         (0, math.nan, .1), (0, .3, False)]:
            with self.subTest(yaw=yaw, lateral=lateral, elevation=elevation), self.assertRaises(TraceError):
                entry_station(path, (0, 0, 0), yaw, max_lateral=lateral, max_elevation=elevation)

    def test_watch_pose_is_past_guide_seven(self):
        with self.subTest(source="synthetic"), synthetic_watch() as (path, pin):
            guide = load_watch_guide(path, expected_sha256=pin)
            # Halfway down the crest at Z=15 the floor is .125, whereas
            # interpolating only between the two guides would give zero.
            self.check_entry(guide, (.03, .145, 15.5), 180., 15.5, .03, .02)
        if WATCH.is_file():
            with self.subTest(source="retained"):
                # Independent XZ projection of the final LEGION seam06 pose.
                guide = load_watch_guide(WATCH, expected_sha256=WATCH_SHA)
                pose = (7155.56494140625, 871.8611450195312, 3064.910888671875)
                self.check_entry(guide, pose, 178.67029007578128, 17.76765765258327,
                                 .03344925726, .00157704360)

    def check_entry(self, guide, pose, yaw, expected_station, lateral, elevation):
        """Check station and independent XZ and Y offsets against the guide profile."""
        path = Corridor(guide.points, guide.half_width - guide.radial, profile=guide.profile)
        station = self.station(path, pose, yaw)
        self.assertAlmostEqual(station, expected_station)
        self.assertLess(path.stations[7], station)
        self.assertLess(station, path.stations[8])
        x, y, z = path.at(station)
        self.assertAlmostEqual(math.hypot(x - pose[0], z - pose[2]), lateral)
        self.assertAlmostEqual(abs(y - pose[1]), elevation)
