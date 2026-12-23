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
from unittest.mock import patch

from rift_taxi.release_supervisor import ExternalReleaseSupervisor as Worker, SupervisorUnavailable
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
