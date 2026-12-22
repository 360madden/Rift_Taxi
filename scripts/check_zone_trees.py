"""Check up to four short offline tree detours in each installed hub survey.

Run python -B -m scripts.check_zone_trees from Taxi with the private map
layers and Node.js installed. Add --hubs to restrict sampling to additional
hub tiles. Use --tiles instead to try each mapped trunk tile once and
require dry ground beneath all simulated motion, including automatic
bypasses. The JSON on stdout includes source positions
and body IDs. Keep it private. Exit 1 means at least one requested survey
did not yield a checked example. No writes, network, game process, browser,
input injection or artificial blockers are used by this check.

Each example is selected near a named pin within its static source tiles.
It establishes contact and two simulated arrivals only for that example.
Tile membership does not establish a zone boundary or current live state.
"""
import argparse
from collections import Counter
from itertools import islice, pairwise, product
import json
import math
from pathlib import Path
import subprocess

from rift_taxi.contracts import TraceError
from rift_taxi.route_editor import _map
from rift_taxi.route_plan import dumps_plan
from rift_taxi.route_surface import RouteSurface
from scripts import adventure_targets, hub_targets, prototype_run, region_targets
from scripts.check_patrol_waves import _safe, require


ROOT = Path(__file__).resolve().parents[1]
LAYERS = ROOT / "artifacts/route-planner"

# One local Node process handles the entire batch. Load the editor's actual
# short-leg search, ordered footprint index and precise terrain callback.
# The canvas stub only supplies an initial size. No drawing or DOM is used.
SEARCH = r"""
const fs=require("node:fs"),vm=require("node:vm");
const code=["review","terrain","atlas","detour"].map(name=>fs.readFileSync(name+".js","utf8")).join("\n");
const api={window:{devicePixelRatio:1}};
const create=vm.runInNewContext(code+"\ncreateAtlas",api);
const {map,cases}=JSON.parse(fs.readFileSync(0,"utf8"));
const canvas={getContext:()=>({}),getBoundingClientRect:()=>({width:800,height:500})};
const atlas=create(canvas,map,()=>{});
const results=cases.map(([start,end])=>{
  const {points,reason}=api.suggestDetour(start,end,map.features,atlas.ground);
  if(!points.length)return {reason};
  const path=[start,...points,end].map(xyz=>({xyz}));
  const review=api.routeReview(path,map.features,atlas.ground);
  if(review.incomplete||review.legs.length||
     api.terrainReview(path,atlas.ground,atlas.possibleWater).legs.length)
    return {reason:"suggestion still flagged in editor"};
  return {points};
});
process.stdout.write(JSON.stringify(results));
"""


def _contacts(surface, endpoints, body):
    """Check the entire direct chord and count substeps refused for this mesh.

    Endpoints must be clear. Follow exact planar terrain cuts and subdivide
    to at most 0.5 XZ units per sweep. Reject any other reported refusal.
    A first contact cannot rule out overlapping bodies in the same substep.
    """
    for p in endpoints:
        surface.validate_sweep(p, p)
    hits = 0
    for a, b in pairwise(surface.profile(endpoints)):
        n = max(1, math.ceil(math.dist(a[::2], b[::2]) / .5))
        previous = a
        for i in range(1, n + 1):
            current = tuple(x + (y - x) * i / n for x, y in zip(a, b))
            try:
                surface.validate_sweep(previous, current)
            except TraceError as error:
                if str(error) != "mapped obstacle tree " + body:
                    raise
                hits += 1
            previous = current
    return hits


def _cases(zone, pins, trunks, surface, stats, *, extra=None, owner=None):
    """Prefer compact walk-height projections near the selected quest hubs."""
    if owner is not None:
        # A body belongs to its placement tile even if some of its low
        # geometry reaches another tile, or its origin is outside the grid.
        origins = [owner]
    elif extra is None:
        origins = adventure_targets.tiles_for_hubs({zone: pins})
    else:
        # These are individual neighborhoods. Do not survey arbitrary
        # straight lines between unrelated pins in the same zone.
        origins = {(x,z) for x,z in extra if any(x-24 <= p["x"] <= x+280
                                                and z-24 <= p["z"] <= z+280 for p in pins)}
    owners = {f"world_{x}_{z}.cdr" for x, z in origins}
    ranked = []
    for f in trunks:
        if f["bodyId"].split("|", 1)[0] not in owners:
            continue
        stats["trunkParts"] += 1
        xs, zs = zip(*f["polygon"])
        if max(max(xs)-min(xs), max(zs)-min(zs)) > 5:
            continue
        x, z = (min(xs)+max(xs))/2, (min(zs)+max(zs))/2
        distance = min(math.hypot(x-p["x"], z-p["z"]) for p in pins)
        ranked.append((distance, x, z, f["bodyId"]))

    # Bound work in dense forests. One source placement can contain multiple
    # mesh bodies and many projected parts. Count that placement only once.
    # Test axes and diagonals first. Sparse surveys can run out of clear
    # approaches, so allow a second pass at intermediate 15-degree bearings.
    axes = ((6, 0), (0, 6), (4, 4), (4, -4), (4, 0), (0, 4))
    oblique = [(6*math.cos(math.radians(i)), 6*math.sin(math.radians(i)))
               for i in range(15, 180, 15) if i % 45]
    selected = set()
    for offsets, (distance, x, z, body) in product((axes, oblique), sorted(ranked)[:500]):
        placement = body.split("@", 1)[0]
        if placement in selected:
            continue
        for dx, dz in offsets:
            stats["chords"] += 1
            endpoints = []
            for sign in (-1, 1):
                u, v = round(x+sign*dx, 3), round(z+sign*dz, 3)
                y = surface.height_at(u, v)
                if y is not None:
                    endpoints.append([u, round(y, 4), v])
            if len(endpoints) < 2:
                stats["missingOrWater"] += 1
                continue
            try:
                hits = _contacts(surface, endpoints, body)
            except TraceError:
                stats["obstructedOrUnsupported"] += 1
                continue
            # Prefer several positive substeps to a single grazing contact.
            if hits < 3:
                stats["insufficientContact"] += 1
                continue
            selected.add(placement)
            stats["contacts"] += 1
            yield dict(zone=zone, bodyId=body, endpoints=endpoints,
                       contactSteps=hits, nearestPinXZ=round(distance, 3))
            # Dense woods can have many otherwise clear endpoints inside
            # the editor's wider outline margin. Limit JS work to 20 cases.
            if len(selected) >= 20:
                return
            break


def _proposals(data, cases):
    """Send only display geometry and coordinates to the fixed planner scripts."""
    if not cases:
        return []
    layers = {k: data[k] for k in ("features", "terrain", "alternatingTriangles", "waterReviewY")}
    request = dict(map=layers, cases=[c["endpoints"] for c in cases])
    result = subprocess.run(["node", "-e", SEARCH], cwd=ROOT / "rift_taxi/planner",
                            input=json.dumps(request, allow_nan=False, separators=(",", ":")).encode(),
                            stdout=subprocess.PIPE, check=True, timeout=90)
    return json.loads(result.stdout)


def _run(zone, xyz, data, surface):
    """Use the same inert travel plan and map snapshot as a desktop rehearsal."""
    points = [dict(name=f"Tree check {i+1}", xyz=p, action="travel", radius=None,
                   kind="destination" if i == len(xyz)-1 else "guide") for i, p in enumerate(xyz)]
    raw = dumps_plan(dict(schema="taxi.route-plan/1", name="Tree check", zone=zone,
                          mapId=data["mapId"], mapSha256=data["mapSha256"], intent="travel",
                          axisOrder=["x", "y", "z"], upAxis="y", points=points,
                          requiresFreshQualification=True, executionEligible=False)).encode()
    result = prototype_run.run(raw, data, surface=surface)
    # The desktop can return a blocked standard turn and a tighter retry.
    # Inspect the release and offline gates of both independent traces.
    for model in result.values():
        _safe(model)
        require(model["surfaceModel"], "missing mapped movement checks")
    return result["model"]


class _FootprintRefusal(Exception):
    """A tile example failed the extra width check, separate from a bad model."""


def _travel(model, surface, *, dry=False):
    """Recheck every step, including a controller's automatic side path.

    These cases have no displacement events. A skipped or teleported
    step must fail even if its end happens to be clear and on schedule.
    """
    travel = 0.
    require(not model["displacements"], "unexpected tree check displacement")
    for first, second in pairwise(model["samples"]):
        p, q = first["xyz"], second["xyz"]
        step = math.dist(p[::2], q[::2])
        require(abs(step - first["forwardSeconds"]*6) < 1e-5, "unexplained tree check motion")
        if p != q:
            surface.validate_sweep(p, q)
            travel += step
        if dry:
            try:
                surface.validate_footprint(p, q)
            except TraceError as exc:
                if str(exc) not in ("possible-water", "unsupported terrain edge", "bridge-near-ground-trail"):
                    raise
                raise _FootprintRefusal(str(exc)) from exc
    return round(travel, 4)


def _rehearse(case, guides, data, surface, *, dry=False):
    """Accept only the same repaired path in both directions without extra rejoining."""
    zone, (a, b) = case["zone"], case["endpoints"]
    record = dict(case, direct={}, guides=guides)
    path = [a, *guides, b]
    for direction, points in (("forward", path), ("reverse", path[::-1])):
        model = _run(zone, points, data, surface)
        if model["status"] != "arrived":
            return None, f"{direction} {model['reason']}"
        if model["rejoins"]:
            return None, f"{direction} needed extra recovery"
        require(model["settledStops"] == model["requiredStops"] == [len(points)-1],
                "repaired route did not settle at the original destination")
        travel = _travel(model, surface, dry=dry)
        miss = math.dist(points[-1][::2], model["samples"][-1]["xyz"][::2])
        record[direction] = dict(seconds=model["elapsedSeconds"], missXZ=round(miss, 5),
                                 movementXZ=travel, tightBends=bool(model.get("tightBends")))
    # Keep successful automatic recoveries on the direct travel plan
    # distinct from genuine blocks. A reverse run must be observed separately.
    for direction, endpoints in (("forward", [a, b]), ("reverse", [b, a])):
        direct = _run(zone, endpoints, data, surface)
        _travel(direct, surface, dry=dry)
        if direct["status"] == "blocked" and direct["reason"] == "mapped obstacle tree " + case["bodyId"]:
            outcome = "blocked"
        elif direct["status"] == "arrived" and any(r["reroute"] for r in direct["rejoins"]):
            require(direct["settledStops"] == direct["requiredStops"] == [1],
                    "automatic bypass missed the destination")
            outcome = "automatic bypass"
        else:
            return None, f"{direction} direct leg did not reproduce the obstacle"
        record["direct"][direction] = outcome
    return record, None


def _tree_tiles(data):
    """Partition projected parts by source CDR. Never fill an empty tile
    with an easier tree from next door, even when the canopy overlaps.
    """
    origins = {f"world_{x}_{z}.cdr": (x, z) for x, z in data["provenance"]["bodyTilesXZ"]}
    groups = {tile: [] for tile in sorted(origins.values())}
    for f in data["features"]:
        if f["kind"] == "trunk":
            key = f["bodyId"].split("|", 1)[0]
            require(key in origins, "unattributed trunk projection")
            groups[origins[key]].append(f)
    return groups


def _edge_cases(name, pins, trunks, surface, stats):
    """Try exposed sides of trees when longer center crossings fail.

    A tree beside a rock can have no clean six-unit approach through its
    center. Probe a shorter chord through an exposed part or just to one
    side. Keep the same minimum of three independent mesh contact steps,
    clear endpoints, planner, full-width tests and both movement directions.
    No origin on its own qualifies as evidence of a collision.
    """
    sites = []
    for f in trunks:
        xs, zs = zip(*f["polygon"])
        center = ((min(xs)+max(xs))/2, (min(zs)+max(zs))/2)
        for x, z in (center, *f["polygon"]):
            height = surface.height_at(x, z)
            if height is None:
                continue
            p = (x, height, z)
            try:
                surface.validate_sweep(p, p)
            except TraceError as exc:
                if str(exc) == "mapped obstacle tree " + f["bodyId"]:
                    sites.append((x, z, f["bodyId"]))
    # Limit expensive editor retries to a few dozen real crossings.
    # Half-lengths and lateral distances are horizontal source units.
    seen = set()
    spread = (0., .4, -.4, .8, -.8)
    for shift, radius, angle, (x, z, body) in product(
            spread, (3., 2., 4.5), range(0, 180, 15), sites[:512]):
        if stats["sideProbes"] >= 6000 or stats["sideContacts"] >= 36:
            return
        dx, dz = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        x, z = x-dz*shift, z+dx*shift
        ends = tuple((round(x+dx*r, 3), round(z+dz*r, 3)) for r in (-radius, radius))
        if (body, ends) in seen:
            continue
        seen.add((body, ends))
        stats["sideProbes"] += 1
        endpoints = []
        for u, v in ends:
            y = surface.height_at(u, v)
            if y is not None:
                endpoints.append([u, round(y, 4), v])
        if len(endpoints) != 2:
            continue
        try:
            hits = _contacts(surface, endpoints, body)
        except TraceError:
            continue
        if hits >= 3:
            stats["sideContacts"] += 1
            distance = min(math.hypot(x-p["x"], z-p["z"]) for p in pins)
            yield dict(zone=name, bodyId=body, endpoints=endpoints, exposedSide=True,
                       contactSteps=hits, nearestPinXZ=round(distance, 3))


def _tile_examples(data, surface):
    """Find a two-way detour per occupied tile with bounded retries.

    Send several candidates for unsolved tiles together. Drawing layers
    are large, so each round shares a single Node process. Keep unsuccessful
    tiles in the denominator. No comparison across different tiles relies
    on an assumed zone boundary.
    """
    groups = _tree_tiles(data)
    pins = [p for p in data["places"] if p["kind"] == "questhub" and not p.get("approximate")]
    stats, rejected, examples, sources, sides = {}, {}, {}, {}, {}
    empty = []
    for tile, trunks in groups.items():
        if not trunks:
            empty.append(tile)
            continue
        name = f"Tile {tile[0]} {tile[1]}"
        stats[name], rejected[name], examples[name] = Counter(), Counter(), []
        sources[name] = _cases(name, pins, trunks, surface, stats[name], owner=tile)
        sides[name] = _edge_cases(name, pins, trunks, surface, stats[name])
    require(pins and sources, "no quest hubs or mapped trunk tiles")
    for pool, batch in ((sources, 1), (sources, 3), (sources, 6), (sources, 10), (sides, 6), (sides, 30)):
        cases = [c for name, stream in pool.items() if not examples[name]
                 for c in islice(stream, batch)]
        if not cases:
            continue
        for case, proposal in zip(cases, _proposals(data, cases), strict=True):
            name = case["zone"]
            if examples[name]:
                continue
            if not proposal.get("points"):
                rejected[name][proposal["reason"]] += 1
                continue
            try:
                record, refusal = _rehearse(case, proposal["points"], data, surface, dry=True)
            except _FootprintRefusal as exc:
                # Extra ground-width screening can remove an otherwise
                # successful centerline. Never suppress a failed sweep.
                record, refusal = None, str(exc)
            if record:
                examples[name].append(record)
            else:
                rejected[name][refusal] += 1
    report = _summary(data, "all trunk tiles", stats, examples, rejected)
    return dict(report, checkedTiles=len(sources), totalTiles=len(groups), withoutTrunks=empty,
                passedTiles=len(sources)-len(report["missing"]), dryFootprint=True)


def check(*, hubs=False, tiles=False):
    """Return up to four distinct tree placements per survey with refusal counts."""
    # An all-world region keeps the original map identity without parsing
    # imagery. The normal loader still verifies the private terrain and mesh pins.
    data = _map(LAYERS, region=(0, 0, 16384, 16384))
    require(data.get("adventureSha256") and data.get("regionSha256"), "need both pinned surveys")
    surface = RouteSurface(data)
    if tiles:
        return _tile_examples(data, surface)
    extra = None
    if hubs:
        require(data.get("hubSha256"), "need the additional hub survey")
        extra = hub_targets.tiles(data["places"])
        sites = hub_targets.hubs(data["places"])
    else:
        sites = {**adventure_targets.hubs(data["places"]), **region_targets.hubs(data["places"])}
    trunks = [f for f in data["features"] if f["kind"] == "trunk"]
    stats = {zone: Counter() for zone in sites}
    cases = [case for zone, pins in sites.items()
             for case in _cases(zone, pins, trunks, surface, stats[zone], extra=extra)]
    examples = {zone: [] for zone in sites}
    rejected = {zone: Counter() for zone in sites}
    for case, proposal in zip(cases, _proposals(data, cases), strict=True):
        zone = case["zone"]
        if len(examples[zone]) >= 4:
            continue
        if not proposal.get("points"):
            rejected[zone][proposal["reason"]] += 1
            continue
        record, refusal = _rehearse(case, proposal["points"], data, surface)
        if record:
            examples[zone].append(record)
        else:
            rejected[zone][refusal] += 1
    return _summary(data, "additional hubs" if hubs else "main surveys", stats, examples, rejected)


def _summary(data, sample, stats, examples, rejected):
    """Count complete placement pairs separately from direct controller outcomes."""
    missing = [zone for zone, rows in examples.items() if not rows]
    directions = Counter(result for rows in examples.values() for case in rows
                         for result in case["direct"].values())
    counts = {} if sample == "all trunk tiles" else dict(
        checkedZones=len(examples), passedZones=len(examples)-len(missing))
    return dict(sample=sample, **counts, missing=missing,
                distinctPlacements=len({c["bodyId"].split("@", 1)[0]
                                        for rows in examples.values() for c in rows}),
                repairedDirections=sum(directions.values()), directDirections=directions,
                maps={k: data.get(k) for k in ("mapSha256", "treeSha256", "boundsSha256",
                                               "adventureSha256", "regionSha256", "linkSha256",
                                               "hubSha256", "passageSha256", "outlineSha256",
                                               "linkOutlineSha256", "hubOutlineSha256",
                                               "passageOutlineSha256", "seamTrunksSha256",
                                               "landmarkSha256", "landmarkOutlineSha256",
                                               "landmarkSeamTrunksSha256")},
                screening=stats, rejected=rejected, examples=examples, gameInputSent=False,
                executionEligible=False, worldCollisionVerified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--hubs", action="store_true")
    mode.add_argument("--tiles", action="store_true")
    report = check(**vars(parser.parse_args()))
    print(json.dumps(report, indent=2, allow_nan=False))
    raise SystemExit(int(bool(report["missing"])))
