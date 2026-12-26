"""Switchback geometry on a temporary, entirely flat test grid."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_surface import RouteSurface
from scripts import check_switchback_patrol as check


class SwitchbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        grid = dict(xMin=7160, zMin=3036, step=2, rows=13, cols=26, heights=[10.]*338)
        cls.data = dict(terrain=[grid], alternatingTriangles=True, mapId="flat", mapSha256=None)
        surface = RouteSurface(cls.data)
        cls.plan = check.plan(cls.data, surface)
        cls.report = plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(cls.plan).encode(), scenario="recovered", **check.FAILED,
            height_at=surface.height_at, surface_profile=surface.profile,
            validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds)

    def test_rehearse_and_save_only_new_plan(self):
        with TemporaryDirectory() as folder, patch.object(check, "_map", return_value=self.data):
            result = check.check(Path(folder))
            self.assertEqual(result["failed"]["minHP"], 42)
            self.assertEqual(result["expired"]["minHP"], 46)
            self.assertEqual(result["reinforced"], "last-stand-no-progress")
            path = Path(result["path"])
            self.assertFalse(route_plan.load_plan(path)["executionEligible"])
            path.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "preserving"):
                check.check(Path(folder))
            self.assertEqual(path.read_bytes(), b"edited")

    def test_recorded_turns_are_a_u_and_a_separate_sharp_bend(self):
        self.assertEqual([leg["bends"] for leg in self.report["rejoins"]], [2, 1])
        first = check.ROAD
        self.assertTrue(first[0][0] > first[1][0] == first[2][0] < first[3][0])
        self.assertEqual(first[0][1], first[1][1])
        self.assertEqual(first[2][1], first[3][1])
        self.assertGreater(first[4][0], first[5][0])
        self.assertGreater(check._verify(self.report, check.FAILED)["minMarginXZ"], 0)

    def test_reject_unconfirmed_clear_and_skipped_bend(self):
        report = deepcopy(self.report)
        report["lastStands"][0]["clearedAt"] = report["lastStands"][0]["time"]
        with self.assertRaisesRegex(ValueError, "last stand"):
            check._verify(report, check.FAILED)
        report = deepcopy(self.report)
        report["rejoins"][0]["bends"] = 1
        with self.assertRaisesRegex(ValueError, "missed switchback"):
            check._verify(report, check.FAILED)


if __name__ == "__main__":
    unittest.main()
