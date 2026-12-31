"""Compare previously occupied IA viewpoints on a single fixed survey layout.

python -B -m scripts.ia_field.viewpoints --help. Offline, private JSON to
stdout only. No game, networking, map changes, routing or unit inference.
Use the field receipt and player snapshots alongside the original journal.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import re

from rift_taxi.contracts import _read_bounded, _strict_json
from rift_taxi.ia import journal, survey_record
from scripts.ia_field import arrivals, footprint, terrain_study


def _summary(counts, positions, masks, samples):
    """Use sample identity for differences. Never subtract counts alone.

    A missing viewpoint breaks adjacent comparisons, but earlier supported
    observations still count toward the union. A pair must be two distinct
    positions and improve on the best single. Ties favor the earlier stop.
    """
    views, first = [], {}
    previous, visited = None, 0
    last = masks.get(positions[-1])
    for i, point in enumerate(positions):
        if point not in masks:
            views.append(None)
            previous = None
            continue
        first.setdefault(point, i)
        current = masks[point]
        before = 0 if i == 0 else previous
        views.append(dict(counts[point], open=current.bit_count(),
                          newOpen=(current & ~visited).bit_count(),
                          lostOpen=None if before is None else (before & ~current).bit_count(),
                          gainedOpen=None if before is None else (current & ~before).bit_count(),
                          retainedOpen=None if before is None else (current & before).bit_count(),
                          sharedWithLast=None if last is None else (current & last).bit_count(),
                          additionalToLast=None if last is None else (current & ~last).bit_count()))
        visited |= current
        previous = current
    single = pair = None
    if visited:
        best = max(first, key=lambda p: masks[p].bit_count())
        single = dict(index=first[best], open=masks[best].bit_count())
        limit = single["open"]
        for a, b in combinations(first, 2):
            n = (masks[a] | masks[b]).bit_count()
            if n > limit:
                pair = dict(indices=[first[a], first[b]], open=n)
                limit = n
    return dict(samples=samples, views=views, everOpen=visited.bit_count() if first else None,
                bestSingle=single, bestPair=pair)


def compare(scene, positions, areas, *, step=4):
    """Measure all circles on one lattice. Simultaneous overlaps count once.

    Bound the study to eight survey circles and 32 observations. Use one
    byte per sampled cell to build each open mask, then compact the bits
    into an integer for cheap repeated comparisons. Only one ray evaluation
    per distinct observer and sample, also when several circles share it.
    """
    if (type(step) is not int or step not in footprint.STEPS or not 1 <= len(positions) <= 32
            or not 1 <= len(areas) <= 8 or not all(map(footprint._circle, areas))):
        raise ValueError("Unsupported IA viewpoint study size, radius or spacing.")
    positions = list(map(tuple, positions))
    support = {p: arrivals._support(scene, p) for p in positions}
    grid = {}
    for i, area in enumerate(areas):
        for x, z in footprint._centers(area):
            if x % step == z % step == 1:
                grid.setdefault((x, z), []).append(i)
    # The last bucket is the union. Area-specific masks have their own
    # dense local indices, stable because we reuse the same ordered grid.
    sizes = [0] * (len(areas)+1)
    for ids in grid.values():
        ids.append(len(areas))
        for i in ids:
            sizes[i] += 1
    counts = [{} for _ in sizes]
    masks = [{} for _ in sizes]
    for p, status in support.items():
        if status != "matched":
            continue
        seen = [bytearray() for _ in sizes]
        stats = [Counter() for _ in sizes]
        within = [0] * len(sizes)
        for cell, ids in grid.items():
            near = footprint.classify(scene, p, cell) == "within120"
            state = footprint._sight(scene, p, cell)
            for i in ids:
                seen[i].append(state == "open")
                stats[i][state] += 1
                within[i] += near
        for i in range(len(sizes)):
            counts[i][p] = dict(within120=within[i], sight=dict(stats[i]))
            masks[i][p] = int.from_bytes(seen[i], "little")
    rows = [_summary(c, positions, m, n) for c, m, n in zip(counts, masks, sizes, strict=True)]
    return dict(terrainOnly=True, executionEligible=False, spacingMeters=step,
                sightLimitMeters=footprint.SIGHT, rangeMeters=footprint.RANGE,
                support=[support[p] for p in positions], distinctPositions=len(support),
                union=rows[-1], areas=rows[:-1])


def _source(path, digest, limit=256*1024):
    raw = _read_bounded(path, limit, "IA viewpoint evidence")
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("IA viewpoint source digest mismatch.")
    return raw


def _record(raw):
    data = _strict_json(raw, "IA viewpoint evidence")
    if not isinstance(data, dict):
        raise ValueError("Expected an IA viewpoint record.")
    return data


def _xyz(value):
    if (not isinstance(value, list) or len(value) != 3 or
            any(type(n) not in (int, float) or not -1e6 <= n <= 1e6 for n in value)):
        raise ValueError("Invalid observer position.")
    return value


def _positions(root, files, route):
    """Check original player-only records and strict chronological order."""
    if not isinstance(route, list) or not 3 <= len(route) <= 32:
        raise ValueError("Incomplete or oversized IA approach.")
    records = [row.get("record") if isinstance(row, dict) else None for row in route]
    if (records[0] != "landing" or records[-2:] != ["observer", "after-survey"]
            or any(not isinstance(n, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", n)
                   or n in {"con", "prn", "aux", "nul", "receipt", "field"}
                   or re.fullmatch(r"(?:com|lpt)[0-9]", n) for n in records)
            or len(set(records)) != len(records)):
        raise ValueError("Invalid IA observation key.")
    previous, points = None, []
    for row, name in zip(route, records, strict=True):
        if not isinstance(row.get("utc"), str):
            raise ValueError("Missing observation time.")
        stamp = datetime.fromisoformat(row["utc"])
        if stamp.utcoffset() is None or previous is not None and stamp <= previous:
            raise ValueError("Unordered IA observations.")
        previous = stamp
        file = name+".json"
        source = _record(_source(root/file, files.get(file)))
        xyz = _xyz(row.get("playerXYZ"))
        if (source.get("actorMatches") is not True or source.get("controls") is not False
                or source.get("comparisonOnly") is not True or source.get("utc") != row["utc"]
                or _xyz(source.get("position")) != xyz):
            raise ValueError("Unverified player observation.")
        points.append(xyz)
    return records, points


def review(root, digest, *, ground, extensions=(), step=4):
    """Replay one reviewed 1185 field bundle with a stationary passive survey.

    Project the survey entry layout back onto the approach as a comparison.
    The intermediate player snapshots cannot prove the layout was active
    at each step. Ignore visual notes, names and inferred NPC positions.
    """
    receipt = _record(_source(root/"receipt.json", digest))
    files = receipt.get("files")
    if (receipt.get("build") != 1185 or receipt.get("observationComplete") is not True
            or not isinstance(files, dict)):
        raise ValueError("Expected a completed build 1185 observation.")
    field = _record(_source(root/"field.json", files.get("field.json")))
    name = "survey-journal.lua.txt"
    raw = _source(root/name, files.get(name), journal.MAX_BYTES)
    study = survey_record.extract(journal.literal(raw), files[name])
    if not study or study[2]["stop"] != "time_limit" or len(study[2]["stages"]) != 1:
        raise ValueError("Expected one timed survey scene.")
    stage = study[2]["stages"][0]
    areas = stage.get("entryAreas")
    if (field.get("locationType") != "player" or field.get("eligibleForNavigation") is not False
            or receipt.get("quest") != stage["quest"] or field.get("objective") != stage["label"]
            or any(field.get(k) != stage[k] or type(field.get(k)) != type(stage[k])
                   for k in ("quest", "zone", "slot", "total"))
            or not areas or field.get("areasXYZRadius") != areas or stage["areasLimited"]
            or any(type(v) is bool for area in field["areasXYZRadius"] for v in area)
            or not stage.get("indicator") or stage["indicator"]["changed"]):
        raise ValueError("Mismatched or incomplete IA survey layout.")
    records, positions = _positions(root, files, field.get("route"))
    window = stage["observer"]
    # Independent player samples and journal positions have different
    # rounding. Compare them, then preserve the native values throughout.
    if (not window["last"] or positions[-2] != positions[-1]
            or any(math.dist(positions[-1], window[k]["xyz"]) > .02 for k in ("first", "last"))
            or field.get("done") != [window["first"]["done"], window["last"]["done"]]
            or any(type(v) is not int for v in field["done"])):
        raise ValueError("Survey endpoints disagree with the recorded observer.")
    used = []
    scene = arrivals._layers(ground, extensions=extensions, used=used).get(stage["zone"])
    result = compare(scene, positions, areas, step=step)
    return dict(result, records=records, receiptSHA256=digest, sourceSHA256=files[name],
                areaKeys=stage["entryKeys"], terrainBuild=terrain_study.BUILD,
                groundSHA256=arrivals.GROUND_SHA256, terrainExtensions=used)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--receipt-sha256", required=True)
    parser.add_argument("--ground", required=True, type=Path)
    parser.add_argument("--extension", type=Path, action="append", default=[])
    parser.add_argument("--step", type=int, choices=footprint.STEPS, default=4)
    args = parser.parse_args()
    try:
        result = review(args.folder, args.receipt_sha256, ground=args.ground,
                        extensions=args.extension, step=args.step)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
