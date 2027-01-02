"""Bounded A/D turn and W-only *calibration probes*, separate from Taxi navigation.

Purpose: learn whether current native yaw and actor matrix candidates respond
to one short physical turn or forward pulse. It NEVER runs route navigation.

The production WindowsScanKeyBackend still requires independently qualified
LivePose. This diagnostic does not fake one. It requires exact OS PID/epoch/
exe/hash/HWND, source-owned self actor, a current scene-image SHA and a live
external release-only child before attempting any physical key DOWN.
Both pulse types renew that child's monotonic lease after the final identity
and key checks. Parent-side checks bound the requested hold and can release
on a late sender return. They cannot interrupt a blocked OS insertion.
"""
from __future__ import annotations

import math
import ntpath
from pathlib import Path
import re
import time
from typing import Callable, Protocol

from .key_observation import Win32KeySnapshot, validate_key_snapshot
from .native_capture import capture_native_candidate
from .owned_havok import HAVOK_BUILD, verify_owned_havok
from .release_supervisor import (
    ExternalReleaseSupervisor, ReleaseLeasePin, SupervisorUnavailable,
    active_release_reservation,
)
from .win32_identity import DesktopCandidate, inspect_desktop
from .win32_input import Win32ScanSender
from .zone_correlation import _pinned_json

_SHA = re.compile(r"[0-9a-fA-F]{64}\Z")
_RELEASE_LEASE_TTL_S = .6


class TurnProbeRefused(RuntimeError):
    """A bounded physical turn could not retain admission or release proof."""


class _DryRunSender:
    """Test-mode sink, never linked to user32 SendInput."""

    def send(self, key: str, is_down: bool) -> bool:
        return True


def _identity(pin: ReleaseLeasePin, inspect: Callable) -> DesktopCandidate:
    candidate = inspect(
        pin.pid, expected_executable_path=pin.executable_path,
        expected_executable_sha256=pin.sha256,
        expected_start_utc_ticks=pin.start_utc_ticks,
        expected_window_handle=pin.hwnd, expected_host=pin.host,
        require_foreground=True,
    )
    if (not isinstance(candidate, DesktopCandidate)
            or not candidate.foreground or candidate.pid != pin.pid
            or candidate.start_utc_ticks != pin.start_utc_ticks
            or candidate.window_handle != pin.hwnd
            or candidate.host.casefold() != pin.host.casefold()
            or candidate.executable_sha256.casefold() != pin.sha256.casefold()
            or ntpath.normcase(candidate.executable_path)
            != ntpath.normcase(pin.executable_path)):
        raise TurnProbeRefused("exact foreground RIFT process admission refused")
    return candidate


def _capture(pin: ReleaseLeasePin, expected_owner_key: int, read: Callable, *,
             expected_binding: dict | None = None) -> dict:
    """Acquire a new observation with source timing for any binding comparison.

    Historical addresses only serve as comparison values for the live chain.
    """
    data = read(
        pid=pin.pid, start_utc_ticks=pin.start_utc_ticks,
        executable_path=pin.executable_path,
        executable_sha256=pin.sha256, window_handle=pin.hwnd, host=pin.host,
        include_matrix_candidate=True,
        **({"include_owned_havok_candidate": True} if expected_binding is not None else {}),
    )
    sample = _probe_candidate(data, pin, expected_owner_key, expected_binding is not None)
    if expected_binding is not None and sample["ownedHavokEvidence"]["binding"] != expected_binding:
        raise TurnProbeRefused("player Havok binding changed since forward preflight")
    return sample


def _probe_candidate(data: dict, pin: ReleaseLeasePin, expected_owner_key: int,
                     require_binding: bool, *, allow_legacy_binding_timing: bool = False) -> dict:
    """Validate candidate identity and evidence, including binding read bounds.

    Source times are monotonic seconds from the native reader. A saved preflight
    can identify the expected binding even if it predates the read start field.
    Only the fresh pre-DOWN capture can meet the age check at key insertion.
    """
    if not isinstance(data, dict) or data.get("schema") != "taxi.native-candidate/1" \
            or data.get("status") != "candidate-only":
        raise TurnProbeRefused("native turn probe source is not an unqualified candidate")
    process, sample, evidence, matrices = (
        data.get("process"), data.get("candidate"),
        data.get("evidence"), data.get("matrixEvidence"),
    )
    if not all(isinstance(part, dict) for part in (process, sample, evidence, matrices)):
        raise TurnProbeRefused("native turn probe report missing source evidence")
    if (type(process.get("pid")) is not int or process["pid"] != pin.pid
            or type(process.get("startUtcTicks")) is not int
            or process["startUtcTicks"] != pin.start_utc_ticks
            or type(process.get("windowHandle")) is not int
            or process["windowHandle"] != pin.hwnd
            or not isinstance(process.get("host"), str)
            or process["host"].casefold() != pin.host.casefold()
            or not isinstance(process.get("onDiskExecutableSha256"), str)
            or process["onDiskExecutableSha256"].casefold() != pin.sha256.casefold()
            or not isinstance(process.get("executablePath"), str)
            or ntpath.normcase(process["executablePath"]) != ntpath.normcase(pin.executable_path)
            or not isinstance(sample.get("ownerKeyDecimal"), str)
            or sample["ownerKeyDecimal"] != str(expected_owner_key)
            or evidence.get("actorHeadingQualified") is not False
            or evidence.get("passivePositionFreshnessQualified") is not False
            or evidence.get("liveInGameResponseVerified") is not False
            or evidence.get("inputSent") is not False
            or matrices.get("actorHeadingQualified") is not False):
        raise TurnProbeRefused("native turn probe actor, session or qualification changed")
    xyz = sample.get("xyz")
    yaw = sample.get("playerSystemBearingDegrees")
    matrix_angle = matrices.get("actorPlanarAngleDegreesCandidate")
    if (not isinstance(xyz, list) or len(xyz) != 3
            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) for v in xyz)
            or isinstance(yaw, bool) or not isinstance(yaw, (int, float))
            or not math.isfinite(yaw)
            or matrix_angle is None or isinstance(matrix_angle, bool)
            or not isinstance(matrix_angle, (int, float))
            or not math.isfinite(matrix_angle)):
        raise TurnProbeRefused("native turn probe XYZ or angle candidates unavailable")
    havok = None
    has_read_start = "nativeReadStartMonotonicSeconds" in sample
    read_start = sample.get("nativeReadStartMonotonicSeconds")
    observed = sample.get("observationMonotonicSeconds")
    if require_binding:
        if (process.get("foregroundAtStartAndEnd") is not True
                or evidence.get("ownedHavokEvidenceRequested") is not True):
            raise TurnProbeRefused("foreground-bracketed owned Havok preflight evidence required")
        if has_read_start or not allow_legacy_binding_timing:
            # Exact int/float types exclude bool and coercible strings. A JSON
            # integer can also exceed the range of the monotonic float clock.
            try:
                valid_read_bounds = (
                    type(read_start) in (int, float) and type(observed) in (int, float)
                    and math.isfinite(read_start) and math.isfinite(observed)
                    and 0 <= read_start <= observed
                )
            except OverflowError:
                valid_read_bounds = False
            if not valid_read_bounds:
                raise TurnProbeRefused("invalid forward binding native read timing")
        try:
            havok = verify_owned_havok(pin.sha256, data.get("ownedHavokEvidence"))
        except (ValueError, TypeError) as error:
            raise TurnProbeRefused("invalid forward probe Havok binding: " + str(error)) from error
    return {
        "ownerKeyDecimal": str(expected_owner_key),
        "xyzCandidate": list(xyz),
        "playerSystemBearingDegreesCandidate": yaw,
        "actorMatrixPlanarAngleDegreesCandidate": matrix_angle,
        "observedMonotonicSeconds": observed,
        **({"nativeReadStartMonotonicSeconds": read_start} if has_read_start else {}),
        "actorHeadingVerified": False,
        "passivePositionFreshnessVerified": False,
        **({"ownedHavokEvidence": havok} if havok is not None else {}),
    }


def _wrap(delta: float) -> float:
    return (delta + 180) % 360 - 180


def _qualified_hold_time(lease: dict, key: str, now: float, down_at: float,
                         earliest: float) -> bool:
    """Validate a held sample or UP timestamp in parent monotonic seconds.

    The 40–350 ms measured pulse window comes from forward_bearing._check_action.
    The 600 ms independent release TTL is a recovery deadline. It does not
    qualify the duration of a calibration. The caller supplies the earliest
    allowed timestamp to reject a premature wake or a rollback during sampling.
    """
    return (active_release_reservation(lease, key, now) and now >= earliest
            and .040 <= now - down_at <= .350)


def _run_calibration_probe(
    *, probe_kind: str, pin: ReleaseLeasePin, expected_owner_key: int,
    key: str, hold_ms: int = 100, audit_path: str,
    scene_image_sha256: str | None = None,
    binding_report: str | Path | None = None, binding_sha256: str | None = None,
    dry_run: bool = True,
    inspect: Callable = inspect_desktop,
    capture: Callable = capture_native_candidate,
    key_factory: Callable = Win32KeySnapshot,
    sender_factory: Callable = Win32ScanSender,
    release_start: Callable = ExternalReleaseSupervisor.start_turn_probe,
    clock: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict:
    """One strictly scoped W/A/D diagnostic pulse, always attempts UP.

    Dry-run is the default. In physical mode an actual JPEG/PNG source SHA is
    required for the already inspected open-ground scene. The image must be
    independently reviewed; this function checks only the receipt format.
    """
    if not isinstance(pin, ReleaseLeasePin):
        raise ValueError("ReleaseLeasePin required")
    if type(expected_owner_key) is not int or expected_owner_key <= 0:
        raise ValueError("explicit positive self owner key required")
    if probe_kind not in ("turn", "forward"):
        raise ValueError("unknown calibration probe kind")
    permitted = ("A", "D") if probe_kind == "turn" else ("W",)
    if type(key) is not str or key not in permitted:
        raise ValueError("only A or D is permitted in the calibration probe" if probe_kind == "turn"
                         else "forward calibration permits W only")
    if type(hold_ms) is not int or not 60 <= hold_ms <= 160:
        raise ValueError("single diagnostic hold must be 60..160 ms")
    if type(dry_run) is not bool:
        raise ValueError("dry_run must be bool")
    if not isinstance(audit_path, str) or not audit_path.strip():
        raise ValueError("new audit path required")
    audit = Path(audit_path)
    if audit.exists() or not audit.parent.is_dir():
        raise ValueError("audit path must be new and its parent must exist")
    if not dry_run and (
            not isinstance(scene_image_sha256, str) or not _SHA.fullmatch(scene_image_sha256)):
        raise ValueError("physical probe requires an independently reviewed current-scene SHA-256")
    if not all(callable(x) for x in (
            inspect, capture, key_factory, sender_factory,
            release_start, clock, sleeper)):
        raise ValueError("turn probe dependencies must be callable")

    # A reconnect on build 1179 preserved even the exact process, player key
    # and world address. Compare the complete binding from the separate
    # preflight associated with the reviewed scene. Never read game memory
    # using the historical addresses in this file.
    expected_binding = None
    binding_source = None
    if binding_report is not None or binding_sha256 is not None:
        if binding_report is None or binding_sha256 is None:
            raise ValueError("forward binding report and SHA-256 must be supplied together")
        original, binding_source = _pinned_json(binding_report, binding_sha256, "forward binding")
        preflight = _probe_candidate(original, pin, expected_owner_key, True,
                                     allow_legacy_binding_timing=True)
        expected_binding = preflight["ownedHavokEvidence"]["binding"]
    elif probe_kind == "forward" and not dry_run and pin.sha256.lower() == HAVOK_BUILD:
        raise ValueError("physical build-1179 W requires a pinned owned Havok binding report")

    _identity(pin, inspect)
    key_reader = key_factory()
    if any(validate_key_snapshot(key_reader.snapshot()).values()):
        raise TurnProbeRefused("W/A/D key already down before turn probe")
    before = _capture(pin, expected_owner_key, capture, expected_binding=expected_binding)
    _identity(pin, inspect)
    sender = _DryRunSender() if dry_run else sender_factory()
    physical_down = None
    physical_up = None
    down_at = None
    up_at = None
    up_returned_at = None
    sampled_down = None
    clear_observed = False
    release_state = None
    pre_down = None
    with release_start(
        pin, ttl_s=_RELEASE_LEASE_TTL_S, dry_run=dry_run, audit_path=str(audit),
        admit=inspect,
    ) as worker:
        if not worker.alive or worker.dry_run != dry_run:
            raise TurnProbeRefused("external release helper unavailable")
        reserved = worker.reserve(key)
        if (not isinstance(reserved, dict) or reserved.get("stopped") is not False
                or key not in reserved.get("possibleHeld", ())):
            raise TurnProbeRefused("external key release reservation not acknowledged")
        try:
            # Recheck after the release child has reserved the key. A lost
            # foreground or stale epoch must refuse the actual key DOWN.
            if expected_binding is not None:
                pre_down = _capture(pin, expected_owner_key, capture,
                                    expected_binding=expected_binding)
            _identity(pin, inspect)
            if any(validate_key_snapshot(key_reader.snapshot()).values()):
                raise TurnProbeRefused("W/A/D changed before diagnostic DOWN")
            # RESERVE predates the potentially expensive checks above. Even
            # a fresh RENEW response can sit in the pipe until the child
            # has expired. Compare its actual deadline to the parent's
            # monotonic clock, shared across Windows processes.
            try:
                lease = worker.renew()
            except SupervisorUnavailable as error:
                raise TurnProbeRefused("diagnostic release lease expired before DOWN") from error
            child_alive = worker.alive
            down_at = clock()
            if not child_alive or not active_release_reservation(lease, key, down_at):
                raise TurnProbeRefused("diagnostic release lease was not live at DOWN")
            hold_until = down_at + hold_ms / 1000.
            if hold_until >= lease["deadlineMonotonicSeconds"]:
                raise TurnProbeRefused("release lease cannot cover the requested hold")
            if pre_down is not None:
                # The chain is as old as its earliest read. Validation and
                # RENEW may finish recently even if the decoder stalled, so
                # check the original start against the 600 ms lease interval
                # at actual DOWN, and reject completion in a future clock.
                read_start = pre_down["nativeReadStartMonotonicSeconds"]
                observed = pre_down["observedMonotonicSeconds"]
                if not (observed <= down_at and down_at - read_start < _RELEASE_LEASE_TTL_S):
                    raise TurnProbeRefused("forward binding observation stale before DOWN")
            physical_down = sender.send(key, True) is True
            if not physical_down:
                raise TurnProbeRefused("calibration key DOWN not accepted")
            # A DOWN may complete after the child's emergency UP. Use the
            # existing deadline and a local liveness check so no blocking
            # IPC is needed with the key held. Charge insertion time against
            # the pulse duration, including any delay before this thread ran.
            child_alive = worker.alive
            after_send = clock()
            if (not child_alive or not active_release_reservation(lease, key, after_send)
                    or not down_at <= after_send < hold_until):
                raise TurnProbeRefused("DOWN returned outside the supervised pulse")
            sleeper(hold_until - after_send)
            # The scheduler can resume us well after the requested wake time.
            # Check before taking even a read-only sample while still holding
            # the key. On any fault go straight to unconditional release.
            child_alive = worker.alive
            held_at = clock()
            if not child_alive or not _qualified_hold_time(lease, key, held_at, down_at, hold_until):
                raise TurnProbeRefused("held sample outside the supervised pulse")
            sampled_down = validate_key_snapshot(key_reader.snapshot())
        finally:
            # Reading receipt metadata must never suppress the parent's UP,
            # even when an insertion failed or the child has already exited.
            try:
                up_at = clock()
            except Exception:
                up_at = None
            try:
                physical_up = sender.send(key, False) is True
            except Exception:
                physical_up = False
            if physical_up:
                # A timely UP call can return late. The sender's actual point
                # of insertion is inside that call. Never skip ledger cleanup
                # if the clock used to bound the call fails.
                try:
                    up_returned_at = clock()
                except Exception:
                    pass
            try:
                if physical_up:
                    clear = worker.clear(key)
                    clear_observed = (isinstance(clear, dict) and clear.get("stopped") is False
                                      and clear.get("possibleHeld") == [])
            except SupervisorUnavailable:
                pass  # STOP/expiry may still release, without a CLEAR receipt.
            finally:
                try:
                    release_state = worker.stop()
                except SupervisorUnavailable:
                    release_state = None
    if not physical_up:
        raise TurnProbeRefused("turn key UP not accepted; release state uncertain")
    if not clear_observed or not isinstance(release_state, dict) or release_state.get("stopped") is not True \
            or release_state.get("possibleHeld") != []:
        raise TurnProbeRefused("external turn release has not confirmed a clear ledger")
    if (not _qualified_hold_time(lease, key, up_at, down_at, held_at)
            or not _qualified_hold_time(lease, key, up_returned_at, down_at, up_at)):
        raise TurnProbeRefused("release timestamp outside the supervised pulse")
    _identity(pin, inspect)
    post_key_states = validate_key_snapshot(key_reader.snapshot())
    if any(post_key_states.values()):
        raise TurnProbeRefused("W/A/D high bit remains down after calibration probe")
    after = _capture(pin, expected_owner_key, capture, expected_binding=expected_binding)
    _identity(pin, inspect)
    # Forward calibration includes an additional read after an explicit pause.
    # A delayed candidate is not proof that RIFT consumed release or updated
    # native XYZ passively; no pose qualification is granted here.
    settled = None
    if probe_kind == "forward":
        sleeper(.20)
        _identity(pin, inspect)
        if any(validate_key_snapshot(key_reader.snapshot()).values()):
            raise TurnProbeRefused("W/A/D re-engaged after forward key release")
        settled = _capture(pin, expected_owner_key, capture, expected_binding=expected_binding)
        _identity(pin, inspect)
    xdelta = [
        to - fr for fr, to in zip(before["xyzCandidate"], after["xyzCandidate"])
    ]
    return {
        "schema": ("taxi.m1-bounded-turn-probe/1" if probe_kind == "turn"
                   else "taxi.m1-bounded-forward-probe/1"),
        "probeKind": probe_kind,
        "status": "calibration-candidate-only",
        "dryRun": dry_run,
        "source": {
            "host": pin.host, "pid": pin.pid,
            "startUtcTicks": pin.start_utc_ticks,
            "executablePath": pin.executable_path,
            "onDiskExecutableSha256": pin.sha256,
            "windowHandle": pin.hwnd,
            "ownerKeyDecimalCandidate": str(expected_owner_key),
            "reviewedSceneImageSha256": scene_image_sha256,
            **({"bindingPreflight": binding_source} if binding_source is not None else {}),
        },
        "action": {
            "requestedKey": key, "requestedHoldMilliseconds": hold_ms,
            "keyDownAtMonotonicSeconds": down_at,
            "keyUpAtMonotonicSeconds": up_at,
            "downAcceptedBySender": physical_down,
            "upAcceptedBySender": physical_up,
            "osKeyDownAccepted": bool(not dry_run and physical_down),
            "osKeyUpAccepted": bool(not dry_run and physical_up),
            "externalLeaseClearObserved": True,
            "sampledDuringHeldKey": sampled_down,
            "sampledAfterKeyUp": post_key_states,
            "inputInjectedByTaxi": not dry_run,
            "gameInputConsumptionVerified": False,
            "physicalKeyReleaseConsumedByGameVerified": False,
        },
        "candidateBefore": before,
        **({"candidateBeforeDown": pre_down} if pre_down is not None else {}),
        "candidateAfter": after,
        "candidateSettledAfterRelease": settled,
        "candidateChanges": {
            "planarDistanceXZCandidate": math.hypot(xdelta[0], xdelta[2]),
            "settledDeltaXYZCandidate": (
                [to - fr for fr, to in zip(before["xyzCandidate"], settled["xyzCandidate"])]
                if settled is not None else None
            ),
            "deltaXYZ": xdelta,
            "playerSystemYawDeltaDegrees": _wrap(
                after["playerSystemBearingDegreesCandidate"]
                - before["playerSystemBearingDegreesCandidate"]
            ),
            "actorMatrixAngleDeltaDegrees": _wrap(
                after["actorMatrixPlanarAngleDegreesCandidate"]
                - before["actorMatrixPlanarAngleDegreesCandidate"]
            ),
            "nativeXYZChanged": before["xyzCandidate"] != after["xyzCandidate"],
            "nativeYawChanged": before["playerSystemBearingDegreesCandidate"]
                                   != after["playerSystemBearingDegreesCandidate"],
            "bodyHeadingQualified": False,
            "passiveXYZFreshnessQualified": False,
            "gameMotionIndependentlyVerified": False,
        },
        "limitations": [
            "This diagnostic is not a qualified navigation LivePose or route run.",
            "SendInput OS acceptance and key-state polling are not game-consumption proof.",
            "Separate-process release ledger clear does not prove RIFT consumed key-up.",
            "The scene screenshot SHA is supplied by the runner, not inspected by this Python function.",
            "Actual on-screen player orientation must be independently compared.",
            "Native XYZ can be refreshed by installed addon Inspect.Unit.Detail polling.",
        ],
    }


def run_turn_probe(
    *, pin: ReleaseLeasePin, expected_owner_key: int,
    key: str, hold_ms: int = 100, audit_path: str,
    scene_image_sha256: str | None = None,
    dry_run: bool = True,
    inspect: Callable = inspect_desktop,
    capture: Callable = capture_native_candidate,
    key_factory: Callable = Win32KeySnapshot,
    sender_factory: Callable = Win32ScanSender,
    release_start: Callable = ExternalReleaseSupervisor.start_turn_probe,
    clock: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict:
    """Strictly A/D only; no W or navigation can be requested via this entry."""
    return _run_calibration_probe(
        probe_kind="turn", pin=pin, expected_owner_key=expected_owner_key,
        key=key, hold_ms=hold_ms, audit_path=audit_path,
        scene_image_sha256=scene_image_sha256, dry_run=dry_run,
        inspect=inspect, capture=capture, key_factory=key_factory,
        sender_factory=sender_factory, release_start=release_start,
        clock=clock, sleeper=sleeper,
    )


def run_forward_probe(
    *, pin: ReleaseLeasePin, expected_owner_key: int,
    hold_ms: int = 100, audit_path: str,
    scene_image_sha256: str | None = None,
    binding_report: str | Path | None = None, binding_sha256: str | None = None,
    dry_run: bool = True,
    inspect: Callable = inspect_desktop,
    capture: Callable = capture_native_candidate,
    key_factory: Callable = Win32KeySnapshot,
    sender_factory: Callable = Win32ScanSender,
    release_start: Callable = ExternalReleaseSupervisor.start_turn_probe,
    clock: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict:
    """One W-only pulse, with external release and 200ms delayed readback.

    This is a candidate acquisition experiment, never a qualified LivePose
    and never an autonomously repeated forward action. On build 1179 a physical
    W requires the independently pinned standalone one-shot from scene preflight.
    Supplying it in dry mode exercises the same checks with the inert sender.
    """
    return _run_calibration_probe(
        probe_kind="forward", pin=pin, expected_owner_key=expected_owner_key,
        key="W", hold_ms=hold_ms, audit_path=audit_path,
        binding_report=binding_report, binding_sha256=binding_sha256,
        scene_image_sha256=scene_image_sha256, dry_run=dry_run,
        inspect=inspect, capture=capture, key_factory=key_factory,
        sender_factory=sender_factory, release_start=release_start,
        clock=clock, sleeper=sleeper,
    )
