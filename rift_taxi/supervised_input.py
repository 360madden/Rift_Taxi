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
        self._release_deadline: float | None = None

    def _accept_lease(self, status: dict | None, required_keys: tuple[str, ...]) -> bool:
        """Remember a current validated ACK only if it covers every required key."""
        if (not isinstance(status, dict) or status.get("stopped") is not False
                or status.get("gameResponseVerified") is not False or not self.supervisor.alive):
            return False
        # ExternalReleaseSupervisor validated the wire structure. All keys
        # share the same deadline. An empty ledger has no deadline.
        held = status["possibleHeld"]
        if any(key not in held for key in required_keys):
            return False
        if held and not active_release_reservation(status, held[0], time.monotonic()):
            return False
        self._release_deadline = status["deadlineMonotonicSeconds"]
        return True

    def guard_available(self) -> bool:
        """Check process liveness and the last ACK locally, even if the child stalls."""
        return (not self.failed and self.supervisor.alive
                and (self._release_deadline is None or time.monotonic() < self._release_deadline))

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

    def press_if(self, key: str, allowed: Callable[[], bool], *,
                 pose: LivePose | None = None) -> bool:
        """Check a repeatable local veto at insertion and before renewal."""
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

        # Either the lease or the independent pose can expire during Windows
        # process/focus inspection. Both checks run after it, without IPC.
        def allowed_at_insertion() -> bool:
            try:
                # The predicate can itself take time. Recheck the local ACK
                # after it returns, including when the predicate says True.
                return self.guard_available() and allowed() is True and self.guard_available()
            except Exception:
                return False

        if not self.backend.press_if(key, allowed_at_insertion, pose=pose):
            return False  # parent gate STOP still attempts the paired UP
        # Check the old deadline before any further IPC. A late sender
        # can return after the child's emergency UP. A stalled but still
        # running child must not delay our compensating UP by an IPC wait.
        after = None
        try:
            # The controller may have a shorter position age budget than
            # Windows. Recheck it before blocking on a child heartbeat.
            if allowed_at_insertion():
                after = self.supervisor.renew()
        except SupervisorUnavailable:
            pass
        if not self._accept_lease(after, self.backend.possibly_held):
            self.failed = True
            self.backend.write_key(key, False)  # best-effort late-DOWN release
            return False
        return True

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
