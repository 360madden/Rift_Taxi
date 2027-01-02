"""Independent, analytic IA sight checks using invented world-space geometry.

Run python -B -m unittest discover -s tests -p test_ia_sight.py. These
fixtures need no game, client files, desktop or companion processes.
All positions are feet in source XYZ. Y is vertical.
"""
from __future__ import annotations

import math
import unittest

from rift_taxi.ia.geometry import Surface
from rift_taxi.ia.sight import Cell, Scene


def wall(x, low=7., high=12., z0=-3., z1=3., label="wall"):
    """Thin, double-sided rectangle. A central shot hits the shared edge."""
    a, b, c, d = (x, low, z0), (x, low, z1), (x, high, z1), (x, high, z0)
    return [Surface(label, (a, b, c)), Surface(label, (c, d, a))]


def flat(*faces, floor=None):
    """Intentionally return extra faces to exercise the narrow intersection."""
    return Scene(floor or (lambda x, z: Cell(8., 8., 8., 8.)), lambda x, z: faces)


class SightTests(unittest.TestCase):
    a, b = (0., 8., 0.), (12., 8., 0.)

    def test_order_direction_and_finite_extent(self):
        # A wall beyond the enemy cannot obscure it. Reversing a shot
        # must reverse which wall is encountered first.
        scene = flat(*wall(-1.), *wall(14.))
        self.assertEqual(scene.predict(self.a, self.b).state, "open")
        scene = flat(*wall(10., label="far"), *wall(3., label="near"))
        for start, end, name, gap in ((self.a, self.b, "near", 3.),
                                      (self.b, self.a, "far", 2.)):
            view = scene.predict(start, end)
            self.assertEqual((view.state, view.reason), ("blocked", name))
            self.assertAlmostEqual(view.distance, gap)
        # The nearest obstacle can be a tree trunk thinner than any
        # fixed marching interval. Include the actual triangle edge.
        s = flat(*wall(2.317, high=11.4))
        self.assertEqual(s.predict(self.a, self.b).state, "blocked")

    def test_step_over_aim_below_and_do_not_promote_an_envelope(self):
        # A weapon line can pass over a railing the body cannot cross.
        scene = flat(*wall(3., high=8.7), *wall(6., low=10.5))
        self.assertEqual(scene.predict(self.a, self.b).state, "open")
        self.assertFalse(scene.lane((0., 0.), (12., 0.), .35))
        self.assertTrue(scene.lane((0., 4.), (12., 4.), .35))
        self.assertFalse(scene.lane((0., 3.2), (12., 3.2), .35))
        for s in (flat(*wall(4., high=9.35)), flat(*wall(5., z1=.005)),
                  flat(Surface.box("bound", (2., 8., -1.), (3., 11., 1.)))):
            self.assertEqual(s.predict(self.a, self.b).state, "uncertain")

    def test_precise_sloping_ray_does_not_use_the_whole_vertical_band(self):
        # The ray rises four units over ten. At x=3.9 its low edge is
        # already above a lip at 10.35. A broad vertical slab lies.
        def floor(x, z):
            h = 8.+x*.4
            return Cell(h, h+.8, h, h+.8)
        b = (10., 12., 0.)
        self.assertEqual(flat(*wall(3.9, high=10.35), floor=floor).predict(self.a, b).state, "open")
        self.assertEqual(flat(*wall(3.9, high=12.), floor=floor).predict(self.a, b).state, "blocked")

    def test_opening_over_a_low_sill_requires_center_upper_and_both_sides(self):
        for faces, expected in ((wall(4., high=9.08), True), (wall(4., high=9.36), False),
                                (wall(4., z0=.01), False), (wall(4., low=9.35), False)):
            view = flat(*faces).predict(self.a, self.b)
            self.assertEqual(view.state, "uncertain")
            self.assertEqual(view.window, expected)

    def test_tiny_foot_offset_does_not_open_a_shot_above_the_bank(self):
        # A small platform/foot offset can lift the center over the lip
        # even though a ground-relative center line would hit it.
        scene = flat(*wall(3., high=9.23))
        self.assertFalse(scene.predict((0., 8.08, 0.), self.b).window)

    def test_low_window_needs_some_room_on_both_sides_of_the_shooter(self):
        # Looking over a low sill while grazing a post is a poor place
        # to brake. A tenth of a unit of drift can close the window.
        scene = flat(*wall(4., high=9.08), *wall(1., z0=.10))
        self.assertFalse(scene.predict(self.a, self.b).window)

    def test_missing_cell_interior_is_unknown_in_both_directions(self):
        # At the right edge flooring x can pick the next, valid cell.
        # An interior hole is still a hole even for a perfectly level ray.
        scene = flat(floor=lambda x, z: None if x == 6 else Cell(8., 8., 8., 8.))
        for a, b in ((self.a, self.b), (self.b, self.a)):
            self.assertEqual(scene.predict(a, b).state, "unknown")
            self.assertFalse(scene.lane(a[::2], b[::2], .4))

    def test_crest_and_both_possible_diagonals(self):
        def ridge(x, z):
            a, b = 8.+3*(x == 6), 8.+3*(x+2 == 6)
            return Cell(a, b, a, b)
        view = flat(floor=ridge).predict(self.a, self.b)
        self.assertEqual((view.state, view.reason), ("blocked", "terrain"))
        self.assertAlmostEqual(view.distance, 4.8, places=4)
        # Opposite high corners with an unknown split can be either a
        # ridge or a valley. A single guessed diagonal would give a
        # confident wrong answer in one of these two actual meshes.
        def saddle(split):
            return flat(floor=lambda x, z: Cell(8., 11., 11., 8., split))
        a, b = (.1, 8.15, .1), (1.9, 8.15, 1.9)
        for split, result in ((0, "uncertain"), (1, "open"), (-1, "blocked")):
            self.assertEqual(saddle(split).predict(a, b).state, result)

    def test_no_extrapolation_to_different_floor_or_unknown_position(self):
        scene = flat(*wall(4.))
        for b in ((1., 17., 0.), (0., 8., 0.), (math.nan, 8., 1.), (1100., 8., 0.)):
            self.assertEqual(scene.predict(self.a, b).state, "unknown")
        self.assertEqual(flat().predict(self.a, (8., 8.3, 0.)).state, "open")

    def test_clear_path_and_clear_shot_are_independent(self):
        # Low overhead blocks walking, yet the ray passes directly under.
        s = flat(*wall(1., low=9.9, high=12.))
        self.assertEqual(s.predict(self.a, self.b).state, "open")
        self.assertFalse(s.lane((0., 0.), (2., 0.), .35))
        self.assertTrue(s.lane((0., -2.), (0., 2.), .35))

    def test_short_departure_clips_raised_corner_to_body_sweep_only(self):
        # One corner of the supporting triangle is .75 above the terrain,
        # behind the actor. Under the feet the surface is only .45 above
        # ground and falls to meet it. Full-face support remains ineligible.
        a, b = (-2., 8.75, -2.), (-2., 8.75, 2.)
        c, d = (3., 8., 2.), (3., 8., -2.)
        top = [Surface("building", (a, b, c)), Surface("building", (a, c, d))]
        foot, end = (0., 8.51, 0.), (3.2, 0.)
        scene = flat(*top)
        self.assertFalse(scene.footing(foot))
        self.assertFalse(scene.lane(foot[::2], end, .32))
        self.assertTrue(scene.departure_lane(foot, end, .32))
        # A local test grants no reusable support, raised return path,
        # leap over a gap or license to disregard a second body.
        self.assertFalse(scene.lane(foot[::2], end, .32))
        self.assertFalse(scene.departure_lane(foot, (-1., 0.), .32))
        self.assertFalse(scene.departure_lane(foot, (6., 0.), .32))
        self.assertFalse(scene.departure_lane((0., 8., 0.), end, .32))
        for obstacle in (wall(2., high=8.4), wall(2., low=10.3),
                         [Surface.box("proxy", (1., 8., -.1), (1.1, 9., .1))],
                         [Surface("mesh", ((1., 8.4, -.5), (1., 8.4, .5), (1.8, 8.3, 0.)))]):
            self.assertFalse(flat(*top, *obstacle).departure_lane(foot, end, .32))
        self.assertFalse(flat(*(Surface("tree", f.points) for f in top)).departure_lane(foot, end, .32))
        gap = flat(*top, floor=lambda x, z: None if x == 2 else Cell(8., 8., 8., 8.))
        self.assertFalse(gap.departure_lane(foot, end, .32))

    def test_ramp_below_flat_ground_can_only_clear_the_trailing_cap(self):
        """The center is past the seam. Only the rear still overlaps.

        A 60% ramp crosses ground behind X=0. Its height at the
        center is -.14 relative to the terrain and +.052 at the heel.
        This cannot authorize a turn back, reuse or an overhead clip.
        """
        ramp = Surface("building", ((-.5, 8.16, -1.), (-.5, 8.16, 1.), (.6, 7.5, 0.)))
        scene = flat(ramp)
        feet, end = (0., 8.06, 0.), (2., 0.)
        self.assertFalse(scene.lane(feet[::2], end, .32))
        self.assertFalse(scene.departure_lane(feet, end, .32))
        self.assertTrue(scene.departure_lane(feet, end, .32, trailing=True))
        self.assertFalse(scene.lane(feet[::2], end, .32))
        for xz in ((-2., 0.), (0., 2.), (.20, 0.), (4.1, 0.)):
            self.assertFalse(scene.departure_lane(feet, xz, .32, trailing=True))
        for obstacle in (wall(1., high=8.1), wall(1., low=10.3),
                         [Surface.box("proxy", (-.4, 8., -.1), (-.2, 9., .1))]):
            self.assertFalse(flat(ramp, *obstacle).departure_lane(feet, end, .32, trailing=True))
        for face in (Surface("tree", ramp.points),
                     Surface("mesh", ((-.5, 8.35, -1.), (-.5, 8.35, 1.), (.5, 7.35, 0.)))):
            self.assertFalse(flat(face).departure_lane(feet, end, .32, trailing=True))
        self.assertFalse(scene.departure_lane((0., 8.5, 0.), end, .32, trailing=True))
        seam = flat(ramp, floor=lambda x, z: Cell(8., 8., 8.02, 8.02))
        self.assertFalse(seam.departure_lane(feet, end, .32, trailing=True))

    def test_submerged_shared_edge_can_split_rear_and_center_hits(self):
        a, b = (-.1, 7.92, -1.), (-.1, 7.92, 1.)
        rear = Surface("building", (a, b, (-.5, 8.16, 0.)))
        front = Surface("building", (a, b, (.5, 7.56, 0.)))
        feet, end = (0., 8.06, 0.), (2., 0.)
        scene = flat(rear, front)
        self.assertTrue(scene.departure_lane(feet, end, .32, trailing=True))
        self.assertFalse(scene.departure_lane(feet, (-2., 0.), .32, trailing=True))
        # A small gap, just one shared vertex or a second possible
        # surface is not a continuous ramp, even below the ground.
        detached = Surface("building", ((-.09, 7.92, -1.), b, (.5, 7.56, 0.)))
        extra = Surface("building", (a, b, (.5, 7.58, 0.)))
        for invalid in ((), (detached,), (front, extra), (Surface("tree", front.points),),
                        (Surface("building", (a, b, (.1, 7.53, 0.))),)):
            self.assertFalse(flat(rear, *invalid).departure_lane(feet, end, .32, trailing=True))

    def test_oblique_exit_requires_every_exposed_point_behind_the_player(self):
        # The straight rear sample misses the ramp but the trailing
        # arc still touches it. Moving forward separates every point
        # of this clipped surface from the center of the swept circle.
        face = Surface("building", ((-.52, 8.14, -.1), (-.52, 8.14, .2), (.5, 7.53, 0.)))
        scene = flat(face)
        feet, end = (0., 8.06, 0.), (1.6, 1.2)
        self.assertFalse(scene.lane(feet[::2], end, .32))
        self.assertTrue(scene.departure_lane(feet, end, .32, trailing=True))
        self.assertFalse(scene.departure_lane(feet, (0., 2.), .32, trailing=True))
        # The same center depth is insufficient with a corner ahead.
        long = Surface("building", (face.points[0], (-.52, 8.14, 1.), face.points[2]))
        self.assertFalse(flat(long).departure_lane(feet, end, .32, trailing=True))

    def test_observed_shallow_ramp_is_support_only_for_a_body_already_on_it(self):
        # The ramp falls from .4 above the terrain to flush with it.
        # Keep the disconnected step, upper slab and vertical wall.
        a, b = (-1., 8.4, -1.), (-1., 8.4, 1.)
        c, d = (2., 8., 1.), (2., 8., -1.)
        top = [Surface("mesh", (a, b, c)), Surface("mesh", (a, c, d))]
        side = Surface("mesh", (a, b, (-1., 8., -1.)))
        detached = Surface("mesh", ((2.2, 8.2, 0.), (3., 8.1, -1.), (3., 8.1, 1.)))
        scene = flat(*top, side, detached)
        self.assertFalse(scene.footing((0., 8., 0.)))
        support = scene.footing((0., 8.33, 0.))
        self.assertEqual(support, frozenset(top))
        self.assertFalse(scene.lane((0., 0.), (1.6, 0.), .25))
        self.assertTrue(scene.lane((0., 0.), (1.6, 0.), .25, support))
        for q in ((-2., 0.), (3., 0.)):
            self.assertFalse(scene.lane((0., 0.), q, .25, support))
        self.assertFalse(flat(*wall(0.)).footing((0., 8., 0.)))
        high = Surface("mesh", tuple((x, y+1., z) for x, y, z in (a, b, c)))
        self.assertFalse(flat(high).footing((0., 9.33, 0.)))
