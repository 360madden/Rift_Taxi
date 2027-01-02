"""Synthetic terrain and inert pack checks for the independent IA survey.

Use unittest discovery. A surveyed center, missing rim, wall and steep floor
must lead to different observations. No installed or remote assets are read.
"""
import json
import unittest

from rift_taxi.ia.geometry import Surface
from rift_taxi.ia.sight import Cell, Scene
from scripts.ia_field import terrain_study as study


def surface(floor, faces=()):
    """Height at each grid corner is independent of the marker Y."""
    def cell(x, z):
        if (h := floor(x, z)) is None:
            return None
        return Cell(h, h, h, h)

    return Scene(cell, lambda x, z: faces)


class TerrainStudyTests(unittest.TestCase):
    def setUp(self):
        self.feet = (1, 100, 1)
        self.center = (61, 270, 1)

    def study(self, layer, center=None):
        return study.inspect_area(layer, self.feet, center or self.center, 20)

    def test_high_marker_above_flat_ground_does_not_veto_the_rim(self):
        out = self.study(surface(lambda x, z: 100))
        self.assertTrue(out["landing_matches"])
        self.assertFalse(out["center_matches"])
        self.assertEqual(out["edge_floor"], (100, 100))
        self.assertEqual(out["upper_ground"], 100)
        self.assertEqual(out["status"], "modeled_lane")
        self.assertGreater(out["rays"]["modeled_lane"], 1)
        self.assertFalse(out["execution_eligible"])

    def test_unseen_tiles_and_disconnected_ground_cannot_claim_reachable(self):
        missing = self.study(surface(lambda x, z: None))
        self.assertEqual(missing["status"], "missing_landing")
        self.assertIsNone(missing["lower_ground"])
        # Every inset ray meets the cliff. A single missing cell in the
        # disk must prevent an exhaustive statement about the elevation.
        high = self.study(surface(lambda x, z: 100 if x < 24 else 150))
        self.assertEqual(high["status"], "outside_height")
        self.assertEqual(high["lower_ground"], 150)
        gap = self.study(surface(lambda x, z: None if (x, z) == (60, 0)
                                 else 100 if x < 24 else 150))
        self.assertEqual(gap["status"], "incomplete")
        self.assertEqual(gap["unknown_cells"], 1)

    def test_wall_across_flat_floor_is_checked_by_existing_body_sweep(self):
        wall = (Surface("building", ((30, 90, -100), (30, 150, 0), (30, 90, 100))),)
        result = self.study(surface(lambda x, z: 100, wall))
        self.assertNotIn("modeled_lane", result["rays"])
        self.assertGreater(result["rays"]["contact"], 0)
        self.assertEqual(result["status"], "no_tested_lane")

    def test_alternative_heading_can_recover_after_a_local_obstruction(self):
        wall = (Surface("rock", ((30, 99, -1), (30, 115, 1), (30, 99, 3))),)
        result = self.study(surface(lambda x, z: 100, wall))
        self.assertGreater(result["rays"]["contact"], 0)
        self.assertGreater(result["rays"]["modeled_lane"], 0)
        self.assertLessEqual(result["rays_total"], 25)

    def test_distant_and_malformed_areas_never_extend_the_admission_limit(self):
        scene = surface(lambda x, z: 100)
        far = self.study(scene, (241, 100, 1))
        self.assertEqual(far["status"], "outside_radius")
        self.assertNotIn("modeled_lane", far["rays"])
        for radius in (0, 255, True, 12):
            with self.assertRaises(ValueError):
                study.inspect_area(scene, self.feet, self.center, radius)

    def test_missing_or_wrong_coordinates_cannot_acquire_a_private_pack(self):
        # Even syntactically valid JSON with the right zone cannot replace
        # a source pinned by the independently checked terrain inventory.
        with self.assertRaises(ValueError):
            study.read_grids(json.dumps({"terrain": [], "zone": 5}).encode(), 5)

    def test_observation_samples_stay_short_of_the_cliff_without_claiming_a_target(self):
        # The flat first 30 units allow a view of a much higher rim. Stop
        # sampling on the low side regardless of what a ray might show.
        scene = surface(lambda x, z: 100 if x < 32 else 145)
        out = study.viewpoints(scene, self.feet, self.center, 20)
        self.assertGreater(out["within_120"], 0)
        self.assertLessEqual(out["max_travel"], 31)
        self.assertLessEqual(out["tested"], 25)
        self.assertEqual(out["unknown_sight"], 0)
        self.assertNotIn("target", out)

    def test_unknown_ground_stops_the_sweep_and_long_sight_is_unresolved(self):
        scene = surface(lambda x, z: None if x == 10 else 100)
        out = study.viewpoints(scene, self.feet, (131, 100, 1), 20)
        self.assertLess(out["max_travel"], 10)
        self.assertEqual(out["unknown_sight"], out["tested"])
        empty = study.viewpoints(surface(lambda x, z: None), self.feet, self.center, 20)
        self.assertEqual(empty["tested"], 0)
        self.assertIsNone(empty["min_rim_distance"])
