"""Pack a private offline surface profile through the Watch bridge.

Run python -B -m scripts.pack_bridge_crossing WORLD PATCH from Taxi, with the
same archive roots as pack_planner_deck. Uses only retained world-space data.
Raw Y is the upper surface along the line, never a commanded player height.
"""
from __future__ import annotations

import argparse
import hashlib
from itertools import pairwise
import json
import math
from pathlib import Path

from scripts import pack_planner_deck as deck
from scripts.pack_planner_geometry import SCENES, WATCH, checked, terrain_mesh, vertices


OUTPUT = deck.OUTPUT.with_name("crossing.json")
MODEL = "b9519bb77fc2ce0f65f8a0728080d2ed09972469a2e66b1f4f97e7e8a2460ed1"
MOTION = {
    337: "4560d91ebd0a35aff6457546cc1532696609442061ea16e5ef7ec01b4ba9a176",
    338: "9b65fe4782aa7ac4833bb02e1a0614fe0d519798e7d2741e2adf55e4045f1faf",
    339: "1f33e78df31aa16921031a4cfd031e20634efea5432080511101fbc0d7059314",
    340: "80f5aa4a368bc7fb9d325d38ba5d64dfecbd1aaf34163cd28a565a82a5ece4bb",
    341: "91f2f74ebcd730df360305f40ef72adc5a69c4191181ed7558898e0ae401cb05",
    367: "49c20a736b022e5c44ca4683466ff03da33f5fe79c993d9d137f713ecb5bd4e6",
    368: "600fae3a79abde680a28652139ebfa0558daea993da738874c26619acf4bfd86",
}
RADIUS, HEIGHT = .50, 1.80
ROOT = (-.03, .10)  # Y offsets tested, not a contact-response estimate
SHELL, RADIAL, MARGIN = .100001, .01, .30


def profile(ridge, heights, cells, west, east):
    """Clip the end edges against flat banks. Reject any unsupported segment."""
    def bank(tip, inner, x, side, index):
        y = heights[2*math.floor(tip[0]/2), 2*math.floor(tip[2]/2)]
        if not tip[1] < y < inner[1] or tip[0] == inner[0]:
            raise ValueError("no buried ramp tip with exposed inner edge")
        t = (y - tip[1]) / (inner[1] - tip[1])
        dx, dz = inner[0] - tip[0], inner[2] - tip[2]
        tie = (tip[0] + t*dx, y, tip[2] + t*dz)
        outside = (x, y, tip[2] + (x-tip[0])*dz/dx)
        return outside, tie, dict(index=index, boundary=side, buriedDepth=y-tip[1],
                                  overlapXZ=t*math.hypot(dx, dz))

    start, entry, a = bank(ridge[0], ridge[1], west, "west", 1)
    end, exit_point, b = bank(ridge[-1], ridge[-2], east, "east", len(ridge))
    points = [start, entry, *ridge[1:-1], exit_point, end]
    for k, (p, q) in enumerate(pairwise(points)):
        if p[0] >= q[0]:
            raise ValueError("expected an increasing X profile")
        # Every point on a terrain triangle is bounded by its three heights.
        # Use the entire cell and the lowest profile Y in each crossed column.
        for x in range(2*math.floor(p[0]/2), 2*math.ceil(q[0]/2), 2):
            ts = (max(0., (x-p[0])/(q[0]-p[0])), min(1., (x+2-p[0])/(q[0]-p[0])))
            low = min(p[1]+t*(q[1]-p[1]) for t in ts)
            z0, z1 = sorted(2*math.floor((p[2]+t*(q[2]-p[2]))/2) for t in ts)
            for z in range(z0, z1+1, 2):
                if len(cells.get((x, z), ())) != 2:
                    raise ValueError("incomplete terrain cell")
                ys = [heights[x+i, z+j] for i in (0, 2) for j in (0, 2)]
                if max(ys) > low or k in (0, len(points)-2) and min(ys) != low:
                    raise ValueError("unresolved terrain above deck or uneven bank")
    return points, [a, b]


def check_tips(triangles, points):
    """Every deck vertex and edge outside the two seams must be buried."""
    for (x, y, _), sign in ((points[1], -1), (points[-2], 1)):
        for face in triangles:
            for p, q in pairwise(face + face[:1]):
                if (p[0]-x)*sign >= 0 and p[1] > y:
                    raise ValueError("exposed deck beyond bank seam")
                if (p[0]-x)*(q[0]-x) < 0:
                    h = p[1] + (q[1]-p[1]) * (x-p[0])/(q[0]-p[0])
                    if h > y + 1e-9:
                        raise ValueError("higher deck edge at bank seam")


def distance(start, end, box):
    """Continuous segment-to-box distance, minimizing each quadratic piece."""
    d = [b-a for a, b in zip(start, end)]
    ts = {0., 1.}
    for p, v, lo, hi in zip(start, d, *box):
        if v:
            ts.update(t for t in ((lo-p)/v, (hi-p)/v) if 0 < t < 1)
    for l, h in pairwise(sorted(ts)):
        outside = []
        for p, v, lo, hi in zip(start, d, *box):
            mid = p + v*(l+h)/2
            if not lo <= mid <= hi:
                outside.append((p-(lo if mid < lo else hi), v))
        denom = sum(v*v for _, v in outside)
        if denom:
            ts.add(max(l, min(h, -sum(a*v for a, v in outside)/denom)))
    return min(math.hypot(*(max(lo-(p+t*v), p+t*v-hi, 0.)
                            for p, v, lo, hi in zip(start, d, *box))) for t in ts)


def excess(points, box):
    """Reflect the upright capsule spine and the Y trial band into a box."""
    lo, hi = box
    expanded = ((lo[0], lo[1] - (HEIGHT-RADIUS+ROOT[1]), lo[2]),
                (hi[0], hi[1] - (RADIUS+ROOT[0]), hi[2]))
    return min(distance(p, q, expanded) for p, q in pairwise(points)) - RADIUS-SHELL-RADIAL-MARGIN


def review(world, index, points, triangles):
    """Use conservative boxes, refining bridge bodies to per-face boxes."""
    motion = {}
    for i, pin in MOTION.items():
        folder = {338: 339, 341: 340}.get(i, i)
        path = world / f"post-update-20261219-legion/bridge-assets-01/p{folder}/motion-{i}.json"
        doc = json.loads(checked(path, pin))
        if doc["ordinal"] != i or doc["physicsExtentVerified"] is not False:
            raise ValueError("unexpected motion source")
        boxes = doc["boxesXYZ"]
        motion[i] = dict(intervals=len(boxes), minimumExcess=min(excess(points, b) for b in boxes))

    selected = {tuple(t) for t in triangles}
    root = world / "watch-source-geometry-restored-20261128-r1/geometry"
    static, unknown = [], []
    for row in index["bodies"]:
        key = [row["ordinal"], row["bodyOffset"]]
        if not row.get("boundsXYZ"):
            unknown.append(key)
            continue
        if key[0] != 384:
            static.append((excess(points, row["boundsXYZ"]), key))
            continue
        mesh = row["mesh"]
        raw = checked(root / mesh["path"], mesh["sha256"])
        xyz = list(vertices(raw))
        for line in raw.splitlines():
            if not line.startswith(b"f "):
                continue
            face = tuple(xyz[int(i)-1] for i in line.split()[1:])
            if key[1] == 31472 and face in selected:
                selected.remove(face)
                continue
            box = tuple(zip(*[(min(a), max(a)) for a in zip(*face)]))
            static.append((excess(points, box), key))
    gap, near = min(static)
    if selected or gap <= 0 or any(m["minimumExcess"] <= 0 for m in motion.values()):
        raise ValueError("unresolved support partition or modeled obstacle separation")
    return dict(radius=RADIUS, height=HEIGHT, trialRootOffsetY=ROOT, shell=SHELL,
                radial=RADIAL, margin=MARGIN, motion=motion, staticBoxes=len(static),
                minimumStaticExcess=gap, nearestBody=near, unrepresentedBodies=unknown)


def pack(world: Path, patch: Path):
    surface = deck.pack(world, patch)
    model = json.loads(checked(patch / "livecheck-connect-02/west-plaza-model.json", MODEL))
    floors = {tuple(map(tuple, t)) for t in model["supports"]}
    if not all(tuple(t) in floors for t in surface["triangles"]):
        raise ValueError("bridge support mismatch")
    folder, pin = SCENES[1]
    scene, = (world / folder / "scenes").glob("*/scene.obj")
    heights, cells = terrain_mesh(checked(scene, pin))
    points, seams = profile(surface["center"], heights, cells, 7218., 7348.)
    check_tips(surface["triangles"], points)
    index = json.loads(checked(world / "watch-source-geometry-restored-20261128-r1/index.json", WATCH))
    checks = review(world, index, points, surface["triangles"])
    provenance = dict(surface["provenance"], terrainSha256=pin, modelSha256=MODEL,
                      motionSha256=MOTION, limits=[
                          "Raw terrain and deck surface profile only. No player height correction.",
                          "Conditional centerline box tests only. Motion extents are visual only.",
                          "Unrepresented geometry, response, lateral paths and walkability unverified."])
    return dict(schema="taxi.bridge-crossing/1", points=points, seams=seams,
                surfaces=["terrain"] + ["deck"]*(len(points)-3) + ["terrain"],
                clearanceTrial=checks, provenance=provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("patch", type=Path)
    args = parser.parse_args()
    try:
        if OUTPUT.parent.resolve() != OUTPUT.parent or OUTPUT.is_symlink() or OUTPUT.exists():
            raise ValueError("crossing output exists or path redirected")
        data = pack(args.world, args.patch)
        raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        with OUTPUT.open("xb") as stream:
            stream.write(raw)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"Bridge profile refused: {exc}\n")
    print(OUTPUT, len(raw), hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
