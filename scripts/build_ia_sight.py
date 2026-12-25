"""Compile the owner's retained local surveys into an IA visibility layer.

From the Taxi checkout use python -B -m scripts.build_ia_sight --watch
PATH_TO_RETAINED_ARTIFACTS --output NEW_FOLDER. Add --install to publish
an exact match under ~/.rift-taxi/sight-v1. No network, game process,
CDR decoding, installation scan, sibling code or edits to source files.

Inputs are the pinned atlas, source-v2 world triangles, complete terrain
cells, nearby zone anchors and the separate Watch inspection. Do not
distribute the resulting private files. Only numerical visibility data
is retained. Holes stay holes. Analytical envelopes indicate uncertainty.
This projection confers no navigation, collision or input authority.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from rift_taxi import adventure_layers as atlas
from rift_taxi.ia import sight_map as fmt
from rift_taxi.ia.link import fingerprint
from rift_taxi.ia.sight import Cell
from scripts import pack_adventure_objects as pack
from scripts.ia_field.watch import load_watch


# The atlas digest binds terrain. Posed objects have independent receipts.
# A newly added region must be reviewed before it can enter this layer.
INVENTORIES = {
    "adventure": pack.INDEX_SHA256,
    "regions": pack.REGION_INDEX_SHA256,
    "links": pack.LINK_INDEX_SHA256,
    "hubs": pack.HUB_INDEX_SHA256,
    "passages": pack.PASSAGE_INDEX_SHA256,
    "landmarks": pack.LANDMARK_INDEX_SHA256,
    "islands": pack.ISLAND_INDEX_SHA256,
}


class Tile:
    """Keep packed vertices in memory and build one bin index at a time."""

    def __init__(self):
        self.grid = bytearray(fmt.BINS)
        self.bank = bytearray()

    def ground(self, x: int, z: int, c: Cell):
        fmt.CELL.pack_into(self.grid, fmt._index(x, z)*fmt.CELL.size, c.split+2, c.a, c.b, c.c, c.d)

    def encode(self, x: int, z: int) -> bytes:
        """Index the actual stored coordinates, rounding outward at seams."""
        bins = [bytearray() for _ in range(fmt.COUNT)]
        for i, row in enumerate(fmt.FACE.iter_unpack(self.bank)):
            axes = row[1:] if row[0] else row[1:7]
            xs, zs = axes[::3], axes[2::3]
            left, right = max(x, 2*math.floor(min(xs)/2)), min(x+254, 2*math.floor(max(xs)/2))
            low, high = max(z, 2*math.floor(min(zs)/2)), min(z+254, 2*math.floor(max(zs)/2))
            relative = fmt.OFFSET.pack(i*fmt.FACE.size)
            for v in range(low, high+1, 2):
                for u in range(left, right+1, 2):
                    bins[fmt._index(u, v)].extend(relative)
        refs = bytearray()
        directory = bytearray()
        base = fmt.REFS+sum(map(len, bins))
        for group in bins:
            directory.extend(fmt.OFFSET.pack(fmt.REFS+len(refs)))
            for offset, in fmt.OFFSET.iter_unpack(group):
                refs.extend(fmt.OFFSET.pack(base+offset))
        directory.extend(fmt.OFFSET.pack(base))
        return bytes(self.grid+directory+refs+self.bank)


def deposit(tiles: dict, label: str, points: tuple):
    """Put a body in every covered tile it reaches, regardless of origin."""
    xs, _, zs = zip(*points)
    padding = (0., 0., 0.) if label == "bound" else ()
    raw = fmt.FACE.pack(fmt.LABELS.index(label), *(v for p in points for v in p), *padding)
    # A float32 step is below .002 at these coordinates. Include the
    # neighboring tile at bounds which might round across a seam.
    for x in range(math.floor((min(xs)-.002)/256), math.floor((max(xs)+.002)/256)+1):
        for z in range(math.floor((min(zs)-.002)/256), math.floor((max(zs)+.002)/256)+1):
            if tile := tiles.get((x*256, z*256)):
                tile.bank.extend(raw)


def _ground(tile: Tile, origin: tuple, parent: tuple, exact=None):
    """Keep the parent stride and every mask, including unsplit Watch grids."""
    grid, holes = parent
    cols, heights = grid["cols"], grid["heights"]
    for z in range(origin[1], origin[1]+256, 2):
        for x in range(origin[0], origin[0]+256, 2):
            i, j = (x-grid["xMin"])//2, (z-grid["zMin"])//2
            pos = j*cols+i
            values = [heights[pos+k] for k in (0, 1, cols, cols+1)]
            if j*(cols-1)+i in holes or None in values:
                continue
            split = 0
            if exact is not None:
                halves = exact.cells.get((x, z))
                if not halves or len(halves) != 2:
                    continue
                split = -1 if (0, 0) in halves else 1
                if any(abs(exact.heights[x+dx, z+dz]-y) > .001
                       for (dx, dz), y in zip(((0, 0), (2, 0), (0, 2), (2, 2)), values)):
                    raise ValueError("Watch surface changed")
            tile.ground(x, z, Cell(*values, split))


def _objects(tiles, source):
    """Use complete original faces even for buildings. Do not fill a convex hull."""
    for row in source["placements"]:
        category = pack._kind(row["name"])
        label = category if category in fmt.LABELS[2:] else "mesh"
        for body in row.get("bodies", ()):
            if body["kind"] in pack.MESHES:
                vertices = body["vertices"]
                for i, j, k in body["faces"]:
                    deposit(tiles, label, (vertices[i], vertices[j], vertices[k]))
            elif body["kind"] in {"cylinder", "sphere-candidate", "list-bound", "proxy-bound"}:
                deposit(tiles, "bound", body["bounds"])
            elif body["kind"] != "unsupported":
                raise ValueError("unknown source kind")


def _zones(origin, places, allowed):
    """Restrict each tile to public zone tags near reviewed anchors.

    Some tiles straddle zone lines. These anchors are a secondary guard,
    never an inferred instance ID or a replacement for observed height.
    """
    x, z = origin
    tags = {fingerprint(p["zoneId"]) for p in places
            if p["zoneId"] == allowed.get(p["zone"])
            and max(x-p["x"], p["x"]-x-256, z-p["z"], p["z"]-z-256) < 256}
    if not tags:
        raise ValueError("unanchored sight tile")
    return sorted(tags)


def gather(watch_root: Path):
    """Admit the original checked inventories. No coordinate transformation."""
    root = pack.ROOT.parent
    places = json.loads(pack.read(root/"places.json", pack.MIB, pack.PLACES))
    watch, facts = load_watch(watch_root)
    original = (7168, 2816)  # the single restored Watch body inventory
    tiles = {original: Tile()}
    zones = {original: _zones(original, places, {p["zone"]: p["zoneId"] for p in places})}
    parents = pack._owners(pack._watch_grids())
    _ground(tiles[original], original, parents[original], watch.terrain)
    sources = dict(places=pack.PLACES, watch=facts["bodyIndexSha256"],
                   watchTerrain=facts["terrainSha256"], watchBinding=facts["bindingSha256"],
                   city=pack.CITY_GRIDS_SHA256)
    inventories = []
    for name, digest, _, _, schema in atlas.surveys():
        if name == "east":  # no original posed source-v2 triangles here
            continue
        folder = root/name
        index = atlas._read(folder/"atlas.json", 4*pack.MIB, digest, atlas.SCHEMA)
        terrain = atlas._read(folder/"terrain/terrain.json", 16*pack.MIB, index["terrainSha256"], schema)
        if any(record["frame"] != atlas.FRAME or record["build"] != fmt.BUILD
               or any(record[k] is not v for k, v in pack.OFFLINE.items())
               for record in (index, terrain["provenance"])):
            raise ValueError("wrong source frame or build")
        source = folder/"objects/source-v2"
        pin = INVENTORIES[name]
        archive = json.loads(pack.read(source/"index.json", pack.MIB, pin))
        sources[name] = [digest, index["terrainSha256"], pin]
        grids = pack._owners(terrain["terrain"])
        for row in index["tiles"]:
            key = atlas._tile(row)
            if key in tiles:
                raise ValueError("duplicate source origin")
            grid = grids[key] if key in grids else parents[key]
            if pack.sha(pack.encode(grid[0])) != row["gridSha256"]:
                raise ValueError("mismatched sight terrain")
            tiles[key] = Tile()
            _ground(tiles[key], key, grid)
            zones[key] = _zones(key, places, index["summary"]["zones"])
            base = f"{key[0]}_{key[1]}"
            inventories.append((source/(base+".json.gz"), archive["files"][base], key))

    # All tile owners must exist before assigning faces at an edge.
    for face in sorted({f for group in watch.bins.values() for f in group},
                       key=lambda f: (f.label, f.points)):
        label = pack._kind(face.label.split(" ", 1)[1])
        if face.box_bound:
            label = "bound"
        elif label not in fmt.LABELS[2:]:
            label = "mesh"
        deposit(tiles, label, face.points)
    for path, record, key in inventories:
        source = pack.inventory(path, record)
        if (source["schema"] != "taxi.adventure-source/1" or source["tileXZ"] != list(key)
                or source["build"] != fmt.BUILD or source["frame"] != atlas.FRAME
                or source["manifestSha256"] != pack.MANIFEST or source["databaseSha256"] != pack.DATABASE
                or any(source.get(k, True) is not v for k, v in pack.OFFLINE.items())):
            raise ValueError("invalid sight source")
        _objects(tiles, source)
    return tiles, zones, sources


def save(root: Path, tiles, zones, sources) -> str:
    """Write new immutable tiles first, then the content-pinned inventory."""
    rows = []
    for x, z in sorted(tiles):
        raw = tiles[x, z].encode(x, z)
        if len(raw) > 32*pack.MIB:
            raise ValueError("oversized sight tile")
        with (root/f"{x}_{z}.bin").open("xb") as stream:
            stream.write(raw)
        rows.append(dict(tile=[x, z], zones=zones[x, z], bytes=len(raw), sha256=pack.sha(raw)))
    data = dict(schema=fmt.SCHEMA, frame=atlas.FRAME, build=fmt.BUILD,
                coverage="partial", navigationQualified=False, worldCollisionVerified=False,
                tiles=rows, sources=sources)
    raw = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    with (root/"index.json").open("xb") as stream:
        stream.write(raw)
    return pack.sha(raw)


def _destination(root: Path) -> Path:
    """Require a new, independent destination outside the build folder."""
    target = fmt.location()
    if (target.exists() or target.is_symlink() or target.resolve() != target.absolute()
            or root.resolve().is_relative_to(target) or target.is_relative_to(root.resolve())):
        raise ValueError("existing, redirected or overlapping sight installation")
    return target


def install(root: Path):
    """Publish just the checked data as a unit. Leave older installs alone.

    A directory copy could include unrelated files, or a partial pack if
    interrupted. Stage on the same volume and recheck the bytes on disk.
    """
    target = _destination(root)
    catalog = fmt.catalog(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as parent:
        staging = Path(parent)/"sight"
        staging.mkdir()
        for record in catalog["tiles"]:
            x, z = record["tile"]
            (staging/f"{x}_{z}.bin").write_bytes(fmt._tile(root, record))
            fmt._tile(staging, record)
        (staging/"index.json").write_bytes(fmt._pinned(root/"index.json", fmt.PIN, 1_000_000))
        fmt.catalog(staging)
        staging.rename(_destination(root))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    root = args.output.absolute()
    if args.install:
        _destination(root)
    root.mkdir(parents=True, exist_ok=False)
    tiles, zones, sources = gather(args.watch)
    pin = save(root, tiles, zones, sources)
    print(f"{len(tiles)} tiles, {sum(len(t.bank)//fmt.FACE.size for t in tiles.values())} pieces, SHA-256 {pin}")
    if args.install:
        if pin != fmt.PIN:
            raise ValueError("sight layer does not match this release")
        install(root)
        print("Installed private IA sight data.")


if __name__ == "__main__":
    main()
