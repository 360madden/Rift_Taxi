"""Assemble a private, offline map survey from the two static exporters.

Run python -B -m scripts.build_adventure_atlas to inspect the deterministic
index. --regions selects the supplementary survey and four Watch object
tiles. --links selects additional ground between existing areas. --hubs
checks the remaining named neighborhoods in the main-world directory.
--passages selects the gaps between previously separated hubs.
--landmarks selects supported outdoor points from the same place directory.
--islands selects Ember Isle approaches and the bridge neighbour.
--install creates a new, pinned index in the ignored layers folder.
--verify checks the installed bytes without writing. Only the complete set
of reviewed geometry, objects and named pins can become a survey.
No game or sibling repository access, no imported routes or player input.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path

from rift_taxi import adventure_layers as atlas, route_editor
from rift_taxi.contracts import _read_bounded, _strict_json
from scripts import adventure_targets, pack_adventure_terrain as source
from scripts import pack_adventure_objects as inventory, pack_region_terrain, region_targets
from scripts import link_targets, pack_link_terrain
from scripts import hub_targets, pack_hub_terrain
from scripts import passage_targets, pack_passage_terrain
from scripts import landmark_targets, pack_landmark_terrain
from scripts import island_targets, pack_island_terrain


LAYERS = Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"
GEOMETRY = "40f3f2e7f96d339dc6ef4ff1551483a8121b3e214e5be3ecdd5c2faf8c75a40e"
# These are explicit horizontal water chunks. Do not expand an isolated
# pond, fountain or decorative water anchor to a whole 256-unit tile.
GREAT_LAKE = {(6400,6912), (6656,6912), (5376,6400), (5376,6656), (5632,6400),
              (5632,6656), (6400,6400), (6656,6400), (6912,5888), (6656,6656),
              (6400,6144), (6656,6144)}


def _digest(raw):
    return sha256(raw).hexdigest()


def _encode(row):
    return json.dumps(row, separators=(",", ":"), allow_nan=False).encode()


def _read(path, limit, sha=None):
    if path.is_symlink() or path.resolve() != path.absolute():
        raise ValueError("redirected survey input")
    raw = _read_bounded(path, limit, path.name)
    if sha and _digest(raw) != sha:
        raise ValueError(f"changed survey source {path.name}")
    return raw


def _check(layer, schema):
    """Require the same upright coordinate system and offline evidence."""
    p = layer["provenance"]
    if (layer["schema"] != schema or p["source"] != "RiftWorld" or p["build"] != atlas.BUILD
            or p["frame"] != atlas.FRAME or p["yUp"] is not True or p["zFlipped"] is not False
            or p["tileSize"] != 256 or p["manifestSha256"] != source.MANIFEST
            or p["placesSha256"] != source.PLACES
            or any(p[k] is not expected for k, expected in atlas.OFFLINE.items())):
        raise ValueError("wrong survey source or qualification")
    return p


def _point(point, length):
    return (len(point) == length and all(type(v) in (int, float)
            and math.isfinite(v) and abs(v) <= 1e6 for v in point))


def _inspect(objects, tile, grid_sha, grid_set=source.GRIDS):
    """Bind every visible outline and physical tree to one grid and owner.

    Keep actual XZ extents, including overhanging limbs and cross-tile
    structures, so a regional worker cannot miss a neighboring body.
    """
    p = _check(objects, "taxi.adventure-objects/1")
    x, z = tile
    if (objects["tileXZ"] != [x, z] or p["tileXZ"] != [x, z]
            or p["terrainSha256"] != grid_sha or p["gridSha256"] != grid_sha
            or p["terrainArraySha256"] != grid_set or p["coverage"] != "partial"
            or p["projection"] != dict(halfWidth=.35, foot=.05, height=2., squareSize=1)
            or p["marginPolicy"] != "Core shapes except list bounds including child margins"):
        raise ValueError("objects do not match grid or walking envelope")
    features, bodies, footprints = objects["features"], objects["bodies"], objects["footprints"]
    if (len(bodies) != p["treeBodyCount"] or len(footprints) != p["trunkCount"]
            or sum(len(b["faces"]) for b in bodies) != p["treeTriangleCount"]
            or Counter(f["kind"] for f in features) != p["featureCounts"]):
        raise ValueError("incomplete object inventory")
    names, meshes = set(), set()
    lo, top, hi, bottom = x, z, x+256, z+256
    for b in bodies:
        points, faces = b["vertices"], b["faces"]
        if (b["id"] in meshes or not 3 <= len(points) <= 8192 or not 1 <= len(faces) <= 16384
                or any(not _point(v, 3) for v in points)
                or any(len(f) != 3 or len(set(f)) != 3 or any(type(i) is not int
                       or not 0 <= i < len(points) for i in f) for f in faces)
                or b["sha256"] != _digest(_encode([points, faces]))):
            raise ValueError("invalid survey tree")
        meshes.add(b["id"])
        for a, _, c in points:
            lo, hi, top, bottom = min(lo, a), max(hi, a), min(top, c), max(bottom, c)
    if meshes != {f["id"] for f in features if f["kind"] == "tree"}:
        raise ValueError("tree body lacks its outline")
    prefix = f"world_{x}_{z}.cdr|"
    for f in features+footprints:
        poly = f["polygon"]
        if (not f["id"].startswith(prefix) or f["id"] in names or not f["name"]
                or f["kind"] not in {"tree","trunk","bound","rock","building","bridge","other"}
                or (f["kind"] == "trunk" and f.get("bodyId") not in meshes)
                or not _point([f["ymin"], f["ymax"]], 2) or f["ymin"] > f["ymax"]
                or not 3 <= len(poly) <= 10000 or any(not _point(v, 2) for v in poly)):
            raise ValueError("invalid or duplicate zone footprint")
        names.add(f["id"])
        for a, c in poly:
            lo, hi, top, bottom = min(lo, a), max(hi, a), min(top, c), max(bottom, c)
    lake = any(w["name"] == "N_W_great_lake_water_chunk_01" and w["xyz"][1] == 880
               for w in p["waterReferences"])
    if lake != (tile in GREAT_LAKE):
        raise ValueError("unexpected Great Lake reference")
    return dict(tileXZ=[x,z], extent=[lo,top,hi,bottom], gridSha256=grid_sha,
                waterReviewY=880. if lake else None)


def assemble(layers=LAYERS, *, regions=False, links=False, hubs=False, passages=False,
             landmarks=False, islands=False):
    """Produce only a compact digest inventory. Never duplicate the meshes."""
    if sum((links, regions, hubs, passages, landmarks, islands)) > 1:
        raise ValueError("select one survey")
    if islands:
        name, selection, terrain_source = "islands", island_targets, pack_island_terrain
        schema, object_pin = terrain_source.SCHEMA, inventory.ISLAND_TILES_SHA256
    elif landmarks:
        name, selection, terrain_source = "landmarks", landmark_targets, pack_landmark_terrain
        schema, object_pin = terrain_source.SCHEMA, inventory.LANDMARK_TILES_SHA256
    elif passages:
        name, selection, terrain_source = "passages", passage_targets, pack_passage_terrain
        schema, object_pin = terrain_source.SCHEMA, inventory.PASSAGE_TILES_SHA256
    elif hubs:
        name, selection, terrain_source = "hubs", hub_targets, pack_hub_terrain
        schema, object_pin = terrain_source.SCHEMA, inventory.HUB_TILES_SHA256
    elif links:
        name, selection, terrain_source = "links", link_targets, pack_link_terrain
        schema, object_pin = terrain_source.SCHEMA, inventory.LINK_TILES_SHA256
    elif regions:
        name, selection, terrain_source = "regions", region_targets, pack_region_terrain
        schema, object_pin = terrain_source.SCHEMA, inventory.REGION_TILES_SHA256
    else:
        name, selection, terrain_source = "adventure", adventure_targets, source
        schema, object_pin = "taxi.adventure-terrain/1", inventory.TILES_SHA256
    folder = layers / name
    places = _strict_json(_read(layers / "places.json", 2 << 20, source.PLACES), "places")
    targets = selection.hubs(places)
    for name, pin in (("geometry-extended.json",GEOMETRY), ("tree-mesh.json",route_editor._TREE_MESH),
                      ("east-bounds.json",route_editor._EAST_BOUNDS)):
        _read(layers / name, 16 << 20, pin)
    terrain = _read(folder / "terrain/terrain.json", 48 << 20)
    doc = _strict_json(terrain, "zone terrain")
    p = _check(doc, schema)
    if (p["gridsSha256"] != terrain_source.GRIDS or _digest(_encode(doc["terrain"])) != terrain_source.GRIDS
            or p["payloadsSha256"] != terrain_source.PAYLOADS
            or p["zones"] != {zone: rows[0]["zoneId"] for zone,rows in targets.items()}):
        raise ValueError("changed terrain sources or survey targets")
    entries, counts = [], Counter()
    neighbors = [source.GRIDS, pack_region_terrain.GRIDS, inventory.CITY_GRIDS_SHA256]
    if hubs or passages or landmarks or islands:
        neighbors.append(pack_link_terrain.GRIDS)
    if passages or landmarks or islands:
        neighbors.append(pack_hub_terrain.GRIDS)
    if landmarks or islands:
        neighbors.append(pack_passage_terrain.GRIDS)
    if islands:
        neighbors.append(pack_landmark_terrain.GRIDS)
    if hubs or landmarks:
        missing = [dict(tileXZ=list(tile), reason=reason)
                   for tile,reason in sorted(selection.OMITTED.items())]
        if p.get("omittedTiles") != missing:
            raise ValueError("changed terrain omissions")

    def collect(tile, digest, grid_set, triangles, masked):
        x, z = tile
        raw = _read(folder / f"objects/{x}_{z}.json", 32 << 20)
        objects = _strict_json(raw, "zone objects")
        entry = _inspect(objects, tile, digest, grid_set)
        entries.append(dict(entry, objectsSha256=_digest(raw)))
        refs = objects["provenance"]
        if (links or hubs or passages or landmarks or islands) and refs.get("neighborTerrainArraySha256") != neighbors:
            raise ValueError("changed neighboring grids for tree outlines")
        counts.update(dict(tiles=1, triangles=triangles, masked=masked,
                           treePlacements=len({b["id"].split("@", 1)[0] for b in objects["bodies"]}),
                           features=len(objects["features"]), trees=len(objects["bodies"]),
                           treeTriangles=refs["treeTriangleCount"], trunkParts=refs["trunkCount"],
                           unsupportedBodies=sum(refs["unsupportedShapeCounts"].values()),
                           unknowns=len(refs["unknowns"])))

    for tile, g, receipt in zip(selection.tiles(places), doc["terrain"], p["tiles"], strict=True):
        digest = _digest(_encode(g))
        if ((g["xMin"],g["zMin"]) != tile or (receipt["xMin"],receipt["zMin"]) != tile
                or receipt["gridSha256"] != digest):
            raise ValueError("mismatched terrain receipt")
        collect(tile, digest, terrain_source.GRIDS, receipt["triangles"], len(g.get("invalidCells", [])))
    binding = {}
    if links or hubs or passages or landmarks or islands:
        _read(layers / "adventure/atlas.json", 1 << 20, atlas.INDEX_SHA256)
        _read(layers / "regions/atlas.json", 1 << 20, atlas.REGION_SHA256)
        binding = dict(adventureSha256=atlas.INDEX_SHA256, regionSha256=atlas.REGION_SHA256)
    if hubs or passages or landmarks or islands:
        _read(layers / "links/atlas.json", 1 << 20, atlas.LINK_SHA256)
        binding.update(linkSha256=atlas.LINK_SHA256)
    if hubs:
        binding.update(omittedTiles=missing)
    if passages or landmarks or islands:
        _read(layers / "hubs/atlas.json", 1 << 20, atlas.HUB_SHA256)
        binding.update(hubSha256=atlas.HUB_SHA256)
    if landmarks or islands:
        _read(layers / "passages/atlas.json", 1 << 20, atlas.PASSAGE_SHA256)
        binding.update(passageSha256=atlas.PASSAGE_SHA256)
    if landmarks:
        binding.update(omittedTiles=missing)
        counts["landmarks"] = sum(map(len, selection.landmarks(places).values()))
    if islands:
        _read(layers / "landmarks/atlas.json", 1 << 20, atlas.LANDMARK_SHA256)
        binding.update(landmarkSha256=atlas.LANDMARK_SHA256)
    if regions:
        _read(layers / "adventure/atlas.json", 1 << 20, atlas.INDEX_SHA256)
        binding = dict(baseTiles=len(inventory.CITY_TILES), adventureSha256=atlas.INDEX_SHA256)
        # City tiles fill old terrain-only gaps. Hash each original *parent*
        # once, without recutting it or double counting any source triangle.
        city = json.loads(_read(layers / "geometry-extended.json", 16 << 20, GEOMETRY))["terrain"]
        if _digest(_encode(city)) != inventory.CITY_GRIDS_SHA256:
            raise ValueError("changed Watch terrain")
        owners = inventory._owners(city)
        for tile in inventory.CITY_TILES:
            collect(tile, _digest(_encode(owners[tile][0])), inventory.CITY_GRIDS_SHA256, 0, 0)
    if _digest(_encode([[*row["tileXZ"],row["objectsSha256"]] for row in entries])) != object_pin:
        raise ValueError("changed object sources")
    return _encode(dict(schema=atlas.SCHEMA, build=atlas.BUILD, frame=atlas.FRAME,
                        geometrySha256=GEOMETRY, placesSha256=source.PLACES,
                        treeSha256=route_editor._TREE_MESH, boundsSha256=route_editor._EAST_BOUNDS,
                        waterReviewY=route_editor._WATER_REVIEW_Y, terrainSha256=_digest(terrain),
                        manifestSha256=source.MANIFEST, tiles=entries,
                        summary=dict(zones=p["zones"], hubs=sum(map(len, targets.values())), **counts),
                        **binding, **atlas.OFFLINE))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    survey = parser.add_mutually_exclusive_group()
    survey.add_argument("--regions", action="store_true")
    survey.add_argument("--links", action="store_true")
    survey.add_argument("--hubs", action="store_true")
    survey.add_argument("--passages", action="store_true")
    survey.add_argument("--landmarks", action="store_true")
    survey.add_argument("--islands", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        raw = assemble(regions=args.regions, links=args.links, hubs=args.hubs, passages=args.passages,
                       landmarks=args.landmarks, islands=args.islands)
        print(_digest(raw), json.loads(raw)["summary"])
        if not (args.install or args.verify):
            return
        if args.islands:
            folder, expected = "islands", atlas.ISLAND_SHA256
        elif args.landmarks:
            folder, expected = "landmarks", atlas.LANDMARK_SHA256
        elif args.passages:
            folder, expected = "passages", atlas.PASSAGE_SHA256
        elif args.hubs:
            folder, expected = "hubs", atlas.HUB_SHA256
        elif args.links:
            folder, expected = "links", atlas.LINK_SHA256
        elif args.regions:
            folder, expected = "regions", atlas.REGION_SHA256
        else:
            folder, expected = "adventure", atlas.INDEX_SHA256
        if _digest(raw) != expected:
            raise ValueError("unreviewed survey digest")
        path = LAYERS / folder / "atlas.json"
        if args.verify:
            _read(path, 1 << 20, expected)
        else:
            with path.open("xb") as target:
                target.write(raw)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"Zone atlas refused: {exc}\n")


if __name__ == "__main__":
    main()
