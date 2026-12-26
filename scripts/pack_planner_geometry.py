"""Build one private offline Watch map from retained RiftWorld exports.

From the Taxi root run python -B scripts/pack_planner_geometry.py WORLD PATCH
where WORLD is a RiftWorld artifacts directory and PATCH is the retained
patch-20261219-01 directory containing the western RiftWorld exports.
No sibling code is imported or run. Only the new ignored Taxi file
artifacts/route-planner/geometry.json is written. Add --extended to write
geometry-extended.json instead, with incomplete cells masked. Use --verify-diagonals
to check the selected existing layer without writing. This layer cannot
certify terrain support, collision behavior, a safe route or a bridge crossing.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path


OUTPUT = Path(__file__).resolve().parents[1] / "artifacts/route-planner/geometry.json"

# Existing serialized layers. Only these exact files can use the retained
# triangulation. The verification mode never changes the packer's output.
LAYER_SHA256 = {
    "geometry.json": "0d0018d9c36b21a270b385390fff9bd0fb3f2c10367e28194305daa9092c5514",
    "geometry-extended.json": "40f3f2e7f96d339dc6ef4ff1551483a8121b3e214e5be3ecdd5c2faf8c75a40e",
}

# The ignored private files stay external. These hashes pin both the Watch
# body index and its per-mesh digests, two western source-body inventories,
# and the corresponding build 1182 placement names. All geometry is already
# in source XYZ, Y up. Do not apply a model transform or mirror the Z axis.
WATCH = "ad094d4e28b5fd1d54741df9296aebe53a4165b66e73748ba9761cf5ff28bbcb"
REVIEW = "e57108f68596e29d34779b2b06fc726a6a68fd177e2b5cbda330548a0f39b8c6"
WEST = {
    2816: ("b8d167249c9b566e5748ed730811c17f7608040a2e2b90426bac489d39fad7de",
           "a941fb60a27d85188a5920c8ea13fe6c17a9d7abf540b8a3db838d5f68803145"),
    3072: ("4771efc90450e91c17fb97008c797a1bcba0c94bed141b9ab3e891e86632d3f6",
           "7588ac6ce51e3ea79498bffbbed41d103083efddf082ce0d0a16b58d34e8d9e5"),
}
RESIDUAL = "6ec2518b7474f5234a868229ef695c0a2b15565c7f873fb200643e13ff44b432"
SIX = ("watch-six-tile-terrain-20261126-r1",
       "3c6c58b899c059be867913133277add200d67bd8a44f8859fd9cf056f0826f64")
SCENES = (
    ("watch-west-two-tile-terrain-20261127-r1",
     "6aff856de1dfe9b4ae06d59c1e4acf6e7d4506b3f1c5f87b2f00e05e1a9581c3"),
    ("watch-four-tile-terrain-20261126-r1",
     "30b8dd5aeea577aa439f154aa7f17701b23561ba6d401e0ca877eede845c468e"),
    ("livecheck-terrain-01/map",
     "b9b3ff7d3abe764e30df65d255f4c40b68b26991945c0ef8cdbbb8d847219efc"),
)


def checked(path: Path, pin: str) -> bytes:
    """Use the same bytes for verification and parsing, never a second read."""
    with path.open("rb") as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != pin.lower():
        raise ValueError(f"changed or oversized map input {path.name}")
    return raw


def vertices(raw):
    """Read only XYZ from pinned, world-space OBJ meshes."""
    for line in raw.splitlines():
        if line.startswith(b"v "):
            _, x, y, z = line.split()
            yield float(x), float(y), float(z)


def terrain(world, patch):
    """Return a complete 257 by 257 grid, plus disagreement on duplicate edges.

    The western two-tile export owns shared vertices. Four far western seam
    heights in the third export differ by at most 0.000123 source units.
    Keep the original first value, then round once for display. Never fill
    gaps with fabricated height or infer the floor of an elevated structure.
    """
    grid, seams = {}, []
    for folder, pin in SCENES:
        root = patch if folder == "livecheck-terrain-01/map" else world
        scene, = (root / folder / "scenes").glob("*/scene.obj")
        for x, y, z in vertices(checked(scene, pin)):
            if not (6912 <= x <= 7424 and 2816 <= z <= 3328):
                continue
            if x % 2 or z % 2:
                raise ValueError("unexpected terrain grid spacing")
            first = grid.setdefault((x, z), y)
            if first != y:
                seams.append(abs(first - y))
    if len(grid) != 257 * 257 or max(seams, default=0.) > .000123:
        raise ValueError("incomplete or inconsistent terrain")
    heights = [round(grid[x, z], 4) for z in range(2816, 3329, 2) for x in range(6912, 7425, 2)]
    return dict(xMin=6912, zMin=2816, step=2, cols=257, rows=257, heights=heights), seams


def terrain_mesh(raw):
    """Index source heights and count complementary triangle halves per cell."""
    xyz = list(vertices(raw))
    heights, cells = {}, {}
    for x, y, z in xyz:
        if not all(map(math.isfinite, (x, y, z))) or x % 2 or z % 2:
            raise ValueError("invalid terrain vertex")
        if heights.setdefault((x, z), y) != y:
            raise ValueError("inconsistent terrain seam")

    for line in raw.splitlines():
        if not line.startswith(b"f "):
            continue
        indices = [int(i) for i in line.split()[1:]]
        if len(indices) != 3 or min(indices) < 1 or max(indices) > len(xyz):
            raise ValueError("invalid terrain face indices")
        points = [xyz[i-1] for i in indices]
        x = min(p[0] for p in points)
        z = min(p[2] for p in points)
        corners = {(px - x, pz - z) for px, _, pz in points}
        missing = {(0, 0), (2, 0), (0, 2), (2, 2)} - corners
        if len(missing) != 1:
            raise ValueError("face is not a triangle on one terrain cell")
        # Two triangles cover a square iff they omit opposite corners.
        # Four heights alone do not prove that any faces were exported.
        (dx, dz), = missing
        halves = cells.setdefault((x, z), set())
        if halves and halves != {(2 - dx, 2 - dz)}:
            raise ValueError("duplicate or overlapping terrain triangle")
        halves.add((dx, dz))
    return heights, cells


def terrain_grid(heights, cells, x_min, z_min, cols, rows):
    """Store unknown samples as null and mask any incomplete cell, including partials."""
    values, invalid = [], []
    for j in range(rows):
        for i in range(cols):
            point = (x_min + 2*i, z_min + 2*j)
            values.append(round(heights[point], 4) if point in heights else None)
            if i < cols - 1 and j < rows - 1 and len(cells.get(point, ())) != 2:
                invalid.append(j * (cols - 1) + i)
    return dict(xMin=x_min, zMin=z_min, step=2, cols=cols, rows=rows,
                heights=values, invalidCells=invalid)


def extend_terrain(world: Path, data):
    """Append four terrain-only tiles without repeating the original two shared tiles."""
    folder, pin = SIX
    scene, = (world / folder / "scenes").glob("*/scene.obj")
    heights, cells = terrain_mesh(checked(scene, pin))
    base, = data["terrain"]
    overlap = terrain_grid(heights, cells, 7168, 2816, 129, 257)
    old = [y for i, y in enumerate(base["heights"]) if i % base["cols"] >= 128]
    if overlap["invalidCells"] or overlap["heights"] != old:
        raise ValueError("six-tile terrain disagrees with original Watch surface")
    strip = terrain_grid(heights, cells, 7168, 2560, 257, 129)
    east = terrain_grid(heights, cells, 7424, 2816, 129, 257)
    if (strip["invalidCells"] or len(east["invalidCells"]) != 149
            or east["heights"].count(None) != 86):
        raise ValueError("unexpected six-tile terrain coverage")
    data["terrain"].extend([strip, east])
    info = data["provenance"]
    info["sceneSha256"][folder] = pin
    info["limits"].append(
        "Extra tiles are terrain only. Never sample null heights or invalidCells "
        "(row * (cols - 1) + column). Partial cells are excluded in full.")


def diagonal_counts(grid, cells):
    """Verify every source triangle and mask entry in one retained grid."""
    if grid["step"] != 2 or grid["xMin"] % 4 or grid["zMin"] % 4:
        raise ValueError("unexpected diagonal grid origin or step")
    # terrain_mesh records the omitted corner of each triangle. For even
    # parity the two shared corners run from (0,0) to (2,2), for odd parity
    # from (0,2) to (2,0). A single surviving triangle still has a parity.
    omitted = ({(0, 2), (2, 0)}, {(0, 0), (2, 2)})
    counts, invalid = Counter(), []
    for j in range(grid["rows"] - 1):
        for i in range(grid["cols"] - 1):
            key = (grid["xMin"] + i*2, grid["zMin"] + j*2)
            halves = cells.get(key, set())
            parity = (i + j) % 2
            if not halves <= omitted[parity]:
                raise ValueError(f"source diagonal mismatch at {key}")
            if len(halves) < 2:
                invalid.append(j * (grid["cols"] - 1) + i)
                counts["partial" if halves else "empty"] += 1
            else:
                counts["odd" if parity else "even"] += 1
    if invalid != grid.get("invalidCells", []):
        raise ValueError("terrain mask disagrees with source faces")
    return counts


def verify_diagonals(world, patch, output):
    """Read only known private layers and their exact retained OBJ inputs."""
    pin = LAYER_SHA256[output.name]
    data = json.loads(checked(output, pin))
    scenes = (*SCENES, SIX) if output.name == "geometry-extended.json" else SCENES
    if data["provenance"]["sceneSha256"] != dict(scenes):
        raise ValueError("source scene provenance mismatch")
    cells = {}
    for folder, digest in scenes:
        root = patch if folder == "livecheck-terrain-01/map" else world
        scene, = (root / folder / "scenes").glob("*/scene.obj")
        _, faces = terrain_mesh(checked(scene, digest))
        for key, halves in faces.items():
            if cells.setdefault(key, halves) != halves:
                raise ValueError(f"overlapping source faces disagree at {key}")
    counts = Counter()
    for grid in data["terrain"]:
        counts.update(diagonal_counts(grid, cells))
    return dict(sha256=pin, **counts)


def hull(points):
    """Monotone chain around each individual body's projected vertices.

    A convex outline can cover empty space in an arch, doorway or canopy.
    Keep different bodies of a placement separate, especially on the bridge.
    """
    points = sorted(set(points))

    def chain(sequence):
        side = []
        for x, z in sequence:
            while len(side) >= 2:
                (ax, az), (bx, bz) = side[-2:]
                if (bx - ax) * (z - az) > (bz - az) * (x - ax):
                    break
                side.pop()
            side.append((x, z))
        return side[:-1]

    return chain(points) + chain(reversed(points))


def feature(root, placement, body):
    """Use the source name for display class only. Never infer a blocker."""
    key = placement["placementKey"]
    name = placement["entityName"]
    words = set(name.lower().split("_"))
    kind = ("bridge" if "bridge" in words else
            "tree" if words & {"tree", "fallen", "stump"} else
            "rock" if words & {"boulder", "rock", "rocks"} else
            "building" if name.startswith("A_") else "other")
    (x0, y0, z0), (x1, y1, z1) = body["boundsXYZ"]
    mesh = body.get("mesh")
    if mesh:
        # Mesh paths are relative to a pinned index, never arbitrary inputs.
        file = (root / mesh["path"]).resolve()
        if not file.is_relative_to(root.resolve()):
            raise ValueError("mesh escapes archive")
        xyz = list(vertices(checked(file, mesh["sha256"])))
        if len(xyz) != mesh["vertices"]:
            raise ValueError("mesh vertex count changed")
        polygon = hull((x, z) for x, _, z in xyz)
    else:
        # Analytic cylinders and western residual bodies provide conservative
        # source bounds. Do not extrapolate a radius from placement origins.
        polygon = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
    if len(polygon) < 3:
        raise ValueError(f"degenerate map outline {key}")
    return dict(id=f"{key}@{body['bodyOffset']}", name=" ".join(name.split("_")[2:]).title(),
                kind=kind, polygon=polygon, ymin=y0, ymax=y1)


def pack(world: Path, patch: Path):
    """Validate the three body inventories and both halves of the western seam."""
    archive = world / "watch-source-geometry-restored-20261128-r1"
    current = world / "post-update-20261219-legion"
    western = patch / "livecheck-archive-02"
    review = json.loads(checked(current / "source-review.json", REVIEW))
    watch = json.loads(checked(archive / "index.json", WATCH))
    if (watch["frame"] != "rift-source-xyz" or review["placementDifferences"]
            or watch["provenance"]["sourceCensusSha256"].lower() != review["oldCensusSha256"]):
        raise ValueError("Watch census or coordinate frame mismatch")

    layer, seams = terrain(world, patch)
    rows = [feature(archive / "geometry", watch["placements"][b["ordinal"]], b)
            for b in watch["bodies"] if b.get("boundsXYZ")]
    # Fifteen western shapes were missing from the mesh export. Their typed
    # bounds carry the same placement, asset and body identifiers.
    residual = json.loads(checked(western / "typed-residual-bounds.json", RESIDUAL))
    extra = {(b["placementKey"], b["bodyOffset"], b["hkxSha256"]): b for b in residual["rows"]}
    for z, (names_pin, body_pin) in WEST.items():
        names = json.loads(checked(current / f"west-1182-01/{z}.json", names_pin))
        source = json.loads(checked(western / f"world_6912_{z}.cdr.bodies.json", body_pin))
        if source["sourceCdrSha256"] != names["sourceCdrSha256"]:
            raise ValueError("western placement source mismatch")
        for b in source["bodies"]:
            placement = names["placements"][b["ordinal"]]
            if placement["placementKey"] != b["placementKey"]:
                raise ValueError("western placement order mismatch")
            if not b.get("boundsXYZ"):
                b = extra.pop((b["placementKey"], b["bodyOffset"], b["hkxSha256"]))
            rows.append(feature(western, placement, b))
    if extra or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("unmatched or duplicate source bodies")

    provenance = dict(
        source="RiftWorld", frame=watch["frame"], yUp=True, zFlipped=False,
        buildReview=review["version"], sourceReviewSha256=REVIEW,
        sceneSha256=dict(SCENES), watchIndexSha256=WATCH, westernSha256=WEST,
        residualSha256=RESIDUAL, seamDifferences=len(seams), maxSeamDifferenceY=max(seams, default=0.),
        bodyTilesXZ=[[6912, 2816], [6912, 3072], [7168, 2816]], tileSize=256,
        unrepresentedWatchBodies=sum(not b.get("boundsXYZ") for b in watch["bodies"]),
        featureCounts=Counter(row["kind"] for row in rows), terrainHeightDecimals=4,
        limits=["Source render heights only. Bridges and other structures have separate outlines.",
                "Per-body convex hulls or analytic bounds may cover open space. No collision inference.",
                "Origins without represented geometry omitted. Cell 7168,3072 has terrain only."],
        offlineOnly=True, worldCollisionVerified=False, navigationQualified=False,
        executionEligible=False, STOP=True)
    return dict(schema="taxi.planner-geometry/1", terrain=[layer], features=rows, provenance=provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("patch", type=Path)
    parser.add_argument("--extended", action="store_true", help="Include four extra terrain tiles")
    parser.add_argument("--verify-diagonals", action="store_true",
                        help="Check the selected existing file and its source triangles without writing")
    args = parser.parse_args()
    output = OUTPUT.with_name("geometry-extended.json") if args.extended else OUTPUT
    try:
        # Never follow a redirected output directory into a source archive.
        if output.parent.resolve() != output.parent or output.is_symlink():
            raise ValueError(f"private {output.name} path is redirected")
        if args.verify_diagonals:
            print(json.dumps(verify_diagonals(args.world, args.patch, output)))
            return
        if output.exists():
            raise ValueError(f"private {output.name} already exists")
        data = pack(args.world, args.patch)
        if args.extended:
            extend_terrain(args.world, data)
        raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            stream.write(raw)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"Planner map refused: {exc}\n")
    print(output, len(raw), hashlib.sha256(raw).hexdigest(), len(data["features"]))


if __name__ == "__main__":
    main()
