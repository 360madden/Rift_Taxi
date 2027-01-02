"""CPU-only pursuit path checks on small, invented RouteSurface surveys.

Run python -B -m unittest discover -s tests -p test_pursuit_path.py.
Replay each returned interval against the same public geometry checks
as a ground trail. No game, installed terrain, or network is needed.
"""
from itertools import pairwise
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.pursuit_path import Ground
from rift_taxi.route_surface import RouteSurface


def survey(height=lambda x, z: 900., **data):
    """One-unit triangles with a dry flat default and explicit map edges."""
    heights = [height(x, z) for z in range(33) for x in range(33)]
    grid = dict(xMin=0, zMin=0, cols=33, rows=33, step=1, heights=heights)
    return RouteSurface(dict(terrain=[grid], **data))


class PursuitPathTests(unittest.TestCase):
    def assert_detour(self, ground, start, goal, marker=None):
        """Require complete motion through the turns, not just a guide list."""
        self.assertFalse(ground.line(start, goal, marker=marker))
        path = ground.path(start, goal, marker=marker)
        self.assertTrue(path)
        self.assertEqual((path[0], path[-1]), (list(start), list(goal)))
        for a, b in pairwise(path):
            self.assertIsInstance(b, list)
            self.assertGreater(math.dist(a, b), 0.)
            self.assertLessEqual(math.dist(a, b), .30)
            self.assertEqual(b[1], ground.surface.height_at(b[0], b[2]))
            ground.surface.validate_sweep(a, b)
            ground.surface.validate_footprint(a, b)
        if marker is not None:
            self.assertTrue(all(math.dist(p, marker) <= 40 for p in path))
        return path

    def test_direct_approach_follows_elevation_and_preserves_arbitrary_ends(self):
        ground = Ground(survey(lambda x, z: 900 + abs(x-16)*.25))
        a, b = ground.point(10.2, 12.1), ground.point(21.9, 13.)
        path = ground.path(a, b)
        self.assertEqual(path, ground.line(a, b))
        self.assertEqual([path[0], path[-1]], [a, b])
        self.assertLess(min(p[1] for p in path), 900.05)
        self.assertEqual(ground.line(a, a), [a])

    def test_tree_face_and_rock_each_force_a_detour(self):
        # One low face suffices even without any projected tree outline.
        tree = dict(id="trunk", vertices=[[16,900,14], [16,900,18], [16,903,16]],
                    faces=[[0,1,2]])
        rock = dict(name="rock", kind="rock", ymin=899, ymax=902,
                    polygon=[[15,14], [17,14], [17,18], [15,18]])
        for surface in (survey(treeMesh=dict(bodies=[tree])), survey(features=[rock])):
            ground = Ground(surface)
            self.assertIsNone(ground.point(16, 16))
            self.assert_detour(ground, (10,900,16), (21.25,900,16))

    def test_synthetic_disk_blocks_between_samples_and_checks_player_radius(self):
        # Closest point is halfway between .25-unit probes. Both probes
        # individually clear the disk by more than the player's .35.
        ground = Ground(survey(), ((16.125, 16.845, .5),))
        for x in (16., 16.25):
            self.assertIsNotNone(ground.point(x, 16))
        self.assertFalse(ground.line([16,900,16], [16.25,900,16]))
        path = self.assert_detour(ground, (12,900,16), (20,900,16))
        self.assertTrue(all(math.hypot(x-16.125,z-16.845) > .85 for x,_,z in path))
        with self.assertRaises(TraceError):
            Ground(survey(), ((0,0,-1),))

    def test_dry_center_cannot_authorize_a_wet_footprint(self):
        # Only one vertex reaches water. The line misses that vertex
        # but the player's corner still overlaps it.
        surface = survey(lambda x,z: 899.9 if (x,z) == (16,16) else 900.,
                         waterReviewY=899.9)
        ground = Ground(surface)
        self.assertIsNotNone(surface.height_at(16, 16.25))
        self.assertIsNone(ground.point(16, 16.25))
        self.assert_detour(ground, (12,900,16.25), (20,900,16.25))

    def test_grade_and_intermediate_xyz_leash_can_each_force_replanning(self):
        steep = survey(lambda x,z: 901. if (x,z) == (16,16) else 900.)
        a, b = (13,900,16), (19,900,16)
        self.assert_detour(Ground(steep), a, b)
        # The same hill with walkable slopes leaves the marker's XYZ
        # sphere near the top, even though both endpoints fit inside it.
        low = Ground(survey(lambda x,z: 900.4 if (x,z) == (16,16) else 900.))
        self.assertTrue(low.line(a,b))
        self.assert_detour(low, a, b, marker=(16,860.2,16))

    def test_no_partial_motion_through_missing_ground_or_to_an_invalid_goal(self):
        surface = survey(lambda x,z: None if x == 16 else 900.)
        ground = Ground(surface)
        a, b = [10,900,16], [21,900,16]
        self.assertFalse(ground.path(a,b))
        self.assertFalse(ground.path(a,a,marker=[10,859,16]))
        for invalid in ([0,900,16], [11,901,16], [16,900,16], [11,math.nan,16]):
            self.assertFalse(ground.path(a, invalid))
            self.assertFalse(ground.path(invalid, a))
