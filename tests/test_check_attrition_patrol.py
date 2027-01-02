"""The attrition checker against a synthetic field and an obstructed road."""

from copy import deepcopy
import unittest

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_surface import RouteSurface
from scripts import check_attrition_patrol as check


class AttritionTests(unittest.TestCase):
    plan = dict(schema="taxi.route-plan/1", name="Practice", zone="Flat", mapId="test",
                mapSha256=None, intent="travel_and_defend", axisOrder=["x", "y", "z"],
                upAxis="y", requiresFreshQualification=True, executionEligible=False, points=[
        dict(name="Start", xyz=[30, 10, 10], kind="guide", action="travel", radius=None),
        dict(name="Finish", xyz=[2, 10, 10], kind="destination", action="travel", radius=None)])
    strip = tuple((25.-i, 10., .6) for i in range(18))

    @classmethod
    def setUpClass(cls):
        grid = dict(xMin=0, zMin=0, step=2, rows=17, cols=17, heights=[10.]*289)
        cls.surface = RouteSurface(dict(terrain=[grid]))
        cls.case = dict(check._case(2.5), blockers=cls.strip)
        cls.expected = cls.run_case(cls.case)

    @classmethod
    def run_case(cls, case):
        return plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(cls.plan).encode(), scenario="recovered", **case,
            surface_profile=cls.surface.profile, height_at=cls.surface.height_at,
            validate_sweep=cls.surface.validate_sweep, bridge_bounds=cls.surface.bridge_bounds)

    def verify(self, report, case):
        return check._verify(report, self.plan, self.surface, case, (self.strip,))

    def test_mid_bypass_heal_and_prolonged_two_charge_variant(self):
        proof = self.verify(self.expected, self.case)
        self.assertEqual((proof["heals"], proof["minHP"], proof["strikes"]), (1, 58, 8))
        self.assertEqual(proof["advanceXZ"], [19.8])
        self.assertGreater(proof["minMarginXZ"], 0)
        case = dict(check._case(2.5, rate=7, groups=5), blockers=self.strip)
        proof = self.verify(self.run_case(case), case)
        self.assertEqual((proof["heals"], proof["minHP"], proof["strikes"]), (2, 60, 10))
        self.assertGreater(proof["longestHold"], 12)

    def test_missed_heal_stops_on_the_bypass(self):
        result = self.run_case(dict(self.case, heal_response=False))
        self.assertEqual(result["reason"], "recovery-unconfirmed")
        self.assertTrue(result["releasedAtEnd"])
        self.assertEqual(result["resumes"], 0)
        self.assertNotIn("confirmedAt", result["defenses"][0])
        self.assertNotIn("settledAt", result["rejoins"][0])

    def test_reject_altered_damage_and_false_confirmation(self):
        report = deepcopy(self.expected)
        next(s for s in report["samples"] if s["time"] == 4.)["health"] += 1
        with self.assertRaisesRegex(ValueError, "combat HP"):
            self.verify(report, self.case)
        report = deepcopy(self.expected)
        report["defenses"][0]["healthAfter"] += 1
        with self.assertRaisesRegex(ValueError, "unverified heal"):
            self.verify(report, self.case)

    def test_reject_stale_anchor_and_uncommanded_motion(self):
        report = deepcopy(self.expected)
        report["rejoins"][0]["missXZ"] += .01
        with self.assertRaisesRegex(ValueError, "unverified return"):
            self.verify(report, self.case)
        report = deepcopy(self.expected)
        report["samples"][10]["xyz"][2] += .1
        with self.assertRaisesRegex(ValueError, "uncommanded"):
            self.verify(report, self.case)


if __name__ == "__main__":
    unittest.main()
