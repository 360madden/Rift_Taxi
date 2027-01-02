"""Sustained holds on synthetic terrain with a second attack mid-return."""

from copy import deepcopy
import unittest

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_surface import RouteSurface
from scripts import check_prolonged_patrol as check


class ProlongedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = dict(schema="taxi.route-plan/1", name="Practice", zone="Flat", mapId="test",
                        mapSha256=None, intent="travel_and_defend", axisOrder=["x", "y", "z"],
                        upAxis="y", requiresFreshQualification=True, executionEligible=False, points=[
            dict(name="Start", xyz=[30, 10, 10], kind="guide", action="travel", radius=None),
            dict(name="Bend", xyz=[2, 10, 10], kind="guide", action="travel", radius=None),
            dict(name="Fight", xyz=[2, 10, 20], kind="hard_stop", action="fight", radius=4),
            dict(name="End", xyz=[2, 10, 28], kind="destination", action="travel", radius=None)])
        grid = dict(xMin=0, zMin=0, step=2, rows=17, cols=17, heights=[10.]*289)
        cls.surface = RouteSurface(dict(terrain=[grid]))
        cls.case = dict(check.SILVER, blockers=tuple((6+i*.48, 10.35, .27) for i in range(-3, 4)))
        cls.expected = cls.run_case(cls.case)

    @classmethod
    def run_case(cls, options, scenario="recovered"):
        return plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(cls.plan).encode(), scenario=scenario,
            surface_profile=cls.surface.profile, height_at=cls.surface.height_at,
            validate_sweep=cls.surface.validate_sweep, bridge_bounds=cls.surface.bridge_bounds, **options)

    def test_two_prolonged_ambushes_one_forward_return_and_one_required_fight(self):
        proof = check._verify(self.expected, self.plan, self.surface, self.case)
        self.assertEqual((proof["holds"], proof["groups"], proof["strikes"]), (3, 27, 54))
        self.assertEqual(proof["advanceXZ"], 2.5)
        self.assertLess(proof["missXZ"], .05)
        self.assertGreater(proof["marginXZ"], 0)
        self.assertEqual(proof["longestHold"], 20.25)

    def test_no_confirmed_hits_or_no_opt_in_means_no_extension(self):
        for prolonged, scenario in ((True, "persistent"), (False, "recovered")):
            report = self.run_case(dict(self.case, prolonged=prolonged, waves_per_fight=1), scenario)
            with self.subTest(prolonged=prolonged):
                self.assertEqual(report["reason"], "recovery-timeout")
                self.assertEqual(report["holds"][0]["seconds"], 12)
                self.assertEqual(report["extensions"], 0)
                self.assertEqual(report["rejoins"], [])
                self.assertEqual(report["resumes"], 0)
                self.assertTrue(report["releasedAtEnd"])

    def test_detect_skipped_bend_and_false_resumption(self):
        report = deepcopy(self.expected)
        report["rejoins"][0].update(advanceXZ=5., anchor=[1., 10., 10.])
        with self.assertRaisesRegex(ValueError, "skipped bend"):
            check._forward(report, self.plan)
        report = deepcopy(self.expected)
        report["samples"][494]["movement"] = []  # 24.70, just before the second fight
        with self.assertRaisesRegex(ValueError, "forward step"):
            check._forward(report, self.plan)

    def test_no_reuse_of_already_removed_attackers(self):
        report = deepcopy(self.expected)
        actions = report["simulatedActions"]
        actions[1]["targets"] = actions[0]["targets"]
        with self.assertRaisesRegex(ValueError, "strike"):
            check._holds(report, 3)


if __name__ == "__main__":
    unittest.main()
