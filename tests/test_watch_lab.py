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
from rift_taxi.watch_driver import Policy, PREVIOUS, REFERENCE, TUNED
from rift_taxi.watch_dynamics import Response, Timing
from rift_taxi import watch_lab_gui as gui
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

    def test_optional_convoy_uses_separate_seeds_and_an_independent_traffic_control(self):
        ordinary = list(cases("holdout", 1))
        self.assertEqual(len(ordinary), 8)
        self.assertEqual(ordinary[-1].seed, 300007)
        extras = list(cases("convoy", 2, 3))
        self.assertEqual([c.scene for c in extras], ["convoy", "convoy"])
        self.assertEqual([lab.challenge(c.seed) for c in extras], extras)
        drive = run(self.course, extras[0], detail=False)
        self.assertTrue(passed(drive))
        out = self.folder/"convoy"
        original = lab.Runner.measure

        def measure(runner, policies, batch, *, recovery=True):
            results = original(runner, policies, batch, recovery=recovery)
            if recovery and batch[0].scene == "convoy":
                for rows in results:
                    for r in rows:
                        r["events"] = [e for e in r["events"] if e["kind"] != "cleared"]
            return results

        with patch.object(Course, "open", return_value=self.course), \
                patch.object(lab.Runner, "measure", new=measure), \
                patch.object(lab, "_examples", return_value={}):
            result = lab.experiment(self.folder, out, workers=1, repeats=1, faults=1, stress=1,
                                    series=3, convoy=2)
        self.assertFalse(result["passed"])
        self.assertEqual(result["comparisons"]["convoy"]["selected"]["failures"],
                         {"missing-recovery": 2})
        self.assertEqual(result["traffic"]["count"], 8)
        self.assertEqual(result["convoyTraffic"]["count"], 2)
        self.assertTrue((out/"convoy-traffic.csv").is_file())
        self.assertIn("convoy-traffic.csv", (out/"index.html").read_text(encoding="utf8"))

    def test_coast_diagnostic_is_separate_reproducible_and_bounded(self):
        rows = list(lab.coast_cases(20))
        self.assertEqual(rows, list(lab.coast_cases(24))[:20])
        self.assertEqual(rows[13].seed, 700013)
        self.assertEqual(lab.challenge(700013), rows[13])
        self.assertNotEqual(lab.challenge(1700013), rows[13])
        self.assertTrue(all(c.response.accel_ms < c.response.brake_ms for c in rows))
        with self.assertRaises(ValueError):
            list(lab.coast_cases(1025))

    def test_braking_screen_and_coast_diagnostic_have_independent_replayable_draws(self):
        for series in (0, lab.MAX_SERIES):
            screen = list(lab.coast_cases(6, series, development=True))
            final = list(lab.coast_cases(6, series))
            self.assertEqual([lab.challenge(c.seed) for c in screen], screen)
            self.assertTrue({c.seed for c in screen}.isdisjoint(c.seed for c in final))
            self.assertNotEqual([c.timing for c in screen], [c.timing for c in final])
            self.assertTrue(all(c.response.accel_ms < c.response.brake_ms for c in screen))

    def test_recovery_must_match_the_detected_object_and_event_order(self):
        events = copy.deepcopy(self.row["events"])
        events[1], events[2] = events[2], events[1]
        self.assertFalse(passed(dict(self.row, events=events)))
        events[1], events[2] = events[2], events[1]
        events[2]["name"] = "C"
        self.assertFalse(passed(dict(self.row, events=events)))

    def test_first_stop_count_excludes_misses_and_corrections(self):
        def row(n):
            return dict(self.row, metrics=dict(self.row["metrics"], corrections=n))
        result = lab.summarize([row(0), row(1), dict(row(0), status="blocked", reason="time-limit")])
        self.assertEqual(result["cleanArrivals"], 2)
        self.assertEqual(result["firstStopArrivals"], 1)
        self.assertEqual(result["meanCorrections"], .5)

    def test_released_policy_is_a_reproducible_search_candidate(self):
        initial = Path(__file__).resolve().parents[1]/"samples"/"watch_search_start.policy.json"
        choices = lab.proposals(lab.read_policy(initial), 64)
        self.assertEqual(len(choices), 66)
        original = replace(PREVIOUS, trim_guard=False, check_bypass=False)
        self.assertIn(original, choices)
        self.assertEqual(identifier(original.parameters()),
                         "af6c8d5e86edcf084fb8076bc22b4202bdd5abde1903b00145ea92f5b0d5056a")
        self.assertTrue(all(p.trim_guard and p.check_bypass for p in lab.proposals(TUNED, 8)))
        self.assertNotIn("trim_guard", original.parameters())

    def test_previous_release_reproduces_and_new_search_keeps_learned_feedback(self):
        self.assertTrue(TUNED.learn_braking and TUNED.learn_pulses)
        self.assertTrue(all(p.learn_braking and p.learn_pulses and p.retry_feedback
                            and p.retry_limit == 2 and p.aim_inside
                            for p in lab.proposals(TUNED, 8)))
        v4 = replace(TUNED, aim_inside=False)
        v3 = replace(v4, retry_limit=14)
        v2 = replace(v3, retry_feedback=False)
        self.assertEqual(identifier(v4.parameters()),
                         "d2467b5101413c4d51a9a45cd396d60b10b5cce7502f721d82b205f169630f37")
        self.assertEqual(identifier(v3.parameters()),
                         "55fcdde511a8ecab8ef06f1bc8eb163aa4638ac2a1fd43f97ff9132f9e36f4d7")
        self.assertEqual(identifier(v2.parameters()),
                         "5648c8cc8be8bb925a4e40f986197f978193381a6f215706dfc15b856830292c")
        initial = Path(__file__).resolve().parents[1]/"samples"/"watch_dynamics_v1.policy.json"
        self.assertEqual(lab.read_policy(initial.with_name("watch_dynamics_v2.policy.json")), v2)
        self.assertEqual(lab.read_policy(initial.with_name("watch_dynamics_v3.policy.json")), v3)
        self.assertEqual(lab.read_policy(initial.with_name("watch_dynamics_v4.policy.json")), v4)
        previous = lab.read_policy(initial)
        self.assertEqual(previous, PREVIOUS)
        self.assertEqual(identifier(previous.parameters()),
                         "6cba1992e2ec7e618c2185d75b0c10180a37a977ca563d3a4ca3f131dbe7a11c")
        self.assertTrue(all(not p.learn_braking and not p.learn_pulses
                            for p in lab.proposals(previous, 8)))

    def test_policy_input_is_complete_and_bounded(self):
        path = self.folder/"policy.json"
        path.write_bytes(canonical(asdict(REFERENCE)))
        self.assertEqual(lab.read_policy(path), REFERENCE)
        for bad in ({}, dict(asdict(TUNED), speed=8.), dict(asdict(TUNED), adaptive=1),
                    dict(asdict(TUNED), lag=100), dict(asdict(TUNED), lag=True),
                    dict(asdict(TUNED), trim_guard=1), dict(asdict(TUNED), check_bypass=1),
                    dict(asdict(TUNED), learn_braking="no"), dict(asdict(TUNED), learn_pulses=1),
                    dict(asdict(TUNED), retry_feedback=1), dict(asdict(TUNED), retry_limit=True),
                    dict(asdict(TUNED), retry_limit=0), dict(asdict(TUNED), retry_limit=15),
                    dict(asdict(TUNED), aim_inside="yes"),
                    dict(asdict(TUNED), aim_inside=True, retry_feedback=False),
                    dict(asdict(TUNED), retry_feedback=True, learn_pulses=False)):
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
        training = {PREVIOUS: [a], Policy(): [a]}

        def measure(policies, batch):
            self.assertTrue(all(200000 <= c.seed < 300000 for c in batch))
            return [[a, miss(b)], [miss(a), fast]]

        chosen, scores, _ = lab.screen(SimpleNamespace(measure=measure), PREVIOUS,
                                       [Policy()], training, 1)
        self.assertEqual(chosen, PREVIOUS)
        self.assertFalse(scores[-1]["eligible"])
        self.assertEqual(scores[-1]["lostSeeds"], [1179])
        self.assertEqual(scores[-1]["gainedSeeds"], [1178])

    def test_new_search_vetoes_a_lost_coasting_trip_before_holdout(self):
        candidate = replace(TUNED, lag=2)
        regular = list(cases("development", 2, series=1))
        guard = list(lab.coast_cases(8, 1, development=True))
        def measure(policies, batch):
            self.assertEqual(policies, [TUNED, candidate])
            self.assertEqual(batch, regular+guard)
            # Keep the fictional combined journey and its required events.
            slow = [dict(self.row, scenario=dict(self.row["scenario"], seed=c.seed)) for c in batch]
            fast = [dict(r, metrics=dict(r["metrics"], seconds=1)) for r in slow]
            fast[-1] = dict(fast[-1], status="blocked", reason="arrival-miss")
            return [slow, fast]

        training = {TUNED: [self.row], candidate: [self.row]}
        chosen, scores, trials = lab.screen(SimpleNamespace(measure=measure), TUNED,
                                            [candidate], training, 2, series=1)
        self.assertEqual(chosen, TUNED)
        self.assertEqual(len(trials[TUNED]), len(regular)+len(guard))
        self.assertEqual(scores[-1]["lostSeeds"], [guard[-1].seed])
        self.assertFalse(scores[-1]["eligible"])
        self.assertEqual(scores[-1]["coastDevelopment"]["failures"], {"arrival-miss": 1})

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
        self.assertNotIn("cadenceId", (out/"holdout.csv").read_text())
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
        self.assertIn("First stop", (out/"index.html").read_text(encoding="utf-8"))
        self.assertFalse(result["automaticDeployment"])

    def test_bad_course_and_invalid_options_produce_no_output(self):
        path = self.folder/"bad.json"
        path.write_text("{}")
        for cmd in ("drive", "benchmark", "optimize"):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                lab.main([cmd, str(path), "--out", str(self.folder/"result")])
            self.assertEqual(caught.exception.code, 2)
            self.assertFalse((self.folder/"result").exists())

    def test_saved_batch_rechecks_the_complete_experiment_without_changing_its_files(self):
        out = self.folder/"study"
        with patch.object(Course, "open", return_value=self.course):
            result = lab.experiment(self.folder, out, workers=1, repeats=1, stress=1, faults=1,
                                    convoy=1, coast=1, against=PREVIOUS, cadence=(78000, 33000))
            stamp = (out/"summary.json").stat().st_mtime_ns
            with redirect_stdout(io.StringIO()) as answer, redirect_stderr(io.StringIO()):
                code = lab.main(["verify-batch", str(self.folder), str(out), "--workers", "1"])
        self.assertEqual(code, 0)
        audit = json.loads(answer.getvalue())
        self.assertTrue(audit["reproduced"])
        self.assertEqual(audit["passed"], result["passed"])
        self.assertEqual(audit["policyId"], result["policyId"])
        self.assertEqual(audit["checkedFiles"],
                         sum(1 for p in out.rglob("*") if p.suffix in (".csv", ".json")))
        self.assertEqual((out/"summary.json").stat().st_mtime_ns, stamp)
        self.assertFalse(audit["gameInputSent"])

    def test_batch_verification_detects_changed_rows_and_missing_replays(self):
        prior = self.folder/"prior"
        new = self.folder/"new"
        for root in (prior, new):
            (root/"example-1").mkdir(parents=True)
            (root/"example-1"/"audit.json").write_text("[]")
            (root/"holdout.csv").write_text("seed,passed\n3,False\n")
        (prior/"index.html").write_text("presentation may change")
        self.assertEqual(lab.compare_files(prior, new), 2)
        (prior/"holdout.csv").write_text("seed,passed\n3,True\n")
        with self.assertRaisesRegex(ValueError, "holdout.csv"):
            lab.compare_files(prior, new)
        (prior/"example-1"/"audit.json").unlink()
        with self.assertRaisesRegex(ValueError, "audit.json"):
            lab.compare_files(prior, new)

    def test_replay_one_seed_loads_its_saved_clock_and_steering_before_publishing(self):
        # Use the smallest actual two-cart split and skip unrelated batches.
        folder, out = self.folder/"archive", self.folder/"opened"
        folder.mkdir()
        clock = (79000, 31000)
        case = lab.challenge(3800000).with_cadence(clock)
        selected, prior = PREVIOUS, TUNED
        summary = dict(schema="taxi.watch-lab/1", classification="OFFLINE_SIMULATION_ONLY",
                       courseSHA256=self.course.digest, selected=selected.parameters(),
                       base=prior.parameters(), policyId=identifier(selected.parameters()),
                       cadence=dict(gaps=len(clock), sha256=identifier(clock)),
                       settings=dict(series=3, candidates=None, training=None, validation=None,
                                     repeats=1, stress=1, faults=1, coast=0, convoy=1))
        for name, value in (("summary", summary), ("incumbent", prior.parameters()),
                            ("policy", selected.parameters())):
            (folder/(name+".json")).write_bytes(canonical(value))
        observations.save_cadence(folder/"cadence.json", clock)
        decisions = [[run(self.course, case, p, detail=False)] for p in (prior, selected)]
        lab.record_batch(folder, "convoy", [prior, selected], decisions)
        with patch.object(Course, "open", return_value=self.course), \
                patch.object(lab, "experiment", side_effect=AssertionError("full rerun")):
            with redirect_stdout(io.StringIO()) as text:
                self.assertEqual(lab.main(["replay-case", "unused", str(folder), "3800000",
                                           "--out", str(out)]), 0)
            result = json.loads(text.getvalue())
            self.assertTrue(result["reproduced"])
            self.assertEqual(result["passed"], passed(decisions[1][0]))
            for name, p in (("journey", selected), ("comparison", prior)):
                self.assertEqual((out/(name+".json")).read_bytes(),
                                 canonical(run(self.course, case, p)))
            self.assertFalse(json.loads((out/"control.json").read_bytes())["recovery"])
            untouched = self.folder/"refused"
            for bad in (2800000, 3800010, 3100000, 3700000):
                with self.assertRaises(ValueError):
                    lab.replay_case(None, folder, bad, untouched)
            arm = json.loads((folder/"convoy.json").read_bytes())
            arm[0]["runs"][0]["metrics"]["seconds"] += .02
            (folder/"convoy.json").write_bytes(canonical(arm))
            with self.assertRaisesRegex(ValueError, "differ"):
                lab.replay_case(None, folder, case.seed, untouched)
            self.assertFalse(untouched.exists())

    def test_batch_verification_refuses_changed_course_and_invalid_archive_before_rerunning(self):
        with patch.object(Course, "open", return_value=self.course), patch.object(lab, "experiment") as launch:
            for row in ([], {}, {"schema":"taxi.watch-lab/1", "courseSHA256":"other"}):
                (self.folder/"summary.json").write_bytes(canonical(row))
                with self.assertRaises(ValueError):
                    lab.reproduce(self.folder, self.folder)
            launch.assert_not_called()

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

    def test_cli_case_and_against_produce_a_third_run_without_overriding_timing(self):
        base = self.folder/"prior.json"
        base.write_bytes(canonical(REFERENCE.parameters()))
        output = self.folder/"trip"
        with patch.object(Course, "open", return_value=self.course), redirect_stdout(io.StringIO()):
            lab.main(["drive", "fiction", "--case", "300003", "--against", str(base),
                      "--out", str(output)])
        prior = json.loads((output/"comparison.json").read_bytes())
        active = json.loads((output/"journey.json").read_bytes())
        self.assertEqual(prior["policy"], REFERENCE.parameters())
        self.assertEqual(active["policy"], TUNED.parameters())
        self.assertEqual(prior["scenario"], active["scenario"])
        self.assertEqual(prior["scenario"], asdict(lab.challenge(300003)))

    def test_batch_highlights_a_lost_trip_even_if_a_prior_miss_had_the_same_reason(self):
        first = dict(self.row, status="blocked", reason="time-limit")
        second = dict(first, scenario=dict(first["scenario"], seed=1180))
        prior = dict(second, status="model-arrived", reason=None, policy=REFERENCE.parameters())
        pairs = lab.changed_examples([first, second], [first, prior])
        self.assertEqual(pairs, {"Lost trip": (second, prior)})
        self.assertEqual(lab.changed_examples([prior], [second]), {"Recovered trip": (prior, second)})
        with self.assertRaises(ValueError):
            lab.changed_examples([first], [prior])

    def test_desktop_uses_same_model_and_dispatch_without_tk(self):
        defaults = {**asdict(Response()), **asdict(Timing()), "scene": "combined",
                    "seed": "1179", "offset": "0"}
        self.assertEqual(gui.manual({k: str(v) for k, v in defaults.items()}), Scenario())
        fake = SimpleNamespace(mainloop=lambda: None)
        tk = SimpleNamespace(Tk=lambda: fake, TclError=Exception)
        with patch.dict(sys.modules, {"tkinter": tk}), patch("rift_taxi.watch_lab_gui.panel") as panel:
            self.assertEqual(app.main(["lab", "fixture.json"]), 0)
            panel.assert_called_once_with(fake, Path("fixture.json"))

    def test_desktop_uses_fixed_reproducible_presets_and_an_explicit_comparison(self):
        quick = gui.settings("benchmark", TUNED, True, "Quick", "9")
        self.assertEqual(quick["series"], 9)
        self.assertEqual(quick["against"], PREVIOUS)
        self.assertEqual(quick["repeats"], 8)
        self.assertIsNone(quick["count"])
        self.assertEqual(gui.settings("trip", PREVIOUS, True, "unused", "bad"), {"against": TUNED})
        self.assertEqual(gui.settings("trip", TUNED, False, "Quick", "0"), {"against": None})
        full = gui.settings("optimize", PREVIOUS, True, "Full", "4000")
        self.assertEqual(full["repeats"], 128)
        self.assertEqual(full["coast"], 500)
        self.assertGreater(full["count"], 8)
        self.assertIsNone(full["against"])
        for invalid in ("-1", "1.0", "4001", "bad"):
            with self.assertRaises(ValueError):
                gui.settings("benchmark", PREVIOUS, False, "Quick", invalid)

    def test_desktop_distinguishes_exact_reproduction_from_passing_checks(self):
        result = {"passed": False, "checkedFiles": 18, "reproduced": True}
        self.assertIn("18 files", gui.audit_status(result))
        self.assertIn("failed", gui.audit_status(result))
        self.assertIn("passed", gui.audit_status(dict(result, passed=True)))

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
