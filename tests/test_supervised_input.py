"""Integrated offline tests: independent release child + inert Win32 sender.

A fabricated *test-only* qualified pose is used exclusively with dry_run=True
and a fake SendInput backend. Never touch the running RIFT client.
"""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from rift_taxi.control import ControlRefused, HeldInputController, LivePose, SessionBinding
from rift_taxi.release_supervisor import ExternalReleaseSupervisor
from rift_taxi.supervised_input import SupervisedKeyBackend
from rift_taxi.win32_identity import DesktopCandidate, ProcessInfo
from rift_taxi.win32_input import WindowsScanKeyBackend

EXE = r"C:\Fake\RIFT\rift_x64.exe"
SHA = "a" * 64


class FakeProbe:
    def __init__(self, s):
        self.session = s
        self.foreground = True

    def host(self):
        return self.session.host

    def process(self, pid):
        return ProcessInfo(pid, self.session.start_ticks, EXE)

    def window_ready(self, hwnd, pid):
        return (self.foreground and hwnd == self.session.window_handle
                and pid == self.session.process_id)

    def foreground_root(self):
        return self.session.window_handle if self.foreground else 0


class InertSender:
    def __init__(self):
        self.events = []
        self.refuse = set()
        self.down_delay_s = 0.0

    def send(self, key, down):
        if down and self.down_delay_s:
            time.sleep(self.down_delay_s)
        self.events.append((key, down))
        return (key, down) not in self.refuse


class SupervisedIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "release-audit.jsonl"
        self.session = SessionBinding(
            host="LEGION", process_id=984_321_567, start_ticks=639_310_000_000_000_000,
            executable_sha256=SHA, window_handle=765432,
            actor_id="SYNTHETIC-ONLY", zone_id="SYNTHETIC-ZONE",
        )
        self.probe = FakeProbe(self.session)
        self.sender = InertSender()

    def pose(self, sequence):
        observed = time.monotonic()
        return LivePose(
            self.session, sequence, observed, (1., 2., 3.),
            90., True, True, position_verified_monotonic_s=observed,
            actor_yaw_verified_monotonic_s=observed,
        )

    def backend(self):
        def admit(pid, **_):
            return DesktopCandidate(
                "LEGION", pid, self.session.start_ticks, EXE, SHA,
                self.session.window_handle, True, time.monotonic(),
            )
        b = WindowsScanKeyBackend(
            self.session, EXE, probe=self.probe, sender=self.sender,
            admit=admit, clock=time.monotonic,
        )
        b.arm(self.pose(1))
        return b

    def spawn(self, ttl_s=.5):
        return ExternalReleaseSupervisor.start(
            self.pose(1), EXE, dry_run=True, ttl_s=ttl_s,
            audit_path=str(self.path), ack_timeout_s=4,
        )

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_same_key_held_across_repeated_pose_updates_renews_child_lease(self):
        b = self.backend()
        with self.spawn(ttl_s=.4) as external:
            combined = SupervisedKeyBackend(b, external)
            with HeldInputController(
                self.session, combined, max_pose_age_s=.35, max_hold_s=.5,
            ) as gate:
                gate.apply(("W",), self.pose(1))
                time.sleep(.17)
                gate.apply(("W",), self.pose(2))  # no key edge, renew child lease
                time.sleep(.15)
                gate.apply(("W", "D"), self.pose(3))
                gate.apply(("W",), self.pose(4))
                gate.stop("synthetic")
                self.assertFalse(gate.status.game_response_verified)
                self.assertEqual(gate.status.potentially_held_keys, ())
                self.assertFalse(gate.status.backend_release_fault_observed)
        self.assertEqual(self.sender.events, [
            ("W", True), ("D", True), ("D", False), ("W", False)
        ])
        audit = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertNotIn("native-key-up-attempt", [row["event"] for row in audit])
        self.assertNotIn("simulated-key-up", [row["event"] for row in audit])
        self.assertEqual(sum(row["event"] == "ready" for row in audit), 1)

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_expired_child_refuses_more_down_and_gate_latches_stop(self):
        b = self.backend()
        with self.spawn(ttl_s=.2) as external:
            combined = SupervisedKeyBackend(b, external)
            with HeldInputController(
                self.session, combined, max_pose_age_s=.40, max_hold_s=.5,
            ) as gate:
                gate.apply(("W",), self.pose(1))
                time.sleep(.28)  # independent helper expires
                with self.assertRaises(ControlRefused):
                    gate.apply(("W", "A"), self.pose(2))
                self.assertTrue(gate.status.stop_latched)
                self.assertNotIn(("A", True), self.sender.events)
        audit = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertIn("simulated-key-up", [row["event"] for row in audit])
        self.assertIn("lease-expired", [row.get("reason") for row in audit])

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_failed_inert_key_down_remains_reserved_until_release_or_ttl(self):
        self.sender.refuse.add(("W", True))
        b = self.backend()
        with self.spawn(ttl_s=.5) as external:
            combined = SupervisedKeyBackend(b, external)
            with HeldInputController(self.session, combined) as gate:
                with self.assertRaisesRegex(ControlRefused, "backend-press-rejected"):
                    gate.apply(("W",), self.pose(1))
                self.assertTrue(gate.status.stop_latched)
        self.assertEqual(self.sender.events, [("W", True), ("W", False)])
        log = [json.loads(line) for line in self.path.read_text().splitlines()]
        commands = [row for row in log if row["event"] == "command"]
        self.assertEqual(commands[1]["action"], "reserve")
        self.assertEqual(commands[2]["action"], "clear")

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_late_key_down_after_child_expiry_gets_compensating_up(self):
        # A slow parent OS insertion can finish AFTER the child expires and
        # sends its dry-run release. The parent MUST then try local key-up.
        self.sender.down_delay_s = .34
        b = self.backend()
        with self.spawn(ttl_s=.20) as external:
            combined = SupervisedKeyBackend(b, external)
            with HeldInputController(self.session, combined, max_hold_s=.5,
                                     max_pose_age_s=.40) as gate:
                with self.assertRaises(ControlRefused):
                    gate.apply(("W",), self.pose(1))
                self.assertTrue(gate.status.stop_latched)
                self.assertFalse(gate.status.game_response_verified)
        self.assertEqual(self.sender.events, [("W", True), ("W", False)])
        audit = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertIn("simulated-key-up", [row["event"] for row in audit])
        self.assertNotIn("native-key-up-attempt", [row["event"] for row in audit])

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_post_send_veto_exception_releases_without_renewing(self):
        backend = self.backend()
        with self.spawn(ttl_s=.8) as worker, patch.object(worker, "renew", wraps=worker.renew) as renew:
            combined = SupervisedKeyBackend(backend, worker)

            def check():
                if self.sender.events:
                    raise RuntimeError("pose clock lost")
                return True

            self.assertFalse(combined.press_if("W", check, pose=self.pose(1)))
            self.assertTrue(combined.failed)
            self.assertEqual(self.sender.events, [("W", True), ("W", False)])
            renew.assert_not_called()

    def test_cannot_use_composer_without_armed_backend(self):
        b = self.backend()
        b.disarm()
        with self.assertRaisesRegex(ControlRefused, "armed"):
            SupervisedKeyBackend(b, None)

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_xyz_expires_inside_final_foreground_check_before_insertion(self):
        # The release lease uses real time. Advance only the controller clock
        # inside the focus check: the read and hold stay current for 100 ms,
        # while the independent XYZ source has just 50 ms to live.
        backend = self.backend()
        with self.spawn(ttl_s=.8) as worker:
            combined = SupervisedKeyBackend(backend, worker)
            now = time.monotonic()
            pose = replace(self.pose(1), observed_monotonic_s=now, actor_yaw_verified_monotonic_s=now,
                           position_verified_monotonic_s=now - .15)

            def slow_foreground():
                nonlocal now
                now += .10
                return self.session.window_handle

            self.probe.foreground_root = slow_foreground
            with HeldInputController(self.session, combined, clock=lambda: now,
                                     max_pose_age_s=.2, max_hold_s=.5) as controller:
                with self.assertRaises(ControlRefused):
                    controller.apply(("W",), pose)
                self.assertTrue(controller.status.stop_latched)
                self.assertEqual(self.sender.events, [])
            audit = [json.loads(line) for line in self.path.read_text().splitlines()]
            self.assertIn("reserve", [row.get("action") for row in audit])

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_expired_heading_retains_failed_release_until_retry(self):
        # The real dry-run child uses its own clock. Advance only controller
        # time so XYZ stays fresh while the original yaw expires.
        backend = self.backend()
        with self.spawn(ttl_s=.8) as worker:
            combined = SupervisedKeyBackend(backend, worker)
            first = self.pose(1)
            now = first.observed_monotonic_s
            backend._clock = lambda: now
            with HeldInputController(self.session, combined, clock=lambda: now,
                                     max_pose_age_s=.20, max_hold_s=.5) as gate:
                gate.apply(("W",), first)
                now += .125
                updated = replace(first, sequence=2, observed_monotonic_s=now,
                                  xyz=(2., 2., 3.), position_verified_monotonic_s=now)
                gate.apply(("W",), updated)
                self.sender.refuse.add(("W", False))
                now += .10
                stopped = gate.check_expiry()
                self.assertEqual(stopped.stop_reason, "yaw-evidence-expired")
                self.assertEqual(stopped.potentially_held_keys, ("W",))
                self.assertEqual(worker.status()["possibleHeld"], ["W"])
                self.sender.refuse.clear()
                final = gate.stop("retry")
                self.assertEqual(final.potentially_held_keys, ())
                self.assertTrue(final.backend_release_fault_observed)
                self.assertFalse(final.game_response_verified)
                self.assertEqual(worker.status()["possibleHeld"], [])
                self.assertEqual(self.sender.events, [("W", True), ("W", False), ("W", False)])

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_slow_true_veto_cannot_extend_release_lease(self):
        backend = self.backend()
        with self.spawn() as worker, patch("rift_taxi.supervised_input.time") as lease_clock:
            lease_clock.monotonic.return_value = time.monotonic()
            combined = SupervisedKeyBackend(backend, worker)

            def slow_allowed():
                lease_clock.monotonic.return_value += 5
                return True

            self.assertFalse(combined.press_if("W", slow_allowed))
            self.assertEqual(self.sender.events, [])

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_late_accepted_down_releases_before_renew_when_xyz_expires(self):
        # The external lease and host observation stay current. Advancing the
        # shared synthetic pose clock in the sender expires only XYZ evidence.
        backend = self.backend()
        # Freeze the clock only after arm() records its admission time.
        # Freezing it before construction would simulate an unrelated rollback.
        now = time.monotonic()
        backend._clock = lambda: now
        send = self.sender.send

        def late_sender(key, down):
            nonlocal now
            accepted = send(key, down)
            if down:
                now += .15
            return accepted

        self.sender.send = late_sender
        with self.spawn(ttl_s=.8) as worker, patch.object(worker, "renew", wraps=worker.renew) as renew:
            combined = SupervisedKeyBackend(backend, worker)
            pose = replace(self.pose(1), observed_monotonic_s=now, actor_yaw_verified_monotonic_s=now,
                           position_verified_monotonic_s=now - .12)
            with HeldInputController(self.session, combined, clock=lambda: now,
                                     max_pose_age_s=.2, max_hold_s=.5) as controller:
                with self.assertRaises(ControlRefused):
                    controller.apply(("W",), pose)
                self.assertEqual(self.sender.events, [("W", True), ("W", False)])
                self.assertEqual(renew.call_count, 1)  # Idle preflight only.

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_child_exits_during_final_focus_check_no_down_reaches_sender(self):
        # The child really acknowledged the reservation. The fake foreground
        # check models time passing before the OS insertion boundary. Only
        # this test's dry-run child is stopped and joined.
        backend = self.backend()
        with self.spawn() as worker:
            combined = SupervisedKeyBackend(backend, worker)

            def foreground_after_exit():
                worker._process.terminate()
                worker._process.join(timeout=2)
                self.assertFalse(worker.alive)
                return self.session.window_handle

            self.probe.foreground_root = foreground_after_exit
            with HeldInputController(self.session, combined) as controller:
                with self.assertRaises(ControlRefused):
                    controller.apply(("W",), self.pose(1))
                self.assertTrue(controller.status.stop_latched)
                self.assertEqual(self.sender.events, [])

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_delayed_heartbeat_cannot_preserve_held_key(self):
        # Model a delayed ACK without relying on a sleep racing child exit.
        # This real dry-run child still owns its reservation. Backdate only
        # the returned deadline, to isolate the parent's consumption of it.
        backend = self.backend()
        with self.spawn() as worker:
            combined = SupervisedKeyBackend(backend, worker)
            with HeldInputController(self.session, combined) as controller:
                controller.apply(("W",), self.pose(1))
                renew = worker.renew

                def stale_ack():
                    status = renew()
                    return dict(status, deadlineMonotonicSeconds=time.monotonic())

                with patch.object(worker, "renew", side_effect=stale_ack):
                    with self.assertRaises(ControlRefused):
                        controller.apply(("W",), self.pose(2))
                self.assertTrue(controller.status.stop_latched)
                self.assertEqual(self.sender.events, [("W", True), ("W", False)])

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_late_sender_releases_before_another_ipc_wait(self):
        # Keep the real dry-run child alive. The injected parent clock jumps
        # once the inert DOWN returns. Waiting for a heartbeat now could hold
        # a late key through the entire pipe timeout if the child had stalled.
        backend = self.backend()
        with self.spawn() as worker, patch("rift_taxi.supervised_input.time") as parent_clock:
            parent_clock.monotonic.return_value = time.monotonic()
            send = self.sender.send

            def insertion_returns_late(key, down):
                result = send(key, down)
                if down:
                    parent_clock.monotonic.return_value += 5
                return result

            self.sender.send = insertion_returns_late
            with patch.object(worker, "renew", wraps=worker.renew) as renew:
                combined = SupervisedKeyBackend(backend, worker)
                with HeldInputController(self.session, combined) as controller:
                    with self.assertRaises(ControlRefused):
                        controller.apply(("W",), self.pose(1))
                    self.assertEqual(self.sender.events, [("W", True), ("W", False)])
                    self.assertEqual(renew.call_count, 1)  # Only the idle preflight.

    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows child test")
    def test_watchdog_releases_on_expired_ack_even_if_child_process_is_alive(self):
        # Only the supervisor-side parent clock advances. The steering pose and
        # controller deadline remain valid, isolating a live but stalled child.
        backend = self.backend()
        with self.spawn() as worker, patch("rift_taxi.supervised_input.time") as parent_clock:
            parent_clock.monotonic.return_value = time.monotonic()
            combined = SupervisedKeyBackend(backend, worker)
            with HeldInputController(self.session, combined) as controller:
                controller.apply(("W",), self.pose(1))
                parent_clock.monotonic.return_value += 5
                self.assertTrue(worker.alive)
                self.assertTrue(controller.check_expiry().stop_latched)
                self.assertEqual(self.sender.events, [("W", True), ("W", False)])


if __name__ == "__main__":
    unittest.main()
