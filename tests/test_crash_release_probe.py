"""Inert crash-release supervision tests; no real RIFT key insertion."""
from __future__ import annotations

import argparse
import hashlib
import json
from itertools import count
import os
import sys
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from rift_taxi import crash_release_probe as cr


EXE = r"C:\Program Files (x86)\Glyph\Games\RIFT\Live\rift_x64.exe"
SHA = "a" * 64


def args_in(folder: Path, *, execute: bool = True) -> argparse.Namespace:
    scene = folder / "review.jpg"
    scene.write_bytes(b"\xff\xd8" + b"x" * 1500)
    return argparse.Namespace(
        host="LEGION", pid=777, start_ticks=639310421805307472,
        hwnd=12345, exe_path=EXE, sha256=SHA, owner_key=1999,
        execute_physical=execute, precrash_hold_ms=0, scene=str(scene),
        scene_sha256=hashlib.sha256(scene.read_bytes()).hexdigest(),
        out=str(folder / "final.json"), audit=str(folder / "release.jsonl"),
        down_marker=str(folder / "down.json"),
        guard=str(folder / "watchdog.json"),
    )


def audit_events(*, accepted: bool, pid: int = 777) -> list[dict]:
    def event(kind, t, **kwargs):
        return {"event": kind, "monotonicSeconds": t, **kwargs}
    reserve_status = {"possibleHeld": ["A"], "stopped": False}
    return [
        event("ready", 100., pid=pid, dryRun=False),
        event("command", 100.01, action="reserve", key="A", status=reserve_status),
        event("command", 100.02, action="renew", key=None, status=reserve_status),
        event("native-key-up-attempt", 100.04, key="A", acceptedByOS=accepted),
        event("stop", 100.06, stopped=True,
              reason="parent-disconnected", possibleHeld=[] if accepted else ["A"]),
    ]


class FakeKeys:
    def snapshot(self):
        return {"W": False, "A": False, "D": False}


class FakeSend:
    sends = []
    def send(self, key: str, is_down: bool):
        self.sends.append((key, is_down))
        return True


class FakeParent:
    def __init__(self, cmd, *, accepted=True, write_marker=True):
        self.returncode = 37
        def get(arg):
            return Path(cmd[cmd.index(arg) + 1])
        audit = get("--audit")
        audit.write_text("\n".join(json.dumps(e) for e in audit_events(accepted=accepted))+"\n")
        if write_marker:
            get("--down-marker").write_text(json.dumps({
                "schema": "taxi.m1-parent-crash-A-down/1",
                "downAcceptedByOS": True,
                "parentIntentionallyOmittedKeyUp": True,
                "externalReleaseProcessReserved": True,
                "requestedPrecrashHoldMilliseconds": int(cmd[cmd.index("--precrash-hold-ms")+1]),
                "targetPid": 777,
                "startUtcTicks": 639310421805307472,
                "atMonotonicSeconds": 100.03,
                "ownerKeyDecimal": "1999"
            }))
    def poll(self):
        return self.returncode


class CrashReleaseTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.args = args_in(self.root)
        FakeSend.sends = []

    def run_inert_worker(self, fault=None):
        """Exercise the actual worker's ordering with fake OS calls and exit.

        Only the guard and DOWN marker use a temporary filesystem. The renew
        deadline and all injected delays share a synthetic monotonic epoch.
        """
        self.args.guard_token = "fixture"
        self.args.launcher_pid = 42
        Path(self.args.guard).write_text(json.dumps({
            "token": "fixture", "launcherPid": 42, "targetPid": self.args.pid,
        }))
        self.worker_events = []
        now = 100.
        launcher_alive = True
        release = MagicMock()
        release.alive = True
        release.__enter__.return_value = release
        release.reserve.return_value = {"stopped": False, "possibleHeld": ["A"]}

        def renew():
            nonlocal now, launcher_alive
            deadline = now + .55
            if fault == "expired ACK":
                now = deadline
            if fault == "short ACK":
                now = deadline - .050
            if fault == "dead child before DOWN":
                release.alive = False
            if fault == "dead launcher before DOWN":
                launcher_alive = False
            return {"stopped": False, "possibleHeld": ["A"], "deadlineMonotonicSeconds": deadline}

        def send(key, down):
            nonlocal now, launcher_alive
            self.worker_events.append((key, down))
            if down and fault == "late insertion":
                now += .55
            if down and fault == "dead child after DOWN":
                release.alive = False
            if down and fault == "dead launcher after DOWN":
                launcher_alive = False
            if down and fault == "70 ms insertion":
                now += .070
            return True

        def sleep(duration):
            nonlocal now
            self.worker_events.append(("sleep", duration))
            now += .6 if fault == "late wake" else duration

        def fsync(_):
            nonlocal now
            if fault == "stalled marker":
                now += .6

        release.renew.side_effect = renew
        with (patch.object(cr.sys, "platform", "win32"), patch.object(cr, "_identity"),
              patch.object(cr, "_capture"), patch.object(cr, "Win32KeySnapshot", FakeKeys),
              patch.object(cr, "_launcher_alive", side_effect=lambda _: launcher_alive),
              patch.object(cr.ExternalReleaseSupervisor, "start_turn_probe", return_value=release),
              patch.object(cr, "Win32ScanSender") as sender, patch.object(cr.os, "fsync", side_effect=fsync),
              patch.object(cr.time, "monotonic", side_effect=lambda: now),
              patch.object(cr.time, "sleep", side_effect=sleep),
              patch.object(cr.os, "_exit", side_effect=lambda code: self.worker_events.append(("exit", code)))):
            sender.return_value.send.side_effect = send
            cr._child(self.args)

    def test_worker_refuses_stale_ack_short_coverage_or_dead_guard_before_down(self):
        self.args.precrash_hold_ms = 100
        for fault in ("expired ACK", "short ACK", "dead child before DOWN", "dead launcher before DOWN"):
            with self.subTest(fault=fault):
                self.args.down_marker = str(self.root / (fault + ".json"))
                with self.assertRaises(cr.CrashReleaseRefused):
                    self.run_inert_worker(fault)
                self.assertEqual(self.worker_events, [])
                self.assertFalse(Path(self.args.down_marker).exists())

    def test_worker_releases_late_or_unguarded_down_before_marker_or_crash(self):
        self.args.precrash_hold_ms = 100
        for fault in ("late insertion", "dead child after DOWN", "dead launcher after DOWN", "late wake"):
            with self.subTest(fault=fault):
                self.args.down_marker = str(self.root / (fault + ".json"))
                with self.assertRaises(cr.CrashReleaseRefused):
                    self.run_inert_worker(fault)
                if fault == "late wake":
                    self.assertEqual([e[0] for e in self.worker_events], ["A", "sleep", "A"])
                else:
                    self.assertEqual(self.worker_events, [("A", True), ("A", False)])
                self.assertEqual(self.worker_events[-1], ("A", False))
                self.assertFalse(Path(self.args.down_marker).exists())

    def test_covered_worker_preserves_immediate_or_held_crash_without_local_up(self):
        for hold_ms, fault in ((0, None), (100, "70 ms insertion")):
            with self.subTest(hold_ms=hold_ms):
                self.args.precrash_hold_ms = hold_ms
                self.args.down_marker = str(self.root / (str(hold_ms) + ".json"))
                self.run_inert_worker(fault)
                self.assertEqual(self.worker_events[0], ("A", True))
                self.assertEqual(self.worker_events[-1], ("exit", 37))
                if hold_ms:
                    self.assertEqual(len(self.worker_events), 3)
                    self.assertEqual(self.worker_events[1][0], "sleep")
                    self.assertAlmostEqual(self.worker_events[1][1], .030)
                else:
                    self.assertEqual(len(self.worker_events), 2)
                marker = json.loads(Path(self.args.down_marker).read_text())
                self.assertTrue(marker["parentIntentionallyOmittedKeyUp"])
                self.assertEqual(marker["requestedPrecrashHoldMilliseconds"], hold_ms)

    def test_marker_io_cannot_authorize_crash_after_child_expiry(self):
        # A completed marker records the accepted DOWN. Its write can outlast
        # the lease, so the worker must compensate and withhold exit code 37.
        with self.assertRaises(cr.CrashReleaseRefused):
            self.run_inert_worker("stalled marker")
        self.assertTrue(Path(self.args.down_marker).exists())
        self.assertEqual(self.worker_events, [("A", True), ("A", False)])

    @unittest.skipUnless(sys.platform == "win32", "Win32 launcher process metadata")
    def test_win32_independent_launcher_liveness_check(self):
        self.assertTrue(cr._launcher_alive(os.getpid()))
        self.assertFalse(cr._launcher_alive(999_999_999))
        self.assertFalse(cr._launcher_alive(True))
        self.assertFalse(cr._launcher_alive(0))

    def test_precrash_A_hold_must_be_bounded_before_any_spawn(self):
        for value in (-1, 141, 999, True, 10.5):
            self.args.precrash_hold_ms = value
            with self.subTest(value=value), patch.object(cr.sys, "platform", "win32"):
                with self.assertRaisesRegex(cr.CrashReleaseRefused, "bounded pre-crash"):
                    cr.run_physical_crash_probe(self.args)
        self.assertFalse(Path(self.args.audit).exists())

    def test_scene_hash_tamper_and_staleness(self):
        result = cr._verify_scene(self.args.scene, self.args.scene_sha256)
        self.assertEqual(result["sha256"], self.args.scene_sha256)
        with self.assertRaisesRegex(cr.CrashReleaseRefused, "SHA-256 mismatch"):
            cr._verify_scene(self.args.scene, "0"*64)
        old = time.time() - 500
        import os
        os.utime(self.args.scene, (old, old))
        with self.assertRaisesRegex(cr.CrashReleaseRefused, "stale"):
            cr._verify_scene(self.args.scene, self.args.scene_sha256)

    def test_requires_current_pin_and_explicit_physical_choice(self):
        self.args.execute_physical = False
        with patch.object(cr.sys, "platform", "win32"):
            with self.assertRaisesRegex(cr.CrashReleaseRefused, "execute-physical"):
                cr.run_physical_crash_probe(self.args)
        self.assertFalse(Path(self.args.audit).exists())
        self.args.execute_physical = True
        self.args.owner_key = 0
        with patch.object(cr.sys, "platform", "win32"):
            with self.assertRaisesRegex(cr.CrashReleaseRefused, "owner"):
                cr.run_physical_crash_probe(self.args)

    def test_audit_report_requires_native_child_OS_UP_not_ledger_only(self):
        p = Path(self.args.audit)
        p.write_text("\n".join(json.dumps(e) for e in audit_events(accepted=True))+"\n")
        pin = cr._pin(self.args)
        summary = cr._audit_summary(p, pin)
        self.assertTrue(summary["reserveAckObserved"])
        self.assertTrue(summary["renewAckObserved"])
        self.assertTrue(summary["nativeChildUpAcceptedByOS"])
        self.assertTrue(summary["childStopObserved"])
        self.assertEqual(summary["childStopReason"], "parent-disconnected")
        events = audit_events(accepted=False)
        p.write_text("\n".join(json.dumps(e) for e in events)+"\n")
        self.assertFalse(cr._audit_summary(p, pin)["nativeChildUpAcceptedByOS"])
        events[0]["pid"] = 789
        p.write_text("\n".join(json.dumps(e) for e in events)+"\n")
        self.assertFalse(cr._audit_summary(p, pin)["auditReadable"])

    def _run_mock(self, *, child_up=True, write_marker=True, exit_code=37):
        # FakeParent writes evidence in a synthetic monotonic epoch around
        # 100 seconds. A fresh hosted Linux runner can have a real uptime
        # below that value, so use a deterministic later clock in the same
        # fixture epoch. Advance it on every read to keep deadline loops
        # bounded even when sleep is mocked out.
        clock = count(start=50000)
        def monotonic():
            return next(clock) / 100.
        def popen(cmd, **kwargs):
            worker = FakeParent(cmd, accepted=child_up, write_marker=write_marker)
            worker.returncode = exit_code
            return worker
        capture = {
            "ownerKeyDecimal": "1999",
            "xyzCandidate": [100., 2., 300.],
            "actorMatrixPlanarAngleDegreesCandidate": 15.,
            "playerSystemBearingDegreesCandidate": -15.,
            "observedMonotonicSeconds": 500.,
            "actorHeadingVerified": False,
            "passivePositionFreshnessVerified": False,
        }
        with (patch.object(cr.sys, "platform", "win32"),
              patch.object(cr, "_identity"),
              patch.object(cr, "_capture", return_value=capture),
              patch.object(cr, "Win32KeySnapshot", return_value=FakeKeys()),
              patch.object(cr, "Win32ScanSender", return_value=FakeSend()),
              patch.object(cr.subprocess, "Popen", side_effect=popen),
              patch.object(cr.time, "monotonic", side_effect=monotonic),
              patch.object(cr.time, "sleep", return_value=None)):
            return cr.run_physical_crash_probe(self.args)

    def test_valid_short_precrash_hold_keeps_release_proof_not_game_claim(self):
        self.args.precrash_hold_ms = 100
        result = self._run_mock()
        self.assertEqual(result["parent"]["requestedPrecrashHoldMilliseconds"], 100)
        self.assertTrue(result["qualification"]["actualParentCrashAndChildOSUpObserved"])
        self.assertFalse(result["qualification"]["gameConsumedReleaseVerified"])

    def test_real_release_audit_in_mock_does_not_request_backup(self):
        result = self._run_mock()
        self.assertEqual(result["parent"]["crashWorkerExitCode"], 37)
        self.assertFalse(result["parent"]["launcherBackupKeyUpAttempted"])
        self.assertEqual(FakeSend.sends, [])
        self.assertTrue(result["qualification"]["actualParentCrashAndChildOSUpObserved"])
        self.assertTrue(result["qualification"]["durableDownMarkerAndChildReleaseOrderVerified"])
        self.assertFalse(result["qualification"]["gameConsumedReleaseVerified"])
        self.assertFalse(result["qualification"]["M1Complete"])
        self.assertTrue(Path(self.args.out).is_file())

    def test_missing_child_OS_up_requires_immediate_backup(self):
        result = self._run_mock(child_up=False)
        self.assertTrue(result["parent"]["launcherBackupKeyUpAttempted"])
        self.assertEqual(FakeSend.sends, [("A", False)])
        self.assertFalse(result["qualification"]["actualParentCrashAndChildOSUpObserved"])
        self.assertTrue(result["qualification"]["osKeysUpAfter"])
        self.assertFalse(result["qualification"]["gameConsumedReleaseVerified"])

    def test_failed_reserved_worker_gets_backup_even_with_earlier_child_up(self):
        # The sender's local compensation could fail after an expired child
        # UP. A surviving launcher must attempt its own UP after worker exit,
        # including when a durable marker was never completed.
        result = self._run_mock(child_up=True, write_marker=False, exit_code=2)
        self.assertEqual(FakeSend.sends, [("A", False)])
        self.assertFalse(result["qualification"]["actualParentCrashAndChildOSUpObserved"])

    def test_marker_written_by_aborted_worker_cannot_qualify_crash_sequence(self):
        result = self._run_mock(child_up=True, write_marker=True, exit_code=2)
        self.assertFalse(result["qualification"]["durableDownMarkerAndChildReleaseOrderVerified"])
        self.assertFalse(result["qualification"]["actualParentCrashAndChildOSUpObserved"])

    def test_bad_child_or_release_audit_never_claims_game_consumption(self):
        p = Path(self.args.audit)
        p.write_text("partial\n")
        summary = cr._audit_summary(p, cr._pin(self.args))
        self.assertFalse(summary["nativeChildUpAcceptedByOS"])
        self.assertFalse(summary["auditReadable"])

    def test_new_paths_are_not_silently_overwritten(self):
        Path(self.args.out).write_text("preserve")
        with patch.object(cr.sys, "platform", "win32"):
            with self.assertRaisesRegex(cr.CrashReleaseRefused, "path must be new"):
                cr.run_physical_crash_probe(self.args)
        self.assertEqual(Path(self.args.out).read_text(), "preserve")

    def test_wrong_process_or_focus_refuses_before_child_spawn(self):
        with (patch.object(cr.sys, "platform", "win32"),
              patch.object(cr, "_identity", side_effect=cr.TurnProbeRefused("wrong foreground")),
              patch.object(cr.subprocess, "Popen") as pop):
            with self.assertRaisesRegex(cr.TurnProbeRefused, "wrong foreground"):
                cr.run_physical_crash_probe(self.args)
            pop.assert_not_called()


if __name__ == "__main__":
    unittest.main()
