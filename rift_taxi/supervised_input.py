"""Composite Windows W/A/D backend with independent release-process lease.

M1 prototype, deliberately not exposed as a live CLI command. The separate
release child must ACK a key reservation BEFORE any key-down insertion, and
the normal controller must renew its lease on EVERY fresh valid pose call,
even if no input edge changes.

No game input is issued during module import. Tests inject fake SendInput and
dry-run release workers. True game-consumed input and crash/restart resilience
remain unverified.
"""
from __future__ import annotations

import ntpath
import time
from typing import Callable, Protocol

from .control import ControlRefused, LivePose, SessionBinding
from .release_supervisor import (
    ExternalReleaseSupervisor, SupervisorUnavailable, active_release_reservation,
)
from .win32_input import WindowsScanKeyBackend

_KEYS = ("W", "A", "D")


class ReleaseSupervisorProtocol(Protocol):
    pin: object
    dry_run: bool
    alive: bool
    def reserve(self, key: str) -> dict: ...
    def clear(self, key: str) -> dict: ...
    def renew(self) -> dict: ...
    def stop(self) -> dict: ...


class SupervisedKeyBackend:
    """For HeldInputController, with external release reservation per DOWN edge.

    If either channel refuses, treat the key state as uncertain and allow
    STOP to attempt release; never label an OS ACK as in-game response.
    """

    def __init__(
        self, backend: WindowsScanKeyBackend,
        supervisor: ReleaseSupervisorProtocol,
    ) -> None:
        if not isinstance(backend, WindowsScanKeyBackend) or not backend.armed:
            raise ControlRefused("explicitly armed WindowsScanKeyBackend required")
        if not isinstance(supervisor, ExternalReleaseSupervisor):
            raise ControlRefused("external release process client required")
        if not supervisor.alive:
            raise ControlRefused("external release process not running")
        s: SessionBinding = backend.session
        pin = supervisor.pin
        if (pin.pid != s.process_id or pin.start_utc_ticks != s.start_ticks
                or pin.hwnd != s.window_handle or pin.host.casefold() != s.host.casefold()
                or pin.sha256.casefold() != s.executable_sha256.casefold()
                or ntpath.normcase(pin.executable_path)
                != ntpath.normcase(backend.executable_path)):
            raise ControlRefused("external release supervisor session mismatch")
        if backend.has_native_sender and supervisor.dry_run:
            raise ControlRefused("dry-run release supervisor cannot guard real OS key insertion")
        self.backend = backend
        self.supervisor = supervisor
        self.failed = False
        self._lease: dict | None = None
        self._last_lease_clock: float | None = None

    def _current(self, status: dict | None) -> bool:
        # Empty ledgers do not have a deadline. Never let a clock rollback
        # make an earlier reservation appear current during sender admission.
        if status is None or not status["possibleHeld"]:
            return True
        try:
            now = time.monotonic()
        except Exception:
            return False
        if (not active_release_reservation(status, status["possibleHeld"][0], now)
                or self._last_lease_clock is not None and now < self._last_lease_clock):
            return False
        # The caller may be suspended after the transport validated the
        # heartbeat. Confirm continuous coverage at the point of local use.
        previous = self._lease
        if (previous is not None and previous is not status and previous["possibleHeld"]
                and now >= previous["deadlineMonotonicSeconds"]):
            return False
        self._last_lease_clock = now
        return True

    def _accept_lease(self, status: dict | None, required_keys: tuple[str, ...]) -> bool:
        """Remember a current validated ACK only if it covers every required key."""
        if (not isinstance(status, dict) or status.get("stopped") is not False
                or status.get("gameResponseVerified") is not False or not self.supervisor.alive):
            return False
        # ExternalReleaseSupervisor validated the wire structure. All keys
        # share the same deadline. An empty ledger has no deadline.
        held = status["possibleHeld"]
        if any(key not in held for key in required_keys) or not self._current(status):
            return False
        self._lease = status
        return True

    def guard_available(self) -> bool:
        """Check process liveness and the last ACK locally, even if the child stalls."""
        return not self.failed and self.supervisor.alive and self._current(self._lease)

    def renew_guard(self) -> bool:
        """Called on every fresh pose by HeldInputController, even W held."""
        if not self.backend.armed or not self.guard_available():
            self.failed = True
            return False
        try:
            state = self.supervisor.renew()
        except SupervisorUnavailable:
            self.failed = True
            return False
        # A stalled reply can outlive its own deadline. An idle child has no
        # reserved keys or deadline, so it is valid on the first pose.
        if not self._accept_lease(state, self.backend.possibly_held):
            self.failed = True
            return False
        return True

    def press_if(self, key: str, allowed: Callable[[], bool], *, pose: LivePose | None = None) -> bool:
        """Pass one current pose to the sender. Direct callers retain the original arm deadline."""
        if type(key) is not str or key not in _KEYS or not callable(allowed):
            return False
        if not self.backend.armed or not self.guard_available():
            self.failed = True
            return False
        try:
            reserved = self.supervisor.reserve(key)
        except SupervisorUnavailable:
            self.failed = True
            return False
        if not self._accept_lease(reserved, (*self.backend.possibly_held, key)):
            self.failed = True
            return False

        # The synchronous veto can take time or invalidate the reservation.
        # Check the same ACK on both sides of the callback, without IPC.
        def permitted(ack: dict) -> bool:
            try:
                return (self._lease is ack and self.guard_available() and allowed() is True
                        and self._lease is ack and self.guard_available())
            except Exception:
                return False

        if not self.backend.press_if(key, lambda: permitted(reserved), pose=pose):
            self.failed = True
            return False  # parent gate STOP still attempts the paired UP

        # A late DOWN can finish after the child's emergency UP. Recheck the
        # request before waiting on IPC, then again when the reply arrives.
        try:
            if permitted(reserved):
                after = self.supervisor.renew()
                if self._accept_lease(after, self.backend.possibly_held) and permitted(after):
                    return True
        except SupervisorUnavailable:
            pass
        self.failed = True
        self.backend.write_key(key, False)  # best-effort late-DOWN release
        return False

    def write_key(self, key: str, is_down: bool) -> bool:
        if type(key) is not str or key not in _KEYS or type(is_down) is not bool:
            return False
        if is_down:
            return self.press_if(key, lambda: True)

        # Key-up must remain available even after lease failure/focus loss.
        # The child forgets uncertainty ONLY after accepted OS key-up.
        inserted = self.backend.write_key(key, False) is True
        if not inserted:
            return False
        try:
            clear = self.supervisor.clear(key)
        except SupervisorUnavailable:
            self.failed = True
            return False
        if (not self._accept_lease(clear, self.backend.possibly_held)
                or key in clear["possibleHeld"]):
            self.failed = True
            return False
        return True

    def stop(self) -> None:
        self.failed = True
        self.backend.disarm()
        try:
            self.supervisor.stop()
        except SupervisorUnavailable:
            pass  # independent TTL/EOF path still attempts child key-up
