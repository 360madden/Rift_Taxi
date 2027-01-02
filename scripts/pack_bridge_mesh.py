"""Pack all eight retained Guardian Bridge bodies for offline volume checks.

Run python -B -m scripts.pack_bridge_mesh WORLD with the RiftWorld artifacts
directory. Reads previously exported XYZ meshes only. Never ship the private
result. The separate, pinned deck selection identifies the support faces.
"""
import argparse
import hashlib
import json
from pathlib import Path

from scripts.pack_planner_geometry import OUTPUT, WATCH, checked, vertices


def pack(world):
    archive = world / "watch-source-geometry-restored-20261128-r1"
    index = json.loads(checked(archive / "index.json", WATCH))
    root = (archive / "geometry").resolve()
    bodies = []
    for body in index["bodies"]:
        if body["ordinal"] != 384:
            continue
        mesh = body["mesh"]
        path = (root / mesh["path"]).resolve()
        if not path.is_relative_to(root):
            raise ValueError("invalid mesh path")
        raw = checked(path, mesh["sha256"])
        points = list(vertices(raw))
        faces = [[int(n)-1 for n in line.split()[1:]] for line in raw.splitlines() if line.startswith(b"f ")]
        if (len(points) != mesh["vertices"] or len(faces) != mesh["triangles"]
                or any(len(f) != 3 or min(f) < 0 or max(f) >= len(points) for f in faces)):
            raise ValueError("unexpected bridge topology")
        bodies.append(dict(offset=body["bodyOffset"], sha256=mesh["sha256"].lower(),
                           vertices=points, faces=faces))
    if len(bodies) != 8 or sum(len(b["faces"]) for b in bodies) != 1557:
        raise ValueError("incomplete bridge")
    return dict(schema="taxi.bridge-mesh/1", indexSha256=WATCH, bodies=bodies)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    target = OUTPUT.with_name("bridge-mesh.json")
    payload = json.dumps(pack(parser.parse_args().world), allow_nan=False, separators=(",", ":")).encode()
    with target.open("xb") as out:
        out.write(payload)
    print(target, hashlib.sha256(payload).hexdigest())
