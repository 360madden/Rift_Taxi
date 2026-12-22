"""Inert eight-turn detours and four successive reinforcement checks."""
from copy import deepcopy
import unittest

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_surface import RouteSurface
from scripts import check_chain_patrol as chain


class ChainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        grid = dict(xMin=7110, zMin=3030, step=2, rows=21, cols=49, heights=[10.]*1029)
        data = dict(mapId="test", mapSha256=None, terrain=[grid])
        cls.surface = RouteSurface(data)
        cls.plan = chain.plan(data, cls.surface)
        cls.report = cls.run_plan(cls.plan)

    @classmethod
    def run_plan(cls, document):
        return plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(document).encode(), scenario="recovered", **chain.FOUR,
            surface_profile=cls.surface.profile,
            validate_sweep=cls.surface.validate_sweep, height_at=cls.surface.height_at,
            bridge_bounds=cls.surface.bridge_bounds)

    def test_four_ambushes_during_one_detour_then_planned_fight(self):
        result = chain._verify(self.report, chain.FOUR, self.surface)
        self.assertEqual(result["reinforced"], 20)
        self.assertEqual(result["strikes"], 55)
        self.assertGreater(result["minimumReserve"], 25)
        self.assertGreater(result["marginOverPointSix"], .1)
        self.assertEqual(len(chain.BLOCKERS), 181)
        self.assertTrue(all(radius == .7 for _, _, radius in chain.BLOCKERS))

    def test_two_unit_spacing_preserves_exit_times_and_shield_recovery(self):
        sampled = chain.dense(self.plan, self.surface)
        self.assertEqual(len(sampled["points"]), 124)
        self.assertEqual(len(self.plan["points"]), 19)
        self.assertEqual(sampled["points"][110], self.plan["points"][17])
        self.assertEqual(sampled["points"][123], self.plan["points"][18])
        replay = self.run_plan(sampled)
        proof = chain._verify(replay, chain.FOUR, self.surface, stops=(110, 123))
        self.assertEqual(proof["reinforced"], 20)
        self.assertEqual(replay["rejoins"][0]["passedTurns"], self.report["rejoins"][0]["passedTurns"])

    def test_new_guides_follow_ground_between_equal_height_endpoints(self):
        # The first arm runs from Z 3065 to 3037, across a slight ridge.
        grid = dict(xMin=7110, zMin=3030, step=2, rows=21, cols=49,
                    heights=[10.25 if i//49 == 10 else 10. for i in range(1029)])
        surface = RouteSurface(dict(terrain=[grid]))
        sampled = chain.dense(self.plan, surface)
        self.assertEqual(sampled["points"][7]["xyz"], [7195, 10.125, 3051])
        self.assertEqual(sampled["points"][8]["xyz"], [7195, 10.125, 3049])

    def test_intermediate_stop_on_the_barrier_cannot_be_collapsed(self):
        sampled = chain.dense(self.plan, self.surface)
        sampled["points"][70].update(kind="hard_stop", action="fight", radius=4)
        report = self.run_plan(sampled)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["reason"], "mapped obstacle rehearsal barrier")
        self.assertTrue(report["releasedAtEnd"])
        self.assertFalse(report["settledStops"] or report["rejoins"] or report["simulatedActions"])

    def test_excessive_guide_count_rejected_before_interpolation(self):
        with self.assertRaisesRegex(ValueError, "point limit"):
            chain.dense(self.plan, self.surface, 1e-8)

    def test_fourth_pair_cannot_refresh_the_first_deadline(self):
        report = deepcopy(self.report)
        report["reinforcements"][3]["deadline"] += 1
        with self.assertRaisesRegex(ValueError, "deadline"):
            chain._verify(report, chain.FOUR, self.surface)

    def test_third_pair_needs_evidence_of_progress(self):
        report = deepcopy(self.report)
        group = report["reinforcements"][1]["encounter"]
        cast = next(a for a in report["simulatedActions"] if a["encounter"] == group)
        cast["remaining"] = 2
        with self.assertRaisesRegex(ValueError, "progress"):
            chain._verify(report, chain.FOUR, self.surface)

    def test_only_measured_exit_points_count(self):
        for key, delta in (("turnExits", -1), ("passedTurns", -.05)):
            report = deepcopy(self.report)
            report["rejoins"][0][key][4] += delta
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "turn exit"):
                chain._verify(report, chain.FOUR, self.surface)

    def test_cannot_reset_progress_during_fourth_ambush(self):
        report = deepcopy(self.report)
        pauses = [e for e in report["events"] if e["state"] == "detour-paused"]
        resumes = [e for e in report["events"] if e["state"] == "detour-resumed"]
        self.assertEqual([e["turnsPassed"] for e in pauses], [0, 2, 4, 6])
        resumes[-1]["turnsPassed"] = 0
        with self.assertRaisesRegex(ValueError, "progress through combat"):
            chain._verify(report, chain.FOUR, self.surface)

    def test_detour_cannot_teleport_an_arm(self):
        report = deepcopy(self.report)
        report["samples"][105]["xyz"][0] -= 7
        with self.assertRaisesRegex(ValueError, "motion"):
            chain._verify(report, chain.FOUR, self.surface)


if __name__ == "__main__":
    unittest.main()
