"""Rehearse the remaining quest hub areas on the pinned offline world map.

Run `python -B -m scripts.adventure_hubs`, optionally with `--zone Silverwood`.
Use `--passages` to check longer links, including installed island pairs.
Repeating a survey rechecks existing proposals before searching. Use
`--refresh` to replace even a zone or passage with accepted pairs.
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
_NEAR = 325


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


def _passage_source(island):
    """Keep earlier proposals reusable when an optional island survey arrives."""
    return "islandSha256" if island else "passageSha256"


def _key(data, rows, pending, *, passage=False, island=False):
    """Bind the whole index space, including older endpoints in this zone.

    Optional polygon refinements can arrive later. Rehearsals always
    check the current surface and its complete list of runtime digests.
    """
    layers = {k: data.get(k) for k in ("mapSha256", "treeSha256", "boundsSha256", "waterReviewY",
                                      "adventureSha256", "regionSha256", "linkSha256", "hubSha256")}
    if passage or island:
        source = _passage_source(island)
        if not data.get(source):
            raise TraceError("missing passage survey")
        layers[source] = data[source]
    sources = dict(schema=SCHEMA, places=rows, targets=pending, layers=layers)
    return hashlib.sha256(json.dumps(sources, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _distance(a, b):
    return math.dist(trails._pin(a), trails._pin(b))


def _candidates(search, a, b, wide, limit):
    """Bound the work for an isolated pin before falling back to a local path."""
    if a == b:
        # One sector can produce seven collinear alternatives beside the
        # same building. Allow room to try other sectors after a refusal.
        yield from islice(trails._local(search, trails._pin(a)), 18)
        return
    start, end = trails._pin(a), trails._pin(b)
    if not wide and not search.hillside and search.visible(start, end):
        yield [start, end]
    # A disconnected pair should not exhaust the full multi-tile search
    # at each marker. Two retries can avoid a rejected edge or turn.
    for _ in range(3):
        chain = search.find(start, end, limit=limit, wide=wide)
        if not chain:
            break
        path = search.simplify(chain)
        if path:
            yield path


def _try(data, surface, rows, i, j, *, wide=False, hillside=False, limit=15000, footprints=False):
    """Offer exactly one visible path or refuse both travel directions."""
    a, b = rows[i], rows[j]
    search = Search(surface, narrow=True, hillside=hillside, footprints=footprints)
    reason = "no supported approach"
    for path in _candidates(search, a, b, wide, limit):
        try:
            docs, runs = trails._check(data, surface, [a, b], 0, int(i != j), path,
                                       wide=wide, footprints=footprints)
        except TraceError as error:
            reason = str(error)
            continue
        if i != j and not docs:
            # Try authoring a visible turn around the first failed sweep.
            # Only a new, complete pair of rehearsals may qualify it.
            adjusted = trails._repair(data, surface, [a, b], 0, path, runs, [],
                                      wide=wide, footprints=footprints)
            if adjusted:
                path = adjusted
                docs, runs = trails._check(data, surface, [a, b], 0, 1, path,
                                           wide=wide, footprints=footprints)
        if docs:
            return dict(origin=i, goal=j, path=path, wide=wide), docs[0]["name"]
        run = runs[-1]
        reason = "hidden rejoin" if "rejoin" in run else run["reason"]
        at = run.get("footprint", run.get("rejoin", run["end"]))
        if at and i != j:
            search.avoid.append(at[::2])
    return None, search.failure or reason


def _partners(rows, pending):
    """Up to three nearest candidates per pin, with each pair proposed once."""
    pairs = []
    for i in pending:
        near = sorted((_distance(rows[i], row), j) for j, row in enumerate(rows) if j != i)
        for distance, j in near[:3]:
            if distance <= _NEAR and (j not in pending or j > i):
                pairs.append((distance, i, j))
    return [(i, j) for _, i, j in sorted(pairs)]


def _retained(data, surface, rows, pending, folder, *, passage, footprints, island=False):
    """Count only selected hubs reached by freshly confirmed reversible trips.

    A longer individually authored path can be difficult to recover with
    the bounded CLI search. Protect that file if any of its trips still
    works. A corrupt or entirely rejected survey can be rebuilt directly.
    """
    if not surface.matches(data):
        return 0
    covered = set()
    try:
        _read(data, surface, rows, pending, folder, passage=passage, island=island,
              footprints=footprints, covered=covered)
    except (TraceError, KeyError, IndexError, TypeError, OverflowError):
        return 0
    return len(covered.intersection(pending))


def _write(data, surface, rows, pending, folder=CACHE, *, footprints=False, refresh=False):
    """Visit nearby candidates by distance, then uncovered pins individually."""
    key = _key(data, rows, pending)
    if not refresh:
        kept = _retained(data, surface, rows, pending, folder, passage=False, footprints=footprints)
        if kept:
            print(f"{rows[0]['zone']} | kept {kept}/{len(pending)} areas | use --refresh to replace",
                  flush=True)
            return kept
    before = time.perf_counter()
    checked, covered, near = [], set(), set()

    def probe(i, j, wide=False):
        result, message = _try(data, surface, rows, i, j, wide=wide, footprints=footprints)
        if (not result and i != j and message not in (
                "no lattice connection", "no start approach", "no end approach")):
            result, message = _try(data, surface, rows, i, j, wide=wide, hillside=True,
                                   footprints=footprints)
        if result:
            covered.update((i, j))
            for index, point in ((i, result["path"][0]), (j, result["path"][-1])):
                if math.dist(trails._pin(rows[index]), point) <= trails.APPROACH:
                    near.add(index)
            checked.append(result)
        else:
            message = f"{rows[i]['name']} / {rows[j]['name']} unresolved ({message})"
        print(f"{rows[i]['zone']} | {message}", flush=True)

    # Prefer exact/close links before trying distant banks. A failed
    # attempt between two pins should not preclude another nearby partner.
    partners = _partners(rows, pending)
    for wide in (False, True):
        for i, j in partners:
            if i not in covered or j in pending and j not in covered:
                probe(i, j, wide)
    for i in pending:
        # A bank 70 units away can be useful for a longer trip without
        # replacing a much closer local approach.
        if i not in near:
            probe(i, i)
    count = len(covered.intersection(pending))
    report = dict(schema=SCHEMA, binding=key, zone=rows[0]["zone"], hubSha256=data["hubSha256"],
                  classification="OFFLINE_MODEL_ONLY", proposals=checked)
    trails._save(folder, key, report)
    print(f"{rows[0]['zone']} | {count}/{len(pending)} areas | {time.perf_counter()-before:.2f}s",
          flush=True)
    return count


def _read(data, surface, rows, pending, folder, *, passage=False, island=False, footprints=False, covered=None):
    """Regenerate all names, heights and outcomes from the current map."""
    key = _key(data, rows, pending, passage=passage, island=island)
    footprints = footprints or island
    raw = _read_bounded(folder / (key+".json"), 256 << 10, "hub trails")
    digest = hashlib.sha256(raw).digest()
    memo = _RECHECKED.setdefault(surface, {})
    identity = key, trails._validator(surface, footprints)
    if identity in memo and memo[identity][0] == digest:
        if covered is not None:
            covered.update(memo[identity][2])
        return deepcopy(memo[identity][1])
    report = _strict_json(raw, "hub trails")
    allowed = {(0, 1)} if passage or island else set(_partners(rows, pending)) | {(i, i) for i in pending}
    source = _passage_source(island)
    if (type(report) is not dict or report.get("schema") != SCHEMA or report.get("binding") != key
            or report.get("hubSha256") != data["hubSha256"] or report.get("zone") != rows[0]["zone"]
            or (passage or island) and report.get(source) != data[source]
            or type(report.get("proposals")) is not list or len(report["proposals"]) > len(allowed)):
        raise TraceError("unexpected hub proposal set")
    output, seen, accepted = [], set(), set()
    for result in report["proposals"]:
        i, j = result["origin"], result["goal"]
        if type(i) is not int or type(j) is not int or (i, j) not in allowed or (i, j) in seen:
            raise TraceError("unexpected hub endpoints")
        seen.add((i, j))
        try:
            docs, _ = trails._check(data, surface, [rows[i], rows[j]], 0, int(i != j),
                                    result["path"], wide=result.get("wide", False), footprints=footprints)
        except TraceError:
            # A local guide can lose its ground without invalidating a
            # separately authored pair in this same source-bound file.
            continue
        output.extend(docs)
        if docs:
            accepted.update((i, j))
    memo[identity] = digest, deepcopy(output), frozenset(accepted)
    if covered is not None:
        covered.update(accepted)
    return output


def plans(data, surface, *, folder=CACHE, footprints=False):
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
            result.extend(_read(data, surface, rows, pending, folder, footprints=footprints))
        except (TraceError, KeyError, TypeError, IndexError, OverflowError):
            continue
    return result


def _passage_pairs(data, *, island=False):
    """Require two original hub rows per link, preserving each one's zone."""
    source = _passage_source(island)
    if (not data.get(source) or not data.get("hubSha256") or not data.get("adventureSha256")
            or data.get("mapId") != "telara-world" or data.get("alternatingTriangles") is not True):
        return []
    if island:
        from scripts import island_targets as targets
    else:
        from scripts import passage_targets as targets

    sites = hub_targets.all_hubs(data["places"])
    pairs, seen = [], set()
    for a, b in targets.pairs(data["places"]):
        identity = frozenset((p["zoneId"], p["name"]) for p in (a, b))
        if (len(identity) != 2 or identity in seen or not 24 <= _distance(a, b) <= 1800
                or any(p not in sites.get(p["zone"], ()) for p in (a, b))):
            raise TraceError("invalid passage markers")
        seen.add(identity)
        pairs.append([a, b])
    return pairs


def _surveys(data):
    """An absent or invalid optional island layer cannot suppress older trips."""
    for island in (False, True):
        try:
            for rows in _passage_pairs(data, island=island):
                yield rows, island
        except (TraceError, ValueError, KeyError, TypeError):
            continue


def _write_passage(data, surface, rows, folder=CACHE, *, footprints=False, refresh=False, island=False):
    """Keep the whole leg continuous. No substitute local trail or loading step."""
    key = _key(data, rows, [0], passage=True, island=island)
    footprints = footprints or island
    if not refresh and _retained(data, surface, rows, [0], folder, passage=True,
                                 island=island, footprints=footprints):
        print(f"{rows[0]['zone']} | kept {rows[0]['name']} to {rows[1]['name']} | use --refresh to replace",
              flush=True)
        return 1
    before = time.perf_counter()
    result, attempts = None, []
    for wide in (False, True):
        for hillside in (False, True):
            result, reason = _try(data, surface, rows, 0, 1, wide=wide,
                                  hillside=hillside, limit=45000 if wide else 30000,
                                  footprints=footprints)
            attempts.append(dict(wide=wide, hillside=hillside, outcome=reason))
            if result or reason in ("no start approach", "no end approach", "no lattice connection"):
                break
        if result:
            break
    elapsed = round(time.perf_counter()-before, 2)
    if not result:
        reason = f"{rows[0]['name']} to {rows[1]['name']} unresolved ({reason})"
    print(f"{rows[0]['zone']} | {reason} | {elapsed}s", flush=True)
    source = _passage_source(island)
    report = dict(schema=SCHEMA, binding=key, zone=rows[0]["zone"], hubSha256=data["hubSha256"],
                  classification="OFFLINE_MODEL_ONLY",
                  proposals=[result] if result else [], attempts=attempts, seconds=elapsed)
    report[source] = data[source]
    trails._save(folder, key, report)
    return int(bool(result))


def passages(data, surface, *, folder=CACHE, footprints=False):
    """Return only independently verified new pairs from the passage survey."""
    if not surface.matches(data):
        return []
    output = []
    for rows, island in _surveys(data):
        try:
            output.extend(_read(data, surface, rows, [0], folder, passage=True,
                                island=island, footprints=footprints))
        except (TraceError, KeyError, TypeError, IndexError, OverflowError):
            continue
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zone", action="append", help="installed zone name, repeatable")
    parser.add_argument("--passages", action="store_true", help="only the longer passage survey")
    parser.add_argument("--footprints", action="store_true", help="require full dry-ground clearance")
    parser.add_argument("--refresh", action="store_true",
                        help="replace selected survey files even when checked pairs remain")
    args = parser.parse_args()
    data = trails.route_editor._map(trails.LAYERS)
    if args.passages:
        pairs = list(_surveys(data))
        zones = {rows[0]["zone"] for rows, _ in pairs}
        if not pairs or set(args.zone or []) - zones:
            parser.error("Install the passage survey and choose a start zone from " + ", ".join(sorted(zones)))
        surface = trails.RouteSurface(data)
        selected = [(rows, island) for rows, island in pairs if not args.zone or rows[0]["zone"] in args.zone]
        count = sum(_write_passage(data, surface, rows, footprints=args.footprints,
                                    refresh=args.refresh, island=island)
                    for rows, island in selected)
        print(f"{count}/{len(selected)} passage pairs with reversible offline examples")
        return 0 if count else 1
    groups = _groups(data)
    if not groups or set(args.zone or []) - groups.keys():
        parser.error("Install the hub survey and choose from " + ", ".join(groups))
    surface = trails.RouteSurface(data)
    total = found = 0
    for zone, (rows, pending) in groups.items():
        if not args.zone or zone in args.zone:
            total += len(pending)
            found += _write(data, surface, rows, pending, footprints=args.footprints, refresh=args.refresh)
    print(f"{found}/{total} additional quest hub areas with reversible offline examples")
    return 0 if found == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
