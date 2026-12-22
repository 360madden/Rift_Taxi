"""Load the optional, pinned main-world survey for offline map work.

attach() is called only by the local layer loader. One reviewed digest
covers terrain, all object files (including tree meshes), the projection
and references used for water review. Runtime reads only fixed local
names, never source archives, user-selected file names or game state.
A missing installation is supported. A changed installation is an error.
"""
from hashlib import sha256
import json

from .contracts import TraceError, _read_bounded


INDEX_SHA256 = "868d144d41a524dfb0482267c9ba865daf718d0209a6b135254340d06dc17d29"
SCHEMA = "taxi.adventure-atlas/1"
BUILD = "STABLE-1-1182-a-1256710"
FRAME = "rift-source-xyz"
OFFLINE = dict(offlineOnly=True, navigationQualified=False,
               worldCollisionVerified=False, executionEligible=False, STOP=True)


def _read(path, limit, expected, schema):
    """Check the byte snapshot against its parent digest before parsing."""
    if not expected or path.is_symlink() or path.resolve() != path.absolute():
        raise TraceError("invalid zone survey path or digest")
    raw = _read_bounded(path, limit, "zone survey")
    if sha256(raw).hexdigest() != expected:
        raise TraceError(f"zone survey digest changed for {path.name}")
    layer = json.loads(raw)
    if not isinstance(layer, dict) or layer.get("schema") != schema:
        raise TraceError(f"unexpected zone survey format for {path.name}")
    return layer


def _extent(grid):
    return (grid["xMin"], grid["zMin"], grid["xMin"]+(grid["cols"]-1)*grid["step"],
            grid["zMin"]+(grid["rows"]-1)*grid["step"])


def _near(a, b, distance):
    """Closed XZ rectangles. Touching a tile edge must retain both sides."""
    return (a[0] <= b[2]+distance and a[2] >= b[0]-distance
            and a[1] <= b[3]+distance and a[3] >= b[1]-distance)


def _tile(row):
    x, z = row["tileXZ"]
    if any(type(n) is not int or n % 256 or not 0 <= n < 16384 for n in (x, z)):
        raise TraceError("invalid zone tile origin")
    return x, z


def attach(folder, data, *, geometry_sha, places_sha, region=None):
    """Extend a fresh map snapshot, optionally limiting a rehearsal to its area.

    The editor requests every tile. A one-shot worker may omit *terrain*
    outside the route plus a 64-unit recovery margin. Motion outside loaded
    support then fails closed. Load every object reaching any retained grid
    (including the original Watch) even if its source tile lies elsewhere.
    The extra unit covers the swept actor and indexing margin.
    """
    if folder is None:
        return
    root = folder / "adventure"
    path = root / "atlas.json"
    if not path.exists() and not path.is_symlink():
        return
    index = _read(path, 1 << 20, INDEX_SHA256, SCHEMA)
    if (index.get("build") != BUILD or index.get("frame") != FRAME
            or any(index.get(k) is not flag for k, flag in OFFLINE.items())
            or index.get("geometrySha256") != geometry_sha or index.get("placesSha256") != places_sha
            or not data.get("alternatingTriangles") or not data.get("treeMesh")
            or any(index.get(k) != data.get(k) for k in ("treeSha256", "boundsSha256", "waterReviewY"))):
        raise TraceError("zone survey does not match the base map")
    rows = index["tiles"]
    if not 1 <= len(rows) <= 256 or len({_tile(row) for row in rows}) != len(rows):
        raise TraceError("invalid zone survey inventory")
    layer = _read(root / "terrain/terrain.json", 48 << 20, index["terrainSha256"],
                  "taxi.adventure-terrain/1")
    if len(layer["terrain"]) != len(rows):
        raise TraceError("incomplete zone terrain inventory")
    for row, grid in zip(rows, layer["terrain"], strict=True):
        if (grid["xMin"], grid["zMin"]) != _tile(row):
            raise TraceError("zone grid identity changed")
        if region is None or _near(region, _extent(grid), 64):
            if row.get("waterReviewY") is not None:
                grid["waterReviewY"] = row["waterReviewY"]
            data["terrain"].append(grid)

    support = [_extent(g) for g in data["terrain"]]
    tiles = []
    bodies = data["treeMesh"]["bodies"]
    for row in rows:
        if region is not None and not any(_near(row["extent"], rect, 1) for rect in support):
            continue
        x, z = _tile(row)
        item = _read(root / f"objects/{x}_{z}.json", 32 << 20, row["objectsSha256"],
                     "taxi.adventure-objects/1")
        if item["tileXZ"] != [x, z] or item["provenance"]["terrainSha256"] != row["gridSha256"]:
            raise TraceError("mismatched objects and zone terrain")
        # Other bridges have no identified walking deck. In particular
        # they must not inherit the Watch crossing's bank exceptions.
        for feature in item["features"]:
            if feature["kind"] == "bridge":
                feature["outlineOnly"] = True
        data["features"].extend(item["features"])
        data["features"].extend(item["footprints"])
        bodies.extend(item["bodies"])
        tiles.append([x, z])
    data["adventureSha256"] = INDEX_SHA256
    # Only these compact review facts are embedded. Raw unknown placement
    # lists, source receipts, and 3-D body meshes stay out of browser JSON.
    data["survey"] = index["summary"]
    data["provenance"]["bodyTilesXZ"].extend(tiles)
    data["provenance"]["partialTilesXZ"] = tiles
