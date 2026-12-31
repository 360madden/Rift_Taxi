"""Measure the part of each IA search area near a recorded observer.

Run python -B -m scripts.ia_field.footprint --help from the checkout.
Read bounded journal literals, a pinned private 1185 terrain study and
an optional reviewed IA map profile for retrospective site comparisons.
Write only private JSON to stdout. No game, network, install, catalog
mutation, route, NPC inference or input. A circle describes a search
area, and the 120 m comparison describes geometry, never roster exposure.
"""
from __future__ import annotations

import argparse
from collections import Counter
from functools import lru_cache
import hashlib
from heapq import merge
from itertools import groupby
import json
import math
from pathlib import Path

from rift_taxi.contracts import _read_bounded, _strict_json
from rift_taxi.ia import journal, locations, map_profile, survey_record
from rift_taxi.ia.discovery import Stage
from scripts.ia_field import arrivals, terrain_study


# Match the existing 3D unit comparison. The independent local sight
# model has a shorter horizon. Do not extend either by extrapolation.
RANGE = 120
SIGHT = 96
STEPS = (2, 4, 8)


def horizontal_fraction(distance, radius):
    """Fraction of a positive-radius disk inside the horizontal 120 m disk.

    Handle containment before dividing by center separation. In the lens
    case the common chord splits the intersection into two circular
    segments. Each signed distance to the chord can be negative, giving
    the *larger* segment. Clamp roundoff at near tangencies.
    """
    if distance >= radius + RANGE:
        return 0.
    if distance <= abs(radius - RANGE):
        return min(1., (RANGE / radius)**2)

    def segment(r, chord):
        angle = math.acos(max(-1., min(1., chord / r)))
        return r*r*(angle - math.sin(angle)*math.cos(angle))

    chord = (distance**2 + (radius-RANGE)*(radius+RANGE)) / (2*distance)
    area = segment(radius, chord) + segment(RANGE, distance-chord)
    return min(1., max(0., area/(math.pi*radius**2)))


def _centers(marker):
    """Yield odd XZ centers of 2 m terrain cells in the closed disk.

    Keep the lattice fixed across circles and observations, including
    negative coordinates. The samples are discrete, unlike the lens area.
    """
    x, _, z, radius = marker

    def axis(c):
        return range(2*math.ceil((c-radius-1)/2)+1, 2*math.floor((c+radius-1)/2)+2, 2)

    for u in axis(x):
        for v in axis(z):
            if math.hypot(u-x, v-z) <= radius:
                yield u, v


def _distances(feet, point, floor):
    """Bound 3D distance to the whole vertical interval, including its interior."""
    low, high = floor
    span = math.dist(feet[::2], point)
    y = feet[1]
    return (math.hypot(span, max(low-y, y-high, 0.)),
            math.hypot(span, max(abs(low-y), abs(high-y))))


def classify(scene, feet, point):
    """Classify a floor interval against the observer's 3D range in metres.

    Bound the nearest and farthest possible heights without choosing a
    diagonal. Do not substitute marker Y, a nearby floor or zero for holes.
    Caller checks observer support once before sampling the disk.
    """
    floor = scene.floor(point)
    if floor is None:
        return "missing"
    near, far = _distances(feet, point, floor)
    if far <= RANGE:
        return "within120"
    if near > RANGE:
        return "beyond120"
    return "split"


def _sight(scene, feet, point):
    """Test a hypothetical local ground endpoint, never a measured unit.

    Withhold a result if either possible floor is outside the model's
    local range, the endpoint is ambiguous, or the two predictions differ.
    The supplied scene contains render terrain only.
    """
    floor = scene.floor(point)
    if floor is None:
        return "unknown"
    near, far = _distances(feet, point, floor)
    if near > SIGHT:
        return "outside"
    if far > SIGHT or floor[1]-floor[0] > .6:
        return "unknown"
    states = {scene.predict(feet, (point[0], y, point[1])).state for y in set(floor)}
    return states.pop() if len(states) == 1 else "uncertain"


def measure(scene, feet, markers, *, sight_step=None):
    """Compare one observed XYZ with its own validated, simultaneous circles.

    Report every circle in source order. A center shared by several circles
    contributes once to the union. Missing observer support leaves only the
    horizontal geometry. Each coarser sight lattice is a strict subset
    of the finer one, always anchored at (1, 1) in source XZ.
    """
    if sight_step is not None and (type(sight_step) is not int or sight_step not in STEPS):
        raise ValueError("Use 2, 4 or 8 metre sight spacing.")
    support = arrivals._support(scene, feet)
    rows = []
    for marker in markers:
        distance = math.dist(feet[::2], marker[:3:2])
        radius = marker[3]
        rows.append(dict(marker=marker, edge=max(0., distance-radius), horizontal=distance,
                         horizontalFraction=horizontal_fraction(distance, radius)))
    result = dict(support=support, areas=rows, union=None, sharedSamples=None)
    if support != "matched":
        return result

    def empty():
        counts = dict(samples=0, within120=0, beyond120=0, split=0, missing=0)
        if sight_step:
            counts["sight"] = Counter()
        return counts

    union = empty()
    # Merge sorted (X, Z) streams. Keep only the next cell of each circle
    # in memory, even for 32 large, disjoint circles on one journal row.
    def samples(i, row):
        for point in _centers(row["marker"]):
            yield point, i

    for row in rows:
        row.update(empty())
    cells = merge(*(samples(i, row) for i, row in enumerate(rows)))
    shared = 0
    for point, matches in groupby(cells, key=lambda pair: pair[0]):
        targets = [rows[i] for _, i in matches]
        shared += len(targets) > 1
        state = classify(scene, feet, point)
        probe = None
        if sight_step and point[0] % sight_step == point[1] % sight_step == 1:
            probe = _sight(scene, feet, point)
        for counts in (union, *targets):
            counts["samples"] += 1
            counts[state] += 1
            if probe:
                counts["sight"][probe] += 1
    result.update(union=union, sharedSamples=shared)
    return result


def _circle(marker):
    return marker and marker[3] is not None and 3 < marker[3] < 255


def _observations(doc, digest):
    """Keep private owner-scoped IDs for deduplication only.

    Limit changes to observations. Never fill a truncated layout with
    indicators from another frame. Survey entry indicators belong to
    the first fresh position only, even if the nearest marker persists.
    """
    journal.evidence_from_document(doc)
    for _, _, stage, token, point in locations.changes(doc, digest):
        if point["kind"] != "observed" or not point["feet"]:
            continue
        record = dict(stage=stage, feet=point["feet"], at=point["at"], done=point["done"])
        if advice := point.get("map"):
            markers = advice["areas"]
            hit = advice.get("sighting")
            if hit:
                # This was a measured distant detail, possibly in a losing
                # circle. Do not borrow any XYZ from a historical hint.
                record["sighting"] = {k: hit[k] for k in ("area", "xyz", "distance")}
            if advice["limited"]:
                # The add-on preserves the sighting's own marker when a
                # complete layout rolls out of the journal. Indices refer
                # to that original layout, never a compacted array.
                kept = {advice["choice"]: advice["marker"]}
                if hit and kept.setdefault(hit["area"], hit["marker"]) != hit["marker"]:
                    raise ValueError("Conflicting retained IA circles.")
                record["retainedIndices"] = sorted(kept)
                markers = [kept[i] for i in record["retainedIndices"]]
            yield token, dict(record, kind="map", choice=advice["choice"], count=advice["count"],
                              limited=advice["limited"], markers=markers)
        elif _circle(point["marker"]):
            yield token, dict(record, kind="marker_only", markers=[point["marker"]])

    study = survey_record.extract(doc, digest)
    if not study:
        return
    token, _, detail = study
    # The extractor traverses the literal ring in insertion order. A copy
    # may serialize the same numeric keys in a different order, so attach
    # the actual slot to the owner-scoped study token for deduplication.
    slots = doc["discovery"]["stages"]
    for index, scene in zip(slots, detail["stages"], strict=True):
        if "observer" not in scene:
            continue
        first = scene["observer"]["first"]
        pairs = [(key, area) for key, area in zip(scene["entryKeys"], scene["entryAreas"], strict=True)
                 if _circle(area)]
        # A truncated entry can omit even the nearest marker. It has
        # independent coordinates but no recoverable indicator key.
        if _circle(first["marker"]) and first["marker"] not in scene["entryAreas"]:
            pairs.append((None, first["marker"]))
        if pairs:
            stage = {k: scene[k] for k in ("zone", "quest", "slot", "label", "total")}
            yield (token, index), dict(
                kind="survey_entry", stage=stage, feet=first["xyz"], done=first["done"],
                elapsedMs=first["elapsedMs"], ageMs=first["ageMs"], rows=scene["rows"],
                search=scene["search"], limited=scene["areasLimited"],
                keys=[k for k, _ in pairs], markers=[area for _, area in pairs])


def _profile(path):
    """Index a reviewed snapshot. Use only the detailed study for ground.

    Require the same validation as the installer, including marker and
    lead containment, without saving or evaluating the compiled Lua.
    Retain the original evidence digests and reuse terms from the JSON.
    """
    raw = _read_bounded(path, map_profile.LIMIT, "IA map")
    map_profile.compile_profile(raw)
    data = _strict_json(raw, "IA map")
    sites = {(Stage(**row["stage"]), tuple(area["marker"])): area
             for row in data["stages"] for area in row["areas"]}
    return hashlib.sha256(raw).hexdigest(), sites


def _history(scene, feet, area):
    """Compare historical points at their own heights, never inferred Y.

    A site that disagrees with bare terrain could be elevated. Preserve
    the original measurement. Neither range nor a floor match establishes
    the presence of a unit at the time of this observation.
    """
    if area is None:
        return None
    sites = []
    for lead in area["leads"]:
        point = lead["point"]
        known = point[1] is not None
        support = arrivals._support(scene, point) if known else "unknown_height"
        sites.append(dict(lead, horizontal=math.dist(feet[::2], point[::2]),
                          spatial=math.dist(feet, point) if known else None,
                          support="height_mismatch" if support == "observer_mismatch" else support))
    return dict(sites=sites, reference=area.get("reference"))


def review(journals, *, zone, quest, ground, extensions=(), sight_step=None, profile=None):
    """Review one full quest and observer zone. Never infer the marker's zone.

    Sources must have been reviewed for build 1185 separately. Identical
    saves and repeated observations cannot multiply evidence. Map changes
    and timed survey entries are distinct even when the player stayed still.
    """
    journal._keys(dict(id=quest, zone=zone))
    provenance = {}
    if profile is not None:
        provenance["profileSHA256"], history = _profile(profile)
    used = []
    scene = arrivals._layers(ground, extensions=extensions, used=used).get(zone)
    sources, records = set(), {}
    for path in journals:
        raw = _read_bounded(path, journal.MAX_BYTES, "IA journal")
        digest = hashlib.sha256(raw).hexdigest()
        if digest in sources:
            continue
        sources.add(digest)
        for token, row in _observations(journal.literal(raw), digest):
            stage = row["stage"]
            if stage["zone"] == zone and stage["quest"] == quest:
                records.setdefault(token, dict(row, sources=[]))["sources"].append(digest)

    # Cache only identical numerical inputs within this invocation. Never
    # reuse stage identity, counters or timestamps from a nearby reading.
    @lru_cache(256)
    def geometry(feet, markers):
        return measure(scene, feet, [list(m) for m in markers], sight_step=sight_step)

    for row in records.values():
        markers = row.pop("markers")
        row.update(geometry(tuple(row["feet"]), tuple(map(tuple, markers))))
        if profile is not None:
            # Geometry may be cached across stages. Attach new area dicts
            # so the historical layer never mutates another frame's result.
            key = Stage(*(row["stage"][k] for k in ("zone", "quest", "slot", "label", "total")))
            row["areas"] = [
                dict(area, history=_history(scene, row["feet"], history.get((key, tuple(area["marker"])))))
                for area in row["areas"]]
        row["sources"].sort()
    return dict(zone=zone, quest=quest, journals=sorted(sources), observations=list(records.values()),
                terrainBuild=terrain_study.BUILD, groundSHA256=arrivals.GROUND_SHA256,
                terrainExtensions=used, rangeMeters=RANGE, spacingMeters=2,
                sightSpacingMeters=sight_step, sightLimitMeters=SIGHT if sight_step else None,
                terrainOnly=True, executionEligible=False, **provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journals", nargs="+", type=Path)
    parser.add_argument("--zone", required=True, help="Full observer zone key.")
    parser.add_argument("--quest", required=True, help="Full IA quest key.")
    parser.add_argument("--ground", type=Path, required=True, help="Pinned 1185 arrival terrain.")
    parser.add_argument("--extension", type=Path, action="append", default=[], help="Pinned additional tiles.")
    parser.add_argument("--profile", type=Path, help="Optional reviewed profile for historical comparisons.")
    parser.add_argument("--sight-step", type=int, choices=STEPS,
                        help="Sample terrain rays at this spacing in metres. Omit for range only.")
    args = parser.parse_args()
    try:
        result = review(args.journals, zone=args.zone, quest=args.quest, ground=args.ground,
                        extensions=args.extension, sight_step=args.sight_step, profile=args.profile)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
