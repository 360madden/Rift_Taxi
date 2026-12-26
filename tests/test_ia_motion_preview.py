"""Offline viewer data checks, using Python only.

No display, JS toolchain, game client or operating-system input adapter
is necessary. The browser consumes only the relative display arrays.
"""
import math
import unittest

from scripts.motion_preview.build import intervals, practice, track


class MotionPreviewTests(unittest.TestCase):
    def test_comparison_reaches_guide_continuously_for_each_turn_profile(self):
        for speed, rate in ((6.4, math.pi), (7.8, 4.5), (4.9, -2.5)):
            with self.subTest(speed=speed, rate=rate):
                scene = practice(speed, rate)
                self.assertFalse(scene["recorded"])
                old, new = scene["tracks"]
                earlier = [b-a for a, b, key in old["keys"] if key == "W"]
                self.assertGreater(len(earlier), 10)
                self.assertLess(sum(earlier)/old["span"], .8)
                self.assertEqual([e for e in new["keys"] if e[2] == "W"], [[0., new["span"], "W"]])
                self.assertEqual({k for _, _, k in new["keys"]}, {"A", "W", "D"})
                self.assertLess(new["span"], old["span"])
                for trace in scene["tracks"]:
                    rows = trace["rows"]
                    self.assertTrue(all(a[0] < b[0] for a, b in zip(rows, rows[1:])))
                    self.assertTrue(all(math.isfinite(v) for row in rows for v in row))
                    self.assertEqual([abs(x) for x in rows[0][1:4]], [0., 0., 0.])
                    self.assertLessEqual(math.hypot(rows[-1][1], rows[-1][3]+scene["range"]), 4.51)

    def test_track_transform_preserves_position_timing_and_stationary_samples(self):
        # Non-zero world origin, bearing down positive Z, and a pause
        # mid-run. No absolute position or absolute clock reaches the page.
        home, end = (900., 42., 800.), (900., 42., 811.)
        pose = (902., 43., 802.)
        frames = [(100., home, math.pi/2), (100.2, pose, math.pi/2),
                  (100.4, pose, math.pi/2), (100.5, end, math.pi/2)]
        trace = track(frames, [(100., 100.2, "W"), (100.4, 100.5, "W")], home, end)
        self.assertEqual(trace["rows"][1], [.2, -2., 1., -2., 0.])
        self.assertEqual(trace["rows"][2], [.4, -2., 1., -2., 0.])
        self.assertEqual(trace["span"], .5)
        self.assertEqual(trace["keys"][-1], [.4, .5, "W"])
        with self.assertRaises(ValueError):
            track(list(reversed(frames)), [(100., 100.5, "W")], home, end)

    def test_nested_turns_do_not_terminate_forward_and_missing_releases_fail(self):
        edges = [(1., "W", True), (2., "A", True), (2.1, "A", False), (4., "W", False)]
        self.assertEqual(intervals(edges), [(1., 4., "W"), (2., 2.1, "A")])
        for bad in (edges[:-1], edges[1:], edges[:1]+edges, [(1., "S", True)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                intervals(bad)
