"""Portable, input-free tests of the Taxi corridor controller and its CLI.

Use a synthetic ramp and a supplied local guide when available. No client,
native sender, sibling repository or network is needed by any test.
"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.journey_safety import HealthSample
from rift_taxi.watch_journey import GUIDE_SHA256, main, rehearse
if __package__:
    from .watch_fixture import WATCH, synthetic_watch
else:
    from watch_fixture import WATCH, synthetic_watch


def bends():
    # A rising track with two changes in steering direction. The guides
    # describe the shape. None is an instruction to stop or to re-arm.
    return Corridor([(0,0,0), (0,.4,6), (4,.9,10), (4,1.,16), (0,1.2,20)], .99)


class WatchJourneyTests(unittest.TestCase):
    def test_bends_without_forward_release(self):
        r = rehearse(bends(), trace=True)
        self.assertEqual(r["status"], "arrived")
        # Only the short terminal approach can trim the last W step.
        steps = [s for s in r["samples"] if s["state"] == "moving"]
        self.assertTrue(all(s["forward"] for s in steps))
        self.assertTrue(all(abs(s["forwardSeconds"]-r["stepSeconds"]) < 1e-9 for s in steps[:-1]))
        self.assertGreaterEqual(r["forwardDuty"], .95)
        self.assertGreater(r["runningTurnSeconds"], 0.)
        self.assertLessEqual(r["finalErrorXZ"], .30)
        self.assertLessEqual(r["finalErrorY"], .10)
        self.assertGreater(r["actualEndXYZ"][1], 1.)
        self.assertFalse(r["gameInputSent"] or r["physicalQualification"])
        self.assertEqual([e["state"] for e in r["events"]], ["moving", "settling", "arrived"])

    def test_two_attacks_suspend_all_axes_and_restart_from_measured_pose(self):
        r = rehearse(bends(), attack_at=(4.5, 13.), trace=True)
        self.assertEqual((r["status"], r["encounters"], r["resumes"]), ("arrived", 2, 2))
        starts = [i for i, s in enumerate(r["samples"]) if s["attacked"]]
        self.assertEqual(len(starts), 2)
        for index in starts:
            samples = r["samples"][index:]
            first_move = next(i for i, s in enumerate(samples) if s["forward"] or s["turn"])
            self.assertGreaterEqual(samples[first_move]["time"]-samples[0]["time"], 3.19)
            self.assertTrue(all(s["xyz"] == samples[0]["xyz"] for s in samples[:first_move+1]))
            self.assertTrue(all(s["released"] for s in samples[1:first_move+1]))
            self.assertEqual(samples[first_move]["health"], 100)

    def test_terminal_faults_never_resume(self):
        cases = dict(persistent="recovery-timeout", death="dead", stop="stop-requested", stale="stale-feed")
        cases["release-failed"] = "release-failed"
        for outcome, reason in cases.items():
            with self.subTest(outcome=outcome):
                r = rehearse(bends(), attack_at=(2.,), outcome=outcome, trace=True)
                self.assertEqual((r["status"], r["reason"], r["resumes"]), ("stopped", reason, 0))
                self.assertTrue(all(not s["forward"] and not s["turn"]
                                    for s in r["samples"] if s["station"] >= 2.))

    def test_sideways_or_reversed_launch_aligns_before_walking(self):
        for yaw in (-180, -90, 90, 180):
            with self.subTest(yaw=yaw):
                r = rehearse(bends(), initial_yaw=yaw)
                self.assertEqual(r["events"][0]["state"], "aligning")
                self.assertEqual(r["status"], "arrived")

    def test_last_step_respects_stop_plane_even_if_arrival_disk_extends_past_it(self):
        # A full 0.4-unit step from 1.6 would cross this end by 0.09.
        r = rehearse(Corridor([(0,0,0), (0,0,1.91)], 1.), speed=8., trace=True)
        self.assertEqual(r["status"], "arrived")
        self.assertGreaterEqual(r["terminalRoomXZ"], .01)
        self.assertTrue(all(s["xyz"][2] < 1.91 for s in r["samples"]))
        self.assertLess(r["forwardDuty"], 1.)

    def test_bad_profile_or_schedule_rejected(self):
        for profile in ([(0,0,0), (0,0,0)], [(0,0,0), (0,2,2)], [(0,0,0), (2,0,0)]):
            with self.assertRaises(TraceError):
                Corridor([(0,0,0), (0,0,2)], 1., profile=profile)
        for times in ((2.,1.), (1.,1.), (float("nan"),), (bends().length+1.,)):
            with self.assertRaises(TraceError):
                rehearse(bends(), attack_at=times)

    def test_no_progress_and_changed_elevation_are_terminal(self):
        for y, reason in ((0., "no-progress"), (.2, "outside-corridor")):
            f = CorridorFollower(bends(), "synthetic")
            for tick in range(20):
                s = HealthSample(tick*.05, "synthetic", 10, 10, False, False, False, tick == 0,
                                 False, False, True)
                decision = f.update((0,y,0), 0., s)
            self.assertEqual((decision.state, decision.reason), ("blocked", reason))

    def test_guide_and_refusal_to_overwrite(self):
        with self.subTest(source="synthetic"), synthetic_watch() as (path, pin):
            self.check_cli(path, pin)
        if WATCH.is_file():
            with self.subTest(source="retained"):
                self.check_cli(WATCH)

    def check_cli(self, path, pin=None):
        """Run an interrupted journey twice, preserving the first report."""
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            dest = Path(tmp)/"trip.json"
            args = [str(path), "--attack-at", "7", "--out", str(dest)]
            if pin is not None:
                # The synthetic file must never pass the default package pin.
                with self.assertRaises(SystemExit) as rejected:
                    main(args)
                self.assertEqual(rejected.exception.code, 2)
                self.assertFalse(dest.exists())
                args.extend(["--sha256", pin])
            self.assertEqual(main(args), 0)
            report = json.loads(dest.read_bytes())
            self.assertEqual(report["guideSha256"], pin or GUIDE_SHA256)
            self.assertEqual(report["status"], "arrived")
            self.assertTrue(report["insideModeledStrips"])
            self.assertEqual(report["resumes"], 1)
            self.assertFalse(report["includesBridge"])
            with self.assertRaises(SystemExit) as failure:
                main(args)
            self.assertEqual(failure.exception.code, 2)
            self.assertEqual(report, json.loads(dest.read_bytes()))
