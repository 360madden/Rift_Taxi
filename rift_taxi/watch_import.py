"""Build the private Watch simulator course from frozen RiftWorld exports.

Only this build-time command reads upstream files. No running siblings, asset
decoders or installed game required. The versioned output contains source
geometry and historical positions and must remain local. The index is
inspection-only, including its STOP flag. Nothing here qualifies traversal.
"""
import argparse
import hashlib
import json
from pathlib import Path

# These inputs are the LEGION November 23 staged RR2 route and November
# 26-28 RiftWorld six-tile terrain and restored world-space body index.
# Restrict the importer to the exact reviewed exports, including OBJ syntax.
ROUTE = "legion-watch-bridge-run-20261123/watch-bridge-to-tavril-plaza.json"
INDEX = "watch-source-geometry-restored-20261128-r1/index.json"
TERRAIN = ("watch-six-tile-terrain-20261126-r1/scenes/"
           "63058d3d56ecc74f5de01f67b82b2f74b304f97d31586bc391da5839289c0242/scene.obj")
PINS = {
    ROUTE: "2a0e497a08f34f8626960e8110149ee218a809c36e8659cef87061792bc37952",
    INDEX: "ad094d4e28b5fd1d54741df9296aebe53a4165b66e73748ba9761cf5ff28bbcb",
    TERRAIN: "3c6c58b899c059be867913133277add200d67bd8a44f8859fd9cf056f0826f64",
}
# Source XYZ, Y up. Clip by intersection, retaining entire triangles at seams.
BOUNDS = [[7214, 868, 3024], [7385, 882, 3076]]


def pinned(file, digest):
    """Check bytes before parsing any geometry or using index-supplied paths."""
    with file.open("rb") as stream:
        raw = stream.read(24 * 1024**2 + 1)
    if hashlib.sha256(raw).hexdigest() != digest.lower():
        raise ValueError(f"Source digest mismatch: {file.name}")
    return raw


def intersects(lo, hi):
    return all(a <= d and b >= c for a, b, c, d in zip(lo, hi, *BOUNDS))


def faces(raw):
    """Copy world-space triangle soup. These pinned OBJs use positive indices."""
    vertices = []
    for line in raw.decode().splitlines():
        if line.startswith("v "):
            vertices.append(list(map(float, line.split()[1:])))
        if line.startswith("f "):
            tri = [vertices[int(i)-1] for i in line.split()[1:]]
            if len(tri) != 3:
                raise ValueError("Expected triangular faces")
            if intersects(map(min, zip(*tri)), map(max, zip(*tri))):
                yield tri


def build(root):
    """Compile a bounded local slice with body IDs and all source hashes."""
    index = json.loads(pinned(root / INDEX, PINS[INDEX]))
    route = json.loads(pinned(root / ROUTE, PINS[ROUTE]))
    sources = dict(PINS)
    meshes = {"terrain": list(faces(pinned(root / TERRAIN, PINS[TERRAIN])))}
    boxes = {}
    for body in index["bodies"]:
        if not body["boundsXYZ"] or not intersects(*body["boundsXYZ"]):
            continue
        if body.get("mesh"):
            mesh = body["mesh"]
            path = Path(INDEX).parent / "geometry" / mesh["path"]
            sources[path.as_posix()] = mesh["sha256"].lower()
            triangles = list(faces(pinned(root / path, mesh["sha256"])))
            if triangles:
                meshes[path.stem] = triangles
        elif body["kind"] == "analytic-cylinder":
            # Conservative box of the decoded core, not a native margin.
            boxes[f"p{body['ordinal']:04}-core{body['bodyOffset']}"] = body["boundsXYZ"]
    course = dict(schema="taxi.watch-course/1", classification="OFFLINE_SIMULATION_ONLY",
                  sourceBuild=1179, sourceFrame=index["frame"], indexId=index["indexId"],
                  STOP=index["STOP"], bounds=BOUNDS, sources=sources, route=route,
                  meshes=meshes, boxes=boxes)
    return json.dumps(course, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("riftworld_artifacts", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        raw = build(args.riftworld_artifacts)
        with args.output.open("xb") as stream:
            stream.write(raw)
        print(hashlib.sha256(raw).hexdigest(), args.output)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
