"""Read-only import of the build 1182 West–Watch approach, ending before the bridge.

load_watch_guide(path, expected_sha256=...) reads one pinned Taxi file. For
offline repackaging only, pack_watch_guide(stage_root) returns its exact bytes
from a retained sim-run-stage-36-02 directory. Neither function executes sibling
code, follows embedded paths, writes files, contacts the game or permits input.

The coordinates are the original model's XYZ (Y up), with no pose transform.
Interior guides are pass-through. Static clearance assumes ground following
and does not verify actor response, unknown anchor extents or live collision.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath

from .contracts import TraceError, _dict, _list, _read_bounded, _require_keys, _strict_json, _xyz


# The four excluded stages are in-place turns. Match the exact walking sources
# and separately authenticate their complete ordered models, not just vertices.
# The latter digest covers West 1, revised Seam 1–16, Watch 12–29 and Foot 30
# from the revision below. No model from the ramp or bridge follows Foot 30.
_WALKS = tuple(i for i in range(1, 41) if i not in (3, 7, 11, 16))
_SOURCE_ROOT = "1f56d11a5a315ebffcc386381ce20f8959a57dffd1951d4b7f82258ee5f14572"
_MODEL_ROOT = "2c33655876f5532a23f90f1e37e42c363fa1e27a86b9de757e1b4573d32ee0b1"
_HEADER = {
    "schema": "taxi.watch-guide/1",
    "build": 1182,
    "buildSha256": "de789d4cbff7cad24f2dc8e065454e25401acaa5774a6dd3e68eb69f50378a79",
    "zoneCandidate": "z0000000CB7B53FD7",
    "source": "patch-20261219-01/bridge-variant/sim-run-stage-36-02",
    "pinRevision": "b334bbeab34a2221814beed095ee4eea4cc6c320",
    "simulationOnly": True,
    "includesBridge": False,
}
XYZ = tuple[float, float, float]
# Each band bounds an XZ projection onto one unit vector by [lower, upper].
_Band = tuple[float, float, float, float]
_Strip = tuple[_Band, _Band]


@dataclass(frozen=True, slots=True)
class WatchGuide:
    """Original guide endpoints, forward-only terrain knots and static limits."""

    points: tuple[XYZ, ...]
    profile: tuple[XYZ, ...]
    sha256: str
    source_sha256: tuple[str, ...]
    model_sha256: tuple[str, ...]
    _strips: tuple[_Strip, ...]
    half_width: float
    radial: float
    y_error: float
    margin_required: float
    minimum_obstacle_xz: float
    modeled_floor_lower_bound: float
    max_disk_height_change: float
    build: int = _HEADER["build"]
    build_sha256: str = _HEADER["buildSha256"]
    zone_candidate: str = _HEADER["zoneCandidate"]
    source: str = _HEADER["source"]
    pin_revision: str = _HEADER["pinRevision"]
    offline_only: bool = True
    includes_bridge: bool = False
    world_collision_verified: bool = False
    execution_eligible: bool = False


def _encode(value) -> bytes:
    # This is also the upstream model digest convention. Preserve numbers and
    # letter case. In particular a boolean cannot masquerade as integer 0 or 1.
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (RecursionError, ValueError) as exc:
        raise TraceError("invalid Watch evidence") from exc


def _digest(value) -> str:
    return hashlib.sha256(_encode(value)).hexdigest()


def pack_watch_guide(stage_root: str | Path) -> bytes:
    """Rebuild the ignored local package from original archived start files."""
    raw = [_read_bounded(Path(stage_root) / f"simulated-{i:02d}" / "start.json",
                         32 * 1024, "Watch start") for i in _WALKS]
    hashes = [hashlib.sha256(data).hexdigest() for data in raw]
    if _digest(hashes) != _SOURCE_ROOT:
        raise TraceError("changed Watch source files")

    # Exact-byte source pin covers the simulated zone and build-specific archive.
    # Strip local reference directories just as the source model hashes do.
    stages = []
    for i, data, pin in zip(_WALKS, raw, hashes, strict=True):
        model = _strict_json(data, "Watch start")["terrain"]
        for ref in model["references"]:
            ref["path"] = PureWindowsPath(ref["path"]).name
        stages.append(dict(stage=i, sourceSha256=pin, terrain=model))
    package = dict(_HEADER, stages=stages)
    _verify(package)
    return _encode(package)


def _verify(package: dict) -> tuple[list[dict], tuple[str, ...], tuple[str, ...]]:
    """Authenticate full rows before using any geometry or clearance values."""
    stages = _list(package.get("stages"), "Watch stages")
    header = {k: v for k, v in package.items() if k != "stages"}
    if _encode(header) != _encode(_HEADER) or len(stages) != len(_WALKS):
        raise TraceError("wrong Watch scope or leg count")

    models, sources = [], []
    for i, row in zip(_WALKS, stages, strict=True):
        _require_keys(_dict(row, "Watch leg"), {"stage", "sourceSha256", "terrain"}, "Watch leg")
        if type(row["stage"]) is not int or row["stage"] != i:
            raise TraceError("wrong Watch stage order")
        sources.append(row["sourceSha256"])
        models.append(_dict(row["terrain"], "Watch terrain"))
    if _digest(sources) != _SOURCE_ROOT:
        raise TraceError("wrong Watch source provenance")
    pins = tuple(_digest(model).upper() for model in models)
    if _digest(pins) != _MODEL_ROOT:
        raise TraceError("changed Watch terrain or clearance model")
    return models, tuple(sources), pins


def load_watch_guide(path: str | Path, *, expected_sha256: str) -> WatchGuide:
    """Load one exact-byte snapshot without consulting the original archive."""
    raw = _read_bounded(Path(path), 512 * 1024, "Watch guide")
    pin = hashlib.sha256(raw).hexdigest()
    if not isinstance(expected_sha256, str) or expected_sha256.lower() != pin:
        raise TraceError("Watch package SHA-256 mismatch")
    models, sources, pins = _verify(_dict(_strict_json(raw, "Watch guide"), "Watch guide"))

    # Each retained sweep goes out and back. Use exactly its outbound half,
    # joining on all three axes so a height discontinuity cannot slip through.
    points, profile = [], []
    for model in models:
        origin, end = _xyz(model["origin"], "origin"), _xyz(model["goalXYZ"], "goal")
        sweep = [_xyz(p, "terrain knot") for p in model["centerlineXYZ"]]
        mid = len(sweep) // 2
        if (not mid or len(sweep) % 2 == 0 or sweep != sweep[::-1]
                or sweep[0] != origin or sweep[mid] != end or (points and points[-1] != origin)):
            raise TraceError("discontinuous Watch terrain profile")
        if not points:
            points.append(origin)
            profile.append(origin)
        points.append(end)
        profile.extend(sweep[1:mid + 1])

    # The reviewed models share 1.0 half-width. Keep observation uncertainty
    # separate. An offline controller must still reserve it inside the lane.
    return WatchGuide(
        points=tuple(points), profile=tuple(profile), sha256=pin,
        source_sha256=sources, model_sha256=pins,
        _strips=tuple(_strip(m["envelopeXZ"], m["radial"]) for m in models),
        half_width=min(m["lateral"] for m in models),
        radial=max(m["radial"] for m in models),
        y_error=max(m["yError"] for m in models),
        margin_required=max(m["marginRequired"] for m in models),
        minimum_obstacle_xz=min(m["minimumObstacleXZ"] for m in models),
        modeled_floor_lower_bound=min(m["modeledFloorLowerBound"] for m in models),
        max_disk_height_change=max(m["maxDiskHeightChange"] for m in models),
    )


def _strip(corners, reserve: float) -> _Strip:
    """Use the authenticated rectangle, including its longitudinal padding."""
    # The first corner's two neighbors span orthogonal edges. Precompute the
    # two projection ranges once, inset on *both* axes by the observation disk.
    (x, z), across, along, _ = corners

    def band(p):
        dx, dz = p[0] - x, p[1] - z
        size = math.hypot(dx, dz)
        u, v = dx / size, dz / size
        base = u * x + v * z
        return u, v, base + reserve, base + size - reserve

    return band(across), band(along)


def _clip(strip: _Strip, a: XYZ, b: XYZ) -> tuple[float, float] | None:
    """Find the full interval of segment parameters lying in one strip."""
    lo, hi = 0., 1.
    for u, v, lower, upper in strip:
        start = u * a[0] + v * a[2]
        finish = u * b[0] + v * b[2]
        if max(start, finish) < lower or min(start, finish) > upper:
            return None
        delta = finish - start
        if delta:
            t0, t1 = (lower - start) / delta, (upper - start) / delta
            lo, hi = max(lo, min(t0, t1)), min(hi, max(t0, t1))
            if lo > hi:
                return None
    return lo, hi


def verify_coverage(guide: WatchGuide, positions: Iterable[XYZ]) -> bool:
    """Check an observed XYZ polyline against the inset XZ union and stop plane.

    This independent check requires no source paths or progress estimates.
    A positive result covers straight segments between supplied samples only.
    Height, motion between observations and physical clearance remain unverified.
    """
    # A signed projection is affine on each segment. Its maximum occurs at
    # an endpoint. The last strip's padding never extends the terminal plane.
    start, end = guide.points[-2:]
    dx, dz = end[0] - start[0], end[2] - start[2]
    length = math.hypot(dx, dz)
    u, v = dx / length, dz / length
    limit = u * end[0] + v * end[2] - guide.radial
    previous = None
    try:
        for item in positions:
            if not isinstance(item, (list, tuple)) or len(item) != 3:
                return False
            point = _xyz(list(item), "Watch observation")
            if max(map(abs, point)) > 1e6 or u * point[0] + v * point[2] > limit:
                return False
            # A single observation or a stationary hold must also be covered.
            a = point if previous is None else previous
            intervals = [_clip(strip, a, point) for strip in guide._strips]
            covered = 0.
            for lo, hi in sorted(iv for iv in intervals if iv is not None):
                if lo > covered:
                    return False  # Gap at a bend, even when both ends are inside.
                covered = max(covered, hi)
            if covered < 1.:
                return False
            previous = point
    except (TypeError, TraceError):
        return False
    return previous is not None
