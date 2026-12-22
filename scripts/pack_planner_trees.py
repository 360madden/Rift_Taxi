"""Pack the retained Watch and western tree meshes for offline route review.

Run python -B -m scripts.pack_planner_trees WORLD WEST_ARCHIVE from Taxi.
WORLD is the RiftWorld artifacts folder. WEST_ARCHIVE contains the two
world_6912_*.cdr.bodies.json exports. Only pinned artifacts are read, never
sibling code. Writes a new private tree-mesh.json beside geometry-extended.
Use --verify to compare an existing output without writing. Hulls are map
hints, not proof of obstruction, support, or live collision.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path

from rift_taxi.route_surface import RouteSurface
from scripts.pack_planner_geometry import (
    LAYER_SHA256, OUTPUT, REVIEW, WATCH, WEST, checked, feature, hull, vertices,
)


GEOMETRY = OUTPUT.with_name("geometry-extended.json")
TARGET = OUTPUT.with_name("tree-mesh.json")
HALF_WIDTH, FOOT, HEIGHT = .35, .05, 2.  # RouteSurface offline walking envelope.


def sources(world, western):
    """Bind each body index to its own placement names and mesh root."""
    archive = world / "watch-source-geometry-restored-20261128-r1"
    current = world / "post-update-20261219-legion"
    watch = json.loads(checked(archive / "index.json", WATCH))
    review = json.loads(checked(current / "source-review.json", REVIEW))
    if (watch["frame"] != "rift-source-xyz" or review["placementDifferences"]
            or watch["provenance"]["sourceCensusSha256"].lower() != review["oldCensusSha256"]):
        raise ValueError("Watch census or frame mismatch")
    yield archive / "geometry", watch["placements"], watch["bodies"]
    for z, (names_pin, body_pin) in WEST.items():
        names = json.loads(checked(current / f"west-1182-01/{z}.json", names_pin))
        source = json.loads(checked(western / f"world_6912_{z}.cdr.bodies.json", body_pin))
        if source["sourceCdrSha256"] != names["sourceCdrSha256"]:
            raise ValueError("western placement source mismatch")
        yield western, names["placements"], source["bodies"]


def mesh_body(root, placement, body, row):
    """Keep the original source XYZ and triangle order with zero-based indices."""
    mesh = body.get("mesh")
    if not mesh:
        raise ValueError("missing tree mesh")
    path = (root / mesh["path"]).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("tree mesh escapes its archive")
    raw = checked(path, mesh["sha256"])
    points = list(vertices(raw))
    faces = [[int(i)-1 for i in line.split()[1:]] for line in raw.splitlines() if line.startswith(b"f ")]
    if (len(points) != mesh["vertices"] or len(faces) != mesh["triangles"] or not faces
            or any(not all(map(math.isfinite, p)) for p in points)
            or any(len(f) != 3 or len(set(f)) != 3 or min(f) < 0 or max(f) >= len(points) for f in faces)):
        raise ValueError("unexpected tree mesh topology")
    # Reproduce the exact feature through the original pinned packer. This
    # independently checks its ID, display name, kind, bounds and XZ outline.
    expected = feature(root, placement, body)
    expected["polygon"] = [list(p) for p in expected["polygon"]]
    if expected != row or row["kind"] != "tree":
        raise ValueError("tree geometry disagrees with map feature")
    return dict(id=row["id"], name=row["name"], sha256=mesh["sha256"].lower(),
                vertices=points, faces=faces)


def clip(points, box):
    """Clip one polygon to a closed XYZ box, retaining contact at its edges."""
    for axis, (lo, hi) in enumerate(box):
        for bound, sign in ((lo, 1), (hi, -1)):
            out = []
            start = points[-1]
            for end in points:
                a = sign*(start[axis]-bound)
                b = sign*(end[axis]-bound)
                if (a < 0) != (b < 0):
                    out.append(tuple(p+(q-p)*a/(a-b) for p, q in zip(start, end)))
                if b >= 0:
                    out.append(end)
                start = end
            if not out:
                return []
            points = out
    return points


def bands(surface):
    """Cache terrain-relative walk bands over aligned one-unit squares.

    The pinned two-unit ground cells have alternating diagonal splits.
    Each diagonal follows an edge or diagonal of the subdivision, so the
    terrain extrema within each square occur at its four corners. Use only
    mapped ground. Bridge support is separate and never inferred here.
    """
    if any(g["step"] != 2 or g["xMin"] % 2 or g["zMin"] % 2 for g, _ in surface.grids):
        raise ValueError("unsupported grid alignment")

    @lru_cache(maxsize=32768)
    def band(x, z):
        if surface.terrain(x+.5, z+.5) is None:
            return None
        heights = [surface.terrain(u, v) for u in (x, x+1) for v in (z, z+1)]
        if None in heights:
            raise ValueError("partial terrain square")
        return min(heights)+FOOT, max(heights)+HEIGHT
    return band


def portions(face, band):
    """Find low parts even on tall faces with no vertex at walking height.

    Expand each ground square by the actor's horizontal half-width when
    choosing source portions. Project actual triangle fragments only.
    No radius is assigned to a tree and no placement center is used.
    """
    (x0,x1), (y0,y1), (z0,z1) = ((min(a), max(a)) for a in zip(*face))
    r = HALF_WIDTH
    for x in range(math.ceil(x0-1-r), math.floor(x1+r)+1):
        for z in range(math.ceil(z0-1-r), math.floor(z1+r)+1):
            level = band(x, z)
            if level and y0 <= level[1] and y1 >= level[0]:
                yield from clip(face, [(x-r, x+1+r), level, (z-r, z+1+r)])


def groups(points, faces, band):
    """Union low faces sharing a retained XYZ point, excluding canopy links."""
    marked, pieces = {}, {}
    for index, face in enumerate(faces):
        low = list(portions([points[i] for i in face], band))
        if not low:
            continue
        # Opposite traversals of a shared edge can differ by roundoff.
        # Quantize only contact keys. Preserve full precision for hulls.
        keys = {(round(x,7), round(y,7), round(z,7)) for x,y,z in low}
        links = {marked[k] for k in keys if k in marked}
        part = min(links, default=index)
        for other in links-{part}:
            old, lookup = pieces.pop(other)
            low.extend(old)
            keys.update(lookup)
        owned, lookup = pieces.setdefault(part, ([],set()))
        owned.extend(low)
        lookup.update(keys)
        for key in keys:
            marked[key] = part
    return [row[0] for row in pieces.values()]


def footprints(body, band):
    """One conservative XZ hull per connected low part, possibly none."""
    for index, part in enumerate(groups(body["vertices"], body["faces"], band), 1):
        polygon = hull((x, z) for x, _, z in part)
        if len(polygon) < 3:
            raise ValueError("degenerate tree footprint")
        heights = [y for _, y, _ in part]
        yield dict(id=f"{body['id']}#trunk-{index}", bodyId=body["id"], name=body["name"],
                   kind="trunk", polygon=polygon, ymin=min(heights), ymax=max(heights))


def pack(world, western):
    """Return a self-contained, source-pinned companion to the extended map."""
    pin = LAYER_SHA256[GEOMETRY.name]
    layer = json.loads(checked(GEOMETRY, pin))
    trees = {f["id"]: f for f in layer["features"] if f["kind"] == "tree"}
    band = bands(RouteSurface(layer))
    bodies, pins, outlines = [], set(), []
    for root, placements, rows in sources(world, western):
        for body in rows:
            placement = placements[body["ordinal"]]
            key = placement["placementKey"]
            if body.get("placementKey", key) != key:
                raise ValueError("placement order mismatch")
            ident = f"{key}@{body['bodyOffset']}"
            if ident not in trees:
                continue
            if ident in pins:
                raise ValueError("duplicate tree body")
            mesh = mesh_body(root, placement, body, trees[ident])
            bodies.append(mesh)
            pins.add(ident)
            outlines.extend(footprints(mesh, band))
    if (pins != set(trees) or len(bodies) != 151 or sum(len(b["faces"]) for b in bodies) != 21424
            or sum(len(b["vertices"]) for b in bodies) != 11135):
        raise ValueError("incomplete tree selection")
    # Elevated bodies may produce no footprints, but every retained tree
    # placement here must have at least one represented near-ground part.
    represented = {f["bodyId"].rsplit("@", 1)[0] for f in outlines}
    if represented != {key.rsplit("@", 1)[0] for key in pins} or len(represented) != 120:
        raise ValueError("incomplete tree placement coverage")
    features = layer["features"]+outlines
    if len(features) >= 4000 or sum(len(f["polygon"]) for f in features) >= 12000:
        raise ValueError("tree layer exceeds map review limits")
    return dict(schema="taxi.tree-mesh/1", frame="rift-source-xyz", geometrySha256=pin,
                watchIndexSha256=WATCH, westernSha256=WEST, sourceReviewSha256=REVIEW,
                projection=dict(halfWidth=HALF_WIDTH, foot=FOOT, height=HEIGHT, squareSize=1),
                bodies=bodies, footprints=outlines, offlineOnly=True, worldCollisionVerified=False,
                executionEligible=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("western", type=Path)
    parser.add_argument("--verify", action="store_true", help="Compare an existing private layer")
    args = parser.parse_args()
    try:
        if TARGET.parent.resolve() != TARGET.parent or TARGET.is_symlink():
            raise ValueError("redirected tree layer")
        layer = pack(args.world, args.western)
        raw = json.dumps(layer, allow_nan=False, separators=(",", ":")).encode()
        digest = hashlib.sha256(raw).hexdigest()
        if args.verify:
            checked(TARGET, digest)
        else:
            with TARGET.open("xb") as out:
                out.write(raw)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        parser.exit(2, f"Tree layer refused. {exc}\n")
    print(TARGET, len(raw), digest, len(layer["footprints"]))


if __name__ == "__main__":
    main()
