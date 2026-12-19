"""Taxi-owned, driver-neutral live control gate (M1 pre-hardware slice).

This module deliberately does not select a RIFT process or inject Windows input.
A future native pose reader and independently tested, bounded OS backend must be
connected before any live-control claim. The recording tests exercise decisions,
not game-consumed keys or real player motion.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
import threading
import time
from typing import Callable, Iterable, Protocol

_ORDER = ("W", "A", "D")
_SHA256 = re.compile(r"[0-9a-fA-F]{64}\Z")


class ControlRefused(RuntimeError):
    """A session, telemetry, input, or latched STOP gate rejected control."""


def _positive_int(value: int, name: str) -> None:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


def _nonempty(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be nonempty trimmed text")


def _finite(value: float, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be finite")
    try:
        x = float(value)
    except (OverflowError, ValueError) as error:
        raise ValueError(f"{name} must be finite") from error
    if not math.isfinite(x):
        raise ValueError(f"{name} must be finite")


@dataclass(frozen=True)
class SessionBinding:
    """Exact-client/actor identity supplied by a *future verified* reader.

    start_ticks is the operating system's process-creation identity, not a
    reusable PID alone. window_handle and actor_id must be freshly qualified.
    """

    host: str
    process_id: int
    start_ticks: int
    executable_sha256: str
    window_handle: int
    actor_id: str
    zone_id: str

    def __post_init__(self) -> None:
        for field in ("host", "actor_id", "zone_id"):
            _nonempty(getattr(self, field), field)
        for field in ("process_id", "start_ticks", "window_handle"):
            _positive_int(getattr(self, field), field)
        if not isinstance(self.executable_sha256, str) or not _SHA256.fullmatch(self.executable_sha256):
            raise ValueError("executable_sha256 must be 64 hex digits")


@dataclass(frozen=True)
class LivePose:
    """One observation and the evidence supplied by its same-session producer.

    position_verified_monotonic_s is the conservative time in host monotonic
    seconds when a trusted source independently verified the complete supplied
    XYZ for this actor and session. Use the earliest plausible verification
    time if it is bracketed. A recent host poll or a change in coordinate
    storage alone cannot establish that time. Legacy and candidate producers
    omit the field. Independent verification can renew it for stationary XYZ.

    actor_yaw_verified_monotonic_s separately dates the actor body heading.
    The flag records source qualification. Neither a newer XYZ sample nor
    fresh camera orientation can renew an earlier body heading.
    """

    session: SessionBinding
    sequence: int
    observed_monotonic_s: float
    xyz: tuple[float, float, float]
    actor_yaw_deg: float
    actor_yaw_verified: bool
    foreground_verified: bool
    position_verified_monotonic_s: float | None = None
    actor_yaw_verified_monotonic_s: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.session, SessionBinding):
            raise ValueError("session must be a SessionBinding")
        _positive_int(self.sequence, "sequence")
        _finite(self.observed_monotonic_s, "observed_monotonic_s")
        if self.observed_monotonic_s < 0:
            raise ValueError("observed_monotonic_s cannot be negative")
        for name, verified in (
            ("position_verified_monotonic_s", self.position_verified_monotonic_s),
            ("actor_yaw_verified_monotonic_s", self.actor_yaw_verified_monotonic_s),
        ):
            if verified is not None:
                _finite(verified, name)
                if not 0 <= verified <= self.observed_monotonic_s:
                    raise ValueError(f"{name} must be between zero and observation time")
        if not isinstance(self.xyz, tuple) or len(self.xyz) != 3:
            raise ValueError("xyz must contain X/Y/Z")
        for axis, value in zip("xyz", self.xyz):
            _finite(value, axis)
        _finite(self.actor_yaw_deg, "actor_yaw_deg")
        if type(self.actor_yaw_verified) is not bool or type(self.foreground_verified) is not bool:
            raise ValueError("qualification flags must be bool")

    def position_verified_within(self, now: float, max_age_s: float) -> bool:
        """Return whether independent XYZ evidence is current at host monotonic `now`.

        The age window includes both endpoints. Missing evidence, an invalid
        clock or budget, or verification in the future cannot authorize input.
        """
        return self._within(self.position_verified_monotonic_s, now, max_age_s)

    def actor_yaw_verified_within(self, now: float, max_age_s: float) -> bool:
        """Only a separately qualified and dated actor heading is current."""
        return self.actor_yaw_verified and self._within(
            self.actor_yaw_verified_monotonic_s, now, max_age_s)

    @staticmethod
    def _within(verified: float | None, now: float, max_age_s: float) -> bool:
        try:
            _finite(now, "now")
            _finite(max_age_s, "max_age_s")
        except ValueError:
            return False
        return verified is not None and 0 <= now - verified <= max_age_s


class KeyBackend(Protocol):
    """Synchronous bounded insertion only. True means *backend accepted*.

    Insertion is NOT a verified in-game key transition. Production must supply
    an independently supervised, tested Windows-specific implementation.
    A supervised backend may also provide guard_available() to report local
    release-child liveness. This watchdog hook must return promptly, without
    issuing an IPC request or extending either the child or parent lease.
    A backend with blocking admission may implement press_if(key, allowed, *,
    pose=None). For each DOWN the controller supplies the exact current LivePose
    so the backend can validate it against its own binding and age limits.
    The backend must call allowed() synchronously at its last cancellable point
    before insertion, require True, and discard the callback on return. UP
    always uses write_key and remains available even when admission has expired.
    """

    def write_key(self, key: str, is_down: bool) -> bool: ...


@dataclass(frozen=True)
class KeyEdge:
    at_monotonic_s: float
    key: str
    is_down: bool
    backend_accepted: bool


@dataclass(frozen=True)
class ControlStatus:
    stop_latched: bool
    stop_reason: str | None
    potentially_held_keys: tuple[str, ...]
    last_pose_sequence: int | None
    backend_release_fault_observed: bool
    game_response_verified: bool = False


class HeldInputController:
    """In-process exclusive W/A/D state with fail-closed, timed release.

    A watchdog thread checks lease/pose expiry independently of a normal
    steering loop. Backends MUST return promptly; Python threads cannot
    rescue a blocked foreign driver or assert RIFT consumed a release.
    Exactly one controller per process is assumed here; cross-process
    exclusion, current native telemetry and Windows injection are not built.
    STOP is latched for the lifetime of the controller; rearm requires a new
    exact-identity controller and fresh pose qualification.
    """

    def __init__(
        self,
        session: SessionBinding,
        backend: KeyBackend,
        *,
        max_pose_age_s: float = 0.35,
        max_hold_s: float = 0.50,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not isinstance(session, SessionBinding):
            raise ValueError("session must be a SessionBinding")
        if not callable(getattr(backend, "write_key", None)):
            raise ValueError("backend must provide write_key")
        for label, limit in (("max_pose_age_s", max_pose_age_s), ("max_hold_s", max_hold_s)):
            _finite(limit, label)
            if not 0.02 <= limit <= 5.0:
                raise ValueError(f"{label} must be between 0.02 and 5 seconds")
        if not callable(clock):
            raise ValueError("clock must be callable")
        self.session = session
        self._backend = backend
        self._clock = clock
        self._pose_age = float(max_pose_age_s)
        self._hold_s = float(max_hold_s)
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._closed = False
        self._stop_latched = False
        self._stop_reason: str | None = None
        # A rejected or exceptional DOWN is also potentially held until UP accepted.
        self._potentially_held: set[str] = set()
        self._last_pose: LivePose | None = None
        self._lease_deadline: float | None = None
        self._last_clock: float | None = None
        self._release_fault = False
        self._edges: list[KeyEdge] = []
        self._thread = threading.Thread(
            target=self._watch, name="RiftTaxiInputWatchdog", daemon=True
        )
        self._thread.start()

    def __enter__(self) -> "HeldInputController":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def events(self) -> tuple[KeyEdge, ...]:
        with self._lock:
            return tuple(self._edges)

    @property
    def status(self) -> ControlStatus:
        with self._lock:
            return ControlStatus(
                stop_latched=self._stop_latched,
                stop_reason=self._stop_reason,
                potentially_held_keys=tuple(k for k in _ORDER if k in self._potentially_held),
                last_pose_sequence=self._last_pose.sequence if self._last_pose else None,
                backend_release_fault_observed=self._release_fault,
            )

    def _write_edge(self, key: str, down: bool, now: float,
                    allowed: Callable[[], bool] | None = None, *, pose: LivePose | None = None) -> bool:
        if down:
            # Assume uncertainty before attempting DOWN, including exceptions.
            self._potentially_held.add(key)
        try:
            press_if = getattr(self._backend, "press_if", None) if down else None
            if press_if is None:
                accepted = self._backend.write_key(key, down) is True
            else:
                accepted = allowed is not None and pose is not None and press_if(key, allowed, pose=pose) is True
        except Exception:
            accepted = False
        self._edges.append(KeyEdge(now, key, down, accepted))
        if not down:
            if accepted:
                self._potentially_held.discard(key)
            else:
                self._release_fault = True
        return accepted

    def _release_all(self, now: float) -> None:
        # Attempt EVERY key even if one release fails; retain unsuccessful keys.
        for key in ("A", "D", "W"):
            if key in self._potentially_held:
                self._write_edge(key, False, now)
        self._lease_deadline = None

    def _stop_locked(self, reason: str, now: float) -> None:
        if not self._stop_latched:
            self._stop_reason = reason
        self._stop_latched = True
        self._release_all(now)
        self._wake.set()

    def _read_clock_locked(self) -> float:
        """Record each valid sample, including checks made inside the sender."""
        try:
            raw = self._clock()
            _finite(raw, "controller clock")
            now = float(raw)
            if now < 0 or (self._last_clock is not None and now < self._last_clock):
                raise ValueError("controller clock moved backward or negative")
        except Exception as error:
            raise ControlRefused("controller-clock-invalid") from error
        self._last_clock = now
        return now

    def _stop_time_locked(self) -> float:
        # A clock failure must never prevent a key-up attempt. The fallback
        # is the last valid audit timestamp, not a fresh observation.
        try:
            return self._read_clock_locked()
        except ControlRefused:
            return self._last_clock if self._last_clock is not None else 0.0

    def _watch_expiry_locked(self) -> None:
        if self._stop_latched:
            return
        try:
            now = self._read_clock_locked()
        except ControlRefused as error:
            self._stop_locked(str(error), self._last_clock if self._last_clock is not None else 0.0)
            return
        self._expire_locked(now)
        if self._stop_latched or not self._potentially_held:
            return
        # If steering stalls, child exit can precede both timeouts. Poll only
        # local availability here; renewing would hide the missing pose stream.
        try:
            available = getattr(self._backend, "guard_available", None)
            if available is None or available() is True:
                return
        except Exception:
            # An unavailable process handle is also a loss of release coverage.
            pass
        self._stop_locked("external release guard unavailable", now)

    def stop(self, reason: str = "explicit-stop") -> ControlStatus:
        """Latch STOP and retry uncertain releases, even with bad metadata.

        The reason is diagnostic text, not authorization for release.
        Preserve the ValueError contract for invalid labels, but only
        raise after making the unconditional release attempt. Never run
        a caller-defined str subclass method during emergency handling.
        """
        with self._lock:
            invalid = (type(reason) is not str or not reason.strip()
                       or reason != reason.strip())
            self._stop_locked("invalid-stop-reason" if invalid else reason,
                              self._stop_time_locked())
            if invalid:
                raise ValueError("reason must be nonempty trimmed text")
            return self.status

    def _expire_locked(self, now: float) -> None:
        if self._stop_latched or not self._potentially_held:
            return
        if self._last_pose is None or now - self._last_pose.observed_monotonic_s > self._pose_age:
            self._stop_locked("pose-expired", now)
        elif not self._last_pose.position_verified_within(now, self._pose_age):
            self._stop_locked("position-evidence-expired", now)
        elif not self._last_pose.actor_yaw_verified_within(now, self._pose_age):
            self._stop_locked("yaw-evidence-expired", now)
        elif self._lease_deadline is None or now >= self._lease_deadline:
            self._stop_locked("lease-expired", now)

    def check_expiry(self) -> ControlStatus:
        """Deterministic expiry check, also used by the watchdog thread."""
        with self._lock:
            self._watch_expiry_locked()
            return self.status

    def _watch(self) -> None:
        while True:
            self._wake.wait(0.025)
            self._wake.clear()
            with self._lock:
                if self._closed:
                    return
                self._watch_expiry_locked()

    def _validate_pose(self, pose: LivePose, now: float) -> None:
        if not isinstance(pose, LivePose):
            raise ControlRefused("native pose missing/invalid")
        if pose.session != self.session:
            raise ControlRefused("process/window/actor/zone identity changed")
        if not pose.actor_yaw_verified:
            raise ControlRefused("actor yaw is not independently qualified")
        if not pose.foreground_verified:
            raise ControlRefused("target window foreground not verified")
        age = now - pose.observed_monotonic_s
        if age < -0.05 or age > self._pose_age:
            raise ControlRefused("pose is stale or from a different clock")
        if not pose.position_verified_within(now, self._pose_age):
            raise ControlRefused("independent position verification missing or outside its age limit")
        if not pose.actor_yaw_verified_within(now, self._pose_age):
            raise ControlRefused("independent actor yaw verification missing or outside its age limit")
        if self._last_pose is not None:
            previous = self._last_pose
            if pose.sequence < previous.sequence:
                raise ControlRefused("pose sequence rolled backward")
            if pose.sequence == previous.sequence and pose != previous:
                raise ControlRefused("contradictory duplicate pose sequence")
            if (pose.sequence > previous.sequence
                    and pose.observed_monotonic_s <= previous.observed_monotonic_s):
                raise ControlRefused("pose timestamp failed to advance")
            # A producer can independently refresh just one measurement.
            # A repeated source time must still describe the same measurement.
            # Compare yaw modulo a full turn so -180 and +180 agree.
            for name, prior, current, same in (
                ("position", previous.position_verified_monotonic_s,
                 pose.position_verified_monotonic_s, previous.xyz == pose.xyz),
                ("actor yaw", previous.actor_yaw_verified_monotonic_s,
                 pose.actor_yaw_verified_monotonic_s,
                 previous.actor_yaw_deg % 360 == pose.actor_yaw_deg % 360),
            ):
                if prior is None or current is None or current < prior:
                    raise ControlRefused(f"{name} verification time moved backward")
                if current == prior and not same:
                    raise ControlRefused(f"{name} changed without newer verification")

    def _check_action_time_locked(self, pose: LivePose, deadline: float) -> float:
        now = self._read_clock_locked()
        # Do not resurrect a prior held-key lease while waiting for a guard,
        # and do not start another edge after this request's own deadline.
        self._expire_locked(now)
        if self._stop_latched:
            raise ControlRefused(f"STOP latched: {self._stop_reason}")
        self._validate_pose(pose, now)
        if now >= deadline:
            raise ControlRefused("action-lease-expired")
        return now

    def apply(self, requested_keys: Iterable[str], pose: LivePose) -> ControlStatus:
        """Set desired W/A/D set, releasing obsolete keys BEFORE pressing new.

        Continuous W is preserved while turning. Source, time and ownership
        checks precede every new input. Any failure latches STOP and attempts
        release; no automatic rearm.
        """
        with self._lock:
            if self._stop_latched or self._closed:
                raise ControlRefused(f"STOP latched: {self._stop_reason}")
            try:
                now = self._read_clock_locked()
                self._expire_locked(now)
                if self._stop_latched:
                    raise ControlRefused(f"STOP latched: {self._stop_reason}")
                deadline = now + self._hold_s
                # Reject strings, unbounded generators and custom iterables, even
                # if they happen to contain valid characters. Never let malformed
                # steering requests leave previously held keys active.
                if type(requested_keys) not in (list, tuple, set, frozenset):
                    raise ControlRefused("requested movement keys must be a finite collection")
                # W/A/D has at most three entries. Bound work before taking
                # a single immutable snapshot, then validate that snapshot
                # rather than iterating caller-owned mutable state twice.
                if len(requested_keys) > len(_ORDER):
                    raise ControlRefused("requested movement key collection exceeds bound")
                snapshot = tuple(requested_keys)
                if len(snapshot) > len(_ORDER):
                    raise ControlRefused("requested movement key collection exceeds bound")
                if any(type(key) is not str or key not in _ORDER for key in snapshot):
                    raise ControlRefused("unsupported movement key")
                desired = set(snapshot)
                if "A" in desired and "D" in desired:
                    raise ControlRefused("invalid or contradictory movement keys")
                self._validate_pose(pose, now)
                # Optional external release supervisor must renew even when W
                # stays held and no new input edge is generated. Failure
                # latches STOP and initiates release through both channels.
                renew = getattr(self._backend, "renew_guard", None)
                if renew is not None and (not callable(renew) or renew() is not True):
                    raise ControlRefused("external release lease unavailable")
                now = self._check_action_time_locked(pose, deadline)
                self._last_pose = pose
                # Establish a finite deadline before attempting any DOWN.
                self._lease_deadline = deadline

                def press_allowed() -> bool:
                    # Called while the synchronous backend may own its own input
                    # or release lock. Never release, renew or call it recursively.
                    try:
                        # A successful check advances the time floor. Otherwise
                        # a rollback inside the sender could evade the next read.
                        at_sender = self._read_clock_locked()
                        self._validate_pose(pose, at_sender)
                    except ControlRefused:
                        return False
                    return (not self._stop_latched and not self._closed
                            and self._last_pose is pose and self._lease_deadline == deadline
                            and at_sender < deadline)

                # Release obsolete inputs before allowing any new direction.
                for key in ("A", "D", "W"):
                    if key in self._potentially_held and key not in desired:
                        now = self._check_action_time_locked(pose, deadline)
                        if not self._write_edge(key, False, now):
                            raise ControlRefused("backend-release-rejected")
                        self._check_action_time_locked(pose, deadline)
                for key in _ORDER:
                    if key in desired and key not in self._potentially_held:
                        now = self._check_action_time_locked(pose, deadline)
                        if not self._write_edge(key, True, now, press_allowed, pose=pose):
                            raise ControlRefused("backend-press-rejected")
                        # A slow accepted DOWN is still uncertain until it has
                        # been released when its pose/lease became stale.
                        self._check_action_time_locked(pose, deadline)
                self._check_action_time_locked(pose, deadline)
                self._lease_deadline = deadline if self._potentially_held else None
                self._wake.set()
                return self.status
            except Exception as error:
                # Validation, driver and time faults all latch STOP. Even a
                # broken clock cannot prevent release of uncertain keys.
                if not self._stop_latched:
                    self._stop_locked(str(error), self._stop_time_locked())
                raise ControlRefused(str(error)) from error

    def close(self) -> None:
        with self._lock:
            self._stop_locked("controller-closed", self._stop_time_locked())
            self._closed = True
            self._wake.set()
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=1)
