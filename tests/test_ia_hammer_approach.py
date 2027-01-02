"""Geometry and fresh passage state for offline IA approaches, in metres."""
from unittest import TestCase

from rift_taxi.ia.approach import Approach, Edge, SearchArea
from rift_taxi.ia.geometry import Surface


class ApproachTests(TestCase):
    def test_body_clearance_rejects_a_center_line_that_would_clip_a_boulder(self):
        points = ((0, 10, 0), (5, 10, 0), (5, 10, -3), (10, 10, 0))
        rock = Surface.box("boulder", (2, 9, .25), (3, 12, 2))
        net = Approach(points, (Edge(0, 1), Edge(1, 3), Edge(0, 2), Edge(2, 3)), (rock,))
        self.assertEqual(net.plan(0, {3}).path, (0, 2, 3))
        self.assertIsNone(net.plan(0, {3}, failed={(0, 2)}))
        self.assertEqual(net.plan(0, {3}).path, (0, 2, 3))

    def test_incomplete_or_changed_door_and_only_explicit_open_qualifies(self):
        net = Approach(((0, 0, 0), (4, 0, 0), (6, 0, 0)), (Edge(0, 1), Edge(1, 2, gate="east")))
        for state in (None, False, 1, "open", "opening"):
            self.assertIsNone(net.plan(0, {2}, gates={"east": state}))
        self.assertEqual(net.plan(0, {2}, gates={"east": True}).path, (0, 1, 2))
        self.assertIsNone(net.plan(0, {2}))

    def test_stair_head_on_entry_and_no_cut_through_overlapping_floor(self):
        # A short side approach would turn ninety degrees at the first step.
        # A separate floor also occupies the same XZ beneath the upper landing.
        points = ((3, 2, 2), (3, 2, 0), (0, 2, 0), (12, 5, 0), (12, 2, 0))
        net = Approach(points, (Edge(0, 1), Edge(0, 2), Edge(2, 1), Edge(1, 3, stair=True),
                                Edge(3, 4), Edge(1, 4)))
        self.assertEqual(net.plan(0, {3}).path, (0, 2, 1, 3))
        self.assertIsNone(net.plan(3, {4}))
        self.assertIsNone(net.plan(1, {3}))
        self.assertEqual(net.plan(1, {3}, previous=2).path, (1, 3))
        self.assertEqual(net.plan(0, {4}).path, (0, 1, 4))
        self.assertEqual(net.stands((12.5, 2, 0), 25), {0, 1, 2, 4})
        self.assertEqual(net.stands((12.5, 5, 0), 3), {3})

    def test_range_requires_floor_and_an_open_line(self):
        points = ((0, 0, 0), (2, 0, -1), (0, 0, -5))
        wall = Surface.box("closed screen", (1, .4, -.3), (1.5, 3, .3))
        net = Approach(points, (), (wall,))
        self.assertEqual(net.stands((2.5, 0, 0), 3), {1})
        self.assertFalse(net.stands((2.5, 0, 0), 0))
        self.assertFalse(net.stands((2.5, 0, 0), 3, hazards=(Surface.box("fire", (1, 0, -2), (3, 1, 0)),)))

    def test_all_highlights_reachable_history_and_replanning_on_new_danger(self):
        points = ((0, 0, 0), (6, 0, 0), (0, 0, 8), (6, 0, 8), (4, 10, 0))
        net = Approach(points, (Edge(0, 1), Edge(0, 2), Edge(2, 3)))
        areas = (SearchArea((4, 10, 0), 2), SearchArea((6, 0, 0), 1), SearchArea((2, 0, 8), 5))
        self.assertEqual(net.search(0, areas).path, (0, 1))
        self.assertEqual(net.search(0, areas, history={2, 4}).path, (0, 2))
        fire = Surface.box("beam", (2, 0, -1), (3, 4, 1))
        self.assertEqual(net.search(0, areas, history={1}, hazards=(fire,)).path, (0, 2))
        self.assertEqual(net.search(0, areas, visited={1, 2}, history={1, 2}).path, (0, 2, 3))
        self.assertIsNone(net.search(0, areas[:1]))
        self.assertIsNone(net.search(0, (), history={2}))

    def test_vertical_jumps_missing_support_and_bad_graph_data_never_route(self):
        net = Approach(((0, 0, 0), (0, 14, 0), (1, 0, 0), (2, 0, 0)),
                       (Edge(0, 1, stair=True), Edge(0, 2, supported=False), Edge(0, 3, width=.3)))
        self.assertIsNone(net.plan(0, {1, 2, 3}))
        for points, edges in ((((0, float("nan"), 0),), ()), (((0, 0, 0),), (Edge(-1, 0),))):
            with self.assertRaises(ValueError):
                Approach(points, edges)
        for radius in (-1, float("inf")):
            with self.assertRaises(ValueError):
                SearchArea((0, 1, 2), radius)

    def test_area_search_intersects_stands_and_rejects_oversized_hints(self):
        points = ((0, 0, 0), (5, 0, 0), (7, 0, 0), (15, 0, 0), (15, 8, 0))
        net = Approach(points, (Edge(0, 1), Edge(1, 2), Edge(2, 3)))
        areas = (SearchArea(points[1], 1), SearchArea(points[4], 12), SearchArea(points[3], 4))
        # A nearby historic encounter is no substitute for a firing position
        # in one of the active circles with a supported approach.
        route = net.search(0, areas, history={1, 2}, stands=net.stands(points[3], 9))
        self.assertEqual(route.path, (0, 1, 2, 3))
        self.assertIsNone(net.search(0, areas, stands=set()))
        self.assertIsNone(net.search(0, areas[:2], stands={3}))
        with self.assertRaises(ValueError):
            net.search(0, areas*11)
        with self.assertRaises(ValueError):
            net.plan(0, {3}, hazards=(Surface.box("far", (99, 0, 0), (100, 2, 1)),)*257)

    def test_line_of_sight_can_change_independently_of_walkable_ground(self):
        points = ((0, 0, 0), (3, 0, 0))
        door = Surface.box("closing gate", (1, .1, -.5), (1.8, 2, .5))
        net = Approach(points, (Edge(0, 1),))
        self.assertEqual(net.stands(points[1], 5), {0, 1})
        self.assertEqual(net.stands(points[1], 5, screens=(door,)), {1})
        self.assertEqual(net.stands(points[1], 5), {0, 1})

    def test_ground_below_a_high_marker_needs_a_local_corroborated_floor(self):
        # Numeric pattern from a multi-level hall. At the same XZ there
        # can be both the lower floor and the underside of the stairs.
        net = Approach(((0, 0, 0), (4, 0, 0), (4, 4, 0), (4, 15, 0)), (Edge(0, 1),))
        high = SearchArea((4, 15, 0), 3)
        self.assertEqual(net.inside((high,)), {3})
        self.assertIsNone(net.search(0, (high,), history={1}))
        lower = high.grounded((4, .08, 0), (0., 4.))
        self.assertEqual(lower.center, high.center)
        self.assertEqual(net.inside((lower,)), {1})
        self.assertEqual(net.search(0, (lower,)).path, (0, 1))
        step = high.grounded((4, 4.12, 0), (0., 4.))
        self.assertEqual(net.inside((step,)), {2})
        self.assertIsNone(net.search(0, (step,)))
        self.assertEqual(net.inside((step, lower)), {1, 2})
        self.assertEqual(net.inside((high,)), {3})  # cannot mutate the source marker
        for feet, hits in (((4, 0, 0), ()), ((4, 4, 0), (0.,)), ((0, 0, 0), (0.,)),
                           ((4, .1, 0), (0., .2)), ((4, 0, 0), (float("inf"),))):
            self.assertIsNone(high.grounded(feet, hits))

    def test_measured_small_stair_rise_does_not_hide_wrong_level_or_reverse_progress(self):
        from rift_taxi.ia.approach import assess_step
        a, b = (0, 0, 0), (1.3, 3.83, 7.43)
        level = (0., 0., 15.)
        self.assertEqual(assess_step(a, b, level, stair=False), "changed floor")
        self.assertEqual(assess_step(a, b, (0, 5, 12), stair=True), "advanced")
        self.assertEqual(assess_step(a, b, (0, 0, -4), stair=False), "diverged")
        self.assertEqual(assess_step(a, (.01, 0, 0), level, stair=False), "no displacement")
        self.assertEqual(assess_step(a, (2, 0, 0), level, stair=False, intercepted=True), "selection")
        self.assertEqual(assess_step(a, (0, 0, 14), level, stair=False, stable=False), "unsettled")
