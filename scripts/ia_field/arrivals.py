"""Review adjacent IA changes across observer zones in saved character journals.

Run python -B -m scripts.ia_field.arrivals JOURNAL [JOURNAL ...] [--from-zone ZONE]
[--ground PACK]. Output is private JSON. No game, network, installation, target
selection, travel, archive writes or completion judgments.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import pairwise
import json
import math
from pathlib import Path
import re

from rift_taxi.contracts import _read_bounded, _strict_json
from rift_taxi.ia import journal, locations, survey_record
from rift_taxi.ia.discovery import Stage
from scripts.ia_field import terrain_study


# Private 1185 sample. Pin the whole numerical file including the source
# manifest, world and full zone assignments, masks and frame. No automatic
# discovery, fallback to another zone or use in the movement controller.
GROUND_SHA256 = "fe7ce1a6a7c91f91bb04e0138951c14a5b61129e3d191426529e6b0bdfd6112f"
_GROUND_LIMIT = 16*1024*1024
_FIELDS = ("quest", "name", "label", "slot", "total")


def _layers(path, *, extensions=()):
    """Load the reviewed base and optional, separately pinned adjoining tiles."""
    raw = _read_bounded(path, _GROUND_LIMIT, "IA arrival terrain")
    if hashlib.sha256(raw).hexdigest() != GROUND_SHA256:
        raise ValueError("Unrecognized IA arrival terrain.")
    data = _strict_json(raw, "IA arrival terrain")
    if (data.get("schema") != "taxi.ia-arrival-terrain/1" or data.get("frame") != "rift-source-xyz"
            or data.get("build") != terrain_study.BUILD or data.get("manifest") != terrain_study.MANIFEST
            or data.get("executionEligible") is not False or data.get("obstacles") is not False):
        raise ValueError("Unsupported IA arrival terrain.")
    groups = defaultdict(list)
    for tile in data["tiles"]:
        for zone in tile["zones"]:
            groups[zone].append(tile["grid"])
    # The two reviewed same-build Silverwood extensions share all 903
    # seam samples with their neighbours. Never overlay arbitrary grids.
    allowed = {"7e9412e087e298679bf65b5ce68057eddde150dbcf3ef7204045b30d27d64c2f",
               "48a202b74f7aafcca2d3615000569a0e246c679335fd13458094fca68b07293e"}
    for source in extensions:
        raw = _read_bounded(source, _GROUND_LIMIT, "IA terrain extension")
        digest = hashlib.sha256(raw).hexdigest()
        if digest not in allowed:
            raise ValueError("Unrecognized or repeated IA terrain extension.")
        allowed.remove(digest)
        extra = _strict_json(raw, "IA terrain extension")
        if (extra.get("base") != GROUND_SHA256 or extra.get("manifest") != terrain_study.MANIFEST
                or extra.get("terrainOnly") is not True or extra.get("executionEligible") is not False):
            raise ValueError("Unsupported IA terrain extension.")
        groups[extra["zoneContext"]].extend(tile["grid"] for tile in extra["tiles"])
    return {zone: terrain_study.ground_scene(grids) for zone, grids in groups.items()}


def _support(scene, feet):
    if scene is None:
        return "zone_unavailable"
    if not scene.floor(feet[::2]):
        return "missing_ground"
    return "matched" if scene.matches(feet) else "observer_mismatch"


def _terrain(scene, feet, marker, edge):
    state = _support(scene, feet)
    out = dict(executionEligible=False, status=state)
    if state != "matched":
        return out
    if edge is None:
        return dict(out, status="no_area")
    if not edge:
        return dict(out, status="inside")
    if marker[3] < 16 or int(marker[3]) != marker[3]:
        return dict(out, status="outside_fan_scope")
    check = terrain_study.inspect_area(scene, feet, marker[:3], int(marker[3]))
    edge_floor = check["edge_floor"]
    return dict(out, status=check["status"], cells=check["cells"], missing=check["unknown_cells"],
                centerMatches=check["center_matches"], rays=check["rays"],
                edgeRise=sum(edge_floor)/2-feet[1] if edge_floor else None)


def _area(layers, first, marker):
    feet = first["feet"]
    radius = marker[3]
    span = math.dist(feet[::2], marker[:3:2])
    # A capped radius is only a bound. Never extrapolate its near edge.
    edge = max(0., span-radius) if radius is not None and 0 < radius < 255 else None
    known = marker[1] is not None
    out = dict(marker=marker, horizontal=span, toEdge=edge,
               spatial=math.dist(feet, marker[:3]) if known else None,
               rise=marker[1]-feet[1] if known else None)
    if layers is not None:
        out["terrain"] = _terrain(layers.get(first["zone"]), feet, marker, edge)
    return out


def _endpoint(stage, point):
    return dict(zone=stage["zone"], at=point["at"], done=point["done"],
                feet=point["feet"], marker=point["marker"])


def _progress(before, after, total):
    if not total or before is None or after is None:
        return "unknown"
    if after:
        return "positive_after"
    return "both_zero" if not before else "reset"


def _save_areas(doc, stage, first):
    # The final save can be later or belong to a different quest. Even
    # matching areas are an independent comparison, never retroactive
    # evidence of which indicators were present on the first frame.
    if not first["marker"] or "at" not in doc or journal._number(doc["at"]) < first["at"]:
        return None
    key = Stage(first["zone"], stage["quest"], stage["slot"], stage["label"], stage["total"])
    saved = survey_record.saved_context(doc, key, first["marker"])
    if saved and saved["name"] == stage["name"]:
        return dict(keys=saved["areaKeys"], areas=saved["areas"])


def _collect(entries, doc, digest, origin):
    journal.evidence_from_document(doc)
    for left, right in pairwise(locations.changes(doc, digest)):
        i, _, prior, previous_id, before = left
        j, _, stage, current_id, after = right
        if (j != i+1 or prior["zone"] == stage["zone"] or (origin and prior["zone"] != origin)
                or any(prior[k] != stage[k] for k in _FIELDS)
                or any(p["kind"] != "observed" or not p["feet"] or p["at"] is None for p in (before, after))
                or after["at"] <= before["at"]):
            continue
        # These IDs include the exact owner scope. Never expose them.
        key = previous_id, current_id
        if key not in entries:
            entries[key] = dict({k: stage[k] for k in _FIELDS}, previous=_endpoint(prior, before),
                                first=_endpoint(stage, after), gap=after["at"]-before["at"],
                                progress=_progress(before["done"], after["done"], stage["total"]),
                                markerRepeated=bool(after["marker"] and before["marker"] == after["marker"]),
                                sources=set(), areaSources=set(), areaConflict=False, saved=None)
        record = entries[key]
        record["sources"].add(digest)
        saved = _save_areas(doc, stage, record["first"])
        if saved:
            record["areaSources"].add(digest)
            if record["areaConflict"] or (record["saved"] is not None and record["saved"] != saved):
                record.update(saved=None, areaConflict=True)
            else:
                record["saved"] = saved


def review(journals, *, origin=None, ground=None):
    """Analyze only adjacent pairs within each file, then de-duplicate."""
    if origin is not None and not re.fullmatch(r"z[0-9a-fA-F]{16}", origin):
        raise ValueError("Use a full observer zone key.")
    sources, entries = set(), {}
    for path in journals:
        raw = _read_bounded(path, journal.MAX_BYTES, "IA journal")
        digest = hashlib.sha256(raw).hexdigest()
        if digest not in sources:
            _collect(entries, journal.literal(raw), digest, origin)
            sources.add(digest)
    layers = _layers(ground) if ground is not None else None
    pairs = list(entries.values())
    for record in pairs:
        first = record["first"]
        record["sources"] = sorted(record["sources"])
        record["areaSources"] = sorted(record["areaSources"])
        if layers is not None:
            earlier = record["previous"]
            record["groundAtPrevious"] = _support(layers.get(earlier["zone"]), earlier["feet"])
            record["groundAtObserver"] = _support(layers.get(first["zone"]), first["feet"])
        marker = first["marker"]
        record["area"] = _area(layers, first, marker) if marker else None
        record["savedAreas"] = []
        if saved := record.pop("saved"):
            for index, other in zip(saved["keys"], saved["areas"], strict=True):
                area = record["area"] if other == marker else _area(layers, first, other)
                record["savedAreas"].append(dict(area, key=index))
    areas = [r["area"] for r in pairs if r["area"]]
    edges = [a["toEdge"] for a in areas if a["toEdge"] is not None]
    progress = Counter(r["progress"] for r in pairs)
    summary = dict(bothZero=progress["both_zero"], progress=dict(progress),
                   markers=len(areas), centerBeyond120=sum(a["horizontal"] > 120 for a in areas),
                   measuredEdges=len(edges), edgeBeyond120=sum(d > 120 for d in edges))
    if layers is not None:
        summary["previousGround"] = dict(Counter(p["groundAtPrevious"] for p in pairs))
        summary["observerGround"] = dict(Counter(p["groundAtObserver"] for p in pairs))
        summary["areaGround"] = dict(Counter(a["terrain"]["status"] for a in areas))
    return dict(journals=len(sources), pairs=pairs, summary=summary, executionEligible=False,
                terrainBuild=terrain_study.BUILD if layers is not None else None,
                terrainSHA256=GROUND_SHA256 if layers is not None else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journals", type=Path, nargs="+")
    parser.add_argument("--from-zone", help="Keep only pairs starting in this full zone key.")
    parser.add_argument("--ground", type=Path, help="Optional pinned private 1185 render survey.")
    args = parser.parse_args()
    try:
        result = review(args.journals, origin=args.from_zone, ground=args.ground)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
