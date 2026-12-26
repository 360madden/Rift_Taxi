"""Independent release verification. Real child tests use a dry ledger only.

No Windows inputs are issued. Runtime coverage includes the simultaneous
trial exclusion mutex and unacknowledged release ledger on parent failure.
"""
import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from rift_taxi.release_supervisor import ExternalReleaseSupervisor as Worker, SupervisorUnavailable
from rift_taxi import release_supervisor
from rift_taxi.win32_identity import DesktopCandidate


class TrialLeaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"release.jsonl"
        self.pin = DesktopCandidate("demo", 900099, 123456789, r"C:\Demo\rift_x64.exe",
                                    "a"*64, 123, True, 100.)

    def test_rejects_unpinned_client_or_reused_audit(self):
        for invalid in (replace(self.pin, executable_path=r"C:\Demo\other.exe"),
                        replace(self.pin, window_handle=0), replace(self.pin, foreground=False)):
            with self.assertRaises(ValueError):
                Worker.start_ia_trial(invalid, audit_path=str(self.path))
        self.path.write_text("prior receipt")
        with self.assertRaises(SupervisorUnavailable):
            Worker.start_ia_trial(self.pin, audit_path=str(self.path))
        self.assertEqual(self.path.read_text(), "prior receipt")

    def test_physical_admission_checks_the_full_epoch_again(self):
        with patch("rift_taxi.release_supervisor.inspect_desktop",
                   return_value=replace(self.pin, start_utc_ticks=999)) as inspect:
            with self.assertRaises(SupervisorUnavailable):
                Worker.start_ia_trial(self.pin, dry_run=False, audit_path=str(self.path))
        self.assertEqual(inspect.call_args.kwargs["expected_window_handle"], 123)
        self.assertTrue(inspect.call_args.kwargs["require_foreground"])
        self.assertFalse(self.path.exists())

    def test_empty_worker_startup_and_reserved_input_have_separate_limits(self):
        # The host sometimes took 5.8 seconds just to reach Python
        # in the child. No reservation is possible during this wait.
        with patch.object(release_supervisor.mp, "get_context") as spawn:
            parent, child = Mock(), Mock()
            spawn.return_value.Pipe.return_value = parent, child
            parent.poll.side_effect = lambda timeout: timeout >= 5.8
            parent.recv.return_value = dict(ok=True, ready=True, dryRun=True)
            spawn.return_value.Process.return_value.is_alive.return_value = False
            with Worker.start_ia_trial(self.pin, audit_path=str(self.path)) as worker:
                self.assertEqual(worker._timeout, 4.)
                self.assertEqual(spawn.return_value.Process.call_args.kwargs["args"][2], .70)
                self.assertLessEqual(parent.poll.call_args.args[0], 12.)
                parent.send.assert_not_called()

    def test_child_exit_during_monitored_startup_fails_on_first_poll(self):
        # A child that dies during import has no ledger. A delayed
        # Windows pipe notification must not burn the whole offer.
        with patch.object(release_supervisor.mp, "get_context") as spawn:
            parent, child = Mock(), Mock()
            spawn.return_value.Pipe.return_value = parent, child
            process = spawn.return_value.Process.return_value
            process.exitcode = None
            def die_during_poll(seconds):
                self.assertIsNone(process.exitcode, "polled after the worker died")
                process.exitcode = 1
                return False
            parent.poll.side_effect = die_during_poll
            check = Mock()
            with self.assertRaisesRegex(SupervisorUnavailable, "exited.*1"):
                Worker.start_ia_trial(self.pin, audit_path=str(self.path), check_startup=check)
            parent.poll.assert_called_once()
            check.assert_called()
            parent.recv.assert_not_called()
            parent.send.assert_not_called()
            parent.close.assert_called_once()
            child.close.assert_called()
            process.terminate.assert_not_called()

    def test_bootstrap_eof_is_a_controlled_refusal(self):
        with patch.object(release_supervisor.mp, "get_context") as spawn:
            parent, child = Mock(), Mock()
            spawn.return_value.Pipe.return_value = parent, child
            parent.poll.return_value = True
            parent.recv.side_effect = EOFError()
            with self.assertRaisesRegex(SupervisorUnavailable, "before .*ready"):
                Worker.start_ia_trial(self.pin, audit_path=str(self.path))
            parent.send.assert_not_called()
            parent.close.assert_called_once()

    def test_slow_startup_must_be_continuously_observed_and_cancellable(self):
        wait = release_supervisor.wait_for_startup
        times = []
        class Pipe:
            clock = 0.
            def poll(self, seconds):
                self.clock += seconds
                return self.clock >= 5.8
        pipe = Pipe()
        monitor = lambda: times.append(pipe.clock)
        with patch.object(release_supervisor.time, "monotonic", side_effect=lambda: pipe.clock):
            self.assertTrue(wait(pipe, 4., dry_run=False, check=monitor))
            self.assertEqual(times[0], 0.)
            self.assertGreaterEqual(times[-1], 5.8)
            self.assertLessEqual(max(b-a for a, b in zip(times, times[1:])), .051)
            pipe.clock = 0.
            with self.assertRaisesRegex(RuntimeError, "operator"):
                wait(pipe, 4., dry_run=False, check=Mock(side_effect=RuntimeError("operator")))
            self.assertEqual(pipe.clock, 0.)
            # An unmonitored real probe retains its original cutoff.
            self.assertFalse(wait(pipe, 4., dry_run=False))
            self.assertEqual(pipe.clock, 4.)

    def test_bootstrap_never_waits_unboundedly(self):
        now = [0.]
        def wait_for_data(delay):
            now[0] += delay
            return False
        pipe = Mock()
        pipe.poll.side_effect = wait_for_data
        with patch.object(release_supervisor.time, "monotonic", side_effect=lambda: now[0]):
            self.assertFalse(release_supervisor.wait_for_startup(
                pipe, 4., dry_run=False, check=lambda: None))
        self.assertAlmostEqual(now[0], 12.)

    @unittest.skipUnless(sys.platform == "win32", "Windows mutex and release worker")
    def test_release_child_exclusive_and_dry_by_default(self):
        with Worker.start_ia_trial(self.pin, audit_path=str(self.path)) as child:
            self.assertTrue(child.dry_run and child.alive)
            with self.assertRaises(SupervisorUnavailable):
                Worker.start_ia_trial(self.pin, audit_path=str(self.path.with_suffix(".second")))
            for key in ("W", "A", "D"):
                self.assertEqual(child.reserve(key)["possibleHeld"], [key])
                self.assertEqual(child.clear(key)["possibleHeld"], [])
            child.reserve("MOUSE_LEFT")
            self.assertEqual(child.stop()["possibleHeld"], [])
        events = [json.loads(line)["event"] for line in self.path.read_text().splitlines()]
        self.assertIn("simulated-key-up", events)
        self.assertFalse(any(e.startswith("native-") for e in events))
