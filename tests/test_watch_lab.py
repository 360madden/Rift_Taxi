"""Exercise the private lab workflow using fictional data only.

Offline CI checks selection fairness, deterministic replay, failure
reporting and input refusals without any copy of the Watch course. For
long runs on pinned geometry use watch_lab from an installed local wheel.
"""
import copy
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_watch_sim import fixture
from rift_taxi import app, watch_lab as lab, watch_observations as observations
from rift_taxi.watch_cases import PROFILES, RANGES, TRIPS, cases, passed
from rift_taxi.watch_drive import Course, Scenario, run
from rift_taxi.watch_driver import Policy, REFERENCE, TUNED
from rift_taxi.watch_dynamics import Response, Timing
from rift_taxi.watch_lab_gui import manual
from rift_taxi.watch_reports import replay
from rift_taxi.watch_verify import canonical, check, identifier, verify


class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.course = Course(fixture())
        cls.report = run(cls.course)
        cls.row = run(cls.course, detail=False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_stored_episode_reproduces_and_both_arms_are_saved(self):
        folder = self.folder/"run"
        trip, control = replay(self.course, Scenario(), TUNED, folder)
        self.assertEqual(trip, self.report)
        with patch.object(Course, "open", return_value=self.course):
            for name, data in (("journey", trip), ("control", control)):
                audit = verify(self.folder/"test.json", folder/(name+".json"))
                self.assertTrue(audit["reproduced"])
                self.assertEqual(audit["reportId"], identifier(data))
        page = (folder/"replay.html").read_text(encoding="utf-8")
        self.assertNotIn("__DYNAMICS_DATA__", page)
        self.assertIn("Ignore traffic", page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("https://", page)
        with self.assertRaises(FileExistsError):
            replay(self.course, Scenario(), TUNED, folder)

    def test_independent_audit_rejects_tampering(self):
        def set_frame(key, value):
            return lambda r: r["samples"][30].__setitem__(key, value)

        mutations = (
            set_frame("observedTick", 31), set_frame("request", "WAD"),
            set_frame("observed", [0, 0, 0]), set_frame("seen", ["future cargo"]),
            set_frame("body", "substituted"), set_frame("speed", 300),
            set_frame("tick", 29), set_frame("hit", "hidden"),
            lambda r: r.update(gameInputSent=True), lambda r: r.update(stopped=False),
            lambda r: r["witnesses"].pop(), lambda r: r["samples"][-1].update(keys="W"),
            lambda r: r["metrics"].update(forwardDuty=-1),
            lambda r: r["edges"][1].update(due=0),
            lambda r: r["events"][-1].update(captured=0),
        )
        for change in mutations:
            with self.subTest(mutation=change), self.assertRaises(ValueError):
                altered = copy.deepcopy(self.report)
                change(altered)
                check(self.course, altered)

    def test_deterministic_rerun_catches_unscored_edits_and_duplicate_json(self):
        path = self.folder/"report.json"
        bad = dict(self.report, telemetry={})
        path.write_bytes(canonical(bad))
        with patch.object(Course, "open", return_value=self.course):
            with self.assertRaisesRegex(ValueError, "not reproducible"):
                verify(self.folder, path)
            path.write_text('{"schema":"a","schema":"b"}')
            with self.assertRaisesRegex(ValueError, "duplicate"):
                verify(self.folder, path)
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "malformed"):
                verify(self.folder, path)

    def test_cases_are_disjoint_recoverable_and_have_fixed_timing(self):
        seen = set()
        for split in RANGES:
            batch = list(cases(split, 3))
            self.assertEqual(batch, list(cases(split, 3)))
            self.assertTrue(seen.isdisjoint(c.seed for c in batch))
            seen.update(c.seed for c in batch)
            for c in batch:
                self.assertEqual(lab.challenge(c.seed), c)
        with self.assertRaises(ValueError):
            lab.challenge(100009)
        with self.assertRaises(ValueError):
            list(cases("train", 129))

    def test_matrix_reproduction_never_merges_manual_parameters(self):
        common = ["drive", "unused", "--out", "unused", "--case", "400007"]
        args = lab.parser().parse_args(common)
        self.assertEqual(lab._scenario(args), lab.challenge(400007))
        with self.assertRaises(ValueError):
            lab._scenario(lab.parser().parse_args(common+["--read-ms", "20"]))
        args = lab.parser().parse_args(common[:4]+["--profile", "bridge", "--accel-ms", "150",
                                                   "--turn", "202.5", "--noise", ".01"])
        response, timing = PROFILES["bridge"]
        self.assertEqual(lab._scenario(args),
                         Scenario(response=replace(response, accel_ms=150, turn=202.5),
                                  timing=replace(timing, noise=.01)))

    def test_new_series_are_disjoint_and_old_seed_ids_remain_stable(self):
        primary = list(cases("holdout", 2))
        fresh = list(cases("holdout", 2, series=1))
        self.assertEqual(primary[0].seed, 300000)
        self.assertEqual(fresh[0].seed, 1300000)
        self.assertNotEqual(primary[1].response, fresh[1].response)
        self.assertTrue({s.seed for s in primary}.isdisjoint(s.seed for s in fresh))
        for case in fresh + list(cases("faults", 2, series=lab.MAX_SERIES)):
            self.assertEqual(lab.challenge(case.seed), case)
        with self.assertRaises(ValueError):
            list(cases("train", 1, series=lab.MAX_SERIES+1))

    def test_coast_diagnostic_is_separate_reproducible_and_bounded(self):
        rows = list(lab.coast_cases(20))
        self.assertEqual(rows, list(lab.coast_cases(24))[:20])
        self.assertEqual(rows[13].seed, 700013)
        self.assertEqual(lab.challenge(700013), rows[13])
        self.assertNotEqual(lab.challenge(1700013), rows[13])
        self.assertTrue(all(c.response.accel_ms < c.response.brake_ms for c in rows))
        with self.assertRaises(ValueError):
            list(lab.coast_cases(1025))

    def test_recovery_must_match_the_detected_object_and_event_order(self):
        events = copy.deepcopy(self.row["events"])
        events[1], events[2] = events[2], events[1]
        self.assertFalse(passed(dict(self.row, events=events)))
        events[1], events[2] = events[2], events[1]
        events[2]["name"] = "C"
        self.assertFalse(passed(dict(self.row, events=events)))

    def test_released_policy_is_a_reproducible_search_candidate(self):
        initial = Path(__file__).resolve().parents[1]/"samples"/"watch_search_start.policy.json"
        choices = lab.proposals(lab.read_policy(initial), 64)
        self.assertEqual(len(choices), 66)
        original = replace(TUNED, trim_guard=False, check_bypass=False)
        self.assertIn(original, choices)
        self.assertEqual(identifier(original.parameters()),
                         "af6c8d5e86edcf084fb8076bc22b4202bdd5abde1903b00145ea92f5b0d5056a")
        self.assertTrue(all(p.trim_guard and p.check_bypass for p in lab.proposals(TUNED, 8)))
        self.assertNotIn("trim_guard", original.parameters())

    def test_policy_input_is_complete_and_bounded(self):
        path = self.folder/"policy.json"
        path.write_bytes(canonical(asdict(REFERENCE)))
        self.assertEqual(lab.read_policy(path), REFERENCE)
        for bad in ({}, dict(asdict(TUNED), speed=8.), dict(asdict(TUNED), adaptive=1),
                    dict(asdict(TUNED), lag=100), dict(asdict(TUNED), lag=True),
                    dict(asdict(TUNED), trim_guard=1), dict(asdict(TUNED), check_bypass=1)):
            path.write_bytes(canonical(bad))
            with self.assertRaises(ValueError):
                lab.read_policy(path)
        for invalid in (0, True, 9):
            with self.assertRaises(ValueError):
                lab.Runner(path, invalid)

    def test_rank_never_buys_a_failed_trip_or_contact_with_a_shorter_time(self):
        s = lab.summarize([self.row])
        slower = dict(s, meanSeconds=s["meanSeconds"]+1000)
        self.assertLess(lab.rank(slower), lab.rank(dict(s, contacts=1)))
        self.assertLess(lab.rank(slower), lab.rank(dict(s, passed=0)))
        self.assertLess(lab.rank(s), lab.rank(dict(s, p05BypassClearance=.001)))
        missing = dict(self.row, events=[])
        self.assertFalse(passed(missing))
        self.assertEqual(lab.summarize([missing])["failures"], {"missing-recovery": 1})
        self.assertFalse(passed(dict(self.row, settled=False)))

    def test_matched_comparison_reports_losses_and_rejects_different_inputs(self):
        lost = dict(self.row, status="blocked", reason="time-limit")
        paired = lab.paired([self.row], [lost])
        self.assertEqual(paired["lostSeeds"], [1179])
        self.assertEqual(paired["matchedArrivals"], 0)
        self.assertIsNone(paired["commonBefore"])
        self.assertEqual(lab.paired([lost], [self.row])["gainedSeeds"], [1179])
        for bad in (dict(lost, courseSHA256="changed"), dict(lost, scenario={}),
                    dict(lost, recovery=False)):
            with self.assertRaises(ValueError):
                lab.paired([lost], [bad])

    def test_search_evaluates_each_training_seed_once_per_policy(self):
        # A fixture measurement replaces only the expensive drives. Every
        # actual candidate, seed, stage and survivor decision is exercised.
        seen = set()

        def measure(policies, batch):
            for p in policies:
                for c in batch:
                    self.assertTrue(100000 <= c.seed < 200000)
                    self.assertNotIn((p, c.seed), seen)
                    seen.add((p, c.seed))
            return [[self.row for c in batch] for p in policies]

        winner, stages, results = lab.optimize(SimpleNamespace(measure=measure), TUNED, 8, 8)
        self.assertEqual(winner, TUNED)  # exact tie keeps the incumbent
        self.assertEqual(len(stages), 3)
        self.assertEqual(len(results[TUNED]), len(TRIPS)*8)
        self.assertEqual(len(seen), sum(map(len, results.values())))
        self.assertEqual(lab.proposals(TUNED, 8), list(results))
        self.assertLess(len(stages[-1]), len(stages[0]))
        with self.assertRaises(ValueError):
            lab.proposals(TUNED, 97)

    def test_traffic_controls_pair_the_same_driver_and_count_actual_contacts(self):
        with patch.object(Course, "open", return_value=self.course), lab.Runner(None, 1) as runner:
            cases = [Scenario("clear", 1178), Scenario()]
            on, = runner.measure([TUNED], cases)
            off, = runner.measure([TUNED], cases, recovery=False)
        effect = lab.traffic_effect(on, off)
        self.assertEqual(effect["count"], 2)
        self.assertEqual(effect["avoidedContactSeeds"], [1179])
        self.assertEqual(effect["introducedContactSeeds"], [])
        self.assertEqual(effect["gainedArrivalSeeds"], [1179])
        self.assertEqual(effect["lostArrivalSeeds"], [])
        self.assertEqual(effect["scenes"]["clear"]["arrivedWithout"], 1)
        self.assertEqual(effect["scenes"]["combined"]["contactsWith"], 0)
        self.assertEqual(effect["scenes"]["combined"]["contactsWithout"], 1)
        for bad in ([], off[:1], off[::-1], on, [off[0], dict(off[1], policy={})],
                    [off[0], dict(off[1], courseSHA256="different")]):
            with self.assertRaises(ValueError):
                lab.traffic_effect(on, bad)

    def test_traffic_control_can_arrive_without_performing_any_recovery(self):
        # Passing through after a cart leaves naturally is a clean arrival.
        # The stricter maneuver check belongs only to the enabled policy.
        control = dict(self.row, recovery=False, events=[])
        self.assertFalse(passed(control))
        active = dict(self.row, contacts=[{"name": "B", "tick": 220}],
                      status="blocked", reason="no-progress")
        effect = lab.traffic_effect([active], [control])
        self.assertEqual(effect["introducedContactSeeds"], [1179])
        self.assertEqual(effect["lostArrivalSeeds"], [1179])
        self.assertEqual(effect["arrivedWithout"], 1)

    def test_screen_rejects_a_fast_but_regressive_finalist(self):
        # A tie in the number of failures can hide *which* seeds were lost.
        # One gained trip may never cancel out a newly lost incumbent trip.
        a = self.row
        b = dict(a, scenario=dict(a["scenario"], seed=1178))
        miss = lambda r: dict(r, status="blocked", reason="time-limit")
        fast = dict(b, metrics=dict(b["metrics"], seconds=2))
        training = {TUNED: [a], Policy(): [a]}

        def measure(policies, batch):
            self.assertTrue(all(200000 <= c.seed < 300000 for c in batch))
            return [[a, miss(b)], [miss(a), fast]]

        chosen, scores, _ = lab.screen(SimpleNamespace(measure=measure), TUNED,
                                       [Policy()], training, 1)
        self.assertEqual(chosen, TUNED)
        self.assertFalse(scores[-1]["eligible"])
        self.assertEqual(scores[-1]["lostSeeds"], [1179])
        self.assertEqual(scores[-1]["gainedSeeds"], [1178])

    def test_benchmark_locks_policy_before_holdout_and_keeps_failed_seeds(self):
        # Reuse the fictional trip for this reporting test. Full integration
        # is checked separately on private geometry. Failures must survive
        # even when the generated summary has no successful arrival.
        out = self.folder/"batch"

        def measure(policies, batch, *, recovery=True):
            self.assertEqual(lab.read_policy(out/"policy.json"), TUNED)
            if not recovery:
                self.assertEqual(list(policies), [TUNED])
                self.assertEqual(list(batch), list(cases("holdout", 1)))
            return [[dict(self.row, scenario=asdict(c), recovery=recovery, policy=p.parameters(),
                          status="blocked", reason="time-limit")
                     for c in batch] for p in policies]

        with patch.object(Course, "open", return_value=self.course), \
                patch.object(lab.Runner, "measure", side_effect=measure), \
                patch.object(lab, "_examples", return_value={}):
            result = lab.experiment(self.folder, out, workers=1, repeats=1, faults=1, stress=1,
                                    against=Policy(), coast=3)
        self.assertFalse(result["passed"])
        self.assertEqual(result["comparisons"]["holdout"]["selected"]["failures"],
                         {"time-limit": len(TRIPS)})
        self.assertIn("300003", (out/"holdout.csv").read_text())
        self.assertEqual(result["traffic"]["count"], len(TRIPS))
        self.assertEqual(result["traffic"]["arrivedWithout"], 0)
        self.assertIn("300003,combined", (out/"traffic.csv").read_text())
        self.assertTrue(all(r["recovery"] is False for r in
                            json.loads((out/"without-recovery.json").read_bytes())))
        self.assertIn("traffic.csv", (out/"index.html").read_text(encoding="utf-8"))
        self.assertEqual(lab.read_policy(out/"incumbent.json"), Policy())
        self.assertIn("700002", (out/"coast.csv").read_text())
        self.assertEqual(result["comparisons"]["coast"]["selected"]["count"], 3)
        self.assertIn("Review failed checks", (out/"index.html").read_text(encoding="utf-8"))
        self.assertFalse(result["automaticDeployment"])

    def test_bad_course_and_invalid_options_produce_no_output(self):
        path = self.folder/"bad.json"
        path.write_text("{}")
        for cmd in ("drive", "benchmark", "optimize"):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                lab.main([cmd, str(path), "--out", str(self.folder/"result")])
            self.assertEqual(caught.exception.code, 2)
            self.assertFalse((self.folder/"result").exists())

    def test_cli_drive_status_distinguishes_arrival_and_intentional_stop(self):
        with patch.object(Course, "open", return_value=self.course):
            for code, scene in enumerate(("combined", "blackout")):
                out = self.folder/scene
                with redirect_stdout(io.StringIO()) as stream:
                    result = lab.main(["drive", "fiction", "--out", str(out), "--scene", scene])
                self.assertEqual(result, code)
                self.assertEqual(json.loads(stream.getvalue())["reason"],
                                 "stale-reading" if code else None)
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(lab.main(["verify", "fiction", str(out/"journey.json")]), 0)

    def test_desktop_uses_same_model_and_dispatch_without_tk(self):
        defaults = {**asdict(Response()), **asdict(Timing()), "scene": "combined",
                    "seed": "1179", "offset": "0"}
        self.assertEqual(manual({k: str(v) for k, v in defaults.items()}), Scenario())
        fake = SimpleNamespace(mainloop=lambda: None)
        tk = SimpleNamespace(Tk=lambda: fake, TclError=Exception)
        with patch.dict(sys.modules, {"tkinter": tk}), patch("rift_taxi.watch_lab_gui.panel") as panel:
            self.assertEqual(app.main(["lab", "fixture.json"]), 0)
            panel.assert_called_once_with(fake, Path("fixture.json"))

    def test_observation_comparison_uses_raw_hold_and_clips_cruise_edges(self):
        start = datetime(2000, 1, 1, tzinfo=timezone.utc)
        when = lambda i: (start+timedelta(milliseconds=i)).isoformat()
        row = dict(keySendEvents=[dict(key="w", phase=phase, callStartedAtUtc=when(t))
                                  for phase, t in (("key-down", 0), ("key-up", 1000))],
                   path=[dict(x=x, z=0, observedAtUtc=when(t)) for t, x in
                         ((-10, 0), (80, .42), (200, 1.14), (800, 4.74), (1050, 6.))])
        segment = observations._segment(row)
        self.assertAlmostEqual(segment[1], 6.)
        response = Response(6., 180., 20, 20, 20)
        residuals = observations._residuals([segment], response, Timing(key_ms=0))
        self.assertAlmostEqual(residuals["meanAbsXZ"], 0.)
        row["keySendEvents"].append(dict(key="a", callStartedAtUtc=when(300)))
        self.assertIsNone(observations._segment(row))
        (self.folder/next(iter(observations.LOGS))).write_text("{}")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            observations.observe(self.folder)


if __name__ == "__main__":
    unittest.main()
