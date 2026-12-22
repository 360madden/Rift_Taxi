"""Rehearse the remaining quest hub areas on the pinned offline world map.

Run `python -B -m scripts.adventure_hubs`, optionally with `--zone Silverwood`.
Requires the private hub survey installed beside the earlier planner layers.
Writes only generated proposals under artifacts/route-planner/adventure/trails/hubs.
The editor calls plans(data, surface) to recheck those proposals. No game,
remote services, user route files, portal access or gameplay claims.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
from itertools import islice
import json
import math
import time
from weakref import WeakKeyDictionary

from rift_taxi.contracts import TraceError, _read_bounded, _strict_json
from scripts import adventure_trails as trails, hub_targets, zone_crossing
from scripts.adventure_search import Search


CACHE = trails.CACHE / "hubs"
SCHEMA = "taxi.hub-trails/1"
_RECHECKED = WeakKeyDictionary()
# The new survey consists of individual tile neighborhoods. Only probe
# short connections between them. Never join alphabetically adjacent pins.
_NEAR = 320


def _groups(data):
    """Keep each remaining hub once, including uncovered names on older tiles."""
    if (data.get("mapId") != "telara-world" or not data.get("mapSha256")
            or not data.get("adventureSha256") or not data.get("hubSha256")
            or not data.get("terrain") or data.get("alternatingTriangles") is not True):
        return {}
    earlier = [row for selections in (trails._targets(data), trails._additional(data))
               for rows in selections.values() for row in rows]
    groups = {}
    for zone, rows in hub_targets.all_hubs(data["places"]).items():
        # The Guardian Bridge examples already serve the Watch on the
        # original map independently of the later surveys.
        pending = [i for i, row in enumerate(rows)
                   if row not in earlier and (row["name"], zone, row["zoneId"]) not in zone_crossing._HUBS]
        if pending:
            groups[zone] = rows, pending
    return groups


def _key(data, rows, pending):
    """Bind the whole index space, including older endpoints in this zone.

    Optional polygon refinements can arrive later. Rehearsals always
    check the current surface and its complete list of runtime digests.
    """
    layers = {k: data.get(k) for k in ("mapSha256", "treeSha256", "boundsSha256", "waterReviewY",
                                      "adventureSha256", "regionSha256", "linkSha256", "hubSha256")}
    sources = dict(schema=SCHEMA, places=rows, targets=pending, layers=layers)
    return hashlib.sha256(json.dumps(sources, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _distance(a, b):
    return math.dist(trails._pin(a), trails._pin(b))


def _candidates(search, a, b):
    """Bound the work for an isolated pin before falling back to a local path."""
    if a == b:
        yield from islice(trails._local(search, trails._pin(a)), 6)
        return
    start, end = trails._pin(a), trails._pin(b)
    if search.visible(start, end):
        yield [start, end]
    # A disconnected pair should not exhaust the full multi-tile search
    # at each marker. A second pass can avoid a rejected edge or turn.
    for _ in range(2):
        chain = search.find(start, end, limit=6000)
        if not chain:
            break
        path = search.simplify(chain)
        if path:
            yield path


def _try(data, surface, rows, i, j):
    """Offer exactly one visible path or refuse both travel directions."""
    a, b = rows[i], rows[j]
    search = Search(surface, narrow=True)
    reason = "no supported approach"
    for path in _candidates(search, a, b):
        try:
            docs, runs = trails._check(data, surface, [a, b], 0, int(i != j), path)
        except TraceError as error:
            reason = str(error)
            continue
        if docs:
            return dict(origin=i, goal=j, path=path), docs[0]["name"]
        run = runs[-1]
        reason = "hidden rejoin" if "rejoin" in run else run["reason"]
        at = run.get("rejoin", run["end"])
        if at and i != j:
            search.avoid.append(at[::2])
    return None, search.failure or reason


def _write(data, surface, rows, pending, folder=CACHE):
    """Visit nearby candidates by distance, then uncovered pins individually."""
    key = _key(data, rows, pending)
    before = time.perf_counter()
    checked, covered, attempted = [], set(), set()

    def probe(i, j):
        result, message = _try(data, surface, rows, i, j)
        if result:
            covered.update((i, j))
            checked.append(result)
        else:
            message = f"{rows[i]['name']} / {rows[j]['name']} unresolved ({message})"
        print(f"{rows[i]['zone']} | {message}", flush=True)

    # One connection attempt per new place. A previously served endpoint
    # can still provide access for a nearby place in this same zone.
    near = sorted((_distance(rows[i], b), i, j) for i in pending
                  for j, b in enumerate(rows) if i != j and _distance(rows[i], b) <= _NEAR)
    for _, i, j in near:
        if i in attempted or i in covered or (j in attempted and j not in covered):
            continue
        attempted.update((i, j))
        probe(i, j)
    for i in pending:
        if i not in covered:
            probe(i, i)
    count = len(covered.intersection(pending))
    report = dict(schema=SCHEMA, binding=key, zone=rows[0]["zone"], hubSha256=data["hubSha256"],
                  classification="OFFLINE_MODEL_ONLY", proposals=checked)
    trails._save(folder, key, report)
    print(f"{rows[0]['zone']} | {count}/{len(pending)} areas | {time.perf_counter()-before:.2f}s",
          flush=True)
    return count


def _read(data, surface, rows, pending, folder):
    """Regenerate all names, heights and outcomes from the current map."""
    key = _key(data, rows, pending)
    raw = _read_bounded(folder / (key+".json"), 256 << 10, "hub trails")
    digest = hashlib.sha256(raw).digest()
    memo = _RECHECKED.setdefault(surface, {})
    if key in memo and memo[key][0] == digest:
        return deepcopy(memo[key][1])
    report = _strict_json(raw, "hub trails")
    if (type(report) is not dict or report.get("schema") != SCHEMA or report.get("binding") != key
            or report.get("hubSha256") != data["hubSha256"] or report.get("zone") != rows[0]["zone"]
            or type(report.get("proposals")) is not list or len(report["proposals"]) > len(pending)):
        raise TraceError("unexpected hub proposal set")
    output, seen = [], set()
    for result in report["proposals"]:
        i, j = result["origin"], result["goal"]
        if (type(i) is not int or i not in pending or i in seen or type(j) is not int
                or not 0 <= j < len(rows) or _distance(rows[i], rows[j]) > _NEAR):
            raise TraceError("unexpected hub endpoints")
        seen.update((i, j))
        docs, _ = trails._check(data, surface, [rows[i], rows[j]], 0, int(i != j), result["path"])
        output.extend(docs)
    memo[key] = digest, deepcopy(output)
    return output


def plans(data, surface, *, folder=CACHE):
    """Return only paired, source-checked travel plans on the supplied surface."""
    if not surface.matches(data):
        return []
    try:
        groups = _groups(data)
    except (ValueError, KeyError, TypeError):
        return []
    result = []
    for rows, pending in groups.values():
        try:
            result.extend(_read(data, surface, rows, pending, folder))
        except (TraceError, KeyError, TypeError, IndexError, OverflowError):
            continue
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zone", action="append", help="installed zone name, repeatable")
    args = parser.parse_args()
    data = trails.route_editor._map(trails.LAYERS)
    groups = _groups(data)
    if not groups or set(args.zone or []) - groups.keys():
        parser.error("Install the hub survey and choose from " + ", ".join(groups))
    surface = trails.RouteSurface(data)
    total = found = 0
    for zone, (rows, pending) in groups.items():
        if not args.zone or zone in args.zone:
            total += len(pending)
            found += _write(data, surface, rows, pending)
    print(f"{found}/{total} additional quest hub areas with reversible offline examples")
    return 0 if found == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
