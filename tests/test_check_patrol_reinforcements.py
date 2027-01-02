"""Exercise overlapping encounters on a synthetic flat field."""

from copy import deepcopy
import unittest

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_surface import RouteSurface
from scripts import check_patrol_reinforcements as check


class ReinforcementTests(unittest.TestCase):
    plan = dict(schema="taxi.route-plan/1", name="Practice", zone="Flat",
                mapId="test", mapSha256=None, axisOrder=["x", "y", "z"], upAxis="y",
                intent="travel_and_defend", requiresFreshQualification=True,
                executionEligible=False, points=[
        dict(name="Start", xyz=[8, 10, 4], kind="guide", action="travel", radius=None),
        dict(name="Fight", xyz=[8, 10, 18], kind="hard_stop", action="fight", radius=4),
        dict(name="Finish", xyz=[8, 10, 26], kind="destination", action="travel", radius=None)])
    case = dict(hostiles=4, waves_per_fight=3, attack_at=(.5,), wave_at=(1., 1.4),
                displacements=((1.45, 2., 0),), blockers=((9., 7., .35),))

    def simulate(self, features=(), **changes):
        grid = dict(xMin=0, zMin=0, step=2, rows=17, cols=17, heights=[10.]*289)
        self.surface = RouteSurface(dict(terrain=[grid], features=features))
        return plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(self.plan).encode(), scenario="recovered",
            surface_profile=self.surface.profile, height_at=self.surface.height_at,
            validate_sweep=self.surface.validate_sweep, **dict(self.case, **changes))

    def test_bend_and_two_overlapping_fights(self):
        report = self.simulate()
        proof = check._verify(report, self.plan, self.surface, self.case, 2)
        self.assertEqual((proof["strikes"], proof["groups"], proof["peakHostiles"]), (12, 6, 10))
        self.assertEqual(proof["detours"], 1)
        self.assertGreater(proof["minBlockerMargin"], 0)
        self.assertLess(proof["maxRejoinMissXZ"], .05)

    def test_roster_cannot_drop_a_survivor_or_reuse_a_target(self):
        expected = self.simulate()
        for key, value in (("attackers", 2), ("waveRemaining", 2),
                           ("targets", expected["simulatedActions"][0]["targets"])):
            report = deepcopy(expected)
            report["simulatedActions"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check._rosters(report, 2)

    def test_reject_a_steering_shortcut_even_when_the_guides_clear(self):
        report = self.simulate()
        a, b = report["rejoins"][0]["xyz"], report["rejoins"][0]["anchor"]
        self.assertLess(check._margin(a, b, self.case["blockers"][0]), 0)
        report["samples"] = [dict(xyz=a, movement=["W"]), dict(xyz=b)]
        with self.assertRaisesRegex(ValueError, "movement clipped"):
            check._detours(report, self.case["blockers"])

    def test_wall_sealing_only_local_returns_allows_a_measured_forward_join(self):
        wall = tuple((9., 7+i*.65, .35) for i in range(-5, 6))
        report = self.simulate(blockers=wall)
        self.assertEqual(report["status"], "arrived")
        self.assertEqual(report["settledStops"], [1,2])
        join, = report["rejoins"]
        self.assertGreater(join["advanceXZ"], 3.25)
        self.assertLessEqual(join["advanceXZ"], 6.)
        self.assertLessEqual(join["missXZ"], .05)
        self.assertEqual(join["time"], 8.75)
        for a,b in zip(report["samples"],report["samples"][1:]):
            if a["movement"]:
                self.assertTrue(all(check._margin(a["xyz"],b["xyz"],disk)>0 for disk in wall))

    def test_sealed_path_holds_through_combat_but_unsafe_landing_is_immediate(self):
        # Extend beyond the six-unit forward search as well as the local radius.
        wall = tuple((9., 7+i*.65, .35) for i in range(-5, 11))
        blocked = self.simulate(blockers=wall)
        self.assertEqual(check._refusal(blocked, .5, 0)["seconds"], 8.75)
        self.assertEqual(blocked["rejoins"], [])
        rock = dict(kind="rock", name="Test rock", ymin=10., ymax=11.,
                    polygon=[[9.95, 6.9], [10.05, 6.9], [10.05, 7.1], [9.95, 7.1]])
        unsafe = self.simulate(features=[rock], blockers=())
        self.assertEqual(check._refusal(unsafe, .5, 0, landing="Test rock")["seconds"], 1.45)


if __name__ == "__main__":
    unittest.main()
