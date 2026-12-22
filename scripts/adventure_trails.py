"""Find and recheck reversible offline trips near the practice quest hubs.

Run `python -B -m scripts.adventure_trails` from the Taxi root, optionally
with `--zone Freemarch`. Pass `--connections` for additional pin pairs in
the third survey. Existing pairs such as Fortune's Shore to Nomad's Furnace
use the regular search with the new terrain. Reads the private layers, writes
only generated search results under artifacts/route-planner/adventure/trails,
and prints one timing/result per attempted connection. A repeat rechecks
each selected zone and keeps its existing file when it still offers checked
trips. Pass --refresh to replace those proposals. No user routes are read.

The editor calls plans(data, surface) to recheck cached XZ proposals with
the current Python desktop follower. Heights, labels and outcomes are
recomputed. An approach or a local trail does not establish access to a
pin, an actual Instant Adventure objective, or physical clearance. No game
access, input, external map service or optional dependency is involved.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
from itertools import pairwise
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from weakref import WeakKeyDictionary

from rift_taxi import route_editor, route_plan
from rift_taxi.contracts import TraceError, _read_bounded, _strict_json
from rift_taxi.route_surface import RouteSurface
from scripts import adventure_targets, prototype_run
from scripts.adventure_search import APPROACH, LOCAL_RADIUS, Search, along, nearby, separation


LAYERS = Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"
CACHE = LAYERS / "adventure" / "trails"
SCHEMA = "taxi.adventure-trails/1"
# Only a repeated request on the same live, source-bound surface can reuse
# an earlier recheck. Releasing the surface drops its private entries.
_RECHECKED = WeakKeyDictionary()


def _pin(row):
    return row["x"], row["z"]


def _targets(data):
    """Use only the named places for installed, independently pinned surveys."""
    zones = adventure_targets.hubs(data["places"])
    if data.get("regionSha256"):
        from scripts import region_targets

        extra = region_targets.hubs(data["places"])
        if zones.keys() & extra.keys():
            raise TraceError("a zone has two trail surveys")
        zones.update(extra)
    return zones


def _additional(data):
    """Resolve only genuinely new pin pairs on the third survey.

    Some tiles fill missing ground beside an existing pair. That pair is
    still generated with its original zone, replacing its local fallback.
    The additional pairs never mint duplicate examples or substitute a
    portal with the same name as a surveyed quest hub.
    """
    if not data.get("linkSha256"):
        return {}
    from scripts import link_targets

    main = _targets(data)
    extra = {}
    for zone, rows in link_targets.hubs(data["places"]).items():
        existing = list(pairwise(main[zone]))
        known = [(a, b) in existing or (b, a) in existing for a, b in pairwise(rows)]
        if not any(known):
            extra[zone] = rows
        elif not all(known):
            raise TraceError("ambiguous extra trail selection")
    return extra


def _binding(data, rows, *, linked=False):
    """Bind paths to this zone's ordered, precise hubs and all map overlays.

    The world imagery digest alone is unchanged when new local terrain
    arrives. Require the adventure layer independently. A zone name with
    conflicting identities cannot supply a connection.
    """
    if (data.get("mapId") != "telara-world" or not data.get("adventureSha256")
            or not data.get("mapSha256") or data.get("alternatingTriangles") is not True
            or not data.get("terrain") or len(rows) not in (2, 3)):
        raise TraceError("expected the installed adventure map")
    zone, zone_id = rows[0]["zone"], rows[0].get("zoneId")
    if not zone_id or any((p.get("zone") == zone) != (p.get("zoneId") == zone_id)
                          or p.get("mapId", "telara-world") != "telara-world"
                          for p in data["places"] if p.get("zone") == zone or p.get("zoneId") == zone_id):
        raise TraceError("ambiguous adventure zone")
    layers = {k: data.get(k) for k in ("mapSha256", "adventureSha256", "treeSha256", "boundsSha256")}
    if zone not in adventure_targets.areas():
        if not data.get("regionSha256"):
            raise TraceError("missing regional survey")
        layers["regionSha256"] = data["regionSha256"]
    if linked:
        if not data.get("linkSha256"):
            raise TraceError("missing connecting survey")
        layers.update({k: data.get(k) for k in ("linkSha256", "regionSha256", "outlineSha256")})
    sources = dict(schema=SCHEMA, layers=layers, hubs=rows)
    return hashlib.sha256(json.dumps(sources, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _documents(data, surface, rows, first, last, path, *, wide=False, exterior=False):
    """Derive both editable travel plans from bounded ordered XZ pairs.

    Refuse arbitrary hub links, far-away excursions and even a short
    unsupported endpoint. Never trust a name, Y or simulated result
    from a local cache. Every adjustment appears in the route itself.
    """
    if (type(first) is not int or type(last) is not int or not 0 <= first <= last < len(rows)
            or last-first > 1 or not isinstance(path, list) or not 2 <= len(path) <= 128
            or any(type(p) not in (list, tuple) or len(p) != 2 or
                   any(type(n) not in (float, int) or not 0 <= n <= 16384 for n in p)
                   for p in path)):
        raise TraceError("invalid adventure path")
    a, b = rows[first], rows[last]
    if exterior:
        # Only the separately surveyed quest-hub / outdoor-marker pair
        # can request this mode. A one-site fallback remains local to the
        # marker and never borrows the identity of its nearest quest hub.
        if (not data.get("landmarkSha256") or wide or len(rows) != 2 or last != 1
                or rows[0]["kind"] != "questhub" or rows[1]["kind"] != "other"
                or any(p.get("approximate") for p in rows)
                or rows[0]["zoneId"] != rows[1]["zoneId"] or rows[0]["zone"] != rows[1]["zone"]
                or math.dist(path[0], _pin(a)) > APPROACH):
            raise TraceError("invalid outdoor landmark approach")
    elif a["kind"] != "questhub" or b["kind"] != "questhub":
        raise TraceError("portal floor unavailable")
    # A city portal can share XZ with a much lower hillside. A successful
    # check on the hillside cannot establish the floor of an elevated plaza.
    stops = data["places"] if exterior else rows
    if any(_pin(p) in (tuple(path[0]), tuple(path[-1])) for p in stops if p["kind"] == "portal"):
        raise TraceError("portal floor unavailable")
    origin, goal = _pin(a), _pin(b)
    length = sum(math.dist(p, q) for p, q in pairwise(path))
    local = first == last
    # Two banks can lie inside overlapping search radii. A tiny segment
    # in their overlap is not a useful substitute for the requested trip.
    if (type(wide) is not bool or local and wide or length < 12
            or wide and along(origin, goal, path[-1])-along(origin, goal, path[0]) < separation(origin, goal)
            or length > min(1800, 2*math.dist(origin, goal)+192)
            or (not local and max(math.dist(path[0], origin), math.dist(path[-1], goal))
                > (LOCAL_RADIUS if wide else APPROACH))
            or (local and (math.dist(path[-1], goal) <= APPROACH
                          or any(math.dist(p, origin) > LOCAL_RADIUS for p in path)))):
        raise TraceError("outside adventure trail extent")

    def label(pin):
        if not exterior or pin["kind"] != "other":
            return pin["name"]
        # Stillmoor has two exterior Hillcrest markers. Keep their real
        # source coordinates visible even on a nearby approach.
        ambiguous = any(p.get("kind") == "other" and p.get("zoneId") == pin["zoneId"]
                        and p.get("name") == pin["name"] and _pin(p) != _pin(pin)
                        for p in data["places"])
        where = f" ({pin['x']}, {pin['z']})" if ambiguous else ""
        return pin["name"] + where + " exterior"

    def name(pin, pos):
        distance = math.dist(_pin(pin), pos)
        if not distance:
            return label(pin)
        kind = "approach" if distance <= APPROACH else "nearby trail"
        return f"{label(pin)} {kind} ({distance:.1f} away)"

    labels = [name(a, path[0]), *[f"Bend {i}" for i in range(1, len(path)-1)],
              f"{label(b)} trailhead" if local else name(b, path[-1])]
    points = []
    for label, (x, z) in zip(labels, path):
        y = surface.height_at(x, z)
        if y is None:
            raise TraceError("unsupported trail point")
        points.append(dict(name=label, kind="guide", action="travel", radius=None, xyz=[x, y, z]))

    for source, target, direction in ((a, b, points), (b, a, points[::-1])):
        route = [*direction[:-1], dict(direction[-1], kind="destination")]
        title = f"{route[0]['name']} to {route[-1]['name']}"
        # This names the two source pins only. A world-map path is
        # continuous, with no portal, teleport or zone-change instruction.
        zone = source["zone"]
        if target["zone"] != zone:
            zone += " → " + target["zone"]
        yield route_plan.validate_plan(dict(
            schema=route_plan.SCHEMA, name=title, zone=zone, mapId=data["mapId"],
            mapSha256=data["mapSha256"], axisOrder=["x", "y", "z"], upAxis="y",
            intent="travel", points=route, requiresFreshQualification=True, executionEligible=False))


def _validator(surface, footprints):
    """Separate dry-ground rechecks from ordinary movement-only rehearsals."""
    if not footprints:
        return None
    method = surface.validate_footprint
    # Avoid retaining a bound method (and hence the surface) in its weak
    # cache. A replaced validator must always trigger fresh checks.
    return getattr(method, "__func__", method)


def _footprint_failure(surface, doc, model):
    """Check both the authored XZ line and the actual, possibly curved steps.

    This additional ground-only test uses XZ. The complete source heights
    and swept motion were independently checked by the real follower.
    Include the start and final stop even when the actor is stationary.
    """
    try:
        for a, b in pairwise(point["xyz"] for point in doc["points"]):
            count = max(1, math.ceil(math.dist(a[::2], b[::2])))
            before = a
            for i in range(1, count+1):
                after = b if i == count else tuple(u+(v-u)*i/count for u, v in zip(a, b))
                surface.validate_footprint(before, after)
                before = after
        before = model["samples"][0]["xyz"]
        for sample in model["samples"]:
            after = sample["xyz"]
            surface.validate_footprint(before, after)
            before = after
    except TraceError as error:
        return dict(footprint=before, reason=str(error))
    return None


def _survey_matches(data, model):
    """Require the whole current survey even when reusing older XZ proposals."""
    keys = ("adventureSha256", "regionSha256", "linkSha256", "linkOutlineSha256", "outlineSha256",
            "hubSha256", "hubOutlineSha256", "passageSha256", "passageOutlineSha256",
            "landmarkSha256", "landmarkOutlineSha256", "obsidianSha256")
    return bool(data.get("adventureSha256")) and all(model.get(k) == data.get(k) for k in keys)


def _check(data, surface, rows, first, last, path, *, wide=False, footprints=False, exterior=False):
    """Exercise both directions independently. A one-way success earns no pair.

    Only the final destination may be a stop. Keep a concise diagnostic of
    a failed direction, including a steering hint for the next search. A
    successful model must use the actual serialized plan and walking layer.
    """
    docs, runs = [], []
    if exterior and not footprints:
        raise TraceError("landmarks require dry-ground clearance")
    for doc in _documents(data, surface, rows, first, last, path, wide=wide, exterior=exterior):
        raw = route_plan.dumps_plan(doc).encode()
        model = prototype_run.run(raw, data, surface=surface)["model"]
        samples = model["samples"]
        end = samples[-1]["xyz"] if samples else None
        last_point = len(doc["points"])-1
        valid = (model["status"] == "arrived" and model["surfaceModel"] is True
                 and model["planSha256"] == hashlib.sha256(raw).hexdigest()
                 and _survey_matches(data, model)
                 and model["requiredStops"] == model["settledStops"] == [last_point]
                 and model["releasedAtEnd"] and model["lastObservedRelease"]
                 and not model["rejoins"] and not model["simulatedActions"]
                 and not model["executionEligible"] and not model["gameInputSent"]
                 and end and math.dist(end[::2], doc["points"][-1]["xyz"][::2]) <= .300001)
        runs.append(dict(direction="return" if docs else "outbound", accepted=bool(valid),
                         seconds=model["elapsedSeconds"], reason=model["reason"], end=end,
                         planSha256=model["planSha256"], tight=bool(model.get("tightBends"))))
        if valid and footprints:
            failed = _footprint_failure(surface, doc, model)
            if failed:
                runs[-1].update(failed, accepted=False)
                return [], runs
        if model["rejoins"]:
            # The controller may have arrived via a bypass the user
            # cannot see in the authored guides. Try to author a visible
            # alternative at that first diversion. Preserve the actual end.
            first_rejoin = model["rejoins"][0]
            runs[-1].update(rejoin=first_rejoin["xyz"], rejoinSeconds=first_rejoin["time"])
        if not valid:
            return [], runs
        docs.append(doc)
    return docs, runs


def _local(search, center):
    """Offer distinct trails near a hub, with no implicit leg to another pin."""
    # Long radial trails first. Vary the bearing before accepting a shorter
    # route. Offset starts let a building surround the named map marker.
    # Some pins lie over unsupported water or a missing structure. Use a
    # separately named nearby trail in that case. Never imply a connection
    # between the named hub and the offset start or extrapolate a height.
    sectors = set()
    for start in nearby(center, LOCAL_RADIUS):
        # A blocked entrance can otherwise consume all 48 attempts on
        # adjacent vertices in the same courtyard. Sample the nearest
        # valid vertex in distinct six-unit squares around the marker.
        sector = start[0]//6, start[1]//6
        if sector in sectors or not search.point(start):
            continue
        if len(sectors) >= 48:
            return
        sectors.add(sector)
        for distance in (72, 52, 36, 28, 24, 18, 14):
            for i in range(16):
                angle = i*math.pi/8
                end = (start[0]+round(distance*math.cos(angle)),
                       start[1]+round(distance*math.sin(angle)))
                if APPROACH < math.dist(end, center) <= LOCAL_RADIUS and search.visible(start, end):
                    yield [start, end]


def _repair(data, surface, rows, first, path, runs, trials, *, wide=False, footprints=False, exterior=False):
    """Retest a few adjustments before abandoning a near miss.

    Work from the failed end, while always testing the original outbound
    trip first. A later block can provide a better search hint. It never
    counts as a successful trial. Limit this expensive step to 12 full
    rehearsals for a single proposal. Nothing about the follower changes.
    """
    search = Search(surface, narrow=True, footprints=footprints)
    remaining = 12
    while remaining:
        failure = runs[-1]
        blocked = failure.get("footprint", failure.get("rejoin", failure["end"]))
        if not blocked or not ("footprint" in failure or "rejoin" in failure or failure["reason"] in (
                "excessive-sweep-grade", "outside-ground-support", "possible-water")
                or failure["reason"].startswith("mapped obstacle ")):
            break
        reverse = failure["direction"] == "return"
        way = path[::-1] if reverse else path
        for detour in search.detours(way, blocked[::2]):
            remaining -= 1
            candidate = detour[::-1] if reverse else detour
            try:
                docs, new = _check(data, surface, rows, first, first+1, candidate,
                                   wide=wide, footprints=footprints, exterior=exterior)
            except TraceError as error:
                trials.append(dict(detour=True, error=str(error)))
                if not remaining:
                    break
                continue
            trials.append(dict(detour=True, runs=new))
            if docs:
                return candidate
            if not remaining:
                break
            # A half-second of simulated motion is about three units.
            # Avoid cycling between nearly identical spots on a bend.
            before = failure.get("rejoinSeconds", failure["seconds"])
            after = new[-1].get("rejoinSeconds", new[-1]["seconds"])
            if len(new) > len(runs) or len(new) == len(runs) and after >= before+.5:
                path, runs = candidate, new
                break
        else:
            break
    return None


def _attempt(data, surface, rows, first, last, *, wide=False, narrow=False, footprints=False):
    """Search one connection. Retain exact offsets and all rehearsal failures."""
    before = time.perf_counter()
    search = Search(surface, narrow=narrow, footprints=footprints)
    hillside = Search(surface, hillside=True, shared=search, narrow=narrow, footprints=footprints)
    start, end = _pin(rows[first]), _pin(rows[last])
    local = first == last
    trials, result = [], None
    options = _local(search, start) if local else None
    current = search
    may_repair = narrow and not local
    for attempt in range(8 if wide else 6):
        if local:
            path = next(options, None)
            if not path:
                trials.append(dict(error="no supported nearby trail"))
                break
        else:
            # Start with the ordinary lattice. A stricter bank check can
            # avoid a failed steering line without changing the endpoint.
            current = hillside if attempt in (1, 3, 6) else search
            # Multi-source searches around an enclosed town can spend
            # the original 40k budget before finding a reachable gate.
            # Only the last, wide retry gets a larger bounded frontier.
            budget = 120000 if wide and narrow else 40000
            chain = current.find(start, end, wide=wide, limit=budget)
            if not chain:
                trials.append(dict(error=current.failure, hillside=current.hillside))
                if current is hillside:
                    continue
                break
            path = current.simplify(chain)
            if not path:
                trials.append(dict(error="failed chord check", hillside=current.hillside))
                continue
        try:
            docs, runs = _check(data, surface, rows, first, last, path, wide=wide, footprints=footprints)
        except TraceError as error:
            trials.append(dict(error=str(error)))
            break
        trials.append(dict(runs=runs, hillside=current.hillside))
        accepted = bool(docs)
        if not accepted and may_repair:
            may_repair = False
            adjusted = _repair(data, surface, rows, first, path, runs, trials,
                               wide=wide, footprints=footprints)
            if adjusted:
                path = adjusted
                accepted = True
        if accepted:
            result = dict(first=first, last=last, path=path, wide=wide,
                          offsets=[math.dist(start, path[0]), math.dist(end, path[-1])],
                          length=sum(math.dist(p, q) for p, q in pairwise(path)))
            break
        if not local:
            if runs[-1]["end"] is None:
                break
            failed = runs[-1]
            current.avoid.append(failed.get("footprint", failed.get("rejoin", failed["end"]))[::2])
    elapsed = round(time.perf_counter()-before, 3)
    label = rows[first]["name"] + (" local trail" if local else " to " + rows[last]["name"])
    if wide:
        label += " (nearby)"
    if narrow:
        label += " (tight gaps)"
    status = (f"both directions, {result['length']:.1f} units, offsets "
              f"{result['offsets'][0]:.1f}/{result['offsets'][1]:.1f}" if result else "unresolved")
    print(f"{rows[0]['zone']} | {label} | {status} | {elapsed:.3f}s", flush=True)
    return dict(first=first, last=last, seconds=elapsed, trials=trials, result=result)


def _connection(data, surface, rows, first, *, footprints=False):
    """Try generous clearance before tight gaps and keep closer approaches.

    A tighter search can take an attractive shortcut that fails while
    steering, while a conservative chord takes a longer successful turn.
    Finish both close approaches before falling back to distant banks.
    A disconnected lattice has no new edges on the tighter sweep pass.
    """
    check = dict(first=first, last=first+1, seconds=0., result=None)
    for wide in (False, True):
        key = "nearbyTrials" if wide else "trials"
        check[key] = []
        for narrow in (False, True):
            trial = _attempt(data, surface, rows, first, first+1, wide=wide,
                             narrow=narrow, footprints=footprints)
            check[key].extend(dict(row, narrow=narrow) for row in trial["trials"])
            check["seconds"] += trial["seconds"]
            if trial["result"]:
                check["result"] = trial["result"]
                return check
            error = trial["trials"][0].get("error")
            if (error in ("no start approach", "no end approach", "no lattice connection")
                    or error == "search budget" and not wide):
                break
    return check


def _write(data, surface, rows, folder, *, connections_only=False, footprints=False, refresh=False):
    """Prefer a replayed zone over replacing carefully tuned guides by default."""
    linked = connections_only or bool(data.get("linkSha256"))
    key = _binding(data, rows, linked=linked)
    if not refresh and (folder / (key+".json")).is_file():
        # A broad search may find only a local walk where more detailed
        # authoring connected two hubs. Reuse never trusts yesterday's
        # outcome. The current validator must accept both directions.
        verified = _load(data, surface, folder, connections_only=connections_only,
                         footprints=footprints, selected_rows=rows)
        if verified:
            count = len(verified)//2
            print(f"{rows[0]['zone']} | kept {count} rechecked pairs | use --refresh to replace", flush=True)
            return count
    checks = []
    for i in range(len(rows)-1):
        if any(p["kind"] != "questhub" for p in rows[i:i+2]):
            checks.append(dict(first=i, last=i+1, seconds=0, result=None,
                               trials=[dict(error="map-only portal, arrival floor unverified")]))
            continue
        checks.append(_connection(data, surface, rows, i, footprints=footprints))
    if not connections_only:
        visited = {i for row in checks if row["result"] for i in (row["first"], row["last"])}
        checks.extend(_attempt(data, surface, rows, i, i, footprints=footprints) for i, row in enumerate(rows)
                      if row["kind"] == "questhub" and i not in visited)
    report = dict(schema=SCHEMA, binding=key, adventureSha256=data["adventureSha256"],
                  regionSha256=data.get("regionSha256"), zone=rows[0]["zone"],
                  linkSha256=data.get("linkSha256"), outlineSha256=data.get("outlineSha256"),
                  classification="OFFLINE_MODEL_ONLY", checks=checks)
    _save(folder, key, report)
    return sum(row["result"] is not None for row in checks)


def _save(folder, key, report):
    """Replace a single private search cache only after a complete write."""
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=folder, delete=False) as handle:
        tmp = Path(handle.name)
    try:
        tmp.write_text(json.dumps(report, allow_nan=False, indent=2), encoding="utf-8")
        tmp.replace(folder / (key+".json"))
    finally:
        tmp.unlink(missing_ok=True)


def plans(data, surface, *, folder=CACHE, footprints=False):
    """Return verified forward/reverse plans. Absent or stale packs add none.

    Search runs only through the developer CLI. Page builds read a bounded
    generated document per zone, then repeat the complete controller check
    against installed layers. Failed rechecks cannot become editor examples.
    """
    return _load(data, surface, folder, connections_only=False, footprints=footprints)


def connections(data, surface, *, folder=CACHE, footprints=False):
    """Return separately bound new journeys, excluding local fallback trails."""
    return _load(data, surface, folder, connections_only=True, footprints=footprints)


def _load(data, surface, folder, *, connections_only, footprints, selected_rows=None):
    if not data.get("adventureSha256") or not surface.matches(data):
        return []
    try:
        zones = ({selected_rows[0]["zone"]: selected_rows} if selected_rows is not None
                 else _additional(data) if connections_only else _targets(data))
    except (ValueError, KeyError, TypeError):
        return []
    output = []
    memo = _RECHECKED.setdefault(surface, {})
    for rows in zones.values():
        try:
            linked = bool(data.get("linkSha256"))
            key = _binding(data, rows, linked=linked)
            if linked and not connections_only and not (folder / (key+".json")).exists():
                # Older surveys remain useful. Recheck their geometry on
                # the complete current surface, including new obstructions.
                linked = False
                key = _binding(data, rows)
            raw = _read_bounded(folder / (key+".json"), 256 << 10, "adventure trails")
            digest = hashlib.sha256(raw).digest()
            identity = key, _validator(surface, footprints)
            if identity in memo and memo[identity][0] == digest:
                output.extend(deepcopy(memo[identity][1]))
                continue
            report = _strict_json(raw, "adventure trails")
            if (type(report) is not dict or report.get("schema") != SCHEMA or report.get("binding") != key
                    or report.get("adventureSha256") != data["adventureSha256"]
                    or report.get("linkSha256") != (data["linkSha256"] if linked else None)
                    or linked and any(report.get(k) != data.get(k)
                                      for k in ("regionSha256", "outlineSha256"))
                    or type(report.get("checks")) is not list or len(report["checks"]) > 5):
                continue
            seen, endpoints, titles = set(), set(), set()
            zone_plans = []
            for check in report["checks"]:
                result = check["result"]
                if result is None:
                    continue
                pair = result["first"], result["last"]
                # Two banks of the same named marker can support
                # different trips. A separately authored alternative
                # must follow the ordinary entry and pass both checks.
                # Never shadow a nearby walk with a duplicate label.
                alternate = check.get("alternate", False)
                if (type(alternate) is not bool or alternate != (pair in seen)
                        or (connections_only or alternate) and pair[0] == pair[1]):
                    raise TraceError("unexpected adventure trail")
                seen.add(pair)
                try:
                    docs, _ = _check(data, surface, rows, *pair, result["path"],
                                     wide=result["wide"], footprints=footprints)
                except TraceError:
                    # A terrain change may invalidate a single proposal.
                    # Keep checking independent legs against this surface.
                    continue
                if docs:
                    ends = tuple(tuple(doc["points"][0]["xyz"]) for doc in docs)
                    if (pair, ends) in endpoints or any(doc["name"] in titles for doc in docs):
                        raise TraceError("duplicate adventure trail")
                    endpoints.add((pair, ends))
                    titles.update(doc["name"] for doc in docs)
                    zone_plans.extend(docs)
            memo[identity] = digest, deepcopy(zone_plans)
            output.extend(zone_plans)
        except (TraceError, KeyError, TypeError, IndexError, OverflowError):
            continue
    return output


def main():
    """Survey the selected zones and report missing connections separately."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zone", action="append", help="installed zone name, repeatable")
    parser.add_argument("--connections", action="store_true", help="only new connecting survey pairs")
    parser.add_argument("--footprints", action="store_true", help="require full dry-ground clearance")
    parser.add_argument("--refresh", action="store_true",
                        help="replace selected survey files even when checked pairs remain")
    args = parser.parse_args()
    data = route_editor._map(LAYERS)
    if not data.get("adventureSha256"):
        parser.error("Install the pinned adventure terrain before searching.")
    surface = RouteSurface(data)
    zones = _additional(data) if args.connections else _targets(data)
    if not zones:
        parser.error("Install the connecting survey before searching additional pairs.")
    if set(args.zone or []) - zones.keys():
        parser.error("Choose an installed zone from " + ", ".join(zones))
    counts = {zone: _write(data, surface, rows, CACHE, connections_only=args.connections,
                           footprints=args.footprints, refresh=args.refresh)
              for zone, rows in zones.items()
              if not args.zone or zone in args.zone}
    print(f"{sum(counts.values())} reversible offline trips in {sum(bool(n) for n in counts.values())}"
          f"/{len(counts)} selected zones")
    return 0 if all(counts.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
