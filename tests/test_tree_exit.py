"""Reproduce a tree close to a mandatory stop on synthetic terrain."""
import unittest
from unittest.mock import patch

from rift_taxi.tree_bypass import TreeSearch
from scripts.check_zone_trees import _travel
from tests.test_tree_bypass import run, scene


class TreeExitTests(unittest.TestCase):
    def test_clear_tail_can_fall_between_regular_search_steps(self):
        # The trunk occupies Z=6. The swept actor clears at 6.35. Sampling
        # every .30 from the original approach puts a blocked endpoint at
        # 6.60, leaving only .40 in the scan. Both exact backward intervals
        # [6.40,6.70] and [6.70,7.00] are actually clear before the reserve.
        surface = scene(tilt=0)
        for markers in ([0, 8], [0, 8, 12], [12, 4]):
            with self.subTest(markers=markers):
                trace = run(surface, markers)
                self.assertEqual(trace["status"], "arrived")
                self.assertEqual(trace["requiredStops"], trace["settledStops"])
                self.assertEqual(len(trace["rejoins"]), 1)
                leg = trace["rejoins"][0]
                self.assertTrue(leg["reroute"])
                self.assertEqual(abs(leg["anchor"][2]-markers[1]), 1.)
                self.assertLessEqual(leg["missXZ"], .05)
                self.assertFalse(trace["gameInputSent"])
                self.assertFalse(trace["executionEligible"])
                self.assertTrue(trace["releasedAtEnd"])
                self.assertTrue(all(abs(p["xyz"][0]) <= 3 for p in trace["samples"]))
                self.assertGreater(_travel(trace, surface), abs(markers[-1]-markers[0]))

    def test_no_shortcut_through_a_trunk_hole_bridge_or_stop_reserve(self):
        # A 7.94 stop leaves just .59 clear. Neither a second stop beyond
        # the first nor the finer search can borrow the missing distance.
        for surface, markers, bridges in [
                (scene(tilt=0), [0,7.94,12], ()),
                (scene(tilt=0, extent=2.8), [0,8], ()),
                (scene(tilt=0, holes=True), [0,8], ()),
                (scene(tilt=0), [0,8], [((-.1,.1), (5.9,6.1))])]:
            with self.subTest(markers=markers, bridges=bridges):
                trace = run(surface, markers, bridges=bridges)
                self.assertEqual(trace["status"], "blocked")
                self.assertEqual(trace["reason"], "mapped obstacle tree fir")
                self.assertFalse(trace["rejoins"])
                self.assertFalse(trace["settledStops"])
                self.assertTrue(trace["releasedAtEnd"])

    def test_ordinary_success_keeps_its_original_search(self):
        surface = scene(tilt=.9)
        original = TreeSearch.candidates
        attempts = []

        def observe(search, *args, **kwargs):
            attempts.append(kwargs.get("terminal", False))
            yield from original(search, *args, **kwargs)

        with patch.object(TreeSearch, "candidates", observe):
            trace = run(surface, [0,12])
        self.assertEqual(trace["status"], "arrived")
        self.assertTrue(attempts)
        self.assertFalse(any(attempts))
