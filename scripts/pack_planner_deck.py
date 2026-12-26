"""Export the selected Watch bridge surface as a private inspection layer.

From the Taxi root use python -B -m scripts.pack_planner_deck WORLD PATCH
with the same RiftWorld artifacts and patch-20261219-01 directories as
pack_planner_geometry. No source geometry is decoded from game assets.
No historical player samples, route heights or contact offsets are exported.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from itertools import pairwise
import json
import math
from pathlib import Path

from scripts.pack_planner_geometry import OUTPUT as MAP, REVIEW, WATCH, checked, vertices


OUTPUT = MAP.with_name("deck.json")
MESH = "092531b774f55cc0c109e59d0bba64467331b6304585517ab080cdf969189098"
OBSERVATIONS = "a10ba0933962995ada94100694a476d8bb1b2aa097433060fd065a6f511c91b5"


def surface(raw, selected, center_z):
    """Cross-check the retained zero-based selection against actual ridge edges."""
    points = list(vertices(raw))
    if not all(math.isfinite(n) for p in points for n in p):
        raise ValueError("invalid bridge vertex")
    # Only this pinned placement has one central row within a unit of its
    # source Z. Preserve its actual, slightly rotated edges and sloping Y.
    ridge = {i for i, p in enumerate(points) if abs(p[2] - center_z) < 1}
    chain = sorted(ridge, key=lambda i: points[i][0])
    incident, triangles, edges = [], [], Counter()
    for index, line in enumerate(s for s in raw.splitlines() if s.startswith(b"f ")):
        face = tuple(int(t) - 1 for t in line.split()[1:])
        if len(face) != 3 or min(face) < 0 or max(face) >= len(points):
            raise ValueError("invalid bridge face indices")
        if ridge.isdisjoint(face):
            continue
        a, b, c = (points[i] for i in face)
        if (b[0]-a[0])*(c[2]-a[2]) >= (c[0]-a[0])*(b[2]-a[2]):
            raise ValueError("bridge face is not upward")
        incident.append(index)
        triangles.append([a, b, c])
        edges.update(tuple(sorted(edge)) for edge in pairwise(face + face[:1]))
    if incident != selected or len(chain) < 2:
        raise ValueError("bridge deck selection changed")
    for u, v in pairwise(chain):
        if points[u][0] >= points[v][0] or edges[tuple(sorted((u, v)))] != 2:
            raise ValueError("bridge centerline is not a chain of shared edges")
    return triangles, [points[i] for i in chain]


def pack(world: Path, patch: Path):
    archive = world / "watch-source-geometry-restored-20261128-r1"
    index = json.loads(checked(archive / "index.json", WATCH))
    review = json.loads(checked(world / "post-update-20261219-legion/source-review.json", REVIEW))
    report = json.loads(checked(patch / "bridge-variant/deck-observations-04.json", OBSERVATIONS))
    body, = (b for b in index["bodies"] if b["ordinal"] == 384 and b["bodyOffset"] == 31472)
    placement = index["placements"][body["ordinal"]]
    mesh = body["mesh"]
    if (index["frame"] != "rift-source-xyz" or review["placementDifferences"]
            or index["provenance"]["sourceCensusSha256"].lower() != review["oldCensusSha256"]
            or mesh["sha256"].lower() != MESH or report["meshSha256"].lower() != MESH
            or report["schema"] != "rr2.deck-observations/1" or report["STOP"] is not True):
        raise ValueError("bridge source mismatch")
    source = (archive / "geometry").resolve()
    path = (source / mesh["path"]).resolve()
    if not path.is_relative_to(source):
        raise ValueError("mesh escapes archive")
    triangles, center = surface(checked(path, MESH), report["deckFaces"], placement["sourcePositionXYZ"][2])
    if len(triangles) != 76 or len(center) != 19:
        raise ValueError("unexpected deck coverage")
    provenance = dict(
        source="RiftWorld", frame=index["frame"], yUp=True, zFlipped=False,
        placementKey=placement["placementKey"], bodyOffset=body["bodyOffset"],
        watchIndexSha256=WATCH, sourceReviewSha256=REVIEW, meshSha256=MESH,
        selectionReportSha256=OBSERVATIONS, heightOffset=0,
        limits=["Selected raw bridge mesh only. No approach, clearance or contact inference.",
                "Inspection only. Never assign terrain, player or route height from this overlay."],
        offlineOnly=True, STOP=True, worldCollisionVerified=False, contactResponseVerified=False,
        executionEligible=False, navigationQualified=False)
    return dict(schema="taxi.planner-deck/1", triangles=triangles, center=center, provenance=provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("patch", type=Path)
    args = parser.parse_args()
    try:
        if OUTPUT.parent.resolve() != OUTPUT.parent or OUTPUT.is_symlink() or OUTPUT.exists():
            raise ValueError("private deck.json already exists or its path is redirected")
        data = pack(args.world, args.patch)
        raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        with OUTPUT.open("xb") as stream:
            stream.write(raw)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"Planner bridge refused: {exc}\n")
    print(OUTPUT, len(raw), hashlib.sha256(raw).hexdigest(), len(data["triangles"]))


if __name__ == "__main__":
    main()
