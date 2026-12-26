"""Assemble the optional eastern Ember coast from four retained pilot snapshots.

Run python -B -m scripts.pack_east to inspect, --install once for an absent
private pack, or --verify to compare installed bytes. These are already
decoded static inventories. No asset decoders, live client or trail edits.
Keep the original masks and partial object coverage. Only complete cells
contribute ground, including submerged terrain subject to the water check.
"""
import argparse
from collections import Counter
import gzip
import io
import json
from pathlib import Path
import tempfile

from rift_taxi import adventure_layers as atlas, route_editor
from rift_taxi.contracts import _strict_json
from scripts import build_adventure_atlas as builder, pack_adventure_objects as objects
from scripts.pack_adventure_objects import encode, read, sha


SOURCES = {
    "detect-east.json.gz": "f2d9a772eb1de67aa80892874f712cda98298d5ac4c342f01724ec9ae13e1cb6",
    "detect-east2.json.gz": "ca5cda6613cb32c473bc8a17e9e3cbc13096837faa767ba342c028ab87446274",
    "detect-east3.json.gz": "277155c5190cd282efbab12b62e521fc48ef7323cd82e9ccc4a0b4c73e2f19a0",
    "detect-east4.json.gz": "08e44d7f0f3580bacc477713a7d4fd0468f5306f62e82e7c7d585fe4fd1d7368",
}
TILES = ((13312,3584),) + tuple((x,z) for x in (13568,13824,14080)
                                for z in (3072,3328,3584,3840,4096))
SCHEMA = "taxi.east-terrain/1"


def _grid(tile, g):
    """Check all support corners while counting only fully represented triangles."""
    holes = g["invalidCells"]
    if ((g["xMin"],g["zMin"]) != tile or g["step"] != 2 or (g["cols"],g["rows"]) != (129,129)
            or len(g["heights"]) != 129**2 or holes != sorted(set(holes))
            or any(type(i) is not int or not 0 <= i < 128**2 for i in holes)):
        raise ValueError("invalid coast grid or mask")
    masked = set(holes)
    for i in range(128**2):
        if i in masked:
            continue
        k = i+i//128
        if not builder._point([g["heights"][k+j] for j in (0,1,129,130)], 4):
            raise ValueError("incomplete coast support")
    return dict(xMin=tile[0], zMin=tile[1], gridSha256=sha(encode(g)),
                triangles=2*(128**2-len(holes)), masked=len(holes))


def _sources():
    """Pin compressed bytes first, then bound expansion and select exact origins."""
    selected = {}
    for name, digest in SOURCES.items():
        raw = read(builder.LAYERS / "qa" / name, 8 << 20, digest)
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            payload = stream.read((16 << 20)+1)
        if len(payload) > 16 << 20:
            raise ValueError("oversize coastal inventory")
        for origin, g, obj in _strict_json(payload, "coastal inventory"):
            tile = tuple(origin)
            if tile in TILES:
                if tile in selected:
                    raise ValueError("duplicate coastal inventory")
                selected[tile] = g, obj
    if set(selected) != set(TILES):
        raise ValueError("missing coastal inventory")
    return [selected[t] for t in TILES]


def assemble():
    """Reproject every placement with the shared terrain bands and mesh checks."""
    layers = builder.LAYERS
    for name, pin in (("places.json", objects.PLACES), ("tree-mesh.json", route_editor._TREE_MESH),
                      ("east-bounds.json", route_editor._EAST_BOUNDS)):
        read(layers / name, 16 << 20, pin)
    grids, sources = map(list, zip(*_sources()))
    receipts = [_grid(tile,g) for tile,g in zip(TILES,grids,strict=True)]
    grid_sha = sha(encode(grids))
    # Earlier crowns and new bodies may extend past their tile boundaries.
    # Use every original neighbor for clipping and reject overlapping origins.
    parents, neighbors = {}, [objects.CITY_GRIDS_SHA256]
    earlier = objects._watch_grids()
    for name, digest, key, _, schema in atlas.surveys():
        if name == "east":
            break
        folder = layers / name
        index = atlas._read(folder / "atlas.json", 1 << 20, digest, atlas.SCHEMA)
        if any(tuple(r["tileXZ"]) in TILES for r in index.get("omittedTiles", [])):
            raise ValueError("cannot fill omitted terrain")
        layer = atlas._read(folder / "terrain/terrain.json", 48 << 20, index["terrainSha256"], schema)
        parents[key] = digest
        earlier.extend(layer["terrain"])
        neighbors.append(sha(encode(layer["terrain"])))
    band = objects._bands(grids+earlier)
    zones = {"Ember Isle": "z76C88A5A51A38D90"}
    provenance = dict(source="RiftWorld", build=atlas.BUILD, frame=atlas.FRAME, yUp=True,
                      zFlipped=False, tileSize=256, placesSha256=objects.PLACES,
                      manifestSha256=objects.MANIFEST, gridsSha256=grid_sha, zones=zones,
                      snapshots=SOURCES, tiles=receipts, **atlas.OFFLINE)
    terrain = dict(schema=SCHEMA, provenance=provenance, terrain=grids)
    builder._check(terrain, SCHEMA)
    files = {"terrain/terrain.json": encode(terrain)}
    rows, counts = [], Counter()
    for tile, source, receipt in zip(TILES, sources, receipts, strict=True):
        digest = receipt["gridSha256"]
        item = objects.project(source, tile, band, source_sha=sha(encode(source)),
                               terrain_sha=digest, source_index_sha=sha(encode(SOURCES)),
                               terrain_array_sha=grid_sha)
        refs = item["provenance"]
        refs["neighborTerrainArraySha256"] = neighbors
        entry = builder._inspect(item, tile, digest, grid_sha)
        raw = encode(item)
        if len(raw) > 16 << 20:
            raise ValueError("oversize coastal objects")
        files[f"objects/{tile[0]}_{tile[1]}.json"] = raw
        rows.append(dict(entry, objectsSha256=sha(raw)))
        counts.update(dict(tiles=1, triangles=receipt["triangles"], masked=receipt["masked"],
                           treePlacements=len({b["id"].split("@",1)[0] for b in item["bodies"]}),
                           features=len(item["features"]), trees=len(item["bodies"]),
                           treeTriangles=refs["treeTriangleCount"], trunkParts=refs["trunkCount"],
                           unsupportedBodies=sum(refs["unsupportedShapeCounts"].values()),
                           unknowns=len(refs["unknowns"])))
    files["atlas.json"] = encode(dict(schema=atlas.SCHEMA, build=atlas.BUILD, frame=atlas.FRAME,
        geometrySha256=builder.GEOMETRY, placesSha256=objects.PLACES,
        treeSha256=route_editor._TREE_MESH, boundsSha256=route_editor._EAST_BOUNDS,
        waterReviewY=route_editor._WATER_REVIEW_Y, terrainSha256=sha(files["terrain/terrain.json"]),
        manifestSha256=objects.MANIFEST, tiles=rows, summary=dict(zones=zones, hubs=0, **counts),
        **parents, **atlas.OFFLINE))
    return files


def publish(files, *, install):
    """Verify the entire snapshot before making it visible to any worker."""
    target = builder.LAYERS / "east"
    if sha(files["atlas.json"]) != atlas.EAST_SHA256 or target.resolve() != target.absolute():
        raise ValueError("changed or redirected coast index")
    # Bind the complete file set before creating even the staging area.
    # A stale grid paired with a new index would otherwise fail at load.
    index = _strict_json(files["atlas.json"], "coast index")
    expected = {"atlas.json": atlas.EAST_SHA256, "terrain/terrain.json": index["terrainSha256"]}
    for (x,z), row in zip(TILES, index["tiles"], strict=True):
        if row["tileXZ"] != [x,z]:
            raise ValueError("unexpected coastal origin")
        expected[f"objects/{x}_{z}.json"] = row["objectsSha256"]
    if expected != {name: sha(payload) for name, payload in files.items()}:
        raise ValueError("inconsistent coast files")
    if install:
        if target.is_symlink() or target.exists():
            raise ValueError("coast pack already installed")
        with tempfile.TemporaryDirectory(dir=builder.LAYERS) as scratch:
            stage = Path(scratch) / "east"
            for name, payload in files.items():
                path = stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(payload)
                read(path, 16 << 20, expected[name])
            stage.rename(target)
    for name, digest in expected.items():
        read(target / name, 16 << 20, digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    files = assemble()
    if args.install or args.verify:
        publish(files, install=args.install)
    print(sha(files["atlas.json"]), json.loads(files["atlas.json"])["summary"])


if __name__ == "__main__":
    main()
