"""Load the optional, pinned main-world survey for offline map work.

attach() is called only by the local layer loader. One reviewed digest
covers terrain, all object files (including tree meshes), the projection
and references used for water review. Runtime reads only fixed local
names, never source archives, user-selected file names or game state.
A missing installation is supported. A changed installation is an error.
"""
from hashlib import sha256
import json

from . import seam_trunks
from .contracts import TraceError, _read_bounded
from .survey_markers import review_markers


INDEX_SHA256 = "868d144d41a524dfb0482267c9ba865daf718d0209a6b135254340d06dc17d29"
REGION_SHA256 = "a048e2f3a556523d7d98c4ebb720b53e6140314fab0cfc8de84e125d3ceef904"
LINK_SHA256 = "be6ad2ecdcd4fa2beba10423f23d90a2b1526fca4fffb0f1fffa85d1f946b56d"
HUB_SHA256 = "6e0f58beaff9565b914721b52a38fc18a44c8f6b648656a55fd3861fc5e30eab"
PASSAGE_SHA256 = "894716c54420d586cff965537f5f447533af87f24934525a6385a1046f234ba9"
LANDMARK_SHA256 = "0f009b2b5a5930033fa002d1867b9aa861ff77a103007fd2277cfad564326225"
ISLAND_SHA256 = "9765f004b399d0c38d0f9c9d447b17e970d6cf6927db31590de0116cb426184d"
EAST_SHA256 = "c6f4d741ecfb662b44c4e88181bac0eeefa7f49941b42ac0537d0d2d78904c5b"
OUTLINE_SHA256 = "91992362da7a72b34373c941d5e290daa43535fceb8a81275ff051b51ba193d3"
LINK_OUTLINE_SHA256 = "08b4333494d8c0befd2ab268ae70bfe936c300ced5efc01afe0629e4847b9843"
HUB_OUTLINE_SHA256 = "d76a83fb71b943e9eb94cae88377d9f744cd8bf2f4de0ae8438fe256bf6c3eb5"
PASSAGE_OUTLINE_SHA256 = "7b0b110585d5c157b7348afb2f4e66321c38b358a7a9b575a130db43e6288fa9"
LANDMARK_OUTLINE_SHA256 = "6a8f2d9192dac0b0adc1e232009bd5874b6dc47db377263a551f31f488c4103d"
ISLAND_OUTLINE_SHA256 = "c10dc3cf4c2c064fe776c3ecc100c073a0962b56cd8e91596c68ef7d26690012"
SCHEMA = "taxi.adventure-atlas/1"
DECK_SCHEMA = "taxi.obsidian-deck/1"
DECK_NAME = "obsidian-deck.json"
DECK_SHA256 = "dfe9b12fbfa068d6ec01f9cb0d2d2841011de98811f7787431a642515a8f7797"
APPROACH_SCHEMA = "taxi.obsidian-approach/1"
APPROACH_NAME = "obsidian-approach.json"
APPROACH_SHA256 = "8b227e3a254b3c93aa4efe642caa7ff9c0994406488ba214926b6232acde5037"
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


def surveys():
    """Fixed private folders in dependency order, including optional maps.

    Keep this list shared with storage accounting. Only these approved
    indices can supply object filenames, and imported plans select none.
    """
    return (
        ("adventure", INDEX_SHA256, "adventureSha256", "survey", "taxi.adventure-terrain/1"),
        ("regions", REGION_SHA256, "regionSha256", "regionalSurvey", "taxi.region-terrain/1"),
        ("links", LINK_SHA256, "linkSha256", "linkSurvey", "taxi.link-terrain/1"),
        ("hubs", HUB_SHA256, "hubSha256", "hubSurvey", "taxi.hub-terrain/1"),
        ("passages", PASSAGE_SHA256, "passageSha256", "passageSurvey", "taxi.passage-terrain/1"),
        ("landmarks", LANDMARK_SHA256, "landmarkSha256", "landmarkSurvey", "taxi.landmark-terrain/1"),
        ("islands", ISLAND_SHA256, "islandSha256", "islandSurvey", "taxi.island-terrain/1"),
        ("east", EAST_SHA256, "eastSha256", "eastSurvey", "taxi.east-terrain/1"),
    )


def outlines():
    """Each exact projection depends on the first N surveyed inventories."""
    return {"zone": (OUTLINE_SHA256, "outlineSha256", 2),
            "link": (LINK_OUTLINE_SHA256, "linkOutlineSha256", 3),
            "hub": (HUB_OUTLINE_SHA256, "hubOutlineSha256", 4),
            "passage": (PASSAGE_OUTLINE_SHA256, "passageOutlineSha256", 5),
            "landmark": (LANDMARK_OUTLINE_SHA256, "landmarkOutlineSha256", 6),
            "island": (ISLAND_OUTLINE_SHA256, "islandOutlineSha256", 7)}


# Use the same inventory in a prepared surface, a fresh worker result and
# the checks that publish examples. A clipped worker retains all digests.
# Keep the existing snapshot prefix stable for older stored receipts.
SURVEY_KEYS = (tuple(row[2] for row in surveys() if row[0] != "east")
               + tuple(row[1] for row in outlines().values())
               + tuple(row[2] for row in seam_trunks.layers())
               + ("obsidianSha256", "eastSha256", "approachSha256"))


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
    # Load *all* requested ground first. A tree over the boundary of
    # two different surveys is still a candidate for the same sweep.
    pending = []
    sources = surveys()
    for i,(name, sha, key, summary, schema) in enumerate(sources):
        root = folder / name
        index = _grids(root, sha, schema, data, geometry_sha, places_sha, region)
        if index is None:
            continue
        # Later packs rely on their neighbors for low branch projections.
        # An otherwise valid new index cannot replace a missing parent.
        for _,_,parent,_,_ in sources[:i]:
            if not data.get(parent) or index.get(parent) != data[parent]:
                label = "regional" if parent == "regionSha256" else parent.removesuffix("Sha256")
                raise TraceError(f"{name} requires its matching {label} survey")
        data[key] = sha
        data[summary] = index["summary"]
        if name in ("hubs", "landmarks"):
            # Never forget an earlier failed tile as new support is added.
            omitted = data["provenance"].setdefault("omittedTilesXZ", [])
            omitted.extend(list(_tile(row)) for row in index["omittedTiles"])
        pending.extend((root,row) for row in index["tiles"])
    overlays = {k: folder / (k+"-outlines.json") for k in outlines()}
    seams = {folder / name: (digest, key, count) for name,digest,key,count in seam_trunks.layers()}
    deck = folder / DECK_NAME
    approach = folder / APPROACH_NAME
    if not pending:
        if any(path.exists() or path.is_symlink() for path in (*overlays.values(), *seams, deck, approach)):
            raise TraceError("zone outlines require the installed surveys")
        return
    if len({_tile(row) for _,row in pending}) != len(pending):
        raise TraceError("overlapping object surveys")
    omitted = set(map(tuple,data["provenance"].get("omittedTilesXZ",())))
    if any(_tile(row) in omitted for _,row in pending):
        raise TraceError("omitted ground requires a new source survey")
    _objects(data, pending, region)
    if deck.exists() or deck.is_symlink():
        layer = _read(deck, 128 << 10, DECK_SHA256, DECK_SCHEMA)
        required = dict(frame=FRAME, build=BUILD, adventureSha256=INDEX_SHA256, coverage="partial", **OFFLINE)
        if (data.get("adventureSha256") != INDEX_SHA256 or
                any(layer["provenance"].get(k) != v for k,v in required.items())):
            raise TraceError("obsidian deck requires the matching adventure survey")
        data["obsidianSha256"] = DECK_SHA256
        # Keep the same identity on distant workers without supplying a
        # deck where the owning ground and solids were not loaded together.
        x,z = layer["guide"][0]
        if any(_near(_extent(g),(x,z,x,z),0) for g in data["terrain"]):
            if not set(layer["proxies"]) <= {f["id"] for f in data["features"]}:
                raise TraceError("obsidian deck structure missing")
            data["obsidian"] = layer
    if approach.exists() or approach.is_symlink():
        layer = _read(approach, 4 << 20, APPROACH_SHA256, APPROACH_SCHEMA)
        parents = dict(islandSha256=ISLAND_SHA256, eastSha256=EAST_SHA256, obsidianSha256=DECK_SHA256)
        required = dict(frame=FRAME, build=BUILD, coverage="partial", **parents, **OFFLINE)
        if (any(data.get(k) != v for k,v in parents.items()) or
                any(layer["provenance"].get(k) != v for k,v in required.items())):
            raise TraceError("obsidian approaches require the matching deck and eastern survey")
        data["approachSha256"] = APPROACH_SHA256
        if region is None or _near(region,(13130,3290,13560,4100),64):
            parts = layer["parts"]
            if region is None:
                ids = {f["id"] for f in data["features"]}
                if any(not set(p["proxies"]) <= ids for p in parts.values()):
                    raise TraceError("obsidian approach structure missing")
            data["deckApproach"] = parts
    for name,path in overlays.items():
        _outlines(path, data, name=name)
    # A previous tree can cast low branches onto more than one newer
    # inventory. Each supplement names only its own verified dependencies.
    for path, (digest, key, count) in seams.items():
        if not path.exists() and not path.is_symlink():
            continue
        layer = _read(path, seam_trunks.LIMIT, digest, seam_trunks.SCHEMA)
        required = dict(frame=FRAME, build=BUILD, geometrySha256=geometry_sha,
                        treeSha256=data.get("treeSha256"), **OFFLINE)
        required.update((parent, data.get(parent)) for _, _, parent, _, _ in sources[:count])
        seam_trunks.attach(data, layer, required, regional=region is not None, digest=digest, key=key)


def _grids(root, sha, schema, data, geometry_sha, places_sha, region):
    """Read only this survey's new grids. Existing Watch grids stay intact."""
    path = root / "atlas.json"
    if not path.exists() and not path.is_symlink():
        return
    index = _read(path, 1 << 20, sha, SCHEMA)
    if (index.get("build") != BUILD or index.get("frame") != FRAME
            or any(index.get(k) is not flag for k, flag in OFFLINE.items())
            or index.get("geometrySha256") != geometry_sha or index.get("placesSha256") != places_sha
            or not data.get("alternatingTriangles") or not data.get("treeMesh")
            or any(index.get(k) != data.get(k) for k in ("treeSha256", "boundsSha256", "waterReviewY"))):
        raise TraceError("zone survey does not match the base map")
    rows = index["tiles"]
    if not 1 <= len(rows) <= 256 or len({_tile(row) for row in rows}) != len(rows):
        raise TraceError("invalid zone survey inventory")
    # The last four region rows add objects above already installed
    # Watch grids. Never count or interpolate that terrain twice.
    count = len(rows)-index.get("baseTiles",0)
    if not 0 < count <= len(rows):
        raise TraceError("incomplete zone terrain inventory")
    if region is not None and all(not _near(region,(x,z,x+256,z+256),64)
                                  for x,z in map(_tile,rows[:count])):
        return index
    layer = _read(root / "terrain/terrain.json", 48 << 20, index["terrainSha256"], schema)
    if len(layer["terrain"]) != count:
        raise TraceError("incomplete zone terrain inventory")
    for row, grid in zip(rows[:count], layer["terrain"], strict=True):
        if (grid["xMin"], grid["zMin"]) != _tile(row):
            raise TraceError("zone grid identity changed")
        if region is None or _near(region, _extent(grid), 64):
            if row.get("waterReviewY") is not None:
                grid["waterReviewY"] = row["waterReviewY"]
            data["terrain"].append(grid)
    return index


def _objects(data, pending, region):
    """Include objects overlapping any retained ground, however it was sourced."""
    support = [_extent(g) for g in data["terrain"]]
    tiles = []
    markers = {}
    bodies = data["treeMesh"]["bodies"]
    for root, row in pending:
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
        # An object origin supplies no solid, footprint or travel height.
        # Only the editor needs these labels. Two neighboring tiles may
        # refer to the very same local pond or sheet of ice.
        if region is None:
            for marker in review_markers(item["provenance"]):
                markers[marker["kind"], tuple(marker["xyz"])] = marker
    if markers:
        data["reviewMarkers"] = [markers[key] for key in sorted(markers)]
    # Only these compact review facts are embedded. Raw unknown placement
    # lists, source receipts, and 3-D body meshes stay out of browser JSON.
    data["provenance"]["bodyTilesXZ"].extend(tiles)
    data["provenance"]["partialTilesXZ"] = tiles


def _outlines(path, data, *, name="zone"):
    """Replace only the pinned building/rock polygon of an existing body.

    The projection includes every triangle, including overhangs. A recess
    outside the resulting silhouette no longer inherits a solid convex
    hull. Keep original Y ranges, object classes and cross-tile extents.
    """
    if not path.exists() and not path.is_symlink():
        return
    digest, key, count = outlines()[name]
    layer = _read(path, 4 << 20, digest, "taxi.zone-outlines/1")
    p = layer["provenance"]
    parents = [row[2] for row in surveys()[:count]]
    if (p.get("source") != "RiftWorld" or p.get("build") != BUILD or p.get("frame") != FRAME
            or any(p.get(k) is not flag for k, flag in OFFLINE.items())
            or any(not data.get(k) or data[k] != p.get(k) for k in parents)
            or p.get("coverage") != "partial" or len(p["records"]) != len(layer["features"])):
        raise TraceError("zone outlines do not match the installed surveys")
    lookup = {f["id"]: f for f in data["features"] if f["kind"] in ("building","rock")}
    loaded = {tuple(tile) for tile in data["provenance"]["partialTilesXZ"]}
    for row, replacement in zip(p["records"], layer["features"], strict=True):
        if _tile(row) not in loaded:
            continue
        original = lookup.pop(row["id"], None)
        raw = json.dumps(original, separators=(",", ":"), allow_nan=False).encode()
        if (not original or sha256(raw).hexdigest() != row["originalSha256"]
                or dict(original, polygon=replacement["polygon"]) != replacement):
            raise TraceError("zone outline does not match its original object")
        original["polygon"] = replacement["polygon"]
    data[key] = digest
