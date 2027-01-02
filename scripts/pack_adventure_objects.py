"""Build or verify private object tiles for the offline adventure editor.

Run python -B -m scripts.pack_adventure_objects from the Taxi checkout.
Add --verify to replay the same inputs without writing. Requires the retained
build-1182 source inventory under artifacts/route-planner/adventure/objects/source-v2
and the matching terrain/terrain.json. Writes only new X_Z.json tile files.
Use --regions for the separate regions/ inventory and terrain plus four
gaps on the original geometry-extended.json grids around Sanctum.
Use --links for the connecting tiles with all previous terrain installed.
Use --hubs for the remaining quest hubs, including link terrain at seams.
Use --passages for the final connectors between these surveys.
Use --landmarks for the additional named landmarks and their neighbours.
Use --islands for the Ember Isle approaches and bridge neighbours.

RiftWorld produced the typed placement associations, posed inspection meshes
and analytic bounds. This build-time adapter does no CDR/HKX decoding, runs
no sibling tools, and never opens a game installation or sends input. It
preserves unknowns. Shapes are partial source evidence for offline review.
"""
from __future__ import annotations

import argparse
from collections import Counter
from functools import lru_cache
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re

from rift_taxi.survey_markers import is_tree_name
from scripts.pack_planner_geometry import LAYER_SHA256, hull
from scripts.pack_planner_trees import FOOT, HALF_WIDTH, HEIGHT, groups

ROOT = Path(__file__).resolve().parents[1] / "artifacts/route-planner/adventure"
OBJECTS = ROOT / "objects"
SOURCE = OBJECTS / "source-v2"
REGION_ROOT = ROOT.with_name("regions")
REGION_OBJECTS = REGION_ROOT / "objects"
REGION_SOURCE = REGION_OBJECTS / "source-v2"
LINK_ROOT = ROOT.with_name("links")
LINK_OBJECTS = LINK_ROOT / "objects"
LINK_SOURCE = LINK_OBJECTS / "source-v2"
HUB_ROOT = ROOT.with_name("hubs")
HUB_OBJECTS = HUB_ROOT / "objects"
HUB_SOURCE = HUB_OBJECTS / "source-v2"
PASSAGE_ROOT = ROOT.with_name("passages")
PASSAGE_OBJECTS = PASSAGE_ROOT / "objects"
PASSAGE_SOURCE = PASSAGE_OBJECTS / "source-v2"
LANDMARK_ROOT = ROOT.with_name("landmarks")
LANDMARK_OBJECTS = LANDMARK_ROOT / "objects"
LANDMARK_SOURCE = LANDMARK_OBJECTS / "source-v2"
ISLAND_ROOT = ROOT.with_name("islands")
ISLAND_OBJECTS = ISLAND_ROOT / "objects"
ISLAND_SOURCE = ISLAND_OBJECTS / "source-v2"
# Local source and output bytes stay outside Git. The source index includes
# RiftWorld reader hashes, the isolated producer digest, and one entry per
# archive. The output digest covers ordered [xMin, zMin, tileSha256] rows.
INDEX_SHA256 = "3fabf35f30afaa7d4c5bdcf7cdcffa0909f436c5ccc04fee0ba032ae6ebea59f"
TERRAIN_SHA256 = "34159426b286e62a92bd0d9900dc5d79768a777f322f520f9f94abc86c1b955f"
GRIDS_SHA256 = "85359751e34a4818443848e4b014aff227a40c3e874c7587914c1e5664f7dde7"
TILES_SHA256 = "d0339e2efb4caf5a50f63b90645ae71a3a53f5e1fece59427807ed6c8214f1a0"
REGION_INDEX_SHA256 = "d16c5cd97126f7d967204e141d3d7849800a739b5c0f4b93560384a6749ff0f0"
REGION_TERRAIN_SHA256 = "af2e95e9c66d3d9dc7bb787be9497607ed76897b3460d65eb4c7c32931de4eea"
REGION_GRIDS_SHA256 = "611be658adbbcdd5eea5a5acc269fac5e29133d8df3a6cfaf3bf8729fa5338eb"
REGION_TILES_SHA256 = "74e412d3c009d846923301960c5e0e0d29286653824dc03fd7ac3a336a1e5a7e"
LINK_INDEX_SHA256 = "6a98e07494fd8aa42916b32e65225fba842528a10dc8a7ec492ed8f1db3aae0b"
LINK_TERRAIN_SHA256 = "98032d518a18adc44f68ef90a8c6dad86124d77e15b70591b6542d4b034bab6b"
LINK_GRIDS_SHA256 = "d7fee99885f750323be424c1ebb6c71f243debdb02471e49d2f03b7b75798535"
LINK_TILES_SHA256 = "4d6bcd51a327852d008551913785ff8b93d321f47544a8e048ee60249da6e067"
HUB_INDEX_SHA256 = "68530c2dd22502f15401f7fd07c663b7e7cfed04fccf81459e517487520dd1e7"
LARGE_INVENTORY_SHA256 = "ac42261ef6bc688117d377fd12c8761492ba92bcb69e5fee717ff640bb27da51"
LARGE_CAVE_SHA256 = "4e4a6351ff4d66a77231a85a7155fd2bd550bd58d6b4289ae0e57eab42f0430a"
HUB_TERRAIN_SHA256 = "994f8f8e4f67af3fe6b5f0747f5b868e68538b67b6de434b57b52b2b6448e610"
HUB_GRIDS_SHA256 = "ca21cc4cf501e593fc0c0e4b179fce25139d03d15d771b059479c3bb236db678"
HUB_TILES_SHA256 = "1e0b390b4f953e304d734fb3dd8771c0444f25ecf35c51fb070a98c4e8925cee"
PASSAGE_INDEX_SHA256 = "5ee9aa79c28957ca404c0b5eb07dabe790a0a9b90bdc48751fc3f4b614639c06"
PASSAGE_TERRAIN_SHA256 = "92b44403233063b924769e36c16e57e3bec850095bfbbf209daa3572b8f928ac"
PASSAGE_GRIDS_SHA256 = "20dbf909e85c7c7074a7172ba9126b73f874cbad2b186eb4e6017804256f3a12"
PASSAGE_TILES_SHA256 = "01a430f17118a0d10845208b3df19940f111e6b0674254f48870d5682fbf81ee"
LANDMARK_INDEX_SHA256 = "538923d8965becfb00784c83bf5c47cb2ff44daa662d3abb0a335e33dee55128"
LANDMARK_TERRAIN_SHA256 = "347ab768a9f279d99d0c55cd39293ab2e4fd2d61b229ab0a5433e90b2b7b7369"
LANDMARK_GRIDS_SHA256 = "f5d09522eea3eb3f6f4864c6ceab365a2574f105f943cda2fa978b6946266418"
LANDMARK_TILES_SHA256 = "5131f189b55bef68fb81653a1b55d91379408a1ba92abdac5912e1b7db74ec2d"
ISLAND_INDEX_SHA256 = "5b8574acc958aa5e4695d37910ed285909083b3da877b15655518f0243899c8f"
ISLAND_TERRAIN_SHA256 = "79c1ab1a85035d079a9a572da502aa6dcec821300b00363aefa44cefc5d347ca"
ISLAND_GRIDS_SHA256 = "45b4a10a860e01e0314418bd63e88792b9c12d78730665e692289f985264ee5f"
ISLAND_TILES_SHA256 = "cb3255f5af59d2e4f771c656d4126f4bd16361cf48fa26f55edebdfa3aca22cc"
# The other four existing tiles already have Watch or seam objects. Use
# the reviewed northern and eastern parents only for these extra origins.
CITY_TILES = ((7424, 2816), (7424, 3072), (7168, 2560), (7424, 2560))
CITY_GRIDS_SHA256 = "da613bfb5bd2fd5452ce5e91560458f73bb9c13e3a9c16e659ee34e575e1a106"
LAMP_CONTROL = "54e341f6f0b5688bb10edb49adc030386c29cf3e5a60952cddf0a51b637c2176"
BUILD = "STABLE-1-1182-a-1256710"
MANIFEST = "972b5765ec2228a1040ff06001b81d8f2be5577319c9c0ace481f4e629f6e66a"
DATABASE = "3c51b48c7b058551a9832f5e7ecd80ed728b82bd6b1598d455b2b0e75717ffec"
PLACES = "d71079292f6fc58534cf4de331971b74f04dac620a6ae5f25c6044b95c97d21a"
OFFLINE = dict(STOP=True, offlineOnly=True, worldCollisionVerified=False,
               navigationQualified=False, executionEligible=False)
MATCHED = "manifest-matched-hkx"
MESHES = {"strict-shape", "triangle-surface-inspection", "raw-record-inspection"}
MIB = 1024 * 1024


def encode(value):
    """Preserve the source array order and rounding for stable SHA-256 pins."""
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, limit, expected=None):
    """Bound the actual read, even if a file grows after it was selected."""
    if path.resolve() != path.absolute() or path.is_symlink():
        raise ValueError(f"redirected layer {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or (expected and sha(raw) != expected):
        raise ValueError(f"oversize or changed layer {path.name}")
    return raw


def inventory(path, record):
    """Pin the archived bytes before decompression and the source JSON after."""
    # One dense tile exceeded the original local JSON budget. Permit only
    # its reviewed archive, with its precise packed and decoded limits.
    large = (path == HUB_SOURCE / "7424_6144.json.gz"
             and record["sha256"] == LARGE_INVENTORY_SHA256)
    packed = read(path, 4_743_226 if large else 4*MIB, record["sha256"])
    size = record["size"]
    if type(size) is not int or not 0 < size <= (11_254_301 if large else 8*MIB):
        raise ValueError("invalid source inventory size")
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream:
        raw = stream.read(size + 1)
    if len(raw) != size or sha(raw) != record["rawSha256"]:
        raise ValueError("changed object inventory")
    return json.loads(raw)


def _point(p):
    return (len(p) == 3 and all(type(v) in (int, float) and math.isfinite(v)
                                and abs(v) <= 1e6 for v in p))


def _kind(name):
    """Classify source *names* only for presentation and review policy.

    Compounds such as Freemarchlargetree and pinetree lack a separate tree
    token. Require a natural object prefix to avoid treating fallen fences
    as trees. A tree bridge is still an unqualified crossing, never a deck.
    """
    label = name.lower()
    words = set(label.split("_"))
    if "bridge" in label:
        return "bridge"
    if is_tree_name(label):
        return "tree"
    if any(v in label for v in ("boulder", "rock", "granite", "outcrop")):
        return "rock"
    if "road" in words or "spiceroad" in words or "floor" in words:
        # The projected extent of a road is not itself a vertical obstacle.
        # Keep this visible, without authorizing the road as floor support.
        return "other"
    return "building" if label.startswith("a_") else "bound"


def _geometry(body, ident, label, category):
    """Preserve world-space tree triangles and project each other body once.

    World vertices already contain the asset and CDR transforms. Never
    transform them twice. Analytic shapes get their measured core envelope
    only. A tree cylinder lacks a source triangle mesh, so it must remain
    a checked bound and cannot be discarded as an advisory crown.
    """
    lo, hi = body["bounds"]
    if (not _point(lo) or not _point(hi) or any(a > b for a, b in zip(lo, hi))
            or any(b-a > 512 for a, b in zip(lo, hi))):
        raise ValueError("invalid world body bounds")
    mesh = None
    if body["kind"] in MESHES:
        points, faces = body["vertices"], body["faces"]
        # The larger Stonecrest cave is an inspected surface. Its exact
        # pinned topology is used for one hull, never loaded as a tree mesh.
        if len(points) > 8192 or len(faces) > 16384:
            if (ident != "world_4096_4096.cdr|193@192" or category != "bound"
                    or (len(points), len(faces)) != (11005, 21974)
                    or sha(encode([points, faces])) != LARGE_CAVE_SHA256):
                raise ValueError("unexpected large mesh")
        if (len(points) < 3 or not faces
                or any(not _point(v) for v in points)
                or any(len(f) != 3 or len(set(f)) != 3 or any(
                    type(i) is not int or not 0 <= i < len(points) for i in f) for f in faces)):
            raise ValueError("invalid inspection mesh")
        if any((min(axis), max(axis)) != (a, b)
               for axis, a, b in zip(zip(*points), lo, hi)):
            raise ValueError("source mesh disagrees with bounds")
        polygon = hull((x, z) for x, _, z in points)
        if category == "tree":
            mesh = dict(id=ident, name=label, sha256=sha(encode([points, faces])),
                        vertices=points, faces=faces)
    elif body["kind"] in {"cylinder", "sphere-candidate", "proxy-bound", "list-bound"}:
        polygon = [(lo[0], lo[2]), (hi[0], lo[2]), (hi[0], hi[2]), (lo[0], hi[2])]
        if category != "bridge":
            category = "bound"
    else:
        raise ValueError("unknown source body type")
    if len(set(polygon)) < 3:
        return None, None
    return dict(id=ident, name=label, kind=category, polygon=polygon,
                ymin=lo[1], ymax=hi[1]), mesh


def _owners(grids):
    """Map every tile to its unsplit source grid and its original cell mask."""
    owners = {}
    for g in grids:
        origin = g["xMin"], g["zMin"]
        cols, rows = g["cols"], g["rows"]
        if (any(v % 256 for v in origin) or g["step"] != 2
                or cols not in (129, 257) or rows not in (129, 257)
                or len(g["heights"]) != cols*rows):
            raise ValueError("expected unique aligned 256-unit grids")
        holes = set(g.get("invalidCells", ()))
        for dz in range(0, 2*(rows-1), 256):
            for dx in range(0, 2*(cols-1), 256):
                key = origin[0]+dx, origin[1]+dz
                if key in owners:
                    raise ValueError("expected unique aligned 256-unit grids")
                owners[key] = g, holes
    return owners


def _bands(grids):
    """Cache one-unit walking bands within a two-unit terrain cell.

    Look up a square by its interior, then use its owning cell for all
    four corners. Adjacent masked cells cannot supply heights, even at
    shared grid edges. A crown can extend into any neighboring tile.
    """
    owners = _owners(grids)

    @lru_cache(maxsize=65536)
    def band(x, z):
        u, v = x % 256, z % 256
        pair = owners.get((x-u, z-v))
        if pair is None:
            return None
        g, holes = pair
        heights, cols = g["heights"], g["cols"]
        i, j = (x-g["xMin"])//2, (z-g["zMin"])//2
        if i + (cols-1)*j in holes:
            return None
        k = i + cols*j
        a, b, c, d = (heights[k+t] for t in (0, 1, cols, cols+1))
        if None in (a, b, c, d):
            raise ValueError("missing corner on a complete terrain cell")

        # The two alternating triangle diagonals fall along sub-square
        # edges or a diagonal. All extrema are at the four corners.
        def sample(dx, dz):
            share = max(0., dx+dz-1) if (i+j) & 1 else min(dx, dz)
            return a+(b-a)*dx+(c-a)*dz+(a-b-c+d)*share

        s, t = .5*(u % 2), .5*(v % 2)
        levels = [sample(dx, dz) for dx in (s, s+.5) for dz in (t, t+.5)]
        return min(levels)+FOOT, max(levels)+HEIGHT
    return band


def _trunks(mesh, band):
    """Show disconnected low branches separately from the projected crown.

    Reuse the editor's one-unit ground bands and connected triangle clipping.
    A point or a line cannot become an area. The precise face stays in the
    mesh for swept tests, even when there is no displayable polygon.
    """
    for n, low in enumerate(groups(mesh["vertices"], mesh["faces"], band), 1):
        polygon = hull((x, z) for x, _, z in low)
        if len(polygon) >= 3:
            ys = [y for _, y, _ in low]
            yield dict(id=f"{mesh['id']}#trunk-{n}", bodyId=mesh["id"], name=mesh["name"],
                       kind="trunk", polygon=polygon, ymin=min(ys), ymax=max(ys))


def project(source, tile, band, *, source_sha, terrain_sha, source_index_sha=INDEX_SHA256,
            terrain_array_sha=GRIDS_SHA256):
    """Convert one immutable source tile. Keep all omissions auditable by ID."""
    if (source["schema"] != "taxi.adventure-source/1" or source["tileXZ"] != list(tile)
            or source["frame"] != "rift-source-xyz" or source["build"] != BUILD
            or source["manifestSha256"] != MANIFEST or source["databaseSha256"] != DATABASE
            or source.get("offlineOnly", True) is not True
            or any(source[k] is not value for k, value in OFFLINE.items() if k != "offlineOnly")):
        raise ValueError("expected offline build-1182 source tile")
    placements = source["placements"]
    if not 1 <= len(placements) <= 4096:
        raise ValueError("invalid placement count")
    categories, statuses, shapes, omitted = Counter(), Counter(), Counter(), Counter()
    unknowns, water, lava, features, meshes, outlines = [], [], [], [], [], []
    represented, ids = set(), set()
    proxies, excluded = [], 0
    cdr = f"world_{tile[0]}_{tile[1]}.cdr"
    for ordinal, row in enumerate(placements):
        name, xyz, status = row["name"], row["xyz"], row["status"]
        if (type(row["ordinal"]) is not int or ordinal != row["ordinal"]
                or not isinstance(name, str) or not name or len(name) > 256
                or (xyz is not None and not _point(xyz))):
            raise ValueError("invalid source placement")
        statuses[status] += 1
        anchor = dict(ordinal=ordinal, name=name, xyz=xyz)
        # Some objects use the water prefix for vegetation or ice details.
        # They remain in the survey without becoming water-level anchors.
        lower = name.lower()
        detail = ("underwater_plant", "icicle", "snow_bluffs", "undead", "underwater_ice",
                  "ice_transparent", "icefall", "ice_plate", "ice_crack")
        if (lower == "water_chunk_test" or lower.startswith("n_l_iron_pine_frozen_lake_")
                or lower.startswith("n_w_") and not any(token in lower for token in detail)):
            (lava if "lava" in lower else water).append(anchor)
        if status == "corroborated-lamp":
            # A separate unknown component in these records is unrelated
            # to the verified template key and pose. Require the independent
            # ordinary placements and keep the affected IDs identifiable.
            control = [row["controlCount"], row["templateKey"], source["assets"][row["asset"]]["idPrefix"]]
            if (sha(encode(control)) != LAMP_CONTROL
                    or any(b["kind"] != "proxy-bound" for b in row["bodies"])):
                raise ValueError("uncorroborated lamp bounds")
            proxies.append(dict(anchor, reason=row["reason"]))
        elif status != MATCHED:
            if row.get("bodies") or status not in {"empty-7318", "no-7318",
                    "placement-unresolved", "template-or-resource-unresolved", "opaque-field"}:
                raise ValueError("unmatched placement has an invalid status or bodies")
            unknowns.append(dict(anchor, status=status, reason=row.get("reason", status)))
            continue
        if (xyz is None or row["asset"] not in source["assets"]
                or not 1 <= len(row["bodies"]) <= 256):
            raise ValueError("missing matched asset or source pose")
        # Compare the stored origin with the translation columns, without
        # reapplying this source matrix to already world-space coordinates.
        matrix = row["matrix"]
        if (len(matrix) != 16 or matrix[12:] != [0, 0, 0, 1] or matrix[3:12:4] != xyz
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in matrix)):
            raise ValueError("invalid placement transform")
        category = _kind(name)
        # Three hub aliases omit the tree token from the display name.
        # Require the matching HKX resource before using its trunk mesh.
        if (lower in {"n_d_droughtlands_cat_clawed_01", "n_d_droughtlands_cat_clawed_02",
                      "n_f_scarwood_jungle_sm_01"}
                and _kind(source["assets"][row["asset"]]["basename"]) == "tree"):
            category = "tree"
        label = re.sub(r"^[A-Z]_[A-Z]+_", "", name).replace("_", " ").title()
        for body in row["bodies"]:
            offset, shape = body["offset"], body["shape"]
            ident = f"{cdr}|{ordinal}@{offset}"
            if type(offset) is not int or offset < 0 or ident in ids or len(ids) >= 8192:
                raise ValueError("invalid or duplicate source body")
            ids.add(ident)
            categories[body["kind"]] += 1
            shapes[shape] += 1
            if body["kind"] == "raw-record-inspection":
                # RiftWorld validates raw arrays against stored bounds and
                # Trimesh. The surface excludes only zero-area source records.
                inspected = body["inspection"]
                skip = inspected["zeroAreaOrdinals"]
                count = inspected["totalRecords"]
                if (type(count) is not int or len(body["faces"])+len(skip) != count
                        or sorted(set(skip)) != skip
                        or any(type(i) is not int or not 0 <= i < count for i in skip)):
                    raise ValueError("incomplete raw record audit")
                excluded += len(skip)
            if body["kind"] == "unsupported":
                feature = None
            else:
                feature, mesh = _geometry(body, ident, label, category)
            if not feature:
                omitted[shape] += 1
                unknowns.append(dict(anchor, id=ident, status="unsupported-body",
                                     reason=body.get("reason", "degenerate projection")))
                continue
            represented.add(ordinal)
            features.append(feature)
            if mesh:
                meshes.append(mesh)
                outlines.extend(_trunks(mesh, band))

    evidence = dict(source="RiftWorld", frame="rift-source-xyz", tileXZ=list(tile), tileSize=256,
                    build=BUILD, yUp=True, zFlipped=False, placesSha256=PLACES,
                    manifestSha256=MANIFEST, databaseSha256=DATABASE, sourceCdr=cdr,
                    sourceCdrSha256=source["sourceCdr"]["sha256"], censusSha256=source["censusSha256"],
                    sourceIndexSha256=source_index_sha, sourceSha256=source_sha, terrainSha256=terrain_sha,
                    gridSha256=terrain_sha, terrainArraySha256=terrain_array_sha, coverage="partial",
                    placementCount=len(placements), representedPlacementCount=len(represented),
                    placementStatusCounts=statuses, bodyCount=len(ids), shapeCounts=shapes,
                    unsupportedShapeCounts=omitted, bodyKindCounts=categories,
                    featureCounts=Counter(f["kind"] for f in features),
                    treeBodyCount=len(meshes), treeTriangleCount=sum(len(m["faces"]) for m in meshes),
                    trunkCount=len(outlines), waterReferences=water, lavaReferences=lava,
                    unknowns=unknowns, corroboratedBounds=proxies, zeroAreaRecordsExcluded=excluded,
                    projection=dict(halfWidth=HALF_WIDTH, foot=FOOT, height=HEIGHT, squareSize=1),
                    marginPolicy="Core shapes except list bounds including child margins",
                    **OFFLINE)
    return dict(schema="taxi.adventure-objects/1", tileXZ=list(tile), features=features,
                bodies=meshes, footprints=outlines, provenance=evidence)


def _terrain(root, file_pin, array_pin):
    """Require both the specific source file and ordered grids for clipping."""
    limit = 16*MIB if root == HUB_ROOT else 8*MIB
    grids = json.loads(read(root / "terrain/terrain.json", limit, file_pin))["terrain"]
    if sha(encode(grids)) != array_pin:
        raise ValueError("changed terrain array")
    return grids


def _watch_grids():
    """Read the original, unsplit Watch grid parents and their cell masks."""
    name = "geometry-extended.json"
    city = json.loads(read(ROOT.parent / name, 4*MIB, LAYER_SHA256[name]))["terrain"]
    if sha(encode(city)) != CITY_GRIDS_SHA256:
        raise ValueError("changed Watch terrain array")
    return city


def packed_tiles(*, regions=False, links=False, hubs=False, passages=False, landmarks=False, islands=False):
    """Yield ((x, z), serialized bytes) in the selected terrain inventory's order.

    The inventory index pins both the archived and decoded bytes for every
    tile. The full grid set is pinned as well because trees span tile edges.
    """
    if sum((links, regions, hubs, passages, landmarks, islands)) > 1:
        raise ValueError("select one object inventory per pass")
    if islands:
        root, folder, index_sha = ISLAND_ROOT, ISLAND_SOURCE, ISLAND_INDEX_SHA256
        terrain_sha, array_sha = ISLAND_TERRAIN_SHA256, ISLAND_GRIDS_SHA256
    elif landmarks:
        root, folder, index_sha = LANDMARK_ROOT, LANDMARK_SOURCE, LANDMARK_INDEX_SHA256
        terrain_sha, array_sha = LANDMARK_TERRAIN_SHA256, LANDMARK_GRIDS_SHA256
    elif passages:
        root, folder, index_sha = PASSAGE_ROOT, PASSAGE_SOURCE, PASSAGE_INDEX_SHA256
        terrain_sha, array_sha = PASSAGE_TERRAIN_SHA256, PASSAGE_GRIDS_SHA256
    elif hubs:
        root, folder, index_sha = HUB_ROOT, HUB_SOURCE, HUB_INDEX_SHA256
        terrain_sha, array_sha = HUB_TERRAIN_SHA256, HUB_GRIDS_SHA256
    elif links:
        root, folder, index_sha = LINK_ROOT, LINK_SOURCE, LINK_INDEX_SHA256
        terrain_sha, array_sha = LINK_TERRAIN_SHA256, LINK_GRIDS_SHA256
    elif regions:
        root, folder, index_sha = REGION_ROOT, REGION_SOURCE, REGION_INDEX_SHA256
        terrain_sha, array_sha = REGION_TERRAIN_SHA256, REGION_GRIDS_SHA256
    else:
        root, folder, index_sha = ROOT, SOURCE, INDEX_SHA256
        terrain_sha, array_sha = TERRAIN_SHA256, GRIDS_SHA256
    index = json.loads(read(folder / "index.json", MIB, index_sha))
    grids = _terrain(root, terrain_sha, array_sha)
    pins = index["files"]
    entries = [((g["xMin"], g["zMin"]), g, array_sha) for g in grids]
    neighbors = []
    if links or hubs or passages or landmarks or islands:
        # New trees can extend into any earlier survey. Clip their visible
        # low branches against those grids too, without reissuing the old
        # bodies, changing a prior terrain pin or filling missing cells.
        grids = (grids + _terrain(ROOT, TERRAIN_SHA256, GRIDS_SHA256)
                 + _terrain(REGION_ROOT, REGION_TERRAIN_SHA256, REGION_GRIDS_SHA256)
                 + _watch_grids())
        neighbors = [GRIDS_SHA256, REGION_GRIDS_SHA256, CITY_GRIDS_SHA256]
        if hubs or passages or landmarks or islands:
            grids += _terrain(LINK_ROOT, LINK_TERRAIN_SHA256, LINK_GRIDS_SHA256)
            neighbors.append(LINK_GRIDS_SHA256)
        if passages or landmarks or islands:
            grids += _terrain(HUB_ROOT, HUB_TERRAIN_SHA256, HUB_GRIDS_SHA256)
            neighbors.append(HUB_GRIDS_SHA256)
        if landmarks or islands:
            grids += _terrain(PASSAGE_ROOT, PASSAGE_TERRAIN_SHA256, PASSAGE_GRIDS_SHA256)
            neighbors.append(PASSAGE_GRIDS_SHA256)
        if islands:
            grids += _terrain(LANDMARK_ROOT, LANDMARK_TERRAIN_SHA256, LANDMARK_GRIDS_SHA256)
            neighbors.append(LANDMARK_GRIDS_SHA256)
    elif regions:
        # Reuse all eight Watch tile bands for cross-border crowns, but
        # emit objects for the four missing tiles only. Each still refers
        # to the full original parent for both masking and provenance.
        city = _watch_grids()
        owners = _owners(city)
        entries.extend((tile, owners[tile][0], CITY_GRIDS_SHA256) for tile in CITY_TILES)
        grids = grids + city
    if (index["schema"] != "taxi.adventure-source-index/1"
            or index["databaseSha256"] != DATABASE or index["manifestSha256"] != MANIFEST
            or index["placesSha256"] != PLACES or len(entries) != len(pins)
            or {f"{x}_{z}" for (x, z), _, _ in entries} != set(pins)):
        raise ValueError("inconsistent source and terrain selection")
    band = _bands(grids)
    for tile, grid, digest in entries:
        key = f"{tile[0]}_{tile[1]}"
        record = pins[key]
        source = inventory(folder / (key+".json.gz"), record)
        data = project(source, tile, band, source_sha=record["rawSha256"],
                       terrain_sha=sha(encode(grid)), source_index_sha=index_sha,
                       terrain_array_sha=digest)
        if neighbors:
            data["provenance"]["neighborTerrainArraySha256"] = neighbors
        raw = encode(data)
        if len(raw) > 16*MIB:
            raise ValueError("object layer exceeds tile budget")
        yield tile, raw


def publish(folder, products, expected, *, verify):
    """Preflight the entire batch before any write. Never replace a tile.

    Keep the small reviewed set in memory so a late source mismatch cannot
    install a partial survey. Verification replays the full calculation and
    compares each output byte for byte without creating anything.
    """
    if folder.resolve() != folder.absolute() or folder.is_symlink():
        raise ValueError("redirected object directory")
    pending, rows, total = {}, [], 0
    for (x, z), raw in products:
        if any(type(v) is not int or not 0 <= v < 16384 or v % 256 for v in (x, z)):
            raise ValueError("invalid tile origin")
        path = folder / f"{x}_{z}.json"
        total += len(raw)
        if (not 0 < len(raw) <= 16*MIB or total > 128*MIB or path in pending
                or len(rows) >= 128 or path.is_symlink() or path.exists() != verify):
            raise ValueError(f"invalid size, duplicate or unexpected output state for {path.name}")
        pending[path] = raw
        rows.append([x, z, sha(raw)])
    if not rows or sha(encode(rows)) != expected:
        raise ValueError("inconsistent object tile set or digest")
    for path, raw in pending.items():
        if verify:
            if read(path, 16*MIB) != raw:
                raise ValueError(f"changed object tile {path.name}")
        else:
            with path.open("xb") as stream:
                stream.write(raw)
    return len(rows), total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="compare an installed object set")
    survey = parser.add_mutually_exclusive_group()
    survey.add_argument("--regions", action="store_true", help="select regional and Sanctum objects")
    survey.add_argument("--links", action="store_true", help="select connecting tiles only")
    survey.add_argument("--hubs", action="store_true", help="select remaining quest hub tiles only")
    survey.add_argument("--passages", action="store_true", help="select final connector tiles only")
    survey.add_argument("--landmarks", action="store_true", help="select landmark tiles only")
    survey.add_argument("--islands", action="store_true", help="select Ember Isle additions only")
    args = parser.parse_args()
    folder, digest = OBJECTS, TILES_SHA256
    if args.regions:
        folder, digest = REGION_OBJECTS, REGION_TILES_SHA256
    elif args.links:
        folder, digest = LINK_OBJECTS, LINK_TILES_SHA256
    elif args.hubs:
        folder, digest = HUB_OBJECTS, HUB_TILES_SHA256
    elif args.passages:
        folder, digest = PASSAGE_OBJECTS, PASSAGE_TILES_SHA256
    elif args.landmarks:
        folder, digest = LANDMARK_OBJECTS, LANDMARK_TILES_SHA256
    elif args.islands:
        folder, digest = ISLAND_OBJECTS, ISLAND_TILES_SHA256
    try:
        products = packed_tiles(regions=args.regions, links=args.links, hubs=args.hubs,
                                passages=args.passages, landmarks=args.landmarks, islands=args.islands)
        count, total = publish(folder, products, digest, verify=args.verify)
    except (OSError, EOFError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.exit(2, f"Adventure objects refused. {exc}\n")
    print(folder, count, total, digest)


if __name__ == "__main__":
    main()
