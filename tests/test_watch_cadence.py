"""Private clock replay tests use only invented capture intervals."""
from contextlib import redirect_stdout
import csv
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import unittest

from test_watch_sim import fixture
from rift_taxi import watch_lab as lab
from rift_taxi import watch_lab_gui as gui
from rift_taxi import watch_observations as observations
from rift_taxi.watch_drive import Course, Scenario, run
from rift_taxi.watch_driver import PREVIOUS, TUNED
from rift_taxi.watch_dynamics import Link, Motion, Timing
from rift_taxi.watch_reports import replay
from rift_taxi.watch_verify import canonical, verify

GAPS = (79000, 93000, 31000, 30000)
ORIGIN = Motion((0., 0., 0.), 0.)


def captures(timing, seed, ticks=1200, blackout=False):
    link = Link(timing, seed)
    for tick in range(ticks):
        link.capture(tick, ORIGIN, blackout=blackout)
        link.receive(tick)
    return link.packets


class CadenceTests(unittest.TestCase):
    def test_unedited_matrix_fields_keep_the_cli_episode_digest_with_either_clock(self):
        for seed in (300001, 400002, 700009, 800010):
            original = lab.challenge(seed)
            fields = {**asdict(original.response), **asdict(original.timing),
                      "scene": original.scene, "seed": seed, "offset": original.offset}
            values = {k: str(v) for k, v in fields.items()}
            for clock in (None, GAPS):
                expected = original.with_cadence(clock) if clock else original
                actual = gui.manual(values, cadence=clock, loaded=original)
                self.assertEqual(canonical(asdict(actual)), canonical(asdict(expected)))
                edited = gui.manual(dict(values, offset="17.5"), cadence=clock, loaded=original)
                self.assertEqual(edited.offset, 17.5)
                self.assertEqual(edited.timing, expected.timing)

    def test_desktop_replaces_disabled_sampling_fields_and_retains_delivery_latency(self):
        values = {**asdict(Scenario().response), **asdict(Timing()), "scene": "combined",
                  "offset": 0., "seed": 1179, "read_ms": 120,
                  "sample_ms": "", "sample_jitter_ms": "bad"}
        with self.assertRaises(ValueError):
            gui.manual(values)
        case = gui.manual(values, cadence=GAPS)
        self.assertEqual(case, Scenario(timing=Timing(read_ms=120)).with_cadence(GAPS))
        for command in ("benchmark", "optimize"):
            batch = gui.settings(command, TUNED, True, "Quick", "3", cadence=GAPS)
            self.assertEqual(batch["cadence"], GAPS)
        self.assertNotIn("cadence", gui.settings("trip", TUNED, True, "Quick", "3", cadence=GAPS))

    def test_export_contains_only_intervals_and_rejects_tampering_or_overwrite(self):
        t0 = datetime(2001, 1, 1, tzinfo=timezone.utc)
        stamp = lambda ms: (t0+timedelta(milliseconds=ms)).isoformat()
        row = dict(keySendEvents=[dict(key="w", phase=phase, callStartedAtUtc=stamp(t))
                                  for phase, t in (("key-down", 0), ("key-up", 400))],
                   path=[dict(x=3000+t*.006, z=4000., observedAtUtc=stamp(t))
                         for t in (-1, 70, 160, 240, 270, 300, 450)])
        # No gap across separate holds or between recordings.
        logs = [(json.dumps(row)+"\n").encode()*n for n in (5, 6)]
        with tempfile.TemporaryDirectory() as folder, patch.object(observations, "pinned", side_effect=logs):
            dest = Path(folder)/"clock.json"
            with redirect_stdout(io.StringIO()) as out:
                status = lab.main(["observe", folder, "--save-cadence", str(dest)])
            self.assertEqual(status, 0)
            gaps = observations.read_cadence(dest)
            self.assertEqual(gaps, (90000, 80000, 30000, 30000)*11)
            data = json.loads(dest.read_bytes())
            self.assertEqual(set(data), {"schema", "gapsUs", "sha256"})
            self.assertEqual(data["sha256"], json.loads(out.getvalue())["cadenceSHA256"])
            with self.assertRaises(FileExistsError):
                observations.save_cadence(dest, gaps)
            data["gapsUs"][2] += 1000
            dest.write_bytes(canonical(data))
            with self.assertRaisesRegex(ValueError, "digest"):
                observations.read_cadence(dest)
            for bad in (None, {}, dict(data, gapsUs=1), dict(data, gapsUs=[])):
                dest.write_bytes(canonical(bad))
                with self.assertRaises(ValueError):
                    observations.read_cadence(dest)

    def test_drive_uses_matrix_and_clock_but_refuses_conflicting_sample_controls(self):
        course = Course(fixture())
        with tempfile.TemporaryDirectory() as folder, patch.object(Course, "open", return_value=course):
            dest = Path(folder)/"clock.json"
            observations.save_cadence(dest, GAPS)
            out = Path(folder)/"out"
            args = ["drive", "unused", "--cadence", str(dest), "--out", str(out)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(lab.main(args+["--case", "300003"]), 0)
            episode = json.loads((out/"journey.json").read_bytes())
            self.assertEqual(Scenario.from_dict(episode["scenario"]),
                             lab.challenge(300003).with_cadence(GAPS))
            for key in ("--sample-ms", "--sample-jitter-ms"):
                with self.assertRaisesRegex(ValueError, "cadence"):
                    lab._scenario(lab.parser().parse_args(args+[key, "20"]))

    def test_runner_attaches_the_clock_to_all_candidates_and_traffic_controls(self):
        course = Course(fixture())
        case = Scenario()
        with patch.object(Course, "open", return_value=course), lab.Runner(None, 1, cadence=GAPS) as runner:
            active, previous = runner.measure([TUNED, PREVIOUS], [case])
            controls, = runner.measure([TUNED], [case], recovery=False)
        for row in (active[0], previous[0], controls[0]):
            self.assertEqual(row["scenario"], asdict(case.with_cadence(GAPS)))
        self.assertEqual(lab.traffic_effect(active, controls)["count"], 1)
        self.assertEqual(lab.paired(previous, active)["before"]["count"], 1)
        self.assertIs(type(case.timing), Timing)

    def test_batch_exports_the_same_clock_and_does_not_label_it_random_jitter(self):
        course = Course(fixture())
        row = run(course, detail=False)
        def measure(policies, batch, *, recovery=True):
            return [[dict(row, scenario=asdict(c.with_cadence(GAPS)), recovery=recovery,
                          policy=p.parameters()) for c in batch] for p in policies]

        with tempfile.TemporaryDirectory() as folder, patch.object(Course, "open", return_value=course), \
                patch.object(lab.Runner, "measure", side_effect=measure), \
                patch.object(lab, "_examples", return_value={}):
            dest = Path(folder)/"report"
            summary = lab.experiment(None, dest, workers=1, repeats=1, stress=1, faults=1,
                                     against=PREVIOUS, cadence=GAPS)
            self.assertEqual(observations.read_cadence(dest/"cadence.json"), GAPS)
            self.assertIn('href="cadence.json"', (dest/"index.html").read_text(encoding="utf8"))
            with (dest/"holdout.csv").open(newline="") as f:
                first = next(csv.DictReader(f))
            self.assertEqual(first["cadenceId"], summary["cadence"]["sha256"])
            self.assertFalse(first["sample_ms"] or first["sample_jitter_ms"])

    def test_millisecond_residual_survives_ticks_and_multiple_cycles(self):
        timing = Scenario().with_cadence((31000,)).timing
        ticks = [t for t, _ in captures(timing, 8)]
        # First available simulation frame after each target. Rounding
        # 31 to 40 on every gap would slip 0.9 seconds in just 100 reads.
        self.assertEqual(ticks[:6], [0, 2, 4, 5, 7, 8])
        self.assertEqual(ticks[100], 155)
        self.assertTrue(all(0 <= t*20000-i*31000 < 20000 for i, t in enumerate(ticks)))

    def test_clock_phase_is_seeded_and_independent_of_delivery_and_blackout(self):
        case = Scenario().with_cadence(GAPS)
        expected = captures(case.timing, 81)
        self.assertEqual(expected, captures(case.timing, 81))
        times = [t for t, _ in expected]
        self.assertTrue(any(times != [t for t, _ in captures(case.timing, seed)]
                            for seed in range(82, 89)))
        for blackout in (True, False):
            changed = replace(case.timing, loss_pct=20, read_ms=100, spike_pct=8)
            self.assertEqual(times, [t for t, _ in captures(changed, 81, blackout=blackout)])
        for i in range(0, len(times), len(GAPS)):
            self.assertLess(times[i]*20000-(i//len(GAPS))*sum(GAPS), 20000)
        self.assertEqual(Scenario.from_dict(json.loads(canonical(asdict(case)))), case)

    def test_reject_ambiguous_or_broken_schedules(self):
        for invalid in ((), (1,), (600001,), (20000.0,), (True,), (30000,)*1025):
            with self.subTest(invalid=str(invalid)[:15]), self.assertRaises(ValueError):
                Scenario().with_cadence(invalid)
        self.assertEqual(asdict(Scenario())["timing"], asdict(Timing()))

    def test_replay_is_self_contained_and_every_arm_gets_the_same_capture_clock(self):
        course = Course(fixture())
        case = Scenario().with_cadence(GAPS)
        with tempfile.TemporaryDirectory() as folder, patch.object(Course, "open", return_value=course):
            out = Path(folder)/"episode"
            active, control, prior = replay(course, case, TUNED, out, against=PREVIOUS)
            for other in (control, prior):
                n = min(len(active["packets"]), len(other["packets"]))
                self.assertEqual(active["packets"][:n], other["packets"][:n])
            for name in ("journey", "control", "comparison"):
                self.assertTrue(verify(Path(folder), out/(name+".json"))["reproduced"])
            self.assertEqual(active, run(course, case, TUNED))
