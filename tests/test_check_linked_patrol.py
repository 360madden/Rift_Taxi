"""Synthetic flat terrain for linked U turns and late attackers."""
from copy import deepcopy
import unittest

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_surface import RouteSurface
from scripts import check_linked_patrol as check


class LinkedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        grid = dict(xMin=7128, zMin=3034, step=2, rows=13, cols=45, heights=[10.]*585)
        data = dict(mapId="test", mapSha256=None, terrain=[grid])
        surface = RouteSurface(data)
        raw = route_plan.dumps_plan(check.plan(data, surface)).encode()
        cls.report = plan_rehearsal.rehearse_bytes(
            raw, scenario="recovered", **check.FAILED, surface_profile=surface.profile,
            validate_sweep=surface.validate_sweep, height_at=surface.height_at,
            bridge_bounds=surface.bridge_bounds)

    def test_fresh_groups_preserve_the_original_hold(self):
        result = check._verify(self.report, check.FAILED, (2, 1, 1))
        self.assertEqual(result["reinforced"], 4)
        self.assertGreater(result["marginOverPointSix"], .1)
        self.assertEqual(self.report["settledStops"], [5, 10])

    def test_no_deadline_reset_or_borrowed_reserve(self):
        for key, value in (("deadline", 42.), ("reserve", 25)):
            report = deepcopy(self.report)
            report["reinforcements"][0][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "reserve"):
                check._verify(report, check.FAILED, (2, 1, 1))

    def test_cannot_skip_a_turn(self):
        report = deepcopy(self.report)
        report["rejoins"][0]["switchbacks"] = 1
        with self.assertRaisesRegex(ValueError, "switchback"):
            check._verify(report, check.FAILED, (2, 1, 1))


if __name__ == "__main__":
    unittest.main()
