"""Rehearse approaches to individually selected outdoor world landmarks.

Run python -B -m scripts.adventure_landmarks with an installed local atlas.
The optional --zone limits the search and --refresh replaces previously
checked proposals. Only ignored private files beneath adventure/trails are
written. plans() replays their geometry on the current map, never trusting
stored outcomes. No client, portal, indoor floor, or live clearance is used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import time

from rift_taxi.contracts import TraceError, _read_bounded, _strict_json
from scripts import adventure_hubs, adventure_trails as trails, landmark_targets
from scripts.adventure_search import APPROACH, Search, nearby


CACHE = trails.CACHE / "landmarks"
SCHEMA = "taxi.landmark-trails/1"


def _pairs(data):
    """Resolve complete source rows, retaining the XZ identity of repeated names."""
    if (data.get("mapId") != "telara-world" or not data.get("mapSha256")
            or not data.get("adventureSha256") or not data.get("landmarkSha256")
            or data.get("alternatingTriangles") is not True or not data.get("terrain")):
        return []
    pairs = landmark_targets.pairs(data["places"])
    seen = set()
    for a, b in pairs:
        site = b["zoneId"], b["name"], b["x"], b["z"]
        if (site in seen or a["zoneId"] != b["zoneId"] or a["zone"] != b["zone"]
                or a["kind"] != "questhub" or b["kind"] != "other"
                or a.get("approximate") or b.get("approximate")
                or not 24 <= math.dist(trails._pin(a), trails._pin(b)) <= 1800):
            raise TraceError("invalid exterior marker selection")
        seen.add(site)
    return pairs


def _key(data, rows):
    """Bind both original marker roles and all surveys supplying this search.

    The underlying hub key includes the full rows and base map identity.
    Optional outline refinements always require a new rehearsal, without
    discarding the source XZ proposals from the preceding survey.
    """
    sources = [SCHEMA, adventure_hubs._key(data, rows, [1]), data.get("passageSha256"),
               data["landmarkSha256"]]
    return hashlib.sha256(json.dumps(sources, allow_nan=False).encode()).hexdigest()


def _check(data, surface, rows, origin, path):
    """Accept hub to exterior or a local trail at the exterior only."""
    if type(origin) is not int or origin not in (0, 1):
        raise TraceError("invalid landmark trail origin")
    return trails._check(data, surface, rows, origin, 1, path, exterior=True, footprints=True)


def _read(data, surface, rows, folder):
    """Load one source-matched proposal and independently re-run both ways."""
    key = _key(data, rows)
    try:
        raw = _read_bounded(folder / (key+".json"), 128 << 10, "landmark trail")
        report = _strict_json(raw, "landmark trail")
        if (type(report) is not dict or report.get("schema") != SCHEMA or report.get("binding") != key
                or report.get("landmarkSha256") != data["landmarkSha256"] or not report.get("result")):
            return []
        proposal = report["result"]
        docs, _ = _check(data, surface, rows, proposal["origin"], proposal["path"])
        return docs
    except (TraceError, KeyError, TypeError, IndexError, OverflowError):
        return []


def plans(data, surface, *, folder=CACHE, footprints=True):
    """Return reversible travel pairs. Exterior routes require dry-ground replay."""
    if footprints is not True or not surface.matches(data):
        return []
    try:
        pairs = _pairs(data)
    except (KeyError, TypeError, ValueError):
        return []
    return [doc for rows in pairs for doc in _read(data, surface, rows, folder)]


def _search(data, surface, rows, attempts):
    """Try the full pair before a local trail with a marker offset up to 24.

    The two search orientations offer different bends around hillside
    props. Every candidate uses the original hub-first order at replay.
    The local trailhead is deliberately unrelated to the quest hub.
    """
    shared = Search(surface, narrow=True, footprints=True)
    # The local-search helper also knows how to stage much farther away.
    # An exterior reference must be at the pin or within the tighter
    # approach limit, even if a distant dry bank would be easier to reach.
    if not any(shared.point(p) for p in nearby(trails._pin(rows[1]), APPROACH)):
        attempts.append("no supported landmark lattice point within the approach radius")
        return None, f"{rows[1]['name']} exterior unresolved"
    for origin, reverse, hillside in ((0, False, False), (0, True, True),
                                      (0, True, False), (1, False, False)):
        search = Search(surface, narrow=True, footprints=True, hillside=hillside, shared=shared)
        start, goal = (rows[1], rows[origin]) if reverse else (rows[origin], rows[1])
        repair = origin == 0
        for candidate in adventure_hubs._candidates(search, start, goal, False, 45000):
            path = candidate[::-1] if reverse else candidate
            if math.dist(path[0], trails._pin(rows[origin])) > APPROACH:
                continue
            try:
                docs, runs = _check(data, surface, rows, origin, path)
                if not docs and repair:
                    repair = False
                    adjusted = trails._repair(data, surface, rows, 0, path, runs, [],
                                              footprints=True, exterior=True)
                    if adjusted:
                        path = adjusted
                        docs, runs = _check(data, surface, rows, origin, path)
            except TraceError as error:
                attempts.append(str(error))
                continue
            if docs:
                return dict(origin=origin, path=path, runs=runs), docs[0]["name"]
            failed = runs[-1]
            attempts.append("hidden rejoin" if "rejoin" in failed else failed["reason"])
            at = failed.get("footprint", failed.get("rejoin", failed["end"]))
            if at and origin == 0:
                search.avoid.append(at[::2])
        if search.failure:
            attempts.append(search.failure)
    return None, f"{rows[1]['name']} exterior unresolved"


def _write(data, surface, rows, folder=CACHE, *, refresh=False):
    """Replace one search file after both independent directions have finished."""
    before = time.perf_counter()
    if not refresh:
        previous = _read(data, surface, rows, folder)
        if previous:
            print(f"{rows[0]['zone']} | kept {previous[0]['name']}", flush=True)
            return 1
    key = _key(data, rows)
    attempts = []
    result, label = _search(data, surface, rows, attempts)
    elapsed = round(time.perf_counter()-before, 2)
    report = dict(schema=SCHEMA, binding=key, landmarkSha256=data["landmarkSha256"],
                  classification="OFFLINE_MODEL_ONLY", result=result, attempts=attempts, seconds=elapsed)
    trails._save(folder, key, report)
    print(f"{rows[0]['zone']} | {label} | {elapsed}s", flush=True)
    return int(result is not None)


def main():
    """Survey explicitly selected outdoor markers and report unsupported sites."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zone", action="append", help="installed zone name, repeatable")
    parser.add_argument("--refresh", action="store_true", help="replace even checked proposals")
    args = parser.parse_args()
    data = trails.route_editor._map(trails.LAYERS)
    pairs = _pairs(data)
    zones = {a["zone"] for a, _ in pairs}
    if not pairs or set(args.zone or []) - zones:
        parser.error("Install the landmark survey and choose a zone from " + ", ".join(sorted(zones)))
    surface = trails.RouteSurface(data)
    targets = [rows for rows in pairs if not args.zone or rows[0]["zone"] in args.zone]
    count = sum(_write(data, surface, rows, refresh=args.refresh) for rows in targets)
    print(f"{count}/{len(targets)} exterior sites with reversible offline examples")
    return 0 if count == len(targets) else 1


if __name__ == "__main__":
    raise SystemExit(main())
