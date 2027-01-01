"""Build one local, inert IA map profile from reviewed build-1185 evidence.

Run python -B -m scripts.ia_field.map_build --help from the checkout.
Only the named journal snapshots, reviewed references and optional pinned
terrain are read. No install, database mutation, game or network access.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path

from rift_taxi.contracts import _read_bounded, _strict_json
from rift_taxi.ia import journal, locations, map_profile, survey_record
from rift_taxi.ia.catalog import Note, Origin, map_sites
from rift_taxi.ia.discovery import Stage
from scripts.ia_field import arrivals, terrain_study


def references(path):
    """Read only explicit map notes. Imported data cannot claim a personal sighting."""
    rows = _strict_json(_read_bounded(path, map_profile.LIMIT, "IA references"), "IA references")
    if not isinstance(rows, list) or len(rows) > 4096:
        raise ValueError("Invalid IA reference list.")
    result = []
    for row in rows:
        try:
            note = Note.read(json.dumps(row, allow_nan=False))
        except (TypeError, KeyError) as error:
            raise ValueError("Invalid IA reference.") from error
        if (note.origin.source != "map" or note.origin.build != "1185" or note.role != "objective"
                or not note.name or (not note.point and (not note.area or not 3 < note.area[3] < 255))):
            raise ValueError("Expected a reviewed 1185 map objective.")
        result.append(note)
    return result


def _stage(row):
    return Stage(*(row[k] for k in ("zone", "quest", "slot", "label", "total")))


def _remote_offer(departures, zone, observer, indicators):
    """Separate geometry seen at a reviewed travel point from a destination.

    Mirror the Lua scene radius, walking grade and 320 m travel budget.
    Compare every edge, including precise points. One local marker keeps
    the whole set. No inference from a title, group progress or terrain.
    """
    if not departures or not observer or len(observer) != 3 or any(
            type(v) not in (int, float) or not -1e6 <= v <= 1e6 for v in observer):
        return False
    if not any(place == zone and math.dist(observer, home) <= 24
               and abs(observer[1]-home[1]) <= max(4., .45*math.dist(observer[::2], home[::2]))
               for place, home in departures):
        return False
    return not any(m and math.dist(observer[::2], m[:3:2]) <= 320+(m[3] or 0) for m in indicators)


def _read(doc, digest, shapes, feet, sites, departures=()):
    """Extract distinct circles independently of current quest title or position."""
    journal.evidence_from_document(doc)

    def add(key, area, observer=None):
        if area and area[3] is not None and 3 < area[3] < 255:
            shapes[key].add(tuple(area))
            if observer:
                feet[key.zone].add(tuple(observer))

    for _, _, stage, _, point in locations.changes(doc, digest):
        key = _stage(stage)
        context = point.get("map", {})
        # A positive local observation or a truncated set of indicators
        # prevents exclusion. Raw archive rows are never rewritten.
        if (not point["unit"] and not context.get("sighting") and point["hits"] == 0
                and not context.get("limited") and _remote_offer(
                    departures, key.zone, point["feet"],
                    [point["marker"], context.get("marker"), *context.get("areas", ())])):
            continue
        add(key, point["marker"], point["feet"])
        if advice := point.get("map"):
            add(key, advice["marker"], point["feet"])
            for area in advice["areas"]:
                add(key, area)
        if hit := point.get("map", {}).get("sighting"):
            add(key, hit["marker"])
            sites[key].append(Note(key, Origin("survey", "1185", digest, "local only"),
                                   "objective", tuple(hit["xyz"]), hit["name"], tuple(hit["marker"])))
        unit = point["unit"]
        # A previous suggestion, the observing player's feet, an assist
        # and an attacker cannot become positive historical objectives.
        if unit and point["role"] == unit["role"] == "objective" and point["name"]:
            sites[key].append(Note(key, Origin("journal", "1185", digest, "local only"),
                                   "objective", tuple(unit["xyz"]), point["name"]))

    # Current indicators can survive an empty scan. Keep them as a separate
    # source of geometry. A later save never rewrites the earlier reading.
    quests = doc.get("quests", {})
    active = [q for q in quests.values() if isinstance(q, dict) and q.get("domain") == "instant"
              and not q.get("failed")] if isinstance(quests, dict) else []
    p = doc["player"]
    if len(active) == 1 and p.get("zone") and isinstance(active[0].get("objective"), dict):
        q = active[0]
        for slot, obj in q["objective"].items():
            if not isinstance(obj, dict) or not obj.get("description") or not obj.get("indicator"):
                continue
            key = Stage(p["zone"], q["id"], slot, obj["description"], obj.get("count") or None)
            if not isinstance(obj["indicator"], dict) or len(obj["indicator"]) > 64:
                raise ValueError("Invalid saved IA areas.")
            indicators = [journal._point(raw, marker=True) for raw in obj["indicator"].values()]
            observer = [p.get("coord"+k) for k in "XYZ"]
            if not _remote_offer(departures, key.zone, observer, indicators):
                for area in indicators:
                    add(key, area)

    study = survey_record.extract(doc, digest)
    if not study:
        return
    detail = study[2]
    for scene in detail["stages"]:
        key = _stage(scene)
        add(key, scene["marker"])
        for area in scene.get("entryAreas", ()):
            add(key, area)
        for sample in scene.get("observer", {}).values():
            if isinstance(sample, dict):
                add(key, sample["marker"], sample["xyz"])
    for sample in detail["samples"]:
        if sample["reason"] in ("candidate", "distant"):
            key = _stage(sample)
            add(key, sample["marker"])
            sites[key].append(Note(key, Origin("survey", "1185", digest, "local only"),
                                   "objective", tuple(sample["xyz"]), sample["name"]))


def _ring(area):
    """Every 4 m square touching the inset circle, including tangent seams."""
    x, _, z, radius = area
    r = max(0., radius-8.)
    for i in range(math.floor((x-r)/4)-1, math.floor((x+r)/4)+1):
        dx = abs(4*i+2-x)
        for j in range(math.floor((z-r)/4)-1, math.floor((z+r)/4)+1):
            dz = abs(4*j+2-z)
            if math.hypot(max(0., dx-2), max(0., dz-2)) <= r <= math.hypot(dx+2, dz+2):
                yield i, j


def _ground(scene, areas, observers, leads):
    """Keep only the rim, known sites and an 8 m neighbourhood of past observers.

    Every saved band bounds both possible diagonals throughout the square.
    A missing corner, hole or known observer mismatch leaves the square
    unknown. The deployed Lua only sees the coarse bounds, so a raised
    observer could otherwise look supported by a higher corner elsewhere.
    """
    cells = {key for area in areas for key in _ring(area)}
    cells.update((math.floor(x/4), math.floor(z/4)) for x, _, z in leads)
    mismatches = set()
    for feet in observers:
        x, _, z = feet
        i, j = math.floor(x/4), math.floor(z/4)
        if not scene.matches(feet):
            mismatches.add((i, j))
        cells.update((i+u, j+v) for u in range(-2, 3) for v in range(-2, 3))
    for i, j in sorted(cells - mismatches):
        if max(abs(i), abs(j)) > 250000:
            continue
        parts = [scene.cell(4*i+u, 4*j+v) for u in (0, 2) for v in (0, 2)]
        if all(parts):
            heights = [v for c in parts for v in (c.a, c.b, c.c, c.d)]
            yield [i, j, math.floor(min(heights)*10)/10, math.ceil(max(heights)*10)/10]


def _same_area(note, area):
    if note.area is None or note.area == area:
        return True
    # Optical frame coordinates are rounded to 1/64 m. Only tolerate
    # half a grid step per axis. An omitted Y cannot match a known one.
    return (note.origin.source in ("journal", "replay") and note.area[3] == area[3]
            and all(a is not None and b is not None and abs(a-b) <= 1/128+1e-7
                    for a, b in zip(area[:3], note.area[:3])))


def _shortlist(notes, area):
    """Prioritize actual sightings. Spread the remaining budget around the circle."""
    sites = {}
    x, _, z, radius = area
    for note in notes:
        p = note.point
        if (note.role != "objective" or note.origin.build != "1185" or not p
                or p[1] is None and note.origin.source != "map"
                or not _same_area(note, area)
                or math.hypot(p[0]-x, p[2]-z) > radius):
            continue
        rank = (note.origin.source == "map", p[1] is None, note.origin.sha256, repr(p))
        if p not in sites or rank < sites[p][0]:
            sites[p] = rank, note
    # Farthest-first coverage within each evidence class. The live pass
    # only compares a bounded set of retained sites against current feet.
    chosen = []
    while sites and len(chosen) < map_profile.SITE_LIMIT:
        def order(p):
            separation = min((math.dist(p[::2], q[::2]) for q in chosen), default=0.)
            return sites[p][0][:2], -separation, math.dist((x, z), p[::2]), sites[p][0]
        p = min(sites, key=order)
        chosen.append(p)
        yield dict(point=list(p), origin=asdict(sites.pop(p)[1].origin))


def build(journals, *, notes=(), layers=None, departures=()):
    """Bind by full typed stage, optionally excluding offers at reviewed hubs."""
    anchors = map_profile.departure_points(list(departures)) if departures else []
    seen, shapes, feet, sites = set(), defaultdict(set), defaultdict(set), defaultdict(list)
    for note in notes:
        sites[note.stage].append(note)
    for path in journals:
        raw = _read_bounded(path, journal.MAX_BYTES, "IA journal")
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        _read(journal.literal(raw), digest, shapes, feet, sites, anchors)
        if len(seen) > 256 or sum(map(len, shapes.values())) > map_profile.AREA_LIMIT:
            raise ValueError("Split the private map into smaller regional studies.")
    stages, ground = [], {}
    areas, points = defaultdict(set), defaultdict(set)
    for key in sorted(shapes, key=repr):
        items = []
        for area in sorted(shapes[key], key=repr):
            leads = list(_shortlist(sites[key], area))
            item = dict(marker=list(area), leads=leads)
            # An area-only report establishes a tie breaker, never an XYZ
            # site, density, quantity to kill or personally matched unit.
            reports = [n.origin for n in sites[key] if n.point is None and n.area == area
                       and n.role == "objective" and n.origin.source == "map" and n.origin.build == "1185"]
            if reports:
                item["reference"] = asdict(min(reports, key=repr))
            items.append(item)
            areas[key.zone].add(area)
            points[key.zone].update(tuple(v["point"]) for v in leads)
        stages.append(dict(stage=asdict(key), areas=items))
    for zone, scene in (layers or {}).items():
        if zone in areas:
            ground[zone] = list(_ground(scene, areas[zone], feet[zone], points[zone]))
    data = dict(schema="taxi.ia-map/1", build=terrain_study.BUILD, manifest=terrain_study.MANIFEST,
                stages=stages, ground=ground)
    if anchors:
        data["departures"] = [dict(zone=z, point=list(point)) for z, point in anchors]
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journals", type=Path, nargs="+")
    parser.add_argument("--build", choices=("1185",), required=True, help="declared build of reviewed journals")
    parser.add_argument("--ground", type=Path, help="pinned arrival terrain pack")
    parser.add_argument("--extension", type=Path, action="append", default=[])
    parser.add_argument("--references", type=Path, help="reviewed map notes in private JSON")
    parser.add_argument("--catalog", type=Path, help="read an existing local IA history catalog")
    parser.add_argument("--departure", nargs=4, action="append", default=[], metavar=("ZONE", "X", "Y", "Z"),
                        help="reviewed waiting point before IA travel (Y is height), repeat up to eight times")
    parser.add_argument("--out", type=Path, required=True, help="fresh profile file outside AddOns")
    args = parser.parse_args()
    if args.extension and not args.ground:
        parser.error("Terrain extensions require the ground pack.")
    if any(p.lower() == "addons" for p in args.out.resolve().parts):
        parser.error("Choose a private output outside AddOns.")
    try:
        terrain = arrivals._layers(args.ground, extensions=args.extension) if args.ground else {}
        notes = references(args.references) if args.references else []
        if args.catalog:
            notes.extend(map_sites(args.catalog))
        departures = [dict(zone=z, point=list(map(float, point))) for z, *point in args.departure]
        data = build(args.journals, notes=notes, layers=terrain, departures=departures)
        raw = json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
        lua = map_profile.compile_profile(raw)
        with args.out.open("xb") as f:
            f.write(raw)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    areas = [v for row in data["stages"] for v in row["areas"]]
    print(json.dumps(dict(stages=len(data["stages"]), areas=len(areas),
                          leads=sum(len(a["leads"]) for a in areas),
                          cells=sum(map(len, data["ground"].values())), bytes=len(raw),
                          luaBytes=len(lua), sha256=hashlib.sha256(raw).hexdigest())))


if __name__ == "__main__":
    main()
