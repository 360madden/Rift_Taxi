"""Optional numerical field for a previously verified three-den IA.

load_den takes the private field02 directory and the links survey root.
Validate both local inputs independently. Only the first actor position,
three markers, three den locations and two attackers enter the simulated
encounter. No game, network, prior inputs or native interfaces are used by
the simulation. The earlier control history is read only for verification.

This is a different site and older terrain representation than Watch.
The grid stores vertex heights but no original diagonals, so we use a
fixed split. Tree triangles and convex non-tree bounds are partial.
The optional posed_field uses the independent source-v2 inventory for
all obstacle types. Keep the older outline client for disagreements.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import statistics

from rift_taxi import adventure_layers as atlas
from rift_taxi.ia.audit import verify
from rift_taxi.ia.link import Source
from .geometry import Field, Prism, Surface, Terrain
from .scenarios import Course


# One reviewed run only. A different recording can use a different
# coordinate frame, quest, area, number of targets or actor binding.
_EVENTS = "cca49d44b41740b1aef22edd16b79c3d65e240e18f2669cffecd2c95bc575f6b"
_TILE = (6400, 4608)


def layout(frames: list[dict]) -> Course:
    """Separate objective and self-defense positions using their observed source.

    The old marker can persist across a kill. Only use the latest marker
    before the first selected den in each step. Reject wandering or
    ambiguous recipients rather than picking a convenient observation.
    """
    units, markers = {}, {}
    for f in frames:
        source = f["source"]
        if source not in (Source.MARKER, Source.ATTACKER, Source.OBJECTIVE):
            continue
        step = f["done"]
        if step not in (0, 1, 2) or f["total"] != 3 or not f["destination"]:
            raise ValueError("unexpected den progression")
        dest = tuple(f["destination"])
        if source == Source.MARKER:
            if f"den{step}" not in units:
                markers[step] = (*dest, f["radius"])
            continue
        role = ("alpha" if source == Source.ATTACKER else "den")+str(step)
        value = f["target"], dest
        if not value[0] or units.setdefault(role, value) != value:
            raise ValueError("ambiguous or moving den recipient")
    roles = ("den0", "den1", "den2", "alpha1", "alpha2")
    if (set(markers) != {0, 1, 2} or set(units) != set(roles)
            or len({key for key, point in units.values()}) != len(roles)):
        raise ValueError("incomplete den observations")
    start = tuple(frames[0]["position"][::2])
    return Course("Dens", (start, *(units[k][1][::2] for k in roles)), "den",
                  tuple(markers[i] for i in range(3)))


def survey_field(grid: dict, objects: dict) -> Field:
    """Use a single checked two-unit tile. No extrapolation across missing cells."""
    x, z, cols, rows = (grid[k] for k in ("xMin", "zMin", "cols", "rows"))
    if grid["step"] != 2 or len(grid["heights"]) != rows*cols:
        raise ValueError("invalid local height grid")
    heights = {(x+2*(i % cols), z+2*(i//cols)): h for i, h in enumerate(grid["heights"])
               if h is not None and math.isfinite(h)}
    missing = set(grid["invalidCells"])
    diagonal = frozenset(((0, 2), (2, 0)))
    cells = {}
    for r in range(rows-1):
        for c in range(cols-1):
            u, v = x+2*c, z+2*r
            if (r*(cols-1)+c not in missing and
                    all((u+i, v+j) in heights for i in (0, 2) for j in (0, 2))):
                cells[u, v] = diagonal

    def bodies():
        # Tree display outlines include broad overhead branches. Use
        # the original mesh at actor height and ignore display trunks.
        for body in objects["bodies"]:
            points = tuple(map(tuple, body["vertices"]))
            for face in body["faces"]:
                yield Surface(body["id"], tuple(points[i] for i in face))
        for obj in objects["features"]:
            if obj["kind"] != "tree":
                yield Prism(obj["id"], tuple(map(tuple, obj["polygon"])), obj["ymin"], obj["ymax"])

    return Field(Terrain(heights, cells), bodies())


def posed_field(reference: Field, links: Path) -> tuple[Field, str]:
    """Build a separate client collider from original vertices, not Taxi bins.

    Some broad display footprints close genuine gaps in the retained
    surfaces. Exercise both models. Reuse the same fixed-split ground
    to isolate the obstacle difference and preserve all client rules.
    """
    from scripts import pack_adventure_objects as pack

    folder = links/"objects"/"source-v2"
    index = json.loads(pack.read(folder/"index.json", pack.MIB, pack.LINK_INDEX_SHA256))
    record = index["files"]["6400_4608"]
    data = pack.inventory(folder/"6400_4608.json.gz", record)
    if (data["schema"] != "taxi.adventure-source/1" or data["tileXZ"] != list(_TILE)
            or data["frame"] != atlas.FRAME or data["build"] != atlas.BUILD
            or data["databaseSha256"] != pack.DATABASE or data["manifestSha256"] != pack.MANIFEST
            or any(data.get(k, True) is not v for k, v in pack.OFFLINE.items())):
        raise ValueError("invalid den obstacle inventory")

    def faces():
        for entry in data["placements"]:
            label = str(entry["ordinal"])
            for body in entry.get("bodies", ()):
                if body["kind"] in pack.MESHES:
                    points = tuple(map(tuple, body["vertices"]))
                    for a, b, c in body["faces"]:
                        yield Surface(label, (points[a], points[b], points[c]))
                elif body["kind"] in {"cylinder", "sphere-candidate", "list-bound", "proxy-bound"}:
                    yield Surface.box(label, *map(tuple, body["bounds"]))
                elif body["kind"] != "unsupported":
                    raise ValueError("unknown den shape")

    return Field(reference.terrain, faces()), pack.LINK_INDEX_SHA256


def _compare(frames, field):
    """Check prior locations and first ready sight lines independently of the new run."""
    errors, lines, steps = [], {}, Counter()
    last = frames[0]["position"][::2]
    for frame in frames:
        x, y, z = frame["position"]
        point = x, z
        height = field.terrain.height(point)
        if height is None or abs(y-height) > .15:
            raise ValueError("recording does not agree with den terrain")
        errors.append(abs(y-height))
        if reason := field.blocked(last, point):
            steps[reason] += 1
        last = point
        if (frame["source"] == Source.OBJECTIVE and frame["action"] in (1, 2, 3, 4)
                and frame["done"] not in lines):
            lines[frame["done"]] = field.sight(point, frame["destination"][::2])
    return dict(sampleCount=len(errors), meanHeightError=round(statistics.mean(errors), 5),
                maxHeightError=round(max(errors), 5), overlappingSegments=sum(steps.values()),
                firstReadyLines=len(lines), rejectedReadyLines=sum(bool(v) for v in lines.values()))


def load_den(folder: Path, links: Path):
    """Check the earlier live receipt and the atlas hash chain before deriving a field."""
    folder, links = folder.resolve(strict=True), links.resolve(strict=True)
    baseline = verify(folder)
    with (folder/"trial/events.jsonl").open("rb") as stream:
        raw = stream.read(4_000_001)
    if (not baseline["allKillStepsMatched"] or len(raw) > 4_000_000
            or hashlib.sha256(raw).hexdigest() != _EVENTS):
        raise ValueError("expected the verified three-den recording")
    frames = [row["frame"] for line in raw.splitlines() if (row := json.loads(line))["event"] == "frame"]
    course = layout(frames)
    # Atlas pins all filenames and content. Never import an unreviewed
    # route, follow a path inside a journal or search the game install.
    index = atlas._read(links/"atlas.json", 4_000_000, atlas.LINK_SHA256, atlas.SCHEMA)
    tile, = (row for row in index["tiles"] if tuple(row["tileXZ"]) == _TILE)
    pack = atlas._read(links/"terrain/terrain.json", 8_000_000,
                       index["terrainSha256"], "taxi.link-terrain/1")
    objects = atlas._read(links/"objects/6400_4608.json", 8_000_000,
                          tile["objectsSha256"], "taxi.adventure-objects/1")
    grid, = (g for g in pack["terrain"] if (g["xMin"], g["zMin"]) == _TILE)
    for record in (index, pack["provenance"], objects["provenance"]):
        if (record["build"] != atlas.BUILD or record["frame"] != atlas.FRAME
                or any(record[k] is not v for k, v in atlas.OFFLINE.items())):
            raise ValueError("unrecognized den survey provenance")
    field = survey_field(grid, objects)
    facts = _compare(frames, field)
    facts.update(treeFaces=sum(len(b["faces"]) for b in objects["bodies"]),
                 outlines=sum(f["kind"] != "tree" for f in objects["features"]),
                 gridCells=len(field.terrain.cells), coverage=objects["provenance"]["coverage"],
                 build=atlas.BUILD, atlasSha256=atlas.LINK_SHA256, eventsSha256=_EVENTS,
                 baselineForwardPresses=baseline["forwardPresses"])
    return field, course, facts
