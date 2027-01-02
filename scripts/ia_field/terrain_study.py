"""Export or replay the private Cape Jule IA terrain study from the Taxi root.

    python -B -m scripts.ia_field.terrain_study export WORLD INSTALL OUTPUT
    python -B -m scripts.ia_field.terrain_study check OUTPUT FIELD

Export stages the pinned authoring tools under a temporary directory. Only
the static 1185 assets are read, with a new numerical file as output. Check
needs just that file and retained field JSON. Neither operation changes the
installed sight catalog, reads a process, communicates online or sends input.
Render terrain omits water and decks. Even a modeled lane cannot prove travel.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from rift_taxi.contracts import _read_bounded, _strict_json
from rift_taxi.ia import navigation as limits
from rift_taxi.ia.hunt_entry import _entries
from rift_taxi.ia.link import Source, fingerprint
from rift_taxi.ia.sight import Cell, Scene
from scripts import pack_adventure_terrain as terrain
from scripts.ia_field.variants import field_frames
from scripts.pack_adventure_objects import _owners


# Three retained dataset-4479 rows independently bind the public zone prefix
# to world2. All nine 1185 source meshes have cloning=0 for both streams.
# The digest covers the reviewed ordering and actual numerical grid content.
ZONE = fingerprint("z698CB7B72B3D69E9")
BUILD = "STABLE-1-1185-a-1256718"
MANIFEST = "2402a68a57d11506b9a02fec840f51ef375f6fffdc309961de581c45eb998655"
PAYLOADS = "3803d3a8730e1dfc6e85a57155351fdbcba2e390667a05cdd835f91311b5a796"
GRIDS = "957336fd3e03617a2fb1f46953940f26c2b12ad488f8a338c57064d1e059b3cf"
ORIGINS = tuple((x, z) for x in (7680, 7936, 8192) for z in (11776, 12032, 12288))
LIMIT = 4 * 1024 * 1024


def read_grids(raw: bytes, zone: int):
    """Only the reviewed zone and numerical content can supply cells."""
    if zone != ZONE or len(raw) > LIMIT:
        raise ValueError("outside Cape Jule study")
    data = _strict_json(raw, "Cape Jule survey")
    if (not isinstance(data, dict) or data.get("schema") != "taxi.ia-terrain-study/1"
            or data.get("build") != BUILD or data.get("manifest") != MANIFEST
            or data.get("zone") != zone or data.get("world") != "world2"
            or data.get("executionEligible") is not False
            or terrain._digest(data.get("sources")) != PAYLOADS
            or terrain._digest(data.get("grids")) != GRIDS):
        raise ValueError("unreviewed terrain study")
    return data["grids"]


def export(world: Path, install: Path, output: Path):
    """Author a *new* private file. Reject changes to the source before publication."""
    host = shutil.which("dotnet")
    if not host:
        raise ValueError("missing .NET host for offline authoring")
    install = install.resolve()
    if (install / "manifest64.txt").read_text(encoding="utf-8").splitlines()[:1] != ["version " + BUILD]:
        raise ValueError("unexpected RIFT build")
    with TemporaryDirectory() as folder, terrain._readers(world, Path(folder)) as reader:
        manifest, table = reader.manifest(install / "assets64.manifest")
        if manifest["sha256"].lower() != MANIFEST:
            raise ValueError("unreviewed source manifest")

        def load(tile):
            x, z = tile
            return terrain._read_grid(tile, f"world2_terrain_{x}_{z}.nif", True,
                                      reader=reader, install=install, manifest=manifest,
                                      table=table, scratch=Path(folder), dotnet=host)

        with ThreadPoolExecutor(max_workers=2) as pool:
            grids, records = zip(*pool.map(load, ORIGINS))
        sources = [[r["xMin"], r["zMin"], r["payloadSha256"]] for r in records]
    with (install / "assets64.manifest").open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != MANIFEST:
            raise ValueError("manifest changed during survey")
    raw = terrain._raw(dict(schema="taxi.ia-terrain-study/1", build=BUILD, manifest=MANIFEST,
                            zone=ZONE, world="world2", grids=grids, sources=sources,
                            executionEligible=False))
    read_grids(raw, ZONE)
    with output.open("xb") as dst:
        dst.write(raw)
    return {"tiles": len(grids), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def ground_scene(grids):
    """Expose render cells to the existing sight math without inventing walls."""
    owners = _owners(grids)

    def cell(x, z):
        owner = owners.get((x-x%256, z-z%256))
        if not owner:
            return None
        g, holes = owner
        i, j = (x-g["xMin"])//2, (z-g["zMin"])//2
        stride = g["cols"]
        pos = j*stride+i
        values = [g["heights"][pos+k] for k in (0, 1, stride, stride+1)]
        if j*(stride-1)+i not in holes and None not in values:
            return Cell(*values)

    return Scene(cell, lambda x, z: ())


def _bounds(scene, center, radius):
    """Bound all terrain triangles touching the closed XZ disk.

    Each triangle is linear and contained in its cell's corner height range.
    Whole edge squares deliberately overestimate the possible elevations.
    Include both sides of tangent seams. One missing cell defeats exclusion.
    """
    x, _, z = center
    low, high, count, missing = math.inf, -math.inf, 0, 0
    for u in range(2*math.floor((x-radius)/2)-2, 2*math.floor((x+radius)/2)+1, 2):
        for v in range(2*math.floor((z-radius)/2)-2, 2*math.floor((z+radius)/2)+1, 2):
            if math.hypot(max(0, u-x, x-u-2), max(0, v-z, z-v-2)) > radius:
                continue
            count += 1
            cell = scene.cell(u, v)
            if cell is None:
                missing += 1
                continue
            low = min(low, cell.a, cell.b, cell.c, cell.d)
            high = max(high, cell.a, cell.b, cell.c, cell.d)
    return (low, high, count, missing) if not missing else (None, None, count, missing)


def inspect_area(scene: Scene, feet, center, radius: int):
    """Survey a distant marker. Never infer the rim floor from center Y.

    Test the same near-side search fan as the hunt planner, with its reserve,
    one-unit sweep, and independent 210/24/320 hard travel bounds. This is
    offline analysis only. A failed fan is not proof against all detours.
    """
    if (type(radius) is not int or not 16 <= radius < 255 or len(feet) != 3 or len(center) != 3
            or not all(type(v) in (int, float) and math.isfinite(v) for v in (*feet, *center[::2]))
            or center[1] is not None and (type(center[1]) not in (int, float) or not math.isfinite(center[1]))):
        raise ValueError("invalid area")
    span = math.dist(feet[::2], center[::2])
    if span <= radius:
        raise ValueError("expected an external landing")
    edge = tuple(a+(b-a)*(span-radius)/span for a, b in zip(feet[::2], center[::2]))
    low, high, count, missing = _bounds(scene, center, radius)
    start_ok = scene.matches(feet)
    rays = Counter()
    band = feet[1]-limits._SEARCH_HEIGHT, feet[1]+limits._SEARCH_HEIGHT
    for point in _entries(feet, center, radius):
        distance = math.dist(feet[::2], point[::2])
        floor = scene.floor(point[::2])
        if distance > min(limits._RADIUS, limits._PATH):
            reason = "radius"
        elif not start_ok or floor is None:
            reason = "unknown"
        elif floor[0] < band[0] or floor[1] > band[1]:
            reason = "height"
        else:
            clear = scene.clearance(feet[::2], point[::2], 1., height_band=band)
            reason = "modeled_lane" if clear else "contact" if clear is False else "uncertain"
        rays[reason] += 1
    if not start_ok:
        status = "missing_landing"
    elif span-radius > limits._RADIUS:
        status = "outside_radius"
    elif missing:
        status = "incomplete"
    elif low > feet[1]+limits._HEIGHT or high < feet[1]-limits._HEIGHT:
        status = "outside_height"
    elif rays["modeled_lane"]:
        status = "modeled_lane"
    else:
        status = "no_tested_lane"
    # The fan uses XZ and sampled ground. It cannot restore the marker's
    # missing vertical coordinate or justify a 3D distance to that marker.
    return dict(status=status, landing_matches=start_ok,
                center_matches=scene.matches(center) if center[1] is not None else None,
                landing_floor=scene.floor(feet[::2]), center_floor=scene.floor(center[::2]),
                edge_floor=scene.floor(edge), edge_distance=span-radius, lower_ground=low,
                upper_ground=high, cells=count, unknown_cells=missing, rays=dict(rays),
                rays_total=sum(rays.values()), execution_eligible=False)


def viewpoints(scene: Scene, feet, center, radius: int):
    """Could a hypothetical survey bring the nearest rim inside 120 in 3D?

    Test at most 25 headings and one viewpoint on each. Advance only in the
    model, in four-unit segments up to the first gap/obstacle, the inset
    fan or the travel limits. Check the entire lane again from the landing.
    A sample on the rim represents bare ground, never an observed entity.
    """
    distances, travel, states = [], [], Counter()
    band = feet[1]-limits._SEARCH_HEIGHT, feet[1]+limits._SEARCH_HEIGHT
    if scene.matches(feet):
        for ray in _entries(feet, center, radius):
            length = math.dist(ray[::2], feet[::2])
            end = feet
            for step in range(4, int(min(length, limits._RADIUS, limits._PATH))+1, 4):
                x, z = (a+(b-a)*step/length for a, b in zip(feet[::2], ray[::2]))
                floor = scene.floor((x, z))
                if not floor or scene.clearance(end[::2], (x, z), 1., height_band=band) is not True:
                    break
                end = (x, sum(floor)/2, z)
            if end != feet and scene.clearance(feet[::2], end[::2], 1., height_band=band) is not True:
                continue
            span = math.dist(end[::2], center[::2])
            if span <= radius:
                continue
            x, z = (b+(a-b)*radius/span for a, b in zip(end[::2], center[::2]))
            floor = scene.floor((x, z))
            if not floor or floor[1]-floor[0] > .40:
                continue
            rim = (x, sum(floor)/2, z)
            distances.append(math.dist(end, rim))
            travel.append(math.dist(feet[::2], end[::2]))
            states[scene.predict(end, rim).state] += 1
    return dict(tested=len(distances), max_travel=max(travel, default=0),
                min_rim_distance=min(distances, default=None),
                within_120=sum(d <= 120 for d in distances),
                unknown_sight=states["unknown"], sight=dict(states))


def check(path: Path, field: Path):
    """Use the admitted feet and a separately published, unambiguous marker."""
    start, *frames = field_frames(field)
    grids = read_grids(_read_bounded(path, LIMIT, "terrain study"), start.zone)
    centers = {(tuple(f.destination), f.radius) for f in frames
               if f.source == Source.MARKER and f.destination and
               (f.character, f.actor, f.epoch, f.zone, f.quest, f.objective, f.total) ==
               (start.character, start.actor, start.epoch, start.zone,
                start.quest, start.objective, start.total)}
    if len(centers) != 1:
        raise ValueError("need one consistent area marker")
    center, radius = next(iter(centers))
    scene = ground_scene(grids)
    return dict(inspect_area(scene, start.position, center, radius),
                viewpoints=viewpoints(scene, start.position, center, radius),
                obstacle_coverage="terrain_only", build=BUILD)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("export")
    for name in ("world", "install", "output"):
        build.add_argument(name, type=Path)
    replay = commands.add_parser("check")
    replay.add_argument("path", type=Path)
    replay.add_argument("field", type=Path)
    args = parser.parse_args()
    result = export(args.world, args.install, args.output) if args.command == "export" else check(
        args.path, args.field)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
