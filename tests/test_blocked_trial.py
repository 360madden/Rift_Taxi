"""Blocked-trial envelopes, handoff geometry and in-memory rehearsal only."""
from itertools import pairwise
import json
import math
import unittest

from rift_taxi import blocked_trial as trial, plan_rehearsal, route_plan
from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface
from scripts import check_chain_patrol as chain


def road(*positions):
    points = [dict(name=f"Point {i}", kind="guide", action="travel", radius=None, xyz=[x, 10, z])
              for i, (x, z) in enumerate(positions)]
    points[-1]["kind"] = "destination"
    return dict(schema="taxi.route-plan/1", name="Test", zone="Example", mapId="test",
                mapSha256=None, intent="travel_and_defend", axisOrder=["x", "y", "z"],
                upAxis="y", points=points, requiresFreshQualification=True, executionEligible=False)


def raw(**changes):
    doc = dict(schema="taxi.blocked-trial/1", firstGuide=2, lastGuide=3,
               plan=road((0, 0), (10, 0), (20, 0), (30, 0)), mode="travel")
    doc.update(changes)
    return json.dumps(doc).encode()


class BlockedTrialTests(unittest.TestCase):
    def test_strict_utf8_bounded_single_document(self):
        good = raw()
        trial.loads_trial(good.ljust(2 << 20))
        duplicate = good.replace(b'"mode":', b'"mode": "four", "mode":')
        for value in (good.decode(), good.ljust((2 << 20)+1), good.decode().encode("utf-16"),
                      duplicate, good+good, b"null", b"[]", b"\xff", raw(firstGuide=float("nan"))):
            with self.subTest(size=len(value)), self.assertRaises(TraceError):
                trial.loads_trial(value)

    def test_only_the_envelope_and_complete_route_are_accepted(self):
        nested = json.loads(raw())["plan"]
        for override in (dict(schema="taxi.blocked-trial/2"), dict(mode="auto"), dict(path="route.json"),
                         dict(scenario="persistent"), dict(blockers=[]), dict(attack_at=[3]),
                         dict(plan="route.json"), dict(plan=dict(nested, path="elsewhere")),
                         dict(plan=dict(nested, executionEligible=True))):
            with self.subTest(fields=list(override)), self.assertRaises(TraceError):
                trial.loads_trial(raw(**override))
        envelope = json.loads(raw())
        del envelope["mode"]
        with self.assertRaises(TraceError):
            trial.loads_trial(json.dumps(envelope).encode())

    def test_indices_are_one_based_interior_integers(self):
        for a, b in ((1, 2), (2, 4), (3, 2), (-1, 3), (2., 3), (2, True), ("2", 3)):
            with self.subTest(a=a, b=b), self.assertRaisesRegex(TraceError, "interior"):
                trial.loads_trial(raw(firstGuide=a, lastGuide=b))
        doc = road((0, 0), (10, 0), (20, 0), (30, 0), (40, 0))
        doc["points"][2]["kind"] = "hard_stop"
        with self.assertRaisesRegex(TraceError, "required stop"):
            trial.loads_trial(raw(plan=doc, lastGuide=4))

    def test_height_required_even_outside_the_barrier(self):
        doc = road((0, 0), (10, 0), (20, 0), (30, 0))
        doc["points"][-1]["xyz"][1] = None
        with self.assertRaisesRegex(TraceError, "elevation"):
            trial.loads_trial(raw(plan=doc))

    def test_travel_intent_keeps_planned_obligation_but_forbids_ambushes(self):
        doc = road((0, 0), (10, 0), (20, 0), (30, 0))
        doc["intent"] = "travel"
        doc["points"][-1].update(action="fight", radius=4)
        document, options = trial.loads_trial(raw(plan=doc))
        self.assertEqual(document, doc)
        self.assertEqual(set(options), {"scenario", "blockers"})
        self.assertEqual(options["scenario"], "recovered")
        for mode in ("failed", "expired", "three", "four", "mixed"):
            with self.subTest(mode=mode), self.assertRaisesRegex(TraceError, "travel_and_defend"):
                trial.loads_trial(raw(plan=doc, mode=mode))

    def test_extra_damage_only_accepts_a_boolean_on_defensive_trials(self):
        for flag in (None, 1, 0, "yes", -1):
            with self.subTest(flag=flag), self.assertRaises(TraceError):
                trial.loads_trial(raw(mode="failed", extraDamage=flag))
        with self.assertRaises(TraceError):
            trial.loads_trial(raw(mode="travel", extraDamage=True))
        self.assertEqual(trial.loads_trial(raw(mode="expired", extraDamage=True))[1]["late_dps"], 1)

    def test_short_approach_and_departure_keep_stop_setback(self):
        doc = road((0, 0), (5, 0), (5, 4.5))
        _, opts = trial.loads_trial(raw(plan=doc, lastGuide=2))
        disks = opts["blockers"]
        self.assertEqual(disks[0], (3, 0, .7))
        self.assertEqual(disks[-1], (5, 1.5, .7))
        self.assertIn((5, 0, .7), disks)
        self.assertTrue(all(math.dist(a, b) <= 1 for a, b in pairwise(disks)))

    def test_extensions_follow_intermediate_guides_around_a_bend(self):
        doc = road((0, 0), (9, 0), (9, 2), (11, 2), (11, 15))
        _, opts = trial.loads_trial(raw(plan=doc, firstGuide=3))
        disks = opts["blockers"]
        self.assertEqual(disks[0], (5, 0, .7))
        self.assertEqual(disks[-1], (11, 6, .7))
        self.assertTrue({(9, 0, .7), (9, 2, .7), (11, 2, .7)} <= set(disks))

    def test_protect_stop_near_segment_even_if_both_guides_are_far(self):
        doc = road((0, 0), (10, 0), (20, 0), (25, 8), (15, 2), (40, 8))
        doc["points"][4]["kind"] = "hard_stop"
        for blocked in (doc, road((0, 0), (2.9, 0), (20, 0), (30, 0))):
            with self.assertRaisesRegex(TraceError, "too close"):
                trial.loads_trial(raw(plan=blocked))

    def test_up_to_eight_ordered_sections_keep_first_range_required(self):
        doc = road(*((20*i, 0) for i in range(11)))
        extra = [dict(firstGuide=i, lastGuide=i) for i in range(3, 11)]
        base = dict(plan=doc, lastGuide=2)
        self.assertEqual(trial.loads_trial(raw(**base)), trial.loads_trial(raw(**base, additionalSections=[])))
        _, opts = trial.loads_trial(raw(**base, additionalSections=extra[:7]))
        self.assertEqual(len(opts["blockers"]), 8*13)
        self.assertEqual([d[0] for d in opts["blockers"][6::13]], list(range(20, 161, 20)))
        with self.assertRaisesRegex(TraceError, "seven"):
            trial.loads_trial(raw(**base, additionalSections=extra))
        missing = json.loads(raw(**base, additionalSections=extra[:2]))
        del missing["firstGuide"]
        with self.assertRaisesRegex(TraceError, "fields"):
            trial.loads_trial(json.dumps(missing).encode())

    def test_additional_ranges_cannot_overlap_reorder_or_override_options(self):
        doc = road(*((20*i, 0) for i in range(8)))
        valid = dict(firstGuide=5, lastGuide=6)
        for extra in (None, {}, "5-6", [None], [[5, 6]], [valid, valid], [dict(firstGuide=4)],
                      [dict(valid, mode="three")], [dict(valid, path="local.json")],
                      [dict(valid, firstGuide=3)], [dict(valid, firstGuide=5.)],
                      [dict(valid, lastGuide=True)], [dict(valid, lastGuide=8)],
                      [valid, dict(firstGuide=4, lastGuide=4)]):
            with self.subTest(extra=extra), self.assertRaises(TraceError):
                trial.loads_trial(raw(plan=doc, additionalSections=extra))

    def test_new_sections_also_respect_stop_clearance_and_intervening_fights(self):
        doc = road((0, 0), (10, 0), (20, 0), (30, 0), (40, 0), (42, 0), (55, 0))
        doc["points"][4].update(kind="hard_stop", action="fight", radius=4)
        for start, reason in ((4, "required stop"), (6, "too close")):
            with self.subTest(start=start), self.assertRaisesRegex(TraceError, reason):
                trial.loads_trial(raw(plan=doc, additionalSections=[dict(firstGuide=start, lastGuide=6)]))

    def test_shared_disk_limit_includes_each_approach_and_departure(self):
        doc = road((0, 0), (10, 0), (253, 0), (300, 0), (543, 0), (560, 0))
        sections = [dict(firstGuide=4, lastGuide=5)]
        opts = trial.loads_trial(raw(plan=doc, additionalSections=sections))[1]
        self.assertEqual(len(opts["blockers"]), 512)
        doc["points"][4]["xyz"][0] += .01
        with self.assertRaisesRegex(TraceError, "512 disks"):
            trial.loads_trial(raw(plan=doc, additionalSections=sections))

    def test_no_silent_truncation_at_512_disks(self):
        doc = road((0, 0), (10, 0), (509, 0), (520, 0))
        self.assertEqual(len(trial.loads_trial(raw(plan=doc))[1]["blockers"]), 512)
        doc["points"][2]["xyz"][0] += .01
        with self.assertRaisesRegex(TraceError, "512 disks"):
            trial.loads_trial(raw(plan=doc))


class ChainHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        grid = dict(xMin=7110, zMin=3030, step=2, rows=21, cols=49, heights=[10.]*1029)
        data = dict(mapId="test", mapSha256=None, terrain=[grid])
        cls.surface = RouteSurface(data)
        cls.plan = chain.plan(data, cls.surface)

    def test_presets_match_the_checked_chain_without_absolute_timing(self):
        for mode, case in (("failed", chain.FAILED), ("expired", chain.EXPIRED), ("four", chain.FOUR)):
            plan, opts = trial.loads_trial(raw(plan=self.plan, lastGuide=17, mode=mode))
            expected = {k: v for k, v in case.items() if k not in ("attack_at", "wave_at")}
            self.assertEqual(plan, self.plan)
            self.assertEqual(opts, dict(expected, scenario="recovered", ambush_on_detour=True))

    def test_mixed_arrivals_follow_measured_turns_and_keep_the_planned_stop(self):
        plan, opts = trial.loads_trial(raw(plan=self.plan, lastGuide=17, mode="mixed"))
        report = plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(plan).encode(), **opts, surface_profile=self.surface.profile,
            height_at=self.surface.height_at, validate_sweep=self.surface.validate_sweep,
            bridge_bounds=self.surface.bridge_bounds)
        self.assertEqual(report["status"], "arrived")
        self.assertEqual(report["settledStops"], [17, 18])
        ambushes = [e["turnsPassed"] for e in report["events"] if e["state"] == "ambush"]
        self.assertEqual(ambushes, [0, 2, 4, 6])
        self.assertEqual([g["count"] for g in report["reinforcements"]], [1, 2, 1, 2]*5)
        self.assertTrue(report["releasedAtEnd"])
        self.assertFalse(report["gameInputSent"] or report["executionEligible"])

    def test_two_detours_keep_the_intervening_fight_under_pressure(self):
        doc = route_plan.validate_plan(self.plan)
        doc["points"].insert(9, dict(name="Central post", kind="hard_stop", action="fight",
                                     xyz=[7167, 10, 3045], radius=4))
        plan, opts = trial.loads_trial(raw(plan=doc, lastGuide=9, mode="three", extraDamage=True,
                                         additionalSections=[dict(firstGuide=11, lastGuide=18)]))
        self.assertTrue(all(math.hypot(x-7167, z-3045) >= 3 for x, z, _ in opts["blockers"]))
        report = plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(plan).encode(), **opts, surface_profile=self.surface.profile,
            height_at=self.surface.height_at, validate_sweep=self.surface.validate_sweep,
            bridge_bounds=self.surface.bridge_bounds)
        self.assertEqual(report["status"], "arrived")
        self.assertEqual(report["settledStops"], [9, 18, 19])
        first, second = report["rejoins"]
        self.assertEqual([first["switchbacks"], second["switchbacks"]], [4, 4])
        self.assertTrue(first["missXZ"] <= .05 and second["missXZ"] <= .05)
        guards = [a for a in report["simulatedActions"] if a["planned"] and a["pointIndex"] == 9]
        self.assertEqual(len(guards), 10)
        self.assertTrue(first["settledAt"] < guards[0]["time"] < guards[-1]["time"] < second["time"])
        self.assertEqual([(e["returnIndex"], e["turnsPassed"]) for e in report["events"]
                          if e["state"] == "ambush"], [(0, 0), (0, 2), (1, 0), (1, 2)])
        self.assertEqual((report["resumes"], len(report["reinforcements"]), report["extraDamage"]),
                         (6, 18, 18))
        self.assertTrue(report["releasedAtEnd"])
        self.assertFalse(report["gameInputSent"] or report["executionEligible"])

    def test_live_members_raise_pressure_and_stop_an_unaffordable_fourth_pair(self):
        for mode, hp, damage, groups in (("failed", 36, 10, 10), ("three", 35, 15, 15), ("four", 35, 3, 3)):
            with self.subTest(mode=mode):
                plan, opts = trial.loads_trial(raw(plan=self.plan, lastGuide=17, mode=mode, extraDamage=True))
                report = plan_rehearsal.rehearse_bytes(
                    route_plan.dumps_plan(plan).encode(), **opts, surface_profile=self.surface.profile,
                    height_at=self.surface.height_at, validate_sweep=self.surface.validate_sweep,
                    bridge_bounds=self.surface.bridge_bounds)
                self.assertEqual((report["minimumHealth"], report["extraDamage"]), (hp, damage))
                self.assertEqual(len(report["reinforcements"]), groups)
                self.assertTrue(report["releasedAtEnd"])
                self.assertTrue(all(s["health"] == 100 for s in report["samples"] if s["movement"]))
                if mode == "four":
                    self.assertEqual(report["reason"], "last-stand-health")
                    self.assertEqual(report["detourAmbushes"], 1)
                    self.assertFalse(report["resumes"] or report["settledStops"])
                else:
                    self.assertEqual(report["status"], "arrived")
                    self.assertEqual(report["settledStops"], [17, 18])
                    self.assertEqual(report["resumes"], 5)


if __name__ == "__main__":
    unittest.main()
