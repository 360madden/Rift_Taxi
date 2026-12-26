"""Admit the retained Watch field for numerical IA practice only.

load_watch takes an explicit RiftWorld artifacts root. Reuse Taxi's
bounded SHA reader and terrain indexing, never a sibling module or the
game installation. No network, extractions, writes or coordinate changes.
The restored geometry is an inspection source, not a navigation product.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from scripts.pack_planner_geometry import SIX, WATCH, checked, terrain_mesh, vertices
from .geometry import Field, Surface, Terrain

_ARCHIVE = "watch-source-geometry-restored-20261128-r1"
_BOUND = "83885e571460cffb6d5708065765f65cd85693d0a80a7729e746c4631bc3d5f3"
_REVIEW = "06c6a11113a407497dfb02543ed29e7326837c86bb7f7497383e01bea5ce1847"
_SCENE = "63058d3d56ecc74f5de01f67b82b2f74b304f97d31586bc391da5839289c0242"


def _inside(root, name):
    """Reject any reparse target outside the named source, including a mesh link."""
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("inspection input escapes archive")
    return path


def check_binding(index, bound, sha256):
    """Account for the terrain references omitted from the restored index.

    Comparing just the frame or ignoring a different index ID would also
    admit an unrelated body inventory. Compare the full placements and
    bodies including every per-face-file digest, plus both upstream hashes.
    """
    for source in (index, bound):
        if (source["schema"] != "riftworld.source-body-index/1"
                or source["frame"] != "rift-source-xyz" or source["STOP"] is not True
                or source["navigationQualified"] is not False
                or source["worldCollisionVerified"] is not False):
            raise ValueError("unrecognized inspection source")
    if (index["bodies"] != bound["bodies"] or index["placements"] != bound["placements"]
            or any(index["provenance"][key] != bound["provenance"][key]
                   for key in ("sourceCensusSha256", "fullReplaySha256"))):
        raise ValueError("unrelated source inventory")
    patch, = (p for p in bound["provenance"]["terrainPatches"] if p["region"] == "six")
    if patch["geometrySha256"].lower() != sha256:
        raise ValueError("terrain does not match source bodies")
    return patch


def body_faces(root: Path, body: dict, label: str) -> list[Surface]:
    """Read the original world-space triangles. Do not extrude convex hulls."""
    kind = body["kind"]
    if kind == "analytic-cylinder":
        if body["boundsXYZ"] != body["cylinder"]["analyticCoreBoundsXYZ"]:
            raise ValueError("unexpected cylinder bounds")
        return [Surface.box(label, *map(tuple, body["boundsXYZ"]))]
    if kind not in ("strict-shape", "triangle-surface-inspection"):
        raise ValueError("unsupported inspection shape")
    mesh = body["mesh"]
    raw = checked(_inside(root, mesh["path"]), mesh["sha256"])
    points = list(vertices(raw))
    if (len(points) != mesh["vertices"] or
            [list(map(f, zip(*points))) for f in (min, max)] != body["boundsXYZ"]):
        raise ValueError("changed source body extent")
    faces = []
    for row in raw.splitlines():
        if not row.startswith(b"f "):
            continue
        indices = [int(i) for i in row.split()[1:]]
        if len(indices) != 3 or min(indices) < 1 or max(indices) > len(points):
            raise ValueError("invalid source triangle")
        faces.append(Surface(label, tuple(points[i-1] for i in indices)))
    if len(faces) != mesh["triangles"]:
        raise ValueError("changed source face count")
    return faces


def _witness(review, groups):
    """Positive controls on the original inspection segments, never steering.

    Independently require the recorded boulder and cart pieces to intersect
    the corresponding swept height bands. The proxy test is conservative,
    not a reproduction of RiftWorld's exact core intersection fractions.
    """
    query = review["query"]
    points = query["pointsXYZ"]
    found = []
    for i in review["intersectionSegments"]:
        (x, y, z), (u, v, w) = points[i:i+2]
        for hit in query["segments"][i]["bodyResults"]:
            faces = groups[hit["ordinal"], hit["bodyOffset"]]
            if not any(face.touches((x, z), (u, w), 0., min(y, v), max(y, v)) for face in faces):
                raise ValueError("missing recorded source intersection")
            found.append(dict(segment=i, body=faces[0].label, box=faces[0].box_bound))
    if not found:
        raise ValueError("empty source control")
    return found


def load_watch(root: Path) -> tuple[Field, dict]:
    """Check the exact terrain and every represented body before the first tick."""
    root = root.resolve(strict=True)
    folder, pin = SIX
    scene = _inside(root, f"{folder}/scenes/{_SCENE}/scene.obj")
    archive = _inside(root, _ARCHIVE)
    index = json.loads(checked(_inside(archive, "index.json"), WATCH))
    bound = json.loads(checked(_inside(root, "watch-source-body-index-map-bound-20261128-r1.json"), _BOUND))
    patch = check_binding(index, bound, pin)
    review = json.loads(checked(_inside(
        root, "watch-source-integration-workbench-20261128-r1/source-review.json"), _REVIEW))
    if (review["indexId"] != bound["indexId"] or review["terrainReference"] != patch
            or review["coordinates"]["frameId"] != index["frame"]):
        raise ValueError("unrelated source review")
    terrain = Terrain(*terrain_mesh(checked(scene, pin)))
    groups = {}
    geometry = _inside(archive, "geometry")
    for body in index["bodies"]:
        if body["kind"] == "unrepresented":
            continue
        ordinal, offset = body["ordinal"], body["bodyOffset"]
        placement = index["placements"][ordinal]
        if placement["ordinal"] != ordinal or (ordinal, offset) in groups:
            raise ValueError("ambiguous placement")
        # Include western bodies projecting over this patch's seam.
        label = f"{ordinal}/{offset} {placement['entityName']}"
        groups[ordinal, offset] = body_faces(geometry, body, label)
    witnesses = _witness(review, groups)
    field = Field(terrain, (face for group in groups.values() for face in group))
    facts = dict(terrainSha256=pin, bodyIndexSha256=WATCH, bindingSha256=_BOUND,
                 reviewSha256=_REVIEW, frame=index["frame"], patch=patch["patchId"],
                 terrainFaces=sum(map(len, terrain.cells.values())),
                 partialCells=sum(len(h) == 1 for h in terrain.cells.values()),
                 placementStatus=dict(Counter(p["status"] for p in index["placements"])),
                 bodies=dict(Counter(b["kind"] for b in index["bodies"])),
                 obstacleFaces=sum(len(g) for g in groups.values() if not g[0].box_bound),
                 controls=witnesses, worldCollisionVerified=False, navigationQualified=False)
    return field, facts
