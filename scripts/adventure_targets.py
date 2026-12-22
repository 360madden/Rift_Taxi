"""Select private world tiles for the planner's Instant Adventure examples.

hubs(places) and tiles(places) take the editor's local place rows. Selection
uses the exact quest hubs named by the offline replay. A line between pins
selects a survey area only. It is never evidence of a quest or a walkable
route. No game access, map extraction, writes or external dependencies.
"""
from itertools import pairwise
import json
import math
from pathlib import Path


SIZE = 256
_SAMPLES = Path(__file__).resolve().parents[1] / "rift_taxi/planner/adventure_samples.js"


def areas():
    """Read the shared JSON literal without executing JavaScript."""
    source = _SAMPLES.read_text(encoding="utf-8")
    prefix, marker, tail = source.partition("const areas=")
    if not marker:
        raise ValueError("missing adventure areas")
    table, end = json.JSONDecoder().raw_decode(tail.lstrip())
    if (not tail.lstrip()[end:].lstrip().startswith(";") or not isinstance(table, list)
            or not 1 <= len(table) <= 32 or any(not isinstance(row, list) or len(row) != 4
            or not all(type(v) is str and 0 < len(v) <= 200 for v in row) for row in table)
            or len({row[0] for row in table}) != len(table)):
        raise ValueError("invalid adventure areas")
    return {zone: names for zone, *names in table}


def hubs(places):
    """Keep the order, coordinates and identity used by the replay."""
    return resolve_places(places, {zone: [("questhub", name) for name in names]
                                   for zone, names in areas().items()})


def resolve_places(places, requested):
    """Resolve exact (kind, name) pairs within each zone, preserving original rows.

    Capitals have a quest hub, portal and approximate label with the same
    name. A portal must never stand in for one of the replay's quest hubs.
    """
    locations = {}
    for p in places:
        if p.get("kind") in ("questhub", "portal") and not p.get("approximate"):
            locations.setdefault((p.get("zone"), p["kind"], p.get("name")), []).append(p)
    selected = {}
    for zone, pins in requested.items():
        rows = selected[zone] = []
        for kind, name in pins:
            found = locations.get((zone, kind, name), [])
            if len(found) != 1:
                raise ValueError(f"need exactly one {kind} for {zone} / {name}")
            p = found[0]
            if (not all(type(p.get(k)) in (float, int) and 0 <= p[k] < 16384 for k in ("x", "z"))
                    or any(q["x"] == p["x"] and q["z"] == p["z"] for q in rows)):
                raise ValueError(f"invalid hub coordinates for {zone} / {name}")
            rows.append(p)
    return selected


def _origin(v):
    return math.floor(v / SIZE) * SIZE


def _intersects(a, b, x, z, margin):
    # Clip the interval of the segment in each dimension. Include grazing
    # cells at corners because either neighbor can contain a close object.
    first, last = 0., 1.
    for k, start in (("x", x), ("z", z)):
        low, high = start - margin, start + SIZE + margin
        offset = b[k] - a[k]
        if not offset:
            if not low <= a[k] <= high:
                return False
            continue
        lo, hi = sorted(((low - a[k]) / offset, (high - a[k]) / offset))
        first, last = max(first, lo), min(last, hi)
        if last < first:
            return False
    return True


def tiles(places, margin=24):
    """Return unique tile minima in XZ units, visiting hub tiles first."""
    return tiles_for_hubs(hubs(places), margin)


def tiles_for_hubs(sites, margin=24):
    """Survey each zone's own consecutive legs without connecting different zones."""
    if type(margin) is not int or not 0 <= margin <= SIZE:
        raise ValueError("expected a whole-tile margin or less")
    chosen = {(_origin(p["x"]), _origin(p["z"])): None for rows in sites.values() for p in rows}
    for pad in dict.fromkeys((0, margin)):
        for rows in sites.values():
            for a, b in pairwise(rows):
                if math.hypot(a["x"]-b["x"], a["z"]-b["z"]) > 2048:
                    raise ValueError("check hub positions before expanding the survey")
                def extent(k):
                    lo, hi = sorted((a[k], b[k]))
                    start = max(0, _origin(lo-pad)-SIZE)
                    stop = min(16384, _origin(hi+pad)+SIZE)
                    return range(start, stop, SIZE)
                for x in extent("x"):
                    for z in extent("z"):
                        if (x, z) not in chosen and _intersects(a, b, x, z, pad):
                            chosen[x, z] = None
    return list(chosen)
