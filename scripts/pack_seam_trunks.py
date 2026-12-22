"""Project existing tree meshes over neighbouring, later-surveyed ground.

Run python -B -m scripts.pack_seam_trunks from Taxi, adding --verify for
a read-only replay. Use --landmarks for the additional projections on the
sixth survey or --islands for the seventh. All inputs are pinned local map layers. No archive,
unresolved placement, inferred tree radius or extra collision body is used.
"""
import argparse
from collections import defaultdict
import json
import math

from rift_taxi import adventure_layers as atlas, route_editor, seam_trunks
from rift_taxi.route_surface import _near_polygon
from scripts import pack_adventure_objects as objects
from scripts.pack_adventure_objects import HALF_WIDTH, MIB, encode, read, sha
from scripts.pack_zone_outlines import publish


OUT = objects.ROOT.parent / seam_trunks.FILENAME
LANDMARK_OUT = OUT.with_name(seam_trunks.layers()[1][0])
ISLAND_OUT = OUT.with_name(seam_trunks.layers()[2][0])
_GEOMETRY = objects.LAYER_SHA256["geometry-extended.json"]


def targets(grids):
    """Keep each projection on one actual grid, including its cell mask."""
    owners = objects._owners(grids)
    bands = {(g["xMin"], g["zMin"]): objects._bands([g]) for g in grids}
    return {tile: ((g["xMin"], g["zMin"]), bands[g["xMin"], g["zMin"]])
            for tile, (g, _) in owners.items()}


def _tiles(values):
    # Same closed one-unit squares as pack_planner_trees.portions.
    start = math.ceil(min(values)-1-HALF_WIDTH)
    stop = math.floor(max(values)+HALF_WIDTH)
    return range(start//256*256, stop+1, 256)


def project(layer, ground, *, landmarks=False, islands=False):
    """Emit only new, terrain-clipped low components of a verified mesh."""
    if landmarks and islands:
        raise ValueError("select one seam survey")
    old = defaultdict(list)
    for f in layer["footprints"]:
        old[f["bodyId"]].append(f["polygon"])
    for body in layer["bodies"]:
        xs, _, zs = zip(*body["vertices"])
        # A 512-unit Watch grid owns four tiles. Project it only once.
        visited = set()
        number = 0
        for x in _tiles(xs):
            for z in _tiles(zs):
                if (x, z) not in ground:
                    continue
                origin, band = ground[x, z]
                if origin in visited:
                    continue
                visited.add(origin)
                for low in objects._trunks(body, band):
                    # The old parts are convex. A single part containing
                    # all new vertices already covers the entire new hull.
                    # Use the low-face join precision for shared edges.
                    if any(all(_near_polygon(u, v, poly, 1e-7) for u, v in low["polygon"])
                           for poly in old[body["id"]]):
                        continue
                    number += 1
                    label = "island-" if islands else "landmark-" if landmarks else ""
                    low["id"] = f"{body['id']}#trunk-seam-{label}{number}"
                    yield low, dict(id=low["id"], gridXZ=list(origin), bodySha256=body["sha256"])


def pack(*, landmarks=False, islands=False):
    """Bind each source to its atlas, ordered object set and terrain grids."""
    if landmarks and islands:
        raise ValueError("select one seam survey")
    grids = {"watch": objects._watch_grids()}
    proof = dict(source="RiftWorld", frame=atlas.FRAME, build=atlas.BUILD, coverage="partial",
                 geometrySha256=_GEOMETRY, treeSha256=route_editor._TREE_MESH, **atlas.OFFLINE)
    inputs = []
    count = seam_trunks.layers()[2 if islands else int(landmarks)][3]
    surveys = atlas.surveys()[:count]
    if len(surveys) != count:
        raise ValueError("missing seam survey")
    for name, pin, key, _, _ in surveys:
        folder = OUT.parent / name
        index = json.loads(read(folder / "atlas.json", MIB, pin))
        prefix = "" if name == "adventure" else name.removesuffix("s").upper()+"_"
        terrain_pin = getattr(objects, prefix+"TERRAIN_SHA256")
        rows = [[*row["tileXZ"], row["objectsSha256"]] for row in index["tiles"]]
        if (index["terrainSha256"] != terrain_pin or index["treeSha256"] != proof["treeSha256"]
                or index["geometrySha256"] != _GEOMETRY
                or sha(encode(rows)) != getattr(objects, prefix+"TILES_SHA256")):
            raise ValueError("changed object or terrain binding")
        proof[key] = pin
        grids[name] = objects._terrain(folder, terrain_pin, getattr(objects, prefix+"GRIDS_SHA256"))
        inputs.append((name, folder / "objects", rows))

    features, records = [], []

    def add(layer, ground):
        for f, record in project(layer, ground, landmarks=landmarks, islands=islands):
            features.append(f)
            records.append(record)

    def remaining(covered):
        # Each supplement covers old meshes over the selected new ground
        # only. Meshes on that ground already used every preceding survey.
        if landmarks or islands:
            latest = surveys[-1][0]
            return targets(grids[latest]) if latest not in covered else {}
        return targets([g for name, items in grids.items() if name not in covered for g in items])

    watch = json.loads(read(OUT.parent / "tree-mesh.json", 4*MIB, proof["treeSha256"]))
    add(watch, remaining({"watch"}))
    # The original adventure inventory used its own terrain. The second
    # used the regional and Watch grids. Later packs used all prior grids.
    previous = {"watch"}
    for name, folder, rows in inputs:
        previous.add(name)
        covered = ({"adventure"} if name == "adventure" else
                   {"watch", "regions"} if name == "regions" else previous)
        ground = remaining(covered)
        for x, z, digest in rows:
            raw = read(folder / f"{x}_{z}.json", 16*MIB, digest)
            if ground:
                add(json.loads(raw), ground)
    if not 0 < len(features) == len({f["id"] for f in features}) <= 512:
        raise ValueError("invalid seam trunk inventory")
    proof["records"] = records
    raw = encode(dict(schema=seam_trunks.SCHEMA, provenance=proof, features=features))
    if len(raw) > seam_trunks.LIMIT:
        raise ValueError("oversize seam trunk layer")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="recheck the installed projections")
    survey = parser.add_mutually_exclusive_group()
    survey.add_argument("--landmarks", action="store_true", help="only the additional landmark seams")
    survey.add_argument("--islands", action="store_true", help="only the additional island seams")
    args = parser.parse_args()
    path, pin = ((ISLAND_OUT, seam_trunks.ISLAND_SHA256) if args.islands else
                 (LANDMARK_OUT, seam_trunks.LANDMARK_SHA256) if args.landmarks else
                 (OUT, seam_trunks.SHA256))
    try:
        raw = pack(landmarks=args.landmarks, islands=args.islands)
        publish(path, raw, pin, verify=args.verify)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.exit(2, f"Seam trunks refused. {exc}\n")
    print(path, len(raw), sha(raw))


if __name__ == "__main__":
    main()
