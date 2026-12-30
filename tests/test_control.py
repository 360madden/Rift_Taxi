"""Deterministic M1 driver-neutral held-input and fail-closed regression tests."""
from __future__ import annotations

from dataclasses import replace
import math
import time
import unittest

from rift_taxi.control import (
    ControlRefused, HeldInputController, LivePose, SessionBinding,
)


class Clock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


class RecordingBackend:
    """Offline fake; accepts events but has no OS or game connection."""

    def __init__(self) -> None:
        self.events: list[tuple[str, bool]] = []
        self.reject: set[tuple[str, bool]] = set()
        self.raise_on: set[tuple[str, bool]] = set()

    def write_key(self, key: str, is_down: bool) -> bool:
        self.events.append((key, is_down))
        if (key, is_down) in self.raise_on:
            raise RuntimeError("simulated backend failure")
        return (key, is_down) not in self.reject


def session() -> SessionBinding:
    return SessionBinding(
        host="LEGION", process_id=1234, start_ticks=123456789,
        executable_sha256="a" * 64, window_handle=301, actor_id="Atank",
        zone_id="SanctumWatch",
    )


def pose(clock: Clock, *, sequence: int = 1, session_id: SessionBinding | None = None,
         foreground: bool = True, yaw_verified: bool = True) -> LivePose:
    return LivePose(
        session=session_id or session(), sequence=sequence,
        observed_monotonic_s=clock(), xyz=(1.0, 2.0, 3.0),
        actor_yaw_deg=90.0, actor_yaw_verified=yaw_verified,
        # This inert fixture models independent position verification at each
        # synthetic observation. Tests can retain the old time across polls.
        foreground_verified=foreground, position_verified_monotonic_s=clock(),
        actor_yaw_verified_monotonic_s=clock(),
    )


class GateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.backend = RecordingBackend()
        self.controller = HeldInputController(
            session(), self.backend, clock=self.clock, max_pose_age_s=.20,
            max_hold_s=.40,
        )
        self.addCleanup(self.controller.close)

    def test_continuous_w_overlapping_steer_and_no_guide_release(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.clock.advance(.05)
        self.controller.apply(("W", "D"), pose(self.clock, sequence=2))
        self.clock.advance(.05)
        self.controller.apply(("W",), pose(self.clock, sequence=3))
        self.assertEqual(
            self.backend.events,
            [("W", True), ("D", True), ("D", False)],
        )
        self.assertFalse(self.controller.status.stop_latched)
        self.assertFalse(self.controller.status.game_response_verified)

    def test_direction_reversal_releases_first(self) -> None:
        self.controller.apply(("W", "D"), pose(self.clock))
        self.clock.advance(.05)
        self.controller.apply(("W", "A"), pose(self.clock, sequence=2))
        self.assertEqual(self.backend.events[-2:], [("D", False), ("A", True)])
        self.assertNotIn(("W", False), self.backend.events)

    def test_stop_latches_and_repeat_stop_is_idempotent(self) -> None:
        self.controller.apply(("W", "D"), pose(self.clock))
        status = self.controller.stop("manual")
        self.assertTrue(status.stop_latched)
        self.assertEqual(status.stop_reason, "manual")
        self.assertEqual(status.potentially_held_keys, ())
        count = len(self.backend.events)
        self.controller.stop("second-stop")
        self.assertEqual(len(self.backend.events), count)
        with self.assertRaisesRegex(ControlRefused, "STOP latched"):
            self.controller.apply(("W",), pose(self.clock, sequence=2))

    def test_malformed_stop_reason_cannot_prevent_release(self) -> None:
        class UnexpectedText(str):
            def strip(self):
                raise AssertionError("caller text hook must not run")

        # All callbacks record inert edges. No actual input is sent.
        for reason in (None, True, "", " ", " padded ", UnexpectedText("stop")):
            with self.subTest(reason=reason):
                clock, backend = Clock(), RecordingBackend()
                with HeldInputController(session(), backend, clock=clock) as gate:
                    gate.apply(("W", "D"), pose(clock))
                    with self.assertRaisesRegex(ValueError, "reason"):
                        gate.stop(reason)
                    self.assertEqual(gate.status.stop_reason, "invalid-stop-reason")
                    self.assertTrue(gate.status.stop_latched)
                    self.assertEqual(gate.status.potentially_held_keys, ())
                    self.assertEqual(backend.events,
                        [("W", True), ("D", True), ("D", False), ("W", False)])

    def test_invalid_stop_label_retries_uncertain_release(self) -> None:
        self.controller.apply(("W", "A"), pose(self.clock))
        self.backend.reject.add(("A", False))
        first = self.controller.stop("manual-stop")
        self.assertEqual(first.potentially_held_keys, ("A",))
        self.backend.reject.clear()
        with self.assertRaises(ValueError):
            self.controller.stop(None)
        self.assertEqual(self.controller.status.potentially_held_keys, ())
        self.assertEqual(self.controller.status.stop_reason, "manual-stop")
        self.assertTrue(self.controller.status.backend_release_fault_observed)

    def test_request_subclass_refused_without_iteration(self) -> None:
        invoked = []
        class CustomList(list):
            def __iter__(self):
                invoked.append(True)
                return super().__iter__()

        self.controller.apply(("W",), pose(self.clock))
        with self.assertRaisesRegex(ControlRefused, "finite collection"):
            self.controller.apply(CustomList(["W", "D"]), pose(self.clock))
        self.assertEqual(invoked, [])
        self.assertEqual(self.backend.events, [("W", True), ("W", False)])
        self.assertTrue(self.controller.status.stop_latched)

    def test_oversized_key_collection_refused_and_released(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        with self.assertRaisesRegex(ControlRefused, "exceeds bound"):
            self.controller.apply(["W"] * 4, pose(self.clock))
        self.assertEqual(self.backend.events, [("W", True), ("W", False)])
        self.assertTrue(self.controller.status.stop_latched)

    def test_builtin_request_snapshot_preserves_set_semantics(self) -> None:
        first = pose(self.clock)
        self.controller.apply(["W", "W"], first)
        self.controller.apply({"W", "D"}, first)
        self.controller.apply(frozenset(("W",)), first)
        self.assertEqual(self.backend.events,
                         [("W", True), ("D", True), ("D", False)])

    def test_lease_expiry_releases_without_steering_loop(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.clock.advance(.41)
        status = self.controller.check_expiry()
        self.assertTrue(status.stop_latched)
        self.assertEqual(status.stop_reason, "pose-expired")
        self.assertIn(("W", False), self.backend.events)

    def test_pose_expiry_dominates_lease(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.clock.advance(.21)
        self.assertEqual(self.controller.check_expiry().stop_reason, "pose-expired")

    def test_watchdog_releases_on_lost_or_unreadable_guard_before_expiry(self) -> None:
        # Frozen monotonic time rules out pose/lease timeout. The watchdog
        # must react to local process availability without renewing the lease.
        for mode in ("exited", "unreadable"):
            with self.subTest(mode=mode):
                clock, backend = Clock(), RecordingBackend()
                renewals = []
                def renew():
                    renewals.append(clock())
                    return True

                def unavailable():
                    if mode == "unreadable":
                        raise OSError("synthetic child handle unavailable")
                    return False

                backend.renew_guard = renew
                with HeldInputController(session(), backend, clock=clock) as gate:
                    gate.apply(("W", "A"), pose(clock))
                    backend.guard_available = unavailable
                    status = gate.check_expiry()
                    self.assertTrue(status.stop_latched)
                    self.assertEqual(status.potentially_held_keys, ())
                    self.assertEqual(backend.events, [
                        ("W", True), ("A", True), ("A", False), ("W", False),
                    ])
                    self.assertEqual(renewals, [100.0])
                    with self.assertRaises(ControlRefused):
                        gate.apply(("D",), pose(clock))

    def test_idle_watchdog_checks_never_latch_for_an_absent_child(self) -> None:
        # Loss matters to the watchdog once an input could be held. The
        # ordinary fresh-pose admission path owns the first DOWN decision.
        self.backend.guard_available = lambda: False
        self.assertFalse(self.controller.check_expiry().stop_latched)
        self.assertEqual(self.backend.events, [])

    def test_stale_pose_refuses_and_releases(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        stale = pose(self.clock, sequence=2)
        self.clock.advance(.25)
        with self.assertRaisesRegex(ControlRefused, "stale|pose-expired"):
            self.controller.apply(("W",), stale)
        self.assertEqual(self.controller.status.potentially_held_keys, ())

    def test_new_process_epoch_rejects_and_releases(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        different = replace(session(), start_ticks=123456790)
        with self.assertRaisesRegex(ControlRefused, "identity changed"):
            self.controller.apply(("W",), pose(self.clock, sequence=2, session_id=different))
        self.assertTrue(self.controller.status.stop_latched)

    def test_zone_or_actor_change_is_rejected(self) -> None:
        for changed in (replace(session(), zone_id="Elsewhere"),
                        replace(session(), actor_id="SomeoneElse")):
            clock, backend = Clock(), RecordingBackend()
            with HeldInputController(session(), backend, clock=clock) as gate:
                with self.assertRaisesRegex(ControlRefused, "identity changed"):
                    gate.apply(("W",), pose(clock, session_id=changed))
                self.assertEqual(backend.events, [])

    def test_focus_loss_releases_and_latches(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.clock.advance(.01)
        with self.assertRaisesRegex(ControlRefused, "foreground"):
            self.controller.apply(("W",), pose(self.clock, sequence=2, foreground=False))
        self.assertTrue(self.controller.status.stop_latched)

    def test_unqualified_actor_yaw_fails_closed(self) -> None:
        with self.assertRaisesRegex(ControlRefused, "yaw"):
            self.controller.apply(("W",), pose(self.clock, yaw_verified=False))
        self.assertEqual(self.backend.events, [])

    def test_yaw_flag_alone_cannot_authorize_down(self):
        # Older pose producers had an XYZ timestamp but no heading timestamp.
        legacy = LivePose(session(), 1, self.clock(), (1., 2., 3.), 90., True, True, self.clock())
        with self.assertRaisesRegex(ControlRefused, "yaw"):
            self.controller.apply(("W",), legacy)
        self.assertEqual(self.backend.events, [])

    def test_repolling_xyz_does_not_renew_heading(self):
        first = pose(self.clock)
        self.controller.apply(("W", "A"), first)
        self.clock.advance(.15)
        cached = replace(pose(self.clock, sequence=2),
                         actor_yaw_verified_monotonic_s=first.observed_monotonic_s)
        self.controller.apply(("W", "A"), cached)
        self.clock.advance(.06)
        status = self.controller.check_expiry()
        self.assertEqual(status.stop_reason, "yaw-evidence-expired")
        self.assertEqual(self.backend.events[-2:], [("A", False), ("W", False)])
        self.assertFalse(status.game_response_verified)

    def test_heading_evidence_has_its_own_bounded_time(self):
        for bad in (True, "100", math.nan, math.inf, -1, self.clock() + .01):
            with self.subTest(value=bad), self.assertRaisesRegex(ValueError, "actor_yaw_verified"):
                replace(pose(self.clock), actor_yaw_verified_monotonic_s=bad)
        p = replace(pose(self.clock), actor_yaw_verified_monotonic_s=0.)
        self.assertTrue(p.actor_yaw_verified_within(.25, .25))
        self.assertFalse(p.actor_yaw_verified_within(.251, .25))
        self.assertFalse(replace(p, actor_yaw_verified=False).actor_yaw_verified_within(0., .25))
        self.assertFalse(p.actor_yaw_verified_within(True, .25))

    def test_fresh_poll_cannot_reassign_or_roll_back_evidence(self):
        for changed in (
            dict(position_verified_monotonic_s=100., xyz=(7., 2., 3.)),
            dict(actor_yaw_verified_monotonic_s=100., actor_yaw_deg=91.),
            dict(position_verified_monotonic_s=99.99),
            dict(actor_yaw_verified_monotonic_s=99.99),
        ):
            clock, backend = Clock(), RecordingBackend()
            with self.subTest(changed=changed), HeldInputController(session(), backend, clock=clock) as gate:
                gate.apply(("W",), pose(clock))
                clock.advance(.05)
                with self.assertRaises(ControlRefused):
                    gate.apply(("W", "D"), replace(pose(clock, sequence=2), **changed))
                self.assertTrue(gate.status.stop_latched)
                self.assertEqual(backend.events, [("W", True), ("W", False)])

    def test_wrapped_equivalent_yaw_can_keep_its_capture_time(self):
        self.controller.apply(("W",), pose(self.clock))
        self.clock.advance(.05)
        later = replace(pose(self.clock, sequence=2), xyz=(2., 2., 3.),
                        actor_yaw_deg=-270., actor_yaw_verified_monotonic_s=100.)
        self.assertFalse(self.controller.apply(("W",), later).stop_latched)

    def test_heading_expires_during_renewal_without_sending_down(self):
        current = replace(pose(self.clock), actor_yaw_verified_monotonic_s=self.clock() - .19)
        def renew():
            self.clock.advance(.02)
            return True
        self.backend.renew_guard = renew
        with self.assertRaisesRegex(ControlRefused, "yaw"):
            self.controller.apply(("W",), current)
        self.assertEqual(self.backend.events, [])

    def test_legacy_position_without_verification_refuses_first_down(self) -> None:
        # A legacy caller supplies the original seven arguments. Its fresh
        # observation and independent yaw still cannot qualify position.
        legacy = LivePose(session(), 1, self.clock(), (1., 2., 3.), 90., True, True)
        with self.assertRaisesRegex(ControlRefused, "position"):
            self.controller.apply(("W",), legacy)
        self.assertTrue(self.controller.status.stop_latched)
        self.assertEqual(self.backend.events, [])

    def test_old_position_evidence_refuses_first_down_on_a_fresh_poll(self) -> None:
        current = replace(pose(self.clock), position_verified_monotonic_s=self.clock() - .21)
        with self.assertRaisesRegex(ControlRefused, "position"):
            self.controller.apply(("W",), current)
        self.assertEqual(self.backend.events, [])

    def test_future_position_verification_refused_within_pose_clock_tolerance(self) -> None:
        later = self.clock() + .01
        future = replace(pose(self.clock), observed_monotonic_s=later,
                         position_verified_monotonic_s=later)
        with self.assertRaisesRegex(ControlRefused, "position"):
            self.controller.apply(("W",), future)
        self.assertEqual(self.backend.events, [])

    def test_position_evidence_expires_during_guard_renewal_before_first_down(self) -> None:
        # Guard renewal blocks briefly. The pose poll and lease remain current
        # while its older independent verification crosses the age limit.
        current = replace(pose(self.clock), position_verified_monotonic_s=self.clock() - .19)
        def renew():
            self.clock.advance(.02)
            return True
        self.backend.renew_guard = renew
        with self.assertRaisesRegex(ControlRefused, "position"):
            self.controller.apply(("W",), current)
        self.assertEqual(self.backend.events, [])

    def test_final_guard_can_cancel_after_backend_admission_delays(self) -> None:
        # Model the last cancellable point before a sender inserts a DOWN.
        # A denied or failed sender remains uncertain to the controller, so
        # it attempts one recovery UP after the backend returns.
        for fault in ("source-age", "hold-boundary", "clock-rollback", "invalid-clock"):
            with self.subTest(fault=fault):
                clock, backend = Clock(), RecordingBackend()
                original = pose(clock)
                if fault == "source-age":
                    original = replace(original, position_verified_monotonic_s=clock() - .1875)
                final_checks = []

                def press_if(key, allowed, *, pose=None):
                    clock.t = {
                        "source-age": 100.125, "hold-boundary": 100.125,
                        "clock-rollback": 99.99, "invalid-clock": math.nan,
                    }[fault]
                    authorized = allowed()
                    final_checks.append((authorized, tuple(backend.events)))
                    return authorized and backend.write_key(key, True)

                backend.press_if = press_if
                hold = .125 if fault == "hold-boundary" else .5
                with HeldInputController(session(), backend, clock=clock,
                                         max_pose_age_s=.25, max_hold_s=hold) as gate:
                    with self.assertRaisesRegex(ControlRefused, "backend-press-rejected"):
                        gate.apply(("W", "D"), original)
                    self.assertEqual(final_checks, [(False, ())])
                    self.assertEqual(backend.events, [("W", False)])
                    self.assertTrue(gate.status.stop_latched)

    def test_final_guard_allows_source_at_exact_age_limit(self) -> None:
        clock, backend = Clock(), RecordingBackend()
        checked = []
        def press_if(key, allowed, *, pose=None):
            clock.t = 100.125
            checked.append(allowed())
            return checked[-1] and backend.write_key(key, True)
        backend.press_if = press_if
        with HeldInputController(session(), backend, clock=clock,
                                 max_pose_age_s=.25, max_hold_s=.5) as gate:
            current = replace(pose(clock), position_verified_monotonic_s=99.875)
            gate.apply(("W", "D"), current)
            gate.stop()
            self.assertEqual(checked, [True, True])
            self.assertEqual(backend.events, [("W", True), ("D", True), ("D", False), ("W", False)])

    def test_final_guard_receives_exact_pose_for_each_new_press(self) -> None:
        # The controller keeps W held across fresh observations. The inert
        # backend needs the current evidence when the later turn starts.
        received = []

        def press_if(key, allowed, *, pose=None):
            received.append(pose)
            return allowed() and self.backend.write_key(key, True)

        self.backend.press_if = press_if
        initial = pose(self.clock)
        self.controller.apply(("W",), initial)
        self.clock.advance(.125)
        current = pose(self.clock, sequence=2)
        self.controller.apply(("W", "D"), current)
        self.assertEqual(len(received), 2)
        self.assertIs(received[0], initial)
        self.assertIs(received[1], current)

    def test_clock_rollback_after_successful_sender_check_releases_uncertain_down(self) -> None:
        def press_if(key, allowed, *, pose=None):
            self.clock.t = 100.125
            if not allowed():
                return False
            accepted = self.backend.write_key(key, True)
            # Still later than apply() started, but earlier than the sender
            # just observed. The post-insertion check must detect this rollback.
            self.clock.t = 100.0625
            return accepted

        self.backend.press_if = press_if
        with self.assertRaisesRegex(ControlRefused, "controller-clock-invalid"):
            self.controller.apply(("W", "D"), pose(self.clock))
        self.assertTrue(self.controller.status.stop_latched)
        self.assertEqual(self.backend.events, [("W", True), ("W", False)])

    def test_repoll_does_not_reset_watchdog_position_expiry(self) -> None:
        verified_at = self.clock()
        self.controller.apply(("W",), pose(self.clock))
        self.clock.advance(.15)
        repeated = replace(pose(self.clock, sequence=2), position_verified_monotonic_s=verified_at)
        self.controller.apply(("W",), repeated)
        self.clock.advance(.06)
        status = self.controller.check_expiry()
        self.assertEqual(status.stop_reason, "position-evidence-expired")
        self.assertEqual(status.potentially_held_keys, ())
        self.assertEqual(self.backend.events, [("W", True), ("W", False)])

    def test_stationary_position_with_renewed_verification_stays_current(self) -> None:
        # An independent source can verify unchanged XYZ across several
        # age windows. Artificially requiring displacement loses this case.
        for sequence in range(1, 5):
            self.controller.apply(("W",), pose(self.clock, sequence=sequence))
            self.clock.advance(.15)
        self.assertFalse(self.controller.check_expiry().stop_latched)
        self.assertEqual(self.backend.events, [("W", True)])

    def test_position_verification_time_is_bounded_by_observation(self) -> None:
        for invalid in (True, "100", -1., math.nan, math.inf, self.clock() + .001):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "position_verified"):
                replace(pose(self.clock), position_verified_monotonic_s=invalid)

    def test_position_verification_age_predicate_is_inclusive_and_fail_closed(self) -> None:
        # Exact binary fractions make the boundary comparison independent of
        # decimal rounding. Zero is a valid timestamp on a synthetic epoch.
        origin = replace(pose(self.clock), position_verified_monotonic_s=0.)
        self.assertTrue(origin.position_verified_within(.25, .25))
        self.assertFalse(origin.position_verified_within(.251, .25))
        self.assertFalse(pose(self.clock).position_verified_within(99., .25))
        self.assertFalse(replace(origin, position_verified_monotonic_s=None).position_verified_within(0., .25))
        for now, budget in ((True, .25), (math.nan, .25), (0., math.inf), (0., -1.), (0., False)):
            with self.subTest(now=now, budget=budget):
                self.assertFalse(origin.position_verified_within(now, budget))

    def test_duplicate_sample_reuse_allowed_only_within_age(self) -> None:
        first = pose(self.clock)
        self.controller.apply(("W",), first)
        self.clock.advance(.08)
        self.controller.apply(("W",), first)
        self.assertEqual(self.backend.events, [("W", True)])
        self.clock.advance(.13)
        with self.assertRaisesRegex(ControlRefused, "stale|pose-expired"):
            self.controller.apply(("W",), first)
        self.assertTrue(self.controller.status.stop_latched)

    def test_contradictory_duplicate_sequence_fails(self) -> None:
        previous = pose(self.clock)
        self.controller.apply(("W",), previous)
        with self.assertRaisesRegex(ControlRefused, "contradictory"):
            self.controller.apply(("W",), replace(previous, xyz=(3, 4, 5)))
        self.assertEqual(self.controller.status.potentially_held_keys, ())

    def test_rollback_sequence_latches_stop(self) -> None:
        self.controller.apply(("W",), pose(self.clock, sequence=3))
        with self.assertRaisesRegex(ControlRefused, "rolled backward"):
            self.controller.apply(("W",), pose(self.clock, sequence=2))

    def test_sequence_increment_without_new_timestamp_is_rejected(self) -> None:
        self.controller.apply(("W",), pose(self.clock, sequence=1))
        with self.assertRaisesRegex(ControlRefused, "timestamp failed to advance"):
            self.controller.apply(("W",), pose(self.clock, sequence=2))
        self.assertTrue(self.controller.status.stop_latched)
        self.assertIn(("W", False), self.backend.events)

    def test_clock_future_pose_rejected_and_released(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.clock.advance(.05)
        future = replace(pose(self.clock, sequence=2), observed_monotonic_s=1000)
        with self.assertRaisesRegex(ControlRefused, "different clock"):
            self.controller.apply(("W",), future)
        self.assertTrue(self.controller.status.stop_latched)

    def test_conflicting_turns_never_sent(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        with self.assertRaisesRegex(ControlRefused, "contradictory"):
            self.controller.apply(("W", "A", "D"), pose(self.clock, sequence=2))
        self.assertNotIn(("A", True), self.backend.events)
        self.assertNotIn(("D", True), self.backend.events)

    def test_bad_keys_never_sent(self) -> None:
        with self.assertRaises(ControlRefused):
            self.controller.apply(("W", "SPACE"), pose(self.clock))
        self.assertEqual(self.backend.events, [])

    def test_failed_key_down_triggers_recovery_up_and_stop(self) -> None:
        self.backend.reject.add(("W", True))
        with self.assertRaisesRegex(ControlRefused, "backend-press-rejected"):
            self.controller.apply(("W",), pose(self.clock))
        self.assertEqual(self.backend.events, [("W", True), ("W", False)])
        self.assertEqual(self.controller.status.potentially_held_keys, ())
        self.assertTrue(self.controller.status.stop_latched)

    def test_exception_on_key_down_treated_as_uncertain(self) -> None:
        self.backend.raise_on.add(("W", True))
        with self.assertRaises(ControlRefused):
            self.controller.apply(("W",), pose(self.clock))
        self.assertEqual(self.backend.events, [("W", True), ("W", False)])

    def test_rejected_release_preserves_uncertain_key_and_stop_retries(self) -> None:
        self.controller.apply(("W", "D"), pose(self.clock))
        self.clock.advance(.01)
        self.backend.reject.add(("D", False))
        with self.assertRaisesRegex(ControlRefused, "backend-release-rejected"):
            self.controller.apply(("W", "A"), pose(self.clock, sequence=2))
        self.assertTrue(self.controller.status.backend_release_fault_observed)
        self.assertIn("D", self.controller.status.potentially_held_keys)
        self.assertNotIn(("A", True), self.backend.events)
        self.backend.reject.clear()
        self.assertEqual(self.controller.stop().potentially_held_keys, ())
        with self.assertRaises(ControlRefused):
            self.controller.apply(("W",), pose(self.clock, sequence=3))

    def test_no_fake_verification_when_all_up_accepted(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.assertFalse(self.controller.stop().game_response_verified)

    def test_close_stops_input(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.controller.close()
        self.assertEqual(self.controller.status.potentially_held_keys, ())
        with self.assertRaises(ControlRefused):
            self.controller.apply(("W",), pose(self.clock))

    def test_invalid_contract_values(self) -> None:
        with self.assertRaises(ValueError):
            replace(session(), process_id=0)
        with self.assertRaises(ValueError):
            replace(session(), executable_sha256="bad")
        with self.assertRaises(ValueError):
            replace(session(), actor_id=" ")
        with self.assertRaises(ValueError):
            replace(pose(self.clock), actor_yaw_deg=float("nan"))
        with self.assertRaises(ValueError):
            replace(pose(self.clock), observed_monotonic_s=float("inf"))
        with self.assertRaises(ValueError):
            replace(pose(self.clock), xyz=(1, math.inf, 3))
        with self.assertRaises(ValueError):
            replace(pose(self.clock), actor_yaw_verified=1)


    def test_background_watchdog_releases_without_control_loop(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.clock.advance(.25)
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and ("W", False) not in self.backend.events:
            time.sleep(.01)
        self.assertIn(("W", False), self.backend.events)
        self.assertTrue(self.controller.status.stop_latched)
        self.assertEqual(self.controller.status.stop_reason, "pose-expired")

    def test_lease_expiry_without_pose_expiry(self) -> None:
        clock, backend = Clock(), RecordingBackend()
        with HeldInputController(session(), backend, clock=clock,
                                 max_pose_age_s=.80, max_hold_s=.10) as gate:
            gate.apply(("W",), pose(clock))
            clock.advance(.11)
            result = gate.check_expiry()
            self.assertEqual(result.stop_reason, "lease-expired")
            self.assertEqual(result.potentially_held_keys, ())

    def test_string_is_not_a_movement_key_collection(self) -> None:
        with self.assertRaisesRegex(ControlRefused, "finite collection"):
            self.controller.apply("WA", pose(self.clock))
        self.assertEqual(self.backend.events, [])
        self.assertTrue(self.controller.status.stop_latched)

    def test_unbounded_iterable_not_evaluated(self) -> None:
        def bad():
            raise AssertionError("generator must never be iterated")
            yield "W"
        with self.assertRaisesRegex(ControlRefused, "finite collection"):
            self.controller.apply(bad(), pose(self.clock))
        self.assertEqual(self.backend.events, [])

    def test_pose_xyz_must_be_immutable(self) -> None:
        with self.assertRaisesRegex(ValueError, "xyz"):
            replace(pose(self.clock), xyz=[1, 2, 3])

    def test_slow_guard_cannot_authorize_a_stale_pose(self) -> None:
        def slow_renew():
            self.clock.advance(.21)
            return True
        self.backend.renew_guard = slow_renew
        with self.assertRaisesRegex(ControlRefused, "stale"):
            self.controller.apply(("W",), pose(self.clock))
        self.assertEqual(self.backend.events, [])
        self.assertTrue(self.controller.status.stop_latched)

    def test_slow_guard_cannot_resurrect_prior_lease(self) -> None:
        clock, backend = Clock(), RecordingBackend()
        with HeldInputController(session(), backend, clock=clock,
                                  max_pose_age_s=.8, max_hold_s=.10) as gate:
            gate.apply(("W",), pose(clock))
            clock.advance(.08)
            def slow_renew():
                clock.advance(.03)
                return True
            backend.renew_guard = slow_renew
            with self.assertRaisesRegex(ControlRefused, "lease-expired"):
                gate.apply(("W", "D"), pose(clock, sequence=2))
            self.assertEqual(backend.events, [("W", True), ("W", False)])
            self.assertEqual(gate.status.potentially_held_keys, ())

    def test_initial_guard_cannot_outlive_action_lease(self) -> None:
        clock, backend = Clock(), RecordingBackend()
        with HeldInputController(session(), backend, clock=clock,
                                  max_pose_age_s=.8, max_hold_s=.10) as gate:
            def slow_renew():
                clock.advance(.11)
                return True
            backend.renew_guard = slow_renew
            with self.assertRaisesRegex(ControlRefused, "action-lease-expired"):
                gate.apply(("W",), pose(clock))
            self.assertEqual(backend.events, [])

    def test_late_accepted_down_releases_and_blocks_second_down(self) -> None:
        write = self.backend.write_key
        def slow_write(key, down):
            if down:
                self.clock.advance(.21)
            return write(key, down)
        self.backend.write_key = slow_write
        with self.assertRaisesRegex(ControlRefused, "pose-expired"):
            self.controller.apply(("W", "D"), pose(self.clock))
        self.assertEqual(self.backend.events, [("W", True), ("W", False)])
        self.assertEqual(self.controller.status.potentially_held_keys, ())
        self.assertTrue(self.controller.status.stop_latched)

    def test_slow_turn_release_blocks_reversal(self) -> None:
        self.controller.apply(("W", "D"), pose(self.clock))
        self.clock.advance(.01)
        write = self.backend.write_key
        def slow_write(key, down):
            if (key, down) == ("D", False):
                self.clock.advance(.21)
            return write(key, down)
        self.backend.write_key = slow_write
        with self.assertRaisesRegex(ControlRefused, "pose-expired"):
            self.controller.apply(("W", "A"), pose(self.clock, sequence=2))
        self.assertEqual(self.backend.events, [
            ("W", True), ("D", True), ("D", False), ("W", False),
        ])
        self.assertEqual(self.controller.status.potentially_held_keys, ())

    def test_clock_rollback_and_nonfinite_release_held_keys(self) -> None:
        for invalid in (99.0, float("nan"), float("inf"), -1.0, True):
            with self.subTest(invalid=invalid):
                clock, backend = Clock(), RecordingBackend()
                with HeldInputController(session(), backend, clock=clock) as gate:
                    gate.apply(("W", "A"), pose(clock))
                    clock.t = invalid
                    status = gate.check_expiry()
                    self.assertEqual(status.stop_reason, "controller-clock-invalid")
                    self.assertEqual(status.potentially_held_keys, ())
                    self.assertEqual(backend.events[-2:], [("A", False), ("W", False)])

    def test_raising_clock_does_not_prevent_stop_or_close(self) -> None:
        for method in ("stop", "close", "check_expiry"):
            with self.subTest(method=method):
                clock, backend = Clock(), RecordingBackend()
                def read():
                    if clock.t < 0:
                        raise OSError("simulated clock failure")
                    return clock()
                with HeldInputController(session(), backend, clock=read) as gate:
                    gate.apply(("W",), pose(clock))
                    clock.t = -1
                    getattr(gate, method)()
                    self.assertEqual(backend.events, [("W", True), ("W", False)])
                    self.assertTrue(gate.status.stop_latched)
                    self.assertEqual(gate.status.potentially_held_keys, ())

    def test_background_watchdog_handles_clock_failure(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.clock.t = float("nan")
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline and ("W", False) not in self.backend.events:
            time.sleep(.01)
        self.assertIn(("W", False), self.backend.events)
        self.assertEqual(self.controller.status.stop_reason, "controller-clock-invalid")

    def test_release_exception_retains_uncertainty_until_retry(self) -> None:
        self.controller.apply(("W",), pose(self.clock))
        self.backend.raise_on.add(("W", False))
        result = self.controller.stop()
        self.assertIn("W", result.potentially_held_keys)
        self.assertTrue(result.backend_release_fault_observed)
        self.backend.raise_on.clear()
        self.assertEqual(self.controller.stop().potentially_held_keys, ())
        self.assertTrue(self.controller.status.stop_latched)


if __name__ == "__main__":
    unittest.main()
