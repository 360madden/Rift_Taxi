"""Verify the patrol checker against a real rehearsal on invented terrain."""

import copy
import unittest

from rift_taxi.route_surface import RouteSurface
from scripts import check_patrol_waves as check


class PatrolWaveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.surface = RouteSurface(dict(terrain=[dict(xMin=0, zMin=0, step=2, rows=17,
                                                       cols=17, heights=[10.]*289)]))
        cls.plan = dict(schema="taxi.route-plan/1", name="Practice", zone="Flat",
                        mapId="test", mapSha256=None, axisOrder=["x", "y", "z"], upAxis="y",
                        intent="travel_and_defend", requiresFreshQualification=True,
                        executionEligible=False, points=[
            dict(name="Start", xyz=[8,10,4], kind="guide", action="travel", radius=None),
            dict(name="Fight", xyz=[8,10,18], kind="hard_stop", action="fight", radius=4),
            dict(name="Finish", xyz=[8,10,26], kind="destination", action="travel", radius=None)])
        cls.attacks = (.5,)
        cls.knocks = ((.75, 2., 0.),)
        cls.report = check.plan_rehearsal.rehearse_bytes(
            check.route_plan.dumps_plan(cls.plan).encode(), scenario="recovered", hostiles=4,
            attack_at=cls.attacks, displacements=cls.knocks, surface_profile=cls.surface.profile,
            height_at=cls.surface.height_at, validate_sweep=cls.surface.validate_sweep)

    def verify(self, report):
        return check._success(report, self.plan, self.surface, 4, self.attacks, self.knocks)

    def test_legal_trace_requires_two_full_waves_and_one_modeled_return(self):
        summary = self.verify(self.report)
        self.assertEqual((summary["waves"], summary["strikes"], summary["rejoins"]), (2, 4, 1))
        self.assertGreater(summary["movementXZ"], 23)
        self.assertLess(summary["maxRejoinMissXZ"], .051)

    def test_duplicate_targets_and_false_clear_are_detected(self):
        for key, value in (("targets", self.report["simulatedActions"][0]["targets"]),
                           ("remaining", 2), ("binding", "W")):
            report = copy.deepcopy(self.report)
            report["simulatedActions"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify(report)

    def test_anchor_tampering_early_motion_and_unexplained_jump_are_detected(self):
        report = copy.deepcopy(self.report)
        report["rejoins"][0]["anchor"][0] += 1
        with self.assertRaisesRegex(ValueError, "anchor"):
            self.verify(report)
        report = copy.deepcopy(self.report)
        del report["rejoins"][0]["settledAt"]
        with self.assertRaisesRegex(ValueError, "settled"):
            self.verify(report)
        report = copy.deepcopy(self.report)
        first_quiet = next(s for s in report["samples"] if s["time"] > 1 and s["health"] == 100)
        first_quiet["movement"] = ["W"]
        with self.assertRaisesRegex(ValueError, "unsafe movement"):
            self.verify(report)
        report = copy.deepcopy(self.report)
        report["samples"][3]["xyz"][2] += .02
        with self.assertRaisesRegex(ValueError, "position"):
            self.verify(report)


if __name__ == "__main__":
    unittest.main()
