"""Synthetic flat banks, linear ramps and moving bounds. No game resources."""
from pathlib import Path
import tempfile
import unittest

from scripts import pack_bridge_crossing as bridge


class CrossingTests(unittest.TestCase):
    def setUp(self):
        self.heights = {(x, z): 4. for x in range(0, 14, 2) for z in (0, 2)}
        self.cells = {(x, 0): {(0, 2), (2, 0)} for x in range(0, 12, 2)}
        self.ridge = [(2., 3., 1.), (6., 5., 1.), (10., 3., 1.)]

    def test_exact_intersections_replace_buried_tips(self):
        pts, seams = bridge.profile(self.ridge, self.heights, self.cells, 0., 12.)
        self.assertEqual(pts, [(0., 4., 1.), (4., 4., 1.), (6., 5., 1.),
                               (8., 4., 1.), (12., 4., 1.)])
        self.assertEqual([s["index"] for s in seams], [1, 3])
        self.assertEqual([s["buriedDepth"] for s in seams], [1., 1.])

    def test_no_gap_fill_missing_faces_or_raised_banks(self):
        for variant in ("floating", "partial", "missing", "raised", "uneven", "reversed"):
            heights, cells, ridge = self.heights.copy(), self.cells.copy(), self.ridge.copy()
            if variant == "floating":
                ridge[0] = (2., 4.1, 1.)
            elif variant == "partial":
                cells[4, 0] = {(2, 0)}
            elif variant == "missing":
                del cells[10, 0]
            elif variant == "raised":
                heights[6, 0] = 4.5
            elif variant == "uneven":
                heights[12, 2] = 3.9
            else:
                ridge.reverse()
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                bridge.profile(ridge, heights, cells, 0., 12.)

    def test_deck_cannot_protrude_above_ground_before_a_seam(self):
        points, _ = bridge.profile(self.ridge, self.heights, self.cells, 0., 12.)
        face = [(2., 3., 0.), (6., 5., 1.), (2., 3., 2.)]
        bridge.check_tips([face], points)
        # The vertices outside the seam are still buried, but the edge
        # connecting to the high vertex would cross the bank too early.
        face[1] = (6., 6., 1.)
        with self.assertRaisesRegex(ValueError, "edge"):
            bridge.check_tips([face], points)
        face[0] = (2., 4.1, 0.)
        with self.assertRaisesRegex(ValueError, "exposed"):
            bridge.check_tips([face], points)

    def test_minimum_excess_includes_capsule_and_trial_margins(self):
        line = [(0., 0., 0.), (2., 0., 0.)]
        lateral = ((.9, 1., .91), (1.1, 1.1, .95))
        self.assertAlmostEqual(bridge.excess(line, lateral), -.000001)
        overhead = ((.9, 2.31, 0.), (1.1, 3., 1.))
        self.assertAlmostEqual(bridge.excess(line, overhead), -.000001)

    def test_continuous_distance_sees_interior_crossing_and_corner_minimum(self):
        a, b = (0., 0., 0.), (10., 0., 0.)
        self.assertEqual(bridge.distance(a, b, ((3., -1., -1.), (4., 1., 1.))), 0.)
        self.assertEqual(bridge.distance(a, b, ((3., 3., 4.), (4., 5., 6.))), 5.)
        # Closest approach at the interior of a slanted segment.
        self.assertAlmostEqual(bridge.distance(a, (4., 0., 4.), ((2., 0., 0.), (3., 1., 1.))),
                               2 ** -0.5)

    def test_low_sweep_fails_even_though_endpoints_are_clear(self):
        points = [(0., 0., 0.), (12., 0., 0.)]
        self.assertLess(bridge.excess(points, ((5., 1., 0.), (6., 2., 0.))), 0)
        self.assertGreater(bridge.excess(points, ((5., 3., 0.), (6., 4., 0.))), 0)

    def test_bad_deck_source_cannot_be_projected(self):
        with tempfile.TemporaryDirectory() as tmp:
            world = Path(tmp)
            idx = world / "watch-source-geometry-restored-20261128-r1/index.json"
            idx.parent.mkdir()
            idx.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                bridge.pack(world, world)
