"""One synthetic obstructed road bend with an unconfirmed primary heal."""

from copy import deepcopy
import unittest

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_surface import RouteSurface
from scripts import check_bend_patrol as check


class BendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = dict(schema="taxi.route-plan/1", name="Practice", zone="Flat", mapId="test",
                        mapSha256=None, intent="travel_and_defend", axisOrder=["x", "y", "z"],
                        upAxis="y", requiresFreshQualification=True, executionEligible=False, points=[
            dict(name="Start", xyz=[38, 10, 8], kind="guide", action="travel", radius=None),
            dict(name="Bend", xyz=[10, 10, 8], kind="guide", action="travel", radius=None),
            dict(name="End", xyz=[2, 10, 16], kind="destination", action="travel", radius=None)])
        grid = dict(xMin=0, zMin=0, step=2, rows=17, cols=25, heights=[10.]*425)
        cls.surface = RouteSurface(dict(terrain=[grid]))
        strip = tuple((10.+i, 8., .6) for i in range(7)) + tuple(
            (10-i*check.U, 8+i*check.U, .6) for i in range(1, 8))
        cls.case = dict(check._case(5.5), blockers=strip)
        cls.report = cls.simulate()

    @classmethod
    def simulate(cls, **changes):
        return plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(cls.plan).encode(), scenario="recovered", **dict(cls.case, **changes),
            height_at=cls.surface.height_at, surface_profile=cls.surface.profile,
            bridge_bounds=cls.surface.bridge_bounds, validate_sweep=cls.surface.validate_sweep)

    def test_one_shield_and_one_measured_bend(self):
        result = check._verify(self.report, self.plan, self.case, self.surface, (1,))
        self.assertEqual((result["shields"], result["minHP"], result["strikes"]), (1, 53, 6))
        self.assertGreater(result["minMarginXZ"], 0)

    def test_shield_failure_leaves_return_incomplete(self):
        report = self.simulate(emergency_response=False)
        self.assertEqual(report["reason"], "emergency-health-loss")
        self.assertTrue(report["releasedAtEnd"])
        self.assertEqual(report["resumes"], 0)
        self.assertNotIn("settledAt", report["rejoins"][0])

    def test_reject_early_shield_and_false_settlement(self):
        report = deepcopy(self.report)
        report["emergencies"][0]["time"] -= .05
        with self.assertRaisesRegex(ValueError, "sequence"):
            check._shields(report, 1)
        report = deepcopy(self.report)
        report["rejoins"][0]["anchor"][0] += 1
        with self.assertRaisesRegex(ValueError, "detour"):
            check._verify(report, self.plan, self.case, self.surface, (1,))


if __name__ == "__main__":
    unittest.main()
