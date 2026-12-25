"""Exact-build read-only native player-position/facing *candidate* decoder.

Independent Taxi-owned implementation based on the source-pinned RR2 lookup
described in docs/RR2_HANDOFF.md. No game input, actor-heading promotion, cached
position freshness claim, global address caching or sibling runtime dependency.

Reads are bounded; each acquisition resolves player ownership afresh and checks
anchors and field payloads again. Sequential reads cannot exclude ABA.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
import time
from typing import Callable, Protocol

from .native_memory import MainModule, ProcessPin
from .ability_facing import ABILITY_FACING_BUILD, IA_FACING_BUILD, is_proper_rotation
from .owned_havok import HAVOK_BUILD, OwnedHavokCandidate, check_membership, read_owned_havok

_MIN_ADDR = 0x10000
_MAX_ADDR = 0x00007FFF_FFFF_FFFF

# Hashes and addresses originate in RR2's CurrentBuildPlayerLookup.cs,
# CurrentBuildPositionSampleCommand.cs and CurrentBuildFacingCandidateReader.cs.
# SHA pinning does NOT prove the current installed game is one of these builds.
# Entries: manager, player system, position selector, position vtable, actor selector.
_BUILD_1182 = "de789d4cbff7cad24f2dc8e065454e25401acaa5774a6dd3e68eb69f50378a79"
_BUILD_LAYOUTS = {
    # The STABLE-1-1185 compatibility check covers only the selected
    # player's position component, including both orientation bases.
    # Do not inherit an actor, zone or physics layout from another build.
    IA_FACING_BUILD: (0x3369968, 0x33698A0, 0x2F5F8A0, 0x26B86B0, None),
    # RR2 PlayerLookup and PositionSampleCommand, LEGION 2026-12-19.
    # Only self position has a matching component type. None is intentional:
    # actor transforms require their own independent build evidence.
    _BUILD_1182: (0x335FB28, 0x335FA60, 0x2F588A0, 0x26B68B0, None),
    "1935a05c9db6d468e34e0055014a4a99c1b5afceb1695884e24600f5c20a4be8": (
        0x33624A8, 0x33623E0, 0x2F588A0, 0x26B4FB0, 0x2F58490),
    "df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01": (
        0x3373C68, 0x3373BA0, 0x2F698A0, 0x26C35C0, 0x2F69490),
}


class NativeCandidateUnavailable(RuntimeError):
    """Build/ownership/field evidence was inadequate for a native candidate."""


class CandidateReadSource(Protocol):
    pin: ProcessPin
    module: MainModule

    def read_exact(self, address: int, size: int) -> bytes: ...


@dataclass(frozen=True)
class MatrixCopyCandidate:
    """Two separately read matrix bytes, no actor-facing qualification."""

    position_secondary_raw_bits: tuple[int, ...]
    actor_raw_bits: tuple[int, ...]
    exact_bits_match: bool
    position_planar_angle_degrees_candidate: float | None
    actor_planar_angle_degrees_candidate: float | None
    position_matrix_status: str
    actor_matrix_status: str
    body_heading_qualified: bool = False
    position_primary_raw_bits: tuple[int, ...] | None = None


@dataclass(frozen=True)
class RefreshGuardCandidate:
    """Source-pinned top-level cache-refresh branch inputs, never execution proof."""

    handle_decimal: str
    handle_hex: str
    flag_raw: int
    top_level_branch: str
    known_writer_executed: bool = False
    passive_xyz_freshness_qualified: bool = False


@dataclass(frozen=True)
class ActorWorldTranslationCandidate:
    """Same-owner model transforms; not an independently fresh player pose."""

    secondary_cache_xyz: tuple[float, float, float]
    actor_stored_xyz: tuple[float, float, float]
    offset_4f8_xyz: tuple[float, float, float]
    offset_770_xyz: tuple[float, float, float]
    reconstructed_actor_xyz: tuple[float, float, float]
    reconstruction_max_abs_delta: float
    primary_secondary_max_abs_delta: float
    actor_flags: int
    render_status: str
    render_xyz: tuple[float, float, float] | None = None
    actor_render_max_abs_delta: float | None = None
    independently_fresh: bool = False
    authoritative_player_position: bool = False


@dataclass(frozen=True)
class ZoneKeyCandidate:
    """Source-backed self-owner raw u32, NOT a public zone/world instance ID."""

    raw_zone_key: int
    source_status: str = "same-owner-typed-raw-zone-key-candidate"
    public_zone_id_status: str = "not-derived"
    world_instance_status: str = "unavailable"
    authoritative_zone_qualified: bool = False


@dataclass(frozen=True)
class PositionFacingCandidate:
    """Owner-bound values read during a host-monotonic interval.

    The start precedes the first owner lookup. The historical observation
    timestamp follows the final validation read. Neither dates a game write.
    Older injected observations can omit the start.
    """

    process_id: int
    process_start_utc_ticks: int
    build_sha256: str
    owner_key: int
    xyz_candidate: tuple[float, float, float]
    yaw_radians_candidate: float
    yaw_bearing_deg_candidate: float
    observed_monotonic_s: float
    qualification: str = "candidate-only; passive-XYZ-freshness-and-body-yaw-unverified"
    actor_heading_qualified: bool = False
    passive_position_freshness_qualified: bool = False
    matrix_copy_candidate: MatrixCopyCandidate | None = None
    refresh_guard_candidate: RefreshGuardCandidate | None = None
    actor_translation_candidate: ActorWorldTranslationCandidate | None = None
    zone_key_candidate: ZoneKeyCandidate | None = None
    owned_havok_candidate: OwnedHavokCandidate | None = None
    native_read_started_monotonic_s: float | None = None
    position_basis: tuple[tuple[int, ...], tuple[int, ...]] | None = None


def _read_clock(clock: Callable[[], float]) -> float:
    """Accept only finite, nonnegative monotonic seconds from the host clock."""
    value = clock()
    if type(value) not in (int, float):
        raise NativeCandidateUnavailable("candidate timestamp invalid")
    try:
        seconds = float(value)
    except OverflowError as error:
        raise NativeCandidateUnavailable("candidate timestamp invalid") from error
    if not math.isfinite(seconds) or seconds < 0:
        raise NativeCandidateUnavailable("candidate timestamp invalid")
    return seconds


def _matrix_descriptor(raw: bytes) -> tuple[tuple[int, ...], float | None, str]:
    """Source-pinned RR2 Y-planar diagnostics; candidate only, never body yaw."""
    if len(raw) != 36:
        raise NativeCandidateUnavailable("actor/position matrix read was not 36 bytes")
    bits = struct.unpack("<9I", raw)
    values = struct.unpack("<9f", raw)
    if not all(math.isfinite(v) for v in values):
        return (bits, None, "nonfinite-matrix")
    v = values
    planar_error = max(abs(v[i]) for i in (1, 3, 5, 7))
    planar_error = max(planar_error, abs(v[4] - 1),
                       abs(v[8] - v[0]), abs(v[2] + v[6]))
    if planar_error >= 0.01 or not is_proper_rotation(v):
        return (bits, None, "unqualified-matrix-shape")
    return (bits, math.degrees(math.atan2(v[6], v[0])),
            "structural-y-planar-matrix-candidate")


def _pointer(value: int, byte_count: int = 8) -> int:
    if (type(value) is not int or type(byte_count) is not int
            or byte_count < 1 or value < _MIN_ADDR or value % 8
            or value > _MAX_ADDR - byte_count):
        raise NativeCandidateUnavailable("native pointer outside bounded aligned user memory")
    return value


def _u64(raw: bytes) -> int:
    return struct.unpack("<Q", raw)[0]


def bucket_index(key: int, count: int) -> int:
    """Mirror the signed 32-bit Schrage hash in RR2's player-table lookup."""
    if type(key) is not int or not 0 < key < (1 << 64):
        raise ValueError("unit key must be a nonzero unsigned 64-bit integer")
    if type(count) is not int or not 1 <= count <= (1 << 24):
        raise ValueError("bucket count invalid")
    return native_key_hash(key) % count


def native_key_hash(key: int) -> int:
    """Mirror RR2's signed 32-bit key mixer before any bucket reduction.

    Owner lookup uses the low word of a 64-bit key. Offline zone replay
    also mixes a uint32 child key, including zero. Match C# division toward
    zero for words with the high bit set.
    """
    low = key & 0xFFFFFFFF
    if low >= 0x80000000:
        low -= 0x100000000
    quotient = (abs(low) // 127773) * (1 if low >= 0 else -1)
    remainder = low - quotient * 127773
    signed = (remainder * 16807 - quotient * 2836 + 0x80000000) % (1 << 32) - 0x80000000
    adjusted = signed if signed >= 0 else signed + 2147483647
    return adjusted & 0xFFFFFFFF


def decode_current_build_candidate(
    source: CandidateReadSource,
    *,
    clock: Callable[[], float] = time.monotonic,
    include_matrix_candidate: bool = False,
    include_refresh_guard_candidate: bool = False,
    include_actor_translation_candidate: bool = False,
    include_zone_key_candidate: bool = False,
    include_owned_havok_candidate: bool = False,
    include_position_basis: bool = False,
) -> PositionFacingCandidate:
    """Read an exact-known-build owner/XYZ/yaw candidate without game actions.

    This object is intentionally NOT a LivePose and cannot be passed directly
    to HeldInputController, whose verified yaw/freshness gates remain required.
    """
    if type(include_matrix_candidate) is not bool:
        raise ValueError("include_matrix_candidate must be bool")
    if type(include_refresh_guard_candidate) is not bool:
        raise ValueError("include_refresh_guard_candidate must be bool")
    if type(include_actor_translation_candidate) is not bool:
        raise ValueError("include_actor_translation_candidate must be bool")
    if type(include_zone_key_candidate) is not bool:
        raise ValueError("include_zone_key_candidate must be bool")
    if type(include_owned_havok_candidate) is not bool:
        raise ValueError("include_owned_havok_candidate must be bool")
    if type(include_position_basis) is not bool:
        raise ValueError("include_position_basis must be bool")
    if not isinstance(source.pin, ProcessPin) or not isinstance(source.module, MainModule):
        raise NativeCandidateUnavailable("pinned process and module identity required")
    pin = source.pin
    base = source.module.base
    size = source.module.size
    build_sha = pin.executable_sha256.lower()
    if include_position_basis and build_sha not in (ABILITY_FACING_BUILD, IA_FACING_BUILD):
        raise NativeCandidateUnavailable("position basis unavailable for this executable")
    if build_sha == IA_FACING_BUILD and (not include_position_basis or include_refresh_guard_candidate
            or include_matrix_candidate or include_actor_translation_candidate
            or include_zone_key_candidate or include_owned_havok_candidate):
        raise NativeCandidateUnavailable("only a self position basis is available for this executable")
    if include_owned_havok_candidate and build_sha != HAVOK_BUILD:
        raise NativeCandidateUnavailable("owned Havok transform unavailable for this executable")
    layout = _BUILD_LAYOUTS.get(build_sha)
    if layout is None:
        raise NativeCandidateUnavailable("unqualified executable build; no offsets available")
    manager_rva, system_rva, position_selector_rva, position_vptr_rva, actor_selector_rva = layout
    if actor_selector_rva is None and (include_matrix_candidate or include_actor_translation_candidate):
        raise NativeCandidateUnavailable("actor component unavailable for this executable")
    # Zone observations use their own type checks below. No actor data
    # is needed to bind the raw zone key to the current player.
    if size <= max(manager_rva + 8, system_rva + 8, position_selector_rva + 4,
                   position_vptr_rva + 8,
                   (actor_selector_rva + 4 if (include_matrix_candidate or include_actor_translation_candidate) else 0)):
        raise NativeCandidateUnavailable("module too small for exact-build addresses")

    anchors: list[tuple[int, bytes]] = []

    def read(address: int, length: int, *, anchor: bool = True) -> bytes:
        if type(address) is not int or type(length) is not int or not 1 <= length <= 4096:
            raise NativeCandidateUnavailable("native candidate read is not bounded")
        if address < _MIN_ADDR or address > _MAX_ADDR - length:
            raise NativeCandidateUnavailable("native candidate read outside user address space")
        raw = source.read_exact(address, length)
        if not isinstance(raw, bytes) or len(raw) != length:
            raise NativeCandidateUnavailable("native candidate read incomplete")
        if anchor:
            anchors.append((address, raw))
        return raw

    def get_ptr(address: int, *, length: int = 8) -> int:
        return _pointer(_u64(read(address, 8)), length)

    def resolve_entity(key: int, manager: int) -> int:
        table = get_ptr(manager + 0x50)
        buckets, stride, count = struct.unpack("<QQQ", read(table, 24))
        _pointer(buckets)
        if stride < 24 or stride > 4096 or stride % 8 or not 1 <= count <= (1 << 24):
            raise NativeCandidateUnavailable("invalid owner table layout")
        bucket = _pointer(buckets + bucket_index(key, count) * stride, 24)
        visited: set[int] = set()
        current = bucket
        for index in range(8):
            if current in visited:
                raise NativeCandidateUnavailable("cyclic owner bucket chain")
            visited.add(current)
            tagged_next, candidate_key, entity = struct.unpack("<QQQ", read(current, 24))
            if (index > 0 or not tagged_next & 1) and candidate_key == key:
                return _pointer(entity, 128)
            next_address = tagged_next & ~1
            if not next_address:
                raise NativeCandidateUnavailable("player unit key not in native owner table")
            current = _pointer(next_address, 24)
        raise NativeCandidateUnavailable("owner bucket chain exceeds eight-node limit")

    # Resolve every pointer from the exact module and current player system.
    # The owner lookup also contributes to the observation. A later anchor
    # check cannot renew the acquisition time of bytes already read.
    read_started = _read_clock(clock)
    system = get_ptr(base + system_rva, length=0x400)
    key = _u64(read(system + 0x360, 8))
    if key == 0:
        raise NativeCandidateUnavailable("player unit key absent")
    manager = get_ptr(base + manager_rva, length=0x58)
    entity = resolve_entity(key, manager)
    entity_bytes = read(entity, 128)

    # Resolve position component selector and sparse entity slot mapping.
    selector = struct.unpack("<i", read(base + position_selector_rva, 4))[0]
    if not 0 <= selector < 0x60:
        raise NativeCandidateUnavailable("invalid native position selector")
    table = _pointer(_u64(entity_bytes[0x78:0x80]))
    slot = entity_bytes[0x18 + selector]
    if slot == 0xFF:
        raise NativeCandidateUnavailable("entity lacks position component")
    component = get_ptr(table + slot * 8, length=0x110)
    payload = read(component, 0x110)
    if _u64(payload[:8]) != base + position_vptr_rva:
        raise NativeCandidateUnavailable("position component dispatch pointer mismatch")
    if _u64(payload[0x10:0x18]) != entity:
        raise NativeCandidateUnavailable("position component owner backlink mismatch")
    xyz = struct.unpack("<fff", payload[0x48:0x54])
    if not all(math.isfinite(value) for value in xyz):
        raise NativeCandidateUnavailable("native XYZ contains nonfinite values")

    # Player-system yaw is a CANDIDATE, never a proven body heading.
    backlink = _u64(read(system + 0x3F8, 8))
    if backlink != entity:
        raise NativeCandidateUnavailable("player-system entity backlink mismatch")
    yaw_raw = read(system + 0x304, 4)
    yaw_rad = struct.unpack("<f", yaw_raw)[0]
    if not math.isfinite(yaw_rad):
        raise NativeCandidateUnavailable("player-system yaw nonfinite")
    bearing = ((math.degrees(yaw_rad) + 180.0) % 360.0) - 180.0

    zone_key = None
    if include_zone_key_candidate:
        # Minimal, attributed adaptation of RR2 CurrentBuildPlayerContext-
        # CandidateReader and CurrentBuildZoneSeedSampleCommand. This reuses
        # our *already resolved* self key/entity/component table rather than
        # implementing the upstream TLS registry/zone ID resolver.
        # RR2 CurrentBuildZoneSeedSampleCommand and PlayerContext (Dec 19).
        # The health selector is shared between 1182 and the oldest build,
        # but their owner dispatch tables differ. Never fall back on a miss.
        if build_sha == _BUILD_1182:
            health_selector_rva, owner_vptr_rva, owner_getter_rva = 0x2F57850, 0x2922FB8, 0x19C9170
        elif build_sha == "df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01":
            health_selector_rva, owner_vptr_rva, owner_getter_rva = 0x2F68850, 0x2933218, 0x19D2020
        elif build_sha == "1935a05c9db6d468e34e0055014a4a99c1b5afceb1695884e24600f5c20a4be8":
            health_selector_rva, owner_vptr_rva, owner_getter_rva = 0x2F57850, 0x2927448, 0x19D21E0
        else:
            raise NativeCandidateUnavailable("zone key unavailable for this executable")
        health_selector = struct.unpack("<i", read(base + health_selector_rva, 4))[0]
        if not 0 <= health_selector < 0x60:
            raise NativeCandidateUnavailable("invalid self health component selector")
        health_slot = entity_bytes[0x18 + health_selector]
        if health_slot == 0xFF:
            raise NativeCandidateUnavailable("self entity lacks health/owner component")
        health = get_ptr(table + health_slot * 8, length=0x48)
        if health == component:
            raise NativeCandidateUnavailable("health and position component unexpectedly alias")
        if _u64(read(health + 0x10, 8)) != entity:
            raise NativeCandidateUnavailable("health component owner backlink mismatch")
        self_owner = get_ptr(health + 0x40, length=0x154)
        # Both the type and its getter must match before reading the key.
        if (_u64(read(self_owner, 8)) != base + owner_vptr_rva
                or _u64(read(base + owner_vptr_rva + 0x40, 8)) != base + owner_getter_rva):
            raise NativeCandidateUnavailable("self-owner type/getter fingerprint mismatch")
        raw_key = struct.unpack("<I", read(self_owner + 0x150, 4))[0]
        zone_key = ZoneKeyCandidate(raw_key)

    guard = None
    if include_refresh_guard_candidate:
        # RR2 CurrentBuildPositionSampleCommand.cs co-samples these raw bytes
        # from the existing 0x110 position component payload, without a getter.
        # The two known conditional writers may still be bypassed by another
        # writer or source. Guard eligibility is not writer execution.
        handle = _u64(payload[0x100:0x108])
        flag = payload[0x108]
        branch = ("handle-present-guard-candidate" if handle != 0
                  else "alternate-flag-guard-candidate" if flag != 0
                  else "both-known-top-level-routes-ineligible-candidate")
        guard = RefreshGuardCandidate(
            str(handle), f"0x{handle:016X}", flag, branch,
        )

    matrix_copy = None
    translation = None
    if include_matrix_candidate or include_actor_translation_candidate:
        # Resolve the same player's actor component through its dynamic selector.
        actor_selector = struct.unpack("<i", read(base + actor_selector_rva, 4))[0]
        if not 0 <= actor_selector < 0x60:
            raise NativeCandidateUnavailable("invalid native actor component selector")
        actor_slot = entity_bytes[0x18 + actor_selector]
        if actor_slot == 0xFF:
            raise NativeCandidateUnavailable("self entity lacks actor component")
        actor = get_ptr(table + actor_slot * 8,
                        length=0x77C if include_actor_translation_candidate else 0x3BC)
        if actor == component:
            raise NativeCandidateUnavailable("actor/position components unexpectedly alias")
        actor_pose_raw = read(actor + 0x398, 0x30 if include_actor_translation_candidate else 36)
        if include_matrix_candidate:
            position_bits, position_angle, position_status = _matrix_descriptor(
                payload[0x94:0xB8])
            actor_bits, actor_angle, actor_status = _matrix_descriptor(actor_pose_raw[:36])
            # Build 1179 ability direction getter RVA 0x698820 loads the third
            # column of the PRIMARY matrix. It is independent of the historical
            # secondary/actor copy comparison. The entire 0x110-byte owner-typed
            # position payload is already sampled and rechecked in this capture.
            primary_bits = None
            if build_sha == ABILITY_FACING_BUILD:
                primary_bits = struct.unpack_from("<9I", payload, 0x60)
            matrix_copy = MatrixCopyCandidate(
                position_bits, actor_bits, position_bits == actor_bits,
                position_angle, actor_angle, position_status, actor_status,
                position_primary_raw_bits=primary_bits)

        if include_actor_translation_candidate:
            # Source-pinned RR2 0x687320 writer: actor stored XYZ is assembled
            # from secondary position and two actor offsets. This is not
            # independent freshness or a verified player-world position.
            def vector(raw: bytes) -> tuple[float, float, float]:
                if len(raw) != 12:
                    raise NativeCandidateUnavailable("actor translation vector incomplete")
                values = struct.unpack("<fff", raw)
                if not all(math.isfinite(v) for v in values):
                    raise NativeCandidateUnavailable("actor translation vector nonfinite")
                return values

            secondary = vector(payload[0x88:0x94])
            stored = vector(actor_pose_raw[0x24:0x30])
            offset_first = vector(read(actor + 0x4F8, 12))
            offset_second = vector(read(actor + 0x770, 12))
            reconstructed = tuple(
                float(a) + float(b) + float(c)
                for a, b, c in zip(secondary, offset_first, offset_second)
            )
            if not all(math.isfinite(v) for v in reconstructed):
                raise NativeCandidateUnavailable("reconstructed actor XYZ nonfinite")
            reconstruction_error = max(abs(a - b) for a, b in zip(stored, reconstructed))
            primary_secondary_error = max(abs(a - b) for a, b in zip(xyz, secondary))
            flags = struct.unpack("<I", read(actor + 0x1C0, 4))[0]
            render = None
            render_error = None
            status = "alternate-render-reference-not-followed"
            if flags & 1 == 0:
                render_pointer = _u64(read(actor + 0x410, 8))
                if render_pointer:
                    renderer = _pointer(render_pointer, 0xD0)
                    render_raw = read(renderer + 0xA0, 0x30)
                    render = vector(render_raw[0x24:0x30])
                    render_error = max(abs(a - b) for a, b in zip(stored, render))
                    status = "normal-render-translation-candidate"
                else:
                    status = "normal-render-pointer-absent"
            translation = ActorWorldTranslationCandidate(
                secondary, stored, offset_first, offset_second,
                reconstructed, reconstruction_error, primary_secondary_error,
                flags, status, render, render_error)

    owned_havok = None
    if include_owned_havok_candidate:
        try:
            owned_havok = read_owned_havok(source, entity, entity_bytes, table, read, get_ptr, _pointer)
        except ValueError as error:
            raise NativeCandidateUnavailable(str(error)) from error

    # A changing pose or owner is refused rather than silently coalesced.
    for address, original in anchors:
        later = read(address, len(original), anchor=False)
        if later != original:
            raise NativeCandidateUnavailable("native owner or pose payload changed during capture")
    if owned_havok is not None:
        try:
            check_membership(read, _pointer, owned_havok.world, owned_havok.phantom)
        except ValueError as error:
            raise NativeCandidateUnavailable(str(error)) from error
    observed = _read_clock(clock)
    if observed < read_started:
        raise NativeCandidateUnavailable("candidate timestamp moved backwards during native read")
    # Extract from the same twice-checked component bytes, avoiding any
    # independent actor reads or an extra sample with a different epoch.
    basis = ((struct.unpack_from("<9I", payload, 0x60), struct.unpack_from("<9I", payload, 0x94))
             if include_position_basis else None)
    return PositionFacingCandidate(
        pin.pid, pin.start_utc_ticks, build_sha, key,
        xyz, yaw_rad, bearing, observed, matrix_copy_candidate=matrix_copy,
        refresh_guard_candidate=guard, actor_translation_candidate=translation,
        zone_key_candidate=zone_key, owned_havok_candidate=owned_havok,
        native_read_started_monotonic_s=read_started, position_basis=basis,
    )
