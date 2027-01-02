"""Portable, editable Taxi routes for offline planning.

validate_plan, loads_plan and dumps_plan operate on plain JSON values.
load_plan and save_plan read or write only the caller's local plan file.
Coordinates use source XYZ with Y up. An unknown elevation stays null.
Neither map metadata nor an edited point establishes clearance, identity
or live authorization. Fight markers express intent and issue no commands.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from .contracts import TraceError, _number, _read_bounded, _strict_json


SCHEMA = "taxi.route-plan/1"
MAX_BYTES = 1024 * 1024
MAX_POINTS = 500
MAX_TEXT = 100
MAX_COORDINATE = 1_000_000
_FIELDS = {"schema", "name", "zone", "mapId", "mapSha256", "intent", "axisOrder", "upAxis",
           "points", "requiresFreshQualification", "executionEligible"}
_POINT_FIELDS = {"name", "kind", "xyz", "action", "radius"}


def _label(value, field):
    if (type(value) is not str or not 1 <= len(value) <= MAX_TEXT
            or value != value.strip() or not value.isprintable()):
        raise TraceError(f"{field} must be 1–{MAX_TEXT} printable characters without outer spaces")
    return value


def _measure(value, field, low=-MAX_COORDINATE, high=MAX_COORDINATE):
    """Normalize integral coordinates and negative zero for JSON interchange."""
    number = _number(value, field)
    if not low <= number <= high:
        raise TraceError(f"{field} must be between {low} and {high}")
    return int(number) if number.is_integer() else number


def _point(row, index, last):
    field = f"point {index + 1}"
    if type(row) is not dict or set(row) != _POINT_FIELDS:
        raise TraceError(f"{field} has missing or unknown fields")
    kind, action, radius = row["kind"], row["action"], row["radius"]
    if (kind not in ("guide", "hard_stop", "destination") or (kind == "destination") != last
            or index == 0 and kind != "guide"):
        raise TraceError(f"{field} must respect the starting guide and single final destination")
    # En-route defensive preference and planned fights at stops are independent.
    # A pass-through point must never acquire a mandatory fight by implication.
    if action == "fight" and kind in ("hard_stop", "destination"):
        radius = _measure(radius, f"{field} fight radius", 1, 50)
    elif action != "travel" or radius is not None:
        raise TraceError(f"{field} requires travel without a radius or a fight at a stop")
    pos = row["xyz"]
    if type(pos) is not list or len(pos) != 3:
        raise TraceError(f"{field} needs X, Y and Z")
    xyz = [None if axis == "y" and v is None else _measure(v, f"{field} {axis}")
           for axis, v in zip("xyz", pos)]
    return dict(name=_label(row["name"], field), kind=kind, xyz=xyz, action=action, radius=radius)


def validate_plan(plan: dict) -> dict:
    """Return a detached, normalized document or raise TraceError on ambiguity."""
    if type(plan) is not dict or set(plan) != _FIELDS or plan["schema"] != SCHEMA:
        raise TraceError("unsupported route plan schema or fields")
    if plan["requiresFreshQualification"] is not True or plan["executionEligible"] is not False:
        raise TraceError("an offline plan must require fresh qualification and forbid execution")
    if plan["axisOrder"] != ["x", "y", "z"] or plan["upAxis"] != "y":
        raise TraceError("route coordinates must use XYZ with Y up")
    if plan["intent"] not in ("travel", "travel_and_defend"):
        raise TraceError("unknown travel intent")
    map_id, digest = plan["mapId"], plan["mapSha256"]
    if type(map_id) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", map_id):
        raise TraceError("invalid map ID")
    if digest is not None and (type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        raise TraceError("map SHA-256 must be lowercase hexadecimal or null")
    rows = plan["points"]
    if type(rows) is not list or not 2 <= len(rows) <= MAX_POINTS:
        raise TraceError(f"route requires 2–{MAX_POINTS} points")
    points = [_point(row, i, i == len(rows) - 1) for i, row in enumerate(rows)]
    for i, (a, b) in enumerate(zip(points, points[1:]), start=1):
        # Match the controller's minimum guide spacing. Later returns to a
        # previously visited position are legitimate, including loop routes.
        if math.dist(a["xyz"][::2], b["xyz"][::2]) < 1e-5:
            raise TraceError(f"points {i} and {i + 1} need distinct horizontal positions")
    return dict(schema=SCHEMA, name=_label(plan["name"], "name"), zone=_label(plan["zone"], "zone"),
                mapId=map_id, mapSha256=digest, intent=plan["intent"], axisOrder=["x", "y", "z"],
                upAxis="y", points=points, requiresFreshQualification=True, executionEligible=False)


def loads_plan(raw: str | bytes) -> dict:
    """Decode a bounded UTF-8 document, rejecting duplicate keys and nonfinite numbers."""
    if type(raw) not in (str, bytes) or len(raw) > MAX_BYTES:
        raise TraceError("expected a route plan of at most 1 MiB")
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        if len(text.encode("utf-8")) > MAX_BYTES:
            raise TraceError("route plan exceeds 1 MiB")
    except UnicodeError as exc:
        raise TraceError("route plan must be UTF-8") from exc
    return validate_plan(_strict_json(text, "route plan"))


def dumps_plan(plan: dict) -> str:
    """Produce editable JSON that round-trips without modifying the editor's state."""
    return json.dumps(validate_plan(plan), ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def load_plan(path: str | Path) -> dict:
    return loads_plan(_read_bounded(Path(path), MAX_BYTES, "route plan"))


def save_plan(path: str | Path, plan: dict, *, overwrite: bool = False) -> None:
    """Create a new plan by default. Explicit edits replace via a local temporary file."""
    if type(overwrite) is not bool:
        raise TraceError("overwrite must be boolean")
    data = dumps_plan(plan).encode("utf-8")
    target = Path(path)
    staged = None
    try:
        if not overwrite:
            with target.open("xb") as stream:
                stream.write(data)
            return
        if target.is_symlink() or target.exists() and not target.is_file():
            raise TraceError("expected an ordinary route plan file")
        # Validate before opening anything and leave the prior edit intact
        # if the write, close or same-directory replacement fails.
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            staged = Path(stream.name)
            stream.write(data)
        staged.replace(target)
        staged = None
    except OSError as exc:
        raise TraceError(f"cannot save route plan: {exc}") from exc
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
