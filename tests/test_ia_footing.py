"""Synthetic IA ledges, projected floor coverage and offline graph decisions.

Run with unittest discovery. Every fixture uses Y up and independent XZ
dimensions in metres. No client, real maps, movement or network access.
"""
import math
from unittest import TestCase

from rift_taxi.ia import approach
from rift_taxi.ia.approach import Approach, Edge
from rift_taxi.ia.geometry import Surface


def deck(left, right, near=-2., far=2., y=10.):
    """Two upwards-wound triangles. The shared diagonal must leave no gap."""
    a, b = (left, y, near), (left, y, far)
    c, d = (right, y, far), (right, y, near)
    return Surface("deck", (a, b, c)), Surface("deck", (a, c, d))


class FootingTests(TestCase):
    def test_verified_ramp_requires_continuous_support_from_its_foot(self):
        # A sloping connector between flat levels must follow the line
        # joining the two verified feet. A deck under that line on a
        # different level cannot fill in a missing tread.
        points = ((-3, 10, 0), (0, 10, 0), (10, 14, 0), (0, 10, 3), (13, 14, 0))
        flats = deck(-5, 0, far=5) + deck(10, 15, y=14)
        stairs = (Edge(0, 1), Edge(1, 2, stair=True), Edge(3, 1),
                  Edge(2, 1, stair=True), Edge(1, 0), Edge(4, 2))

        def ramp(left, right):
            return tuple(Surface("ramp", tuple((x, 10+.4*x, z) for x, _, z in t.points))
                         for t in deck(left, right, far=5))

        graph = Approach(points, stairs, floor=approach.LevelFloor(flats+ramp(0, 10)))
        self.assertIsNotNone(graph.plan(0, {2}))
        self.assertIsNotNone(graph.plan(4, {0}))
        self.assertIsNotNone(graph.plan(3, {1}))
        # The return edge lets the planner align at point 0. A right
        # angle or a start at the lip cannot skip this approach.
        self.assertEqual(graph.plan(3, {2}).path, (3, 1, 0, 1, 2))
        self.assertEqual(graph.plan(1, {2}).path, (1, 0, 1, 2))
        broken = flats + ramp(0, 4.98) + ramp(5.02, 10) + deck(4., 6., y=10)
        graph = Approach(points, stairs, floor=approach.LevelFloor(broken))
        self.assertIsNone(graph.plan(0, {2}))
        self.assertIsNone(graph.plan(4, {0}))

    def test_stair_designation_must_be_an_explicit_boolean(self):
        # A truthy string such as "false" must never allow a change of floor.
        slope = tuple(Surface("ramp", tuple((x, 10+.3*x, z) for x, _, z in f.points))
                      for f in deck(-2, 8))
        floor = approach.LevelFloor(slope)
        p, q = (0., 10., 0.), (6., 11.8, 0.)
        self.assertTrue(floor.covers(p, q, stair=True))
        for unknown in ("false", 1, None):
            with self.subTest(stair=unknown):
                self.assertFalse(floor.covers(p, q, stair=unknown))

    def test_direct_shortcut_across_a_shaft_loses_to_supported_detour(self):
        # With only a wall check both endpoints and the short path are clear.
        # The support layer is interrupted two metres into the direct edge.
        points = ((0, 10, 0), (6, 10, 0), (0, 10, 4), (6, 10, 4))
        edges = (Edge(0, 1), Edge(0, 2), Edge(2, 3), Edge(3, 1))
        self.assertEqual(Approach(points, edges).plan(0, {1}).path, (0, 1))
        faces = deck(-2, 2, far=6) + deck(4, 8, far=6) + deck(2, 4, 3, 6)
        net = Approach(points, edges, floor=approach.LevelFloor(faces))
        self.assertEqual(net.plan(0, {1}).path, (0, 2, 3, 1))

    def test_unsupported_stand_cannot_be_a_goal_even_if_already_there(self):
        # The far point is 40 cm back from a ledge. A center check passes.
        points = ((0, 10, 0), (4, 10, 0))
        net = Approach(points, (Edge(0, 1),), floor=approach.LevelFloor(deck(-2, 4.4)))
        self.assertEqual(net.stands((3.9, 10, 0), 5), {0})
        self.assertIsNone(net.plan(1, {1}))
        self.assertIsNone(net.plan(0, {1}))

    def test_stands_require_a_unique_witness_at_the_actual_feet(self):
        # Projecting a floor .4 m up can fill the full width. At the
        # standing point we also need a close, unambiguous height.
        p = (3., 10., 0.)
        for faces, expected in ((deck(0, 6, y=10.4), set()),
                                (deck(0, 6) + deck(0, 6, y=10.1), set()),
                                (deck(0, 6) + deck(0, 6, y=10.01), {0}),
                                (deck(0, 6) + deck(0, 6, y=4), {0})):
            with self.subTest(expected=expected):
                net = Approach((p,), (), floor=approach.LevelFloor(faces))
                self.assertEqual(net.stands(p, 1), expected)

    def test_budget_exhaustion_does_not_fill_the_rest_of_a_corridor(self):
        # Both triangles are necessary. Refuse a partial inspection rather
        # than letting the second one hide a budget overrun.
        p, q = (0, 10, 0), (6, 10, 0)
        self.assertTrue(approach.LevelFloor(deck(-2, 8)).covers(p, q))
        self.assertFalse(approach.LevelFloor(deck(-2, 8), work_limit=1).covers(p, q))
        for bad in (0, False, 1.2, 10**8):
            with self.subTest(limit=bad), self.assertRaises(ValueError):
                approach.LevelFloor(deck(-2, 8), work_limit=bad)

    def test_lower_floor_and_upper_walkway_do_not_close_a_hole(self):
        for height in (0., 9.49, 10.51, 15.):
            with self.subTest(height=height):
                floor = approach.LevelFloor(deck(-2, 8, y=height))
                self.assertFalse(floor.covers((0, 10, 0), (6, 10, 0)))

    def test_ceiling_underside_cannot_supply_a_floor(self):
        faces = tuple(Surface("underside", t.points[::-1]) for t in deck(-2, 8))
        self.assertFalse(approach.LevelFloor(faces).covers((0, 10, 0), (6, 10, 0)))

    def test_grade_and_height_clip_both_apply_before_projection(self):
        # Even though the midpoint is at 10, the right-hand end is too high.
        # At 10% grade the usable band ends at x=5. A vertical face and a
        # reversed ceiling have no usable upward projected area.
        for grade, short in ((.1, True), (.6, False)):
            with self.subTest(grade=grade):
                ramp = tuple(Surface("slope", tuple((x, 10 + grade*x, z) for x, _, z in face.points))
                             for face in deck(-2, 10))
                floor = approach.LevelFloor(ramp)
                self.assertEqual(floor.covers((0, 10, 0), (.05, 10, 0)), short)
                self.assertFalse(floor.covers((0, 10, 0), (6, 10, 0)))

    def test_boxes_cannot_become_support_and_missing_data_stays_missing(self):
        self.assertFalse(approach.LevelFloor(()).covers((0, 10, 0), (1, 10, 0)))
        with self.assertRaises(ValueError):
            approach.LevelFloor((Surface.box("box", (-5, 9, -5), (5, 10, 5)),))

    def test_no_implicit_floor_changes_or_stair_passages(self):
        floor = approach.LevelFloor(deck(-2, 6))
        self.assertFalse(floor.covers((0, 10, 0), (4, 10.4, 0)))
        net = Approach(((0, 10, 0), (4, 10, 0), (8, 10, 0)),
                       (Edge(0, 1), Edge(1, 2, stair=True)),
                       floor=approach.LevelFloor(deck(-2, 10)))
        self.assertIsNone(net.plan(0, {2}))

    def test_centimetre_slit_between_samples_in_both_directions(self):
        # Endpoints and points every 125 mm land on apparently flat floor.
        floor = approach.LevelFloor(deck(-2, 2.055) + deck(2.065, 8))
        for a, b in ((0, 6), (6, 0)):
            self.assertFalse(floor.covers((a, 10, 0), (b, 10, 0)))

    def test_off_axis_hole_and_caps(self):
        # A 10 cm square defect 60 cm to the side is inside the sweep.
        # Beyond the endpoint, a defect inside the bounding rectangle
        # can be wholly outside the rounded cap.
        for x, want in ((3., False), (6.1, False), (6.6, True)):
            with self.subTest(x=x):
                faces = (deck(-2, x) + deck(x+.1, 8) + deck(x, x+.1, far=.6)
                         + deck(x, x+.1, near=.7))
                self.assertEqual(approach.LevelFloor(faces).covers((0, 10, 0), (6, 10, 0)), want)

    def test_room_and_numerical_limits(self):
        # Huge finite world coordinates can overflow area products. Reject
        # malformed/reused inputs before they look like empty polygons.
        floor = approach.LevelFloor(deck(-2, 10))
        for invalid in ((0., math.nan, 0.), (0., 10., math.inf),
                        (0., 10., 1e100), (0., 10.), (0., True, 0.)):
            with self.subTest(invalid=invalid):
                self.assertFalse(floor.covers(invalid, (6, 10, 0)))
        with self.assertRaises(ValueError):
            approach.LevelFloor(deck(-2, 8)*4097)
        with self.assertRaises(ValueError):
            approach.LevelFloor(deck(-2, 1e100))

    def test_unordered_overlaps_and_world_translation_do_not_hide_a_slot(self):
        # Order, duplicated faces and map sign must not change the decision.
        for dx in (-8000., 0., 11600.):
            left = deck(dx-2, dx+2)
            right = deck(dx+2.02, dx+9)
            for faces in (left*3+right, right+left*3):
                with self.subTest(dx=dx):
                    a, b = (dx, 10, 0), (dx+6, 10, 0)
                    self.assertFalse(approach.LevelFloor(faces).covers(a, b))
                    filled = faces + deck(dx+1, dx+3)
                    self.assertTrue(approach.LevelFloor(filled).covers(a, b))

    def test_closed_gate_hazard_and_unsupported_edge_still_override_the_mesh(self):
        floor = approach.LevelFloor(deck(-2, 10))
        points = ((0, 10, 0), (2, 10, 0), (4, 10, 0))
        net = Approach(points, (Edge(0, 1, gate="door"), Edge(1, 2, supported=False)), floor=floor)
        self.assertIsNone(net.plan(0, {1}))
        opened = {"door": True}
        self.assertEqual(net.plan(0, {1}, gates=opened).path, (0, 1))
        self.assertIsNone(net.plan(0, {2}, gates=opened))
        beam = Surface.box("beam", (.8, 10, -1), (1, 11, 1))
        self.assertIsNone(net.plan(0, {1}, gates=opened, hazards=(beam,)))
        self.assertIsNone(net.plan(0, {1}, gates=opened, failed={(0, 1)}))
        self.assertIsNone(net.plan(0, {1}))
