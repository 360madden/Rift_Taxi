"""Review synthetic historical sites with actual Taxi sight and lane math.

There is no live target or action channel. Confirm that matching a map
point cannot bypass a wall, unsupported ground, a floor or marker change.
"""
from dataclasses import replace
import unittest

from rift_taxi.ia.catalog import Hint
from rift_taxi.ia.link import fingerprint
from rift_taxi.ia.sight import Cell
from scripts.ia_field.site_review import examine
from test_ia_catalog import note, STAGE
from test_ia_sight import flat, wall


HERE = (0, 8, 0)
AREA = (35, 8, 0, 35)


def check(scene, point, reach=35, *, limit="unchecked", **fields):
    scene.zone = fingerprint(STAGE.zone)
    row = note(point=point, area=AREA)
    if fields:
        row = replace(row, **fields)
    # Deliberately bogus precomputed lengths force the reviewer to use
    # the current feet, not reported distances from a prior observation.
    return examine(scene, HERE, Hint(row, 0., 0., limit), reach)


class SiteReviewTests(unittest.TestCase):
    def test_ranged_hunt_does_not_require_crossing_a_low_barrier(self):
        self.assertEqual(check(flat(*wall(3., high=9.08)), (12, 8, 0)).state, "in_reach")
        self.assertEqual(check(flat(*wall(3.)), (12, 8, 0)).state, "no_window")

    def test_clear_standoff_requires_full_body_lane_and_range_at_the_end(self):
        review = check(flat(), (50, 8, 0))
        self.assertEqual(review.state, "straight")
        self.assertAlmostEqual(review.travel, 22.)
        self.assertEqual(check(flat(*wall(3.)), (50, 8, 0)).state, "contact")
        self.assertEqual(check(flat(*wall(30.)), (50, 8, 0)).state, "no_window")
        self.assertEqual(check(flat(*wall(3.)), (12, 8, 0), reach=3).state, "contact")
        self.assertEqual(check(flat(), (70, 8, 0), reach=3).state, "approach_limit")

    def test_reject_bad_floor_foreign_area_nonobjective_and_missing_ground(self):
        self.assertEqual(check(flat(), (6, None, 0)).state, "unknown_height")
        self.assertEqual(check(flat(), (6, 10, 0)).state, "floor")
        self.assertEqual(check(flat(), (6, 44, 0)).state, "height")
        self.assertEqual(check(flat(), (71, 8, 0)).state, "outside_indicator")
        self.assertEqual(check(flat(), (12, 8, 0), role="attacker").state, "nonobjective")
        zone = replace(STAGE, zone="z0000000000000007")
        self.assertEqual(check(flat(), (6, 8, 0), stage=zone).state, "other_zone")
        self.assertEqual(check(flat(), (6, 8, 0), area=None).state, "unknown_indicator")
        missing = flat(floor=lambda x, z: None if x == 8 else Cell(8., 8., 8., 8.))
        self.assertEqual(check(missing, (50, 8, 0)).state, "uncertain_lane")
        self.assertEqual(check(missing, (8, 8, 0)).state, "missing_ground")
