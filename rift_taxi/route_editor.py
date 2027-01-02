"""Build a private, standalone offline RiftTaxi map and route editor.

Use `python -m rift_taxi.route_editor --layers DIR --guide GUIDE --out FILE`.
All map data and code are embedded locally. Opening the result needs only
a modern browser. There is no server, online dependency or input endpoint.
The map file can contain private game imagery and belongs outside Git.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import zlib

from . import adventure_layers
from .contracts import TraceError, _read_bounded
from .route_plan import MAX_BYTES, dumps_plan, loads_plan, validate_plan
from .plan_rehearsal import SCENARIOS, rehearse_bytes
from .route_surface import RouteSurface
from .watch_guide import load_watch_guide
from .watch_journey import GUIDE_SHA256


def _finite(values):
    return all(type(v) in (int, float) and math.isfinite(v) and abs(v) <= 1e6 for v in values)


def _layer(folder, name, schema):
    """Read only named local files. Embedded URLs and third-party code are forbidden."""
    if folder is None or not (folder / name).exists():
        return {}, None
    raw = _read_bounded(folder / name, 256 << 20, name)
    layer = json.loads(raw)
    if type(layer) is not dict or layer.get("schema") != schema:
        raise TraceError(f"unsupported map layer {name}")
    return layer, hashlib.sha256(raw).hexdigest()


def _places(folder):
    """Named points are for browsing. Approximate zone centers are never stops."""
    if folder is None or not (folder / "places.json").is_file():
        return [], None
    raw = _read_bounded(folder / "places.json", 2 << 20, "places.json")
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) > 5000:
        raise TraceError("invalid place list")
    for row in rows:
        if (not isinstance(row, dict) or not _finite((row["x"], row["z"]))
                or any(type(row[k]) is not str or not 0 < len(row[k]) <= 200
                       for k in ("name", "zone", "kind"))):
            raise TraceError("invalid place")
    return rows, hashlib.sha256(raw).hexdigest()


_IMAGERY = ("tiles-world.json", "tiles-silverwood.json", "tiles.json")
# Exact retained packs whose OBJ faces were checked for alternating cell
# diagonals. A new export must not inherit a triangulation by filename.
_WATCH_PACKS = frozenset({
    "0d0018d9c36b21a270b385390fff9bd0fb3f2c10367e28194305daa9092c5514",
    "40f3f2e7f96d339dc6ef4ff1551483a8121b3e214e5be3ecdd5c2faf8c75a40e",
})
# Other worlds may share this triangulation but have different water
# levels and object inventories. Keep those qualifications independent.
_TRIANGLE_PACKS = _WATCH_PACKS
_DECK_PACK = "2c5f404a127c5a85646f1085138021dbf3aef08003b61397d1a2bf53b98c4519"
_BRIDGE_MESH = "e8e3a30cbe887146b399f53faf38c8bd7ac9628c9d243b163b160dea7421f72e"
_TREE_MESH = "91b6bb22fc9010ea6d950e0b24593d23a1a2804c04d3731b5815cc85cb906ccc"
_EAST_BOUNDS = "fa493fce1247e22d3fb4d7d5408c901a1df5307663f94fdd7f31ec5e080c4705"
# The four adjacent Watch inventories all place water_chunk_test at
# Y=820. The export contains the riverbed, not a wet/dry cell mask.
# Withhold walking support on low ground throughout these local packs.
# This is a conservative review threshold, not a universal sea level.
_WATER_REVIEW_Y = 820.

# The verified geometry groups plants, props and effects under "other".
# These are the small fixed objects with individually identified collision
# bodies. Keep each box's own Y range. Do not promote an entire placement,
# a broad prop prefix or an origin with no recorded shape.
_FIXED_PROPS = frozenset({
    "Silverwood Lamp Post 01", "Guardian Lamp Post 01", "Lamp Wood 01",
    "Iron Fence 01", "Sawbench Med 01", "Bench 01", "Barrel Group 01",
    "Barrel 01", "Butter Churn 01", "Banner Guardian Pole 01",
    "Crate Group 03", "Armorrack 02", "Rack Weapon 01",
})


def _static_props(features):
    return [dict(f, kind="bound") if f.get("kind") == "other"
            and f.get("name") in _FIXED_PROPS else f for f in features]


def _map(folder, *, region=None):
    """Load one world, optionally for a worker restricted to an XZ region.

    A rehearsal still hashes the identical imagery bytes for map binding,
    but it neither renders nor decodes 40+ MiB of embedded pictures.
    """
    geometry = "geometry-extended.json" if folder and (folder / "geometry-extended.json").is_file() else "geometry.json"
    terrain, h1 = _layer(folder, geometry, "taxi.planner-geometry/1")
    deck, deck_sha = _layer(folder, "deck.json", "taxi.planner-deck/1")
    # Only the complete pair enables deck support in the Python model.
    # Keep the base map digest stable for existing documents.
    mesh, mesh_sha = _layer(folder, "bridge-mesh.json", "taxi.bridge-mesh/1")
    if mesh_sha and (mesh_sha != _BRIDGE_MESH or not deck_sha):
        raise TraceError("bridge mesh requires the verified deck and structure")
    if deck_sha and (deck_sha != _DECK_PACK or h1 not in _TRIANGLE_PACKS):
        raise TraceError("bridge overlay does not match the verified geometry")
    # Keep old plan digests stable, but bind the optional tree layer to
    # its exact source geometry. The desktop checks this separate digest
    # on every response, avoiding stale previews after a layer change.
    trees, tree_sha = _layer(folder, "tree-mesh.json", "taxi.tree-mesh/1")
    if tree_sha and (tree_sha != _TREE_MESH or trees.get("geometrySha256") != h1):
        raise TraceError("tree overlay does not match the verified geometry")
    bounds, bounds_sha = _layer(folder, "east-bounds.json", "taxi.planner-bounds/1")
    if bounds_sha and (bounds_sha != _EAST_BOUNDS or bounds.get("geometrySha256") != h1):
        raise TraceError("object bounds do not match the verified geometry")
    name = next((n for n in _IMAGERY if folder and (folder / n).is_file()), "tiles.json")
    if region is not None and folder and (folder / name).is_file():
        imagery = {}
        h2 = hashlib.sha256(_read_bounded(folder / name, 256 << 20, name)).hexdigest()
    else:
        imagery, h2 = _layer(folder, name, "taxi.planner-tiles/1")
    grids, features, tiles = terrain.get("terrain", []), terrain.get("features", []), imagery.get("tiles", [])
    provenance = terrain.get("provenance")
    if h1 in _WATCH_PACKS:
        features = _static_props(features)
    if bounds_sha:
        # This tile contributes conservative bounds only. It cannot fill
        # terrain holes, supply a bridge deck or establish a tree mesh.
        tile = bounds["provenance"]["tileXZ"]
        provenance = dict(provenance, bodyTilesXZ=[*provenance["bodyTilesXZ"], tile],
                          boundsOnlyTilesXZ=[tile])
        features += bounds["features"]
    features = features + trees.get("footprints", [])
    overview = imagery.get("overview")
    pin = hashlib.sha256(f"{h1}/{h2}".encode()).hexdigest() if h1 or h2 else None
    places, place_sha = _places(folder)
    snapshot = dict(terrain=grids, features=features, tiles=tiles, overview=overview, bridgeMesh=mesh,
                    places=places, deck=deck or None, mapId="telara-world", mapSha256=pin,
                    treeMesh=trees, treeSha256=tree_sha, boundsSha256=bounds_sha, provenance=provenance,
                    alternatingTriangles=h1 in _TRIANGLE_PACKS,
                    waterReviewY=_WATER_REVIEW_Y if h1 in _WATCH_PACKS else None)
    adventure_layers.attach(folder, snapshot, geometry_sha=h1, places_sha=place_sha, region=region)
    for grid in grids:
        rows, cols = grid["rows"], grid["cols"]
        if (not all(type(x) is int and 2 <= x <= 2049 for x in (rows, cols))
                or not _finite((grid["xMin"], grid["zMin"], grid["step"])) or grid["step"] <= 0
                or len(grid["heights"]) != rows*cols or not _finite(x for x in grid["heights"] if x is not None)):
            raise TraceError("invalid elevation grid")
        if any(type(c) is not int or not 0 <= c < (rows-1)*(cols-1) for c in grid.get("invalidCells", [])):
            raise TraceError("invalid terrain cell mask")
    for feature in features:
        polygon = feature["polygon"]
        if not 3 <= len(polygon) <= 10000 or any(len(p) != 2 or not _finite(p) for p in polygon):
            raise TraceError("invalid map footprint")
    for tile in tiles + ([overview] if overview is not None else []):
        if (tile["top"] not in ("minZ", "maxZ") or not _finite(tile[k] for k in ("xMin","xMax","zMin","zMax"))
                or tile["xMin"] >= tile["xMax"] or tile["zMin"] >= tile["zMax"]):
            raise TraceError("invalid raster coordinates")
        prefix, _, data = tile["src"].partition(",")
        headers = {"data:image/png;base64": b"\x89PNG\r\n\x1a\n", "data:image/jpeg;base64": b"\xff\xd8\xff",
                   "data:image/webp;base64": b"RIFF"}
        if prefix not in headers or not base64.b64decode(data, validate=True).startswith(headers[prefix]):
            raise TraceError("expected embedded PNG, JPEG or WebP")
    return snapshot


def _pack_display(data):
    """Compress large, reviewed terrain and outline arrays without rounding.

    Keep small, generic and historical maps in the original JSON format.
    Browser scripts never see the full collision meshes or raw inventories.
    Saved routes and imagery retain their identities.
    """
    if data.get("adventureSha256") != adventure_layers.INDEX_SHA256:
        return data
    display = data.copy()
    raw = json.dumps([display.pop("terrain"), display.pop("features")],
                     allow_nan=False, separators=(",", ":")).encode("ascii")
    if not 2 << 20 <= len(raw) <= 256 << 20:
        return data
    payload = base64.b64encode(zlib.compress(raw, level=3)).decode("ascii")
    if len(payload) >= len(raw):
        return data
    display["packedSurvey"] = dict(format="deflate", size=len(raw), payload=payload)
    return display


def _example(guide, data):
    """Keep the full reference overlay and give the user an editable bend list."""
    points = []
    for i, p in enumerate(guide.points):
        if 0 < i < len(guide.points)-1:
            a, b = guide.points[i-1], guide.points[i+1]
            before = math.atan2(p[2]-a[2], p[0]-a[0])
            after = math.atan2(b[2]-p[2], b[0]-p[0])
            if abs(math.remainder(after-before, 2*math.pi)) < math.radians(1.):
                continue
        last = i == len(guide.points)-1
        name = "Western approach" if not i else "Bridge approach" if last else f"Guide {len(points)}"
        points.append(dict(name=name, kind="destination" if last else "guide",
                           xyz=list(p), action="travel", radius=None))
    return validate_plan(dict(schema="taxi.route-plan/1", name="Watch to the bridge", zone="Sanctum Watch",
                              mapId=data["mapId"], mapSha256=data["mapSha256"], axisOrder=["x","y","z"],
                              upAxis="y", intent="travel", points=points,
                              requiresFreshQualification=True, executionEligible=False))


def bridge_plan(data, surface):
    """Explicit XYZ anchors along the retained ridge, including flat banks."""
    a, b = data["deck"]["center"][0], data["deck"]["center"][-1]
    points = []
    for x, name in ((7218., "West bank"), (7284., "Guardian arch"), (7348., "East bank")):
        z = a[2]+(x-a[0])*(b[2]-a[2])/(b[0]-a[0])
        points.append(dict(name=name, kind="guide", xyz=[x, surface.height_at(x,z), z],
                           radius=None, action="travel"))
    points[-1]["kind"] = "destination"
    return validate_plan(dict(schema="taxi.route-plan/1", name="Guardian Bridge", zone="Sanctum Watch",
                              mapId=data["mapId"], mapSha256=data["mapSha256"], axisOrder=["x","y","z"],
                              upAxis="y", intent="travel", points=points,
                              requiresFreshQualification=True, executionEligible=False))


def build_trial(path, *, layers, guide=None):
    """Open a bounded, self-contained trial from the planner.

    Geometry is loaded only from the caller's trusted layers folder. The
    trial cannot redirect the loader, choose a device or change live flags.
    """
    from .blocked_trial import MAX_BYTES as trial_limit, loads_trial
    plan, settings = loads_trial(_read_bounded(Path(path), trial_limit, "blocked trial"))
    return build(layers=layers, guide=guide, plan=dumps_plan(plan).encode(), **settings)


def build(*, layers=None, guide=None, plan=None, scenario="pause", attack_at=(),
          hostiles=1, displacements=(), wave_at=(), waves_per_fight=1, blockers=(), prolonged=False,
          damage_per_second=0, heal_response=True, emergency=False, emergency_response=True,
          last_stand=False, reinforce=False, late_hostiles=0, late_delay=.4,
          repeated=False, late_delays=(), late_counts=(), ambush_on_detour=False, late_dps=0, examples=(),
          journey=None, trails=(), links=(), tree_trails=(), _snapshot=None):
    """Build a self-contained editor with an optional offline controller trace.

    The replay and initial document always come from one byte snapshot.
    A fresh edit invalidates the preview of that model. No external plan
    or trace can specify scripts, authorize inputs or set controller flags.
    """
    # The desktop builder has already read all layers to check the trail
    # library. Reuse that same trusted snapshot and prepared surface. A
    # second read could mix revisions and keep two full mesh sets alive.
    # No file input or CLI setting can supply the private snapshot.
    if _snapshot is None:
        data = _map(Path(layers) if layers is not None else None)
        surface = None
    else:
        source, surface = _snapshot
        if type(surface) is not RouteSurface or not surface.matches(source):
            raise TraceError("unexpected editor map snapshot")
        data = source.copy()
    def checked_plan(doc):
        result = validate_plan(doc)
        if any(result[field] != data[field] for field in ("mapId", "mapSha256")):
            raise ValueError("Journey must use the installed planner map.")
        return result

    if journey is not None:
        data["journey"] = checked_plan(journey)
    if trails:
        data["trails"] = [checked_plan(doc) for doc in trails]
    if links:
        data["links"] = [[checked_plan(travel), checked_plan(fight)] for travel, fight in links]
    if tree_trails:
        # These are map-specific examples. No mesh, raw placement row or
        # test report needs to travel with the two checked travel plans.
        data["treeTrails"] = [[checked_plan(a), checked_plan(b)] for a,b in tree_trails]
    if examples:
        # The desktop build embeds optional inert sample trials. Rehearsal
        # still parses every selected document independently in Python.
        data["examples"] = list(examples)
    options = {}
    if data["alternatingTriangles"]:
        if surface is None:
            surface = RouteSurface(data)
        options.update(surface_profile=surface.profile, height_at=surface.height_at,
                       validate_sweep=surface.validate_motion, bridge_bounds=surface.bridge_bounds)
        if data["bridgeMesh"]:
            crossing = bridge_plan(data, surface)
            result = rehearse_bytes(dumps_plan(crossing).encode(), **options)
            if result["status"] == "arrived":
                result["surfaceModel"] = True
                data.update(crossing=crossing, crossingModel=result)
    if guide is not None:
        watch = load_watch_guide(guide, expected_sha256=GUIDE_SHA256)
        data.update(example=_example(watch, data), reference=watch.profile, guideSha256=watch.sha256)
    if plan is not None:
        raw = plan if type(plan) is bytes else _read_bounded(Path(plan), MAX_BYTES, "route plan")
        data["initial"] = loads_plan(raw)
        if data["initial"]["mapId"] != data["mapId"]:
            raise TraceError("plan belongs to another world map")
    if plan is not None or guide is not None:
        if plan is None:
            raw = dumps_plan(data["example"]).encode("utf-8")
        if options and (data.get("initial") or data["example"])["mapSha256"] != data["mapSha256"]:
            raise TraceError("plan does not match the terrain map digest")
        # Compare the same plan snapshot and scheduled threats with a
        # single-pair limit. Both traces are computed offline, so changing
        # views never needs the source layers or another Python session.
        settings = dict(scenario=scenario, attack_at=tuple(attack_at), hostiles=hostiles,
                        displacements=tuple(displacements), wave_at=tuple(wave_at),
                        waves_per_fight=waves_per_fight, blockers=tuple(blockers),
                        prolonged=prolonged, damage_per_second=damage_per_second,
                        heal_response=heal_response, emergency=emergency,
                        emergency_response=emergency_response, last_stand=last_stand,
                        reinforce=reinforce, late_hostiles=late_hostiles, late_delay=late_delay,
                        late_delays=late_delays, ambush_on_detour=ambush_on_detour, late_dps=late_dps, **options)
        data["model"] = rehearse_bytes(raw, repeated=repeated, late_counts=late_counts, **settings)
        data["model"]["surfaceModel"] = bool(options)
        if repeated and len(late_delays) > 1 and late_hostiles == 2:
            data["singlePairModel"] = rehearse_bytes(raw, repeated=False, **settings)
            data["singlePairModel"]["surfaceModel"] = bool(options)
    data.pop("bridgeMesh", None)
    data.pop("treeMesh", None)  # Only walk-height projections are needed for drawing.
    data.pop("deckApproach", None)  # Bank clearance belongs to the simulation worker.
    if data.get("obsidian"):
        # The browser draws the measured strip. Collision faces remain
        # with the independent simulator, including on a clipped reload.
        data["obsidian"] = {k:data["obsidian"][k] for k in
                            ("step","z","rows","triangles","proxies","guide")}
    base = Path(__file__).with_name("planner")
    # Nothing from an imported map is interpreted as markup, CSS or script.
    # Escaping '<' also prevents a feature name from ending the JSON element.
    packed = json.dumps(_pack_display(data), separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    read = lambda name: (base / name).read_text(encoding="utf-8")
    js = "\n".join(read(name) for name in (
        "plan.js", "review.js", "terrain.js", "detour.js", "long_detour.js", "relocate.js",
        "trace.js", "atlas.js", "trial.js",
        "search.js", "zones.js", "adventure.js", "adventure_samples.js",
        "adventure_view.js", "adventure_practice.js", "trips.js", "survey_data.js", "editor.js"))
    return (read("editor.html").replace("/*__CSS__*/", read("editor.css") + "\n" + read("trips.css"))
            .replace("/*__JS__*/", js).replace("__LOCAL_MAP__", packed))


def main(argv=None, *, prog=None):
    parser = argparse.ArgumentParser(prog=prog, description=__doc__)
    parser.add_argument("--layers", type=Path, help="private directory with geometry, tiles and optional places")
    parser.add_argument("--guide", type=Path, help="pinned watch-guide-1182-v1.json for the starter route")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--plan", type=Path, help="saved route to rehearse and display")
    source.add_argument("--trial", type=Path, help="local .trial.json exported from Test a blocked section")
    parser.add_argument("--scenario", choices=SCENARIOS, default="pause", help="synthetic encounter outcome")
    parser.add_argument("--hostiles", type=int, default=1, help="synthetic attackers per encounter (1-6)")
    parser.add_argument("--wave-at", type=float, action="append", default=[],
                        help="spawn another group at this elapsed second, repeatable")
    parser.add_argument("--waves-per-fight", type=int, default=1, help="1–3 groups, up to 9 with --prolonged")
    parser.add_argument("--prolonged", action="store_true", help="extend combat while clearing hostiles")
    parser.add_argument("--damage-per-second", type=int, default=0, help="synthetic HP loss during group combat")
    parser.add_argument("--late-dps", type=int, default=0, help="extra HP/s per surviving reinforcement")
    parser.add_argument("--emergency", action="store_true", help="test one temporary shield if healing fails or runs out")
    parser.add_argument("--reinforce", action="store_true", help="reassess one small group after shield loss")
    parser.add_argument("--late-hostiles", type=int, default=0, help="add 2–6 attackers during the last stand")
    parser.add_argument("--late-count", type=int, action="append", default=[],
                        help="one or two late attackers per delay, instead of --late-hostiles")
    parser.add_argument("--repeated", action="store_true", help="reassess successive late pairs after shield loss")
    parser.add_argument("--late-delay", type=float, action="append", default=[],
                        help="seconds from shield loss to each group, repeat for multiple arrivals")
    parser.add_argument("--last-stand", action="store_true", help="test finishing a small group after shield loss")
    parser.add_argument("--no-emergency-response", action="store_true", help="let incoming damage through the shield")
    parser.add_argument("--no-heal-response", action="store_true", help="simulate a missed recovery")
    parser.add_argument("--blocker", type=float, nargs=3, action="append", default=[],
                        metavar=("X","Z","RADIUS"), help="synthetic exclusion disk including clearance")
    parser.add_argument("--displace", type=float, nargs=3, action="append", default=[],
                        metavar=("SECONDS","DX","DZ"), help="model knockback during combat on terrain")
    parser.add_argument("--attack-at", action="append", type=float, default=[],
                        help="test a surprise attack at this elapsed second, repeatable")
    parser.add_argument("--out", type=Path, required=True, help="new local HTML file")
    parser.add_argument("--replace", action="store_true", help="replace an earlier generated HTML file")
    args = parser.parse_args(argv)
    try:
        if args.out.suffix.lower() != ".html":
            raise TraceError("output must be an HTML file")
        layer_names = (*_IMAGERY, "geometry.json", "geometry-extended.json")
        if args.layers and not any((args.layers/name).is_file() for name in layer_names):
            raise TraceError("no local map layers found")
        if (args.scenario != "pause" or args.attack_at or args.displace or args.hostiles != 1
                or args.wave_at or args.waves_per_fight != 1 or args.blocker or args.prolonged
                or args.damage_per_second or args.no_heal_response or args.emergency or args.no_emergency_response
                or args.last_stand or args.reinforce or args.late_hostiles or args.late_count
                or args.late_delay or args.repeated or args.late_dps) and not args.plan:
            raise TraceError("select a saved plan for an encounter scenario")
        if args.trial:
            page = build_trial(args.trial, layers=args.layers, guide=args.guide)
        else:
            page = build(layers=args.layers, guide=args.guide, plan=args.plan, scenario=args.scenario,
                         attack_at=args.attack_at, hostiles=args.hostiles, displacements=args.displace,
                         wave_at=args.wave_at, waves_per_fight=args.waves_per_fight, blockers=args.blocker,
                         prolonged=args.prolonged, damage_per_second=args.damage_per_second,
                         heal_response=not args.no_heal_response, emergency=args.emergency,
                         emergency_response=not args.no_emergency_response,
                         last_stand=args.last_stand, reinforce=args.reinforce, late_hostiles=args.late_hostiles,
                         repeated=args.repeated, late_delays=args.late_delay, late_counts=args.late_count,
                         late_dps=args.late_dps)
        temp = tempfile.NamedTemporaryFile(mode="w", delete=False, dir=args.out.parent,
                                           encoding="utf-8", suffix=".tmp")
        tmp = Path(temp.name)
        try:
            with temp:
                temp.write(page)
            if args.replace:
                os.replace(tmp, args.out)
            else:
                os.link(tmp, args.out)
        finally:
            tmp.unlink(missing_ok=True)
        print(args.out.resolve())
        return 0
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        parser.exit(2, f"Cannot build the local planner: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
