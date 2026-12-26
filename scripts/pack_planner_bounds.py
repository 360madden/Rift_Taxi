"""Pack source-backed obstacle bounds for the Watch tile south of the bridge.

Run python -B -m scripts.pack_planner_bounds PATCH/seam-01/index.json
from Taxi after installing geometry-extended.json. Writes a new, private
east-bounds.json. Add --verify to compare an existing layer read-only.
No sibling code is run. No archive, game session or external service is
needed. These are conservative body bounds, never precise tree meshes.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

from scripts.pack_planner_geometry import LAYER_SHA256, OUTPUT, checked


GEOMETRY = OUTPUT.with_name("geometry-extended.json")
TARGET = OUTPUT.with_name("east-bounds.json")
SOURCE_SHA256 = "afb3d20cd1c0f385e1117d317674059388a7310e5a70cb06e3843ba602d8ff29"
TARGET_SHA256 = "fa493fce1247e22d3fb4d7d5408c901a1df5307663f94fdd7f31ec5e080c4705"
MARGIN = .050001
_TILE = "world_7168_3072.cdr"


def _feature(identity, bounds, margin):
    """Expand each XYZ interval once by its recorded margin, round outwards.

    A body can extend beyond its tile. Preserve those edges. The actor's
    own clearance is additional and belongs to the sweep at rehearsal.
    """
    ordinal, offset, _ = identity
    low, high = bounds
    if (type(ordinal) is not int or not 0 <= ordinal < 126 or type(offset) is not int
            or offset < 0 or margin != MARGIN or len(low) != 3 or len(high) != 3
            or any(not math.isfinite(v) for v in (*low, *high))
            or any(a >= b for a, b in zip(low, high))):
        raise ValueError("invalid east body or margin")
    x0, y0, z0 = (math.floor((v - margin)*10000)/10000 for v in low)
    x1, y1, z1 = (math.ceil((v + margin)*10000)/10000 for v in high)
    return dict(id=f"{_TILE}|{ordinal}@{offset}", name=f"Obstacle {ordinal}/{offset}",
                kind="bound", polygon=[[x0, z0], [x1, z0], [x1, z1], [x0, z1]], ymin=y0, ymax=y1)


def _project(source, geometry):
    """Keep only matched bodies from the east inventory of rr2.static-seam/1.

    Its narrow limits describe a separate seam terrain crop. The indexed
    body rows cover the complete placement census for this source tile.
    Watch rows duplicate the existing map. The other east rows are point
    anchors without measured extents and cannot be given an invented size.
    """
    if (source["schema"] != "rr2.static-seam/1" or source["STOP"] is not True
            or any(source[key] is not False for key in (
                "inputSent", "executionEligible", "navigationQualified", "worldCollisionVerified"))
            or geometry["provenance"]["frame"] != "rift-source-xyz"):
        raise ValueError("expected offline source geometry")
    rows, anchors, shapes = [], set(), Counter()
    placements = set()
    for group, identity, bounds, margin in source["rows"]:
        if group == "watch-mesh":
            continue
        if group in ("east-empty-7318", "east-no-7318"):
            key = identity.split(" ", 1)[0]
            tile, ordinal = key.split("|")
            if tile != _TILE or bounds[0] != bounds[1] or margin != 0:
                raise ValueError("invalid east anchor")
            anchors.add(int(ordinal))
            continue
        shape = identity[2]
        if group != ("east-cylinder" if shape == "hkpCylinderShape" else "east-mesh"):
            raise ValueError("unexpected east body group")
        rows.append(_feature(identity, bounds, margin))
        placements.add(identity[0])
        shapes[shape] += 1

    ids = {row["id"] for row in rows}
    if (len(ids) != 150 or len(placements) != 80 or len(anchors) != 46
            or placements | anchors != set(range(126))
            or shapes != {"hkpMoppBvTreeShape": 69, "hkpBoxShape": 57, "hkpCylinderShape": 24}
            or any(row["id"] in ids for row in geometry["features"])):
        raise ValueError("incomplete or duplicate east inventory")

    # Only use hashes embedded in the pinned snapshot. Never resolve or
    # open paths from the source inventory. The editor binds the companion
    # to the original height grid separately from the route map digest.
    sources = source["sources"]
    cdr, = [pin for name, pin in sources.items() if name.endswith("_493e8cc897ee7320.bin")]
    provenance = dict(source="rr2.static-seam/1", sourceSha256=SOURCE_SHA256,
                      buildReview=geometry["provenance"]["buildReview"],
                      manifestSha256=sources["post-update-20261219-legion/assets64.manifest"].lower(),
                      sourceCdrSha256=cdr.lower(), tileXZ=[7168, 3072], tileSize=256,
                      bodyCount=len(rows), placementCount=len(placements), anchorOnlyCount=len(anchors),
                      shapeCounts=shapes, margin=MARGIN,
                      limits="Expanded boxes may include empty space. Anchor-only placements omitted.")
    return dict(schema="taxi.planner-bounds/1", frame="rift-source-xyz",
                geometrySha256=LAYER_SHA256[GEOMETRY.name], features=rows, provenance=provenance,
                offlineOnly=True, worldCollisionVerified=False, navigationQualified=False,
                executionEligible=False, STOP=True)


def pack(index):
    """Read just the pinned seam index and the matching Taxi geometry."""
    source = json.loads(checked(index, SOURCE_SHA256))
    geometry = json.loads(checked(GEOMETRY, LAYER_SHA256[GEOMETRY.name]))
    return _project(source, geometry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("--verify", action="store_true", help="Compare the existing private layer")
    args = parser.parse_args()
    try:
        if TARGET.parent.resolve() != TARGET.parent or TARGET.is_symlink():
            raise ValueError("redirected bounds layer")
        layer = pack(args.index)
        raw = json.dumps(layer, allow_nan=False, separators=(",", ":")).encode()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != TARGET_SHA256:
            raise ValueError("generated bounds do not match the reviewed layer")
        if args.verify:
            checked(TARGET, digest)
        else:
            with TARGET.open("xb") as stream:
                stream.write(raw)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        parser.exit(2, f"Bounds layer refused. {exc}\n")
    print(TARGET, len(raw), digest, len(layer["features"]))


if __name__ == "__main__":
    main()
