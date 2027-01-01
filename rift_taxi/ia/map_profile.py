"""Compile a bounded, private IA map into a literal for the local add-on.

A profile can only describe advisory geometry and historical sites. It
cannot supply executable Lua, identity, live entities, actions or quest
completion. The install and launch checks independently derive the same
bytes from local JSON. No profile, history or map is distributed in Taxi.
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import stat

from ..contracts import _read_bounded, _strict_json
from .catalog import Origin, _coords
from .discovery import Stage

BUILD = "STABLE-1-1185-a-1256718"
MANIFEST = "2402a68a57d11506b9a02fec840f51ef375f6fffdc309961de581c45eb998655"
LIMIT = 1_048_576
CELL_LIMIT = 16384
AREA_LIMIT = 256
SITE_LIMIT = 32


def _fields(row, names):
    if not isinstance(row, dict) or row.keys() != set(names.split()):
        raise ValueError("Invalid IA map fields.")
    return row


def _items(values, limit, minimum=0):
    if not isinstance(values, list) or not minimum <= len(values) <= limit:
        raise ValueError("Invalid IA map list.")
    return values


def _shape(xyz):
    x, y, z = xyz[:3]
    return dict(x=x, z=z) if y is None else dict(x=x, y=y, z=z)


def _areas(rows):
    """Reject duplicates and out-of-highlight leads before stripping provenance."""
    areas = {}
    for row in _items(rows, 64, 1):
        reference = isinstance(row, dict) and "reference" in row
        _fields(row, "marker leads reference" if reference else "marker leads")
        area = _coords(tuple(_items(row["marker"], 4, 4)), area=True)
        if area in areas or not 3 < area[3] < 255:
            raise ValueError("Invalid IA map circle.")
        sites = {}
        for site in _items(row["leads"], SITE_LIMIT):
            _fields(site, "point origin")
            origin = Origin(**_fields(site["origin"], "build source sha256 terms"))
            point = _coords(tuple(_items(site["point"], 3, 3)), unknown=origin.source == "map")
            if (origin.build != "1185" or origin.source not in ("journal", "survey", "map", "replay")
                    or point in sites or math.dist(area[:3:2], point[::2]) > area[3]):
                raise ValueError("Invalid IA map history.")
            sites[point] = dict(_shape(point), source=origin.source)
        item = dict(_shape(area), radius=area[3])
        if reference:
            origin = Origin(**_fields(row["reference"], "build source sha256 terms"))
            if origin.build != "1185" or origin.source != "map":
                raise ValueError("Invalid IA map area reference.")
            item["reference"] = 1
        if sites:
            item["leads"] = [sites[p] for p in sorted(sites, key=repr)]
        areas[area] = item
    return [areas[k] for k in sorted(areas, key=repr)]


def departure_points(rows):
    """Validate up to eight opt-in waiting spots. No name or runtime identity."""
    anchors = set()
    for value in _items(rows, 8, 1):
        _fields(value, "zone point")
        zone = value["zone"]
        if not isinstance(zone, str) or not re.fullmatch(r"z[0-9a-fA-F]{16}", zone):
            raise ValueError("Invalid IA departure zone.")
        point = _coords(tuple(_items(value["point"], 3, 3)), unknown=False)
        if (zone, point) in anchors:
            raise ValueError("Duplicate IA departure point.")
        anchors.add((zone, point))
    return sorted(anchors)


def _zones(doc):
    """Use nested typed keys. No title, lossy tag or concatenated-key lookup."""
    fields = "schema build manifest stages ground"
    has_departures = isinstance(doc, dict) and "departures" in doc
    _fields(doc, fields + " departures" if has_departures else fields)
    if (doc["schema"] != "taxi.ia-map/1" or doc["build"] != BUILD or doc["manifest"] != MANIFEST
            or not isinstance(doc["ground"], dict)):
        raise ValueError("Unsupported IA map profile.")
    zones, size = {}, 0
    for row in _items(doc["stages"], AREA_LIMIT, 1):
        _fields(row, "stage areas")
        key = Stage(**_fields(row["stage"], "zone quest slot label total"))
        if (isinstance(key.slot, int) and not 0 <= key.slot <= 65534
                or isinstance(key.slot, str) and not key.slot.isprintable()
                or not key.label.isprintable()):
            raise ValueError("Invalid IA map stage.")
        zone = zones.setdefault(key.zone, dict(quests={}, ground={}))
        quest = zone["quests"].setdefault(key.quest, {})
        counts = quest.setdefault(key.slot, {}).setdefault(key.label, {})
        total = key.total or 0
        if total in counts:
            raise ValueError("Repeated IA map stage.")
        counts[total] = _areas(row["areas"])
        size += len(counts[total])
        if size > AREA_LIMIT:
            raise ValueError("Too many IA map circles.")
    remaining = CELL_LIMIT
    for zone, cells in doc["ground"].items():
        if zone not in zones:
            raise ValueError("IA ground outside recorded zones.")
        grid = zones[zone]["ground"]
        for cell in _items(cells, remaining):
            i, j, low, high = _items(cell, 4, 4)
            if (any(type(k) is not int or abs(k) > 250000 for k in (i, j))
                    or any(type(h) not in (int, float) for h in (low, high))
                    or not -1e6 <= low <= high <= 1e6):
                raise ValueError("Invalid terrain cell.")
            # Exact in Lua doubles for signed 4 m indices throughout the
            # frame. Two adjacent X columns cannot alias any allowed Z.
            key = i*524288+j
            if key in grid:
                raise ValueError("Repeated terrain cell.")
            # Two signed decimetre bounds fit in one exact 50-bit
            # number. Round outwards to avoid inventing a height veto.
            grid[key] = (math.floor(low*10)+10**7)*2**25 + math.ceil(high*10)+10**7
            remaining -= 1
    # Waiting points cannot create terrain, quests or historical leads.
    if has_departures:
        for zone, xyz in departure_points(doc["departures"]):
            data = zones.setdefault(zone, dict(quests={}, ground={}))
            data.setdefault("departures", []).append(_shape(xyz))
    return zones


def _literal(value):
    """Only emit tables, finite decimal numbers and escaped UTF-8 bytes."""
    if type(value) in (int, float):
        return str(value)
    if isinstance(value, str):
        return '"'+"".join(f"\\{b:03d}" for b in value.encode("utf-8"))+'"'
    if isinstance(value, list):
        return "{"+",".join(map(_literal, value))+"}"
    return "{"+",".join(f"[{_literal(k)}]={_literal(value[k])}" for k in sorted(value, key=repr))+"}"


def compile_profile(raw: bytes) -> bytes:
    """Validate first, then materialize the sole generated add-on file."""
    if len(raw) > LIMIT:
        raise ValueError("Oversize IA map profile.")
    try:
        data = _zones(_strict_json(raw, "IA map"))
    except (TypeError, KeyError, OverflowError) as error:
        raise ValueError("Invalid IA map profile.") from error
    content = ("local _,taxi=...\ntaxi.mapData="+_literal(data)+"\n").encode("ascii")
    if len(content) > LIMIT:
        raise ValueError("Oversize compiled IA map.")
    return content


def local_bytes(path: Path, default: Path) -> bytes:
    """Use the plain bundled stub only when no profile was selected."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return default.read_bytes()
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("IA map must be a regular private file.")
    return compile_profile(_read_bounded(path, LIMIT, "IA map"))
