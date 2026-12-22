"""Build a small optional set of terrain-independent XZ obstacle outlines.

Run python -B -m scripts.pack_zone_outlines from the Taxi checkout. Use
--verify for a read-only replay. Use --links, --hubs, --passages or --landmarks for a
later survey on its own. Requires the selected private atlases and
retained build-1182 source inventories. Does not open a client or sibling
repository. The originals stay intact, including their full height ranges.

The convex hull of a large building can cover much of an exterior courtyard.
Keep one closed polygon per source body and all its projected triangles,
including roofs. These are conservative obstacles, never walking surfaces.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
import json
import math

from rift_taxi import adventure_layers as atlas
from scripts import pack_adventure_objects as objects
from scripts.pack_adventure_objects import MIB, encode, inventory, read, sha

SCHEMA = "taxi.zone-outlines/1"
OUT = objects.ROOT.parent / "zone-outlines.json"
LAYER_SHA256 = "91992362da7a72b34373c941d5e290daa43535fceb8a81275ff051b51ba193d3"
LINK_OUT = OUT.with_name("link-outlines.json")
LINK_ATLAS_SHA256 = "be6ad2ecdcd4fa2beba10423f23d90a2b1526fca4fffb0f1fffa85d1f946b56d"
LINK_LAYER_SHA256 = "08b4333494d8c0befd2ab268ae70bfe936c300ced5efc01afe0629e4847b9843"
HUB_OUT = OUT.with_name("hub-outlines.json")
HUB_ATLAS_SHA256 = "6e0f58beaff9565b914721b52a38fc18a44c8f6b648656a55fd3861fc5e30eab"
HUB_LAYER_SHA256 = "d76a83fb71b943e9eb94cae88377d9f744cd8bf2f4de0ae8438fe256bf6c3eb5"
PASSAGE_OUT = OUT.with_name("passage-outlines.json")
PASSAGE_ATLAS_SHA256 = "894716c54420d586cff965537f5f447533af87f24934525a6385a1046f234ba9"
PASSAGE_LAYER_SHA256 = "7b0b110585d5c157b7348afb2f4e66321c38b358a7a9b575a130db43e6288fa9"
LANDMARK_OUT = OUT.with_name("landmark-outlines.json")
LIMIT = 4*MIB


def area(poly):
    """Shift to a local origin before comparing candidate polygon areas."""
    x, z = poly[0]
    return abs(math.fsum((a-x)*(d-z)-(b-z)*(c-x)
                         for (a, b), (c, d) in zip(poly, poly[1:]+poly[:1]))*.5)


def _chain(chain, sign, scale):
    """Drop a vertex only for an outward change of at most .02 per step."""
    kept = []
    for x, y in chain:
        while len(kept) >= 2:
            (a, b), (c, d) = kept[-2:]
            shift = sign*((d-b)*(x-a)-(y-b)*(c-a))
            if shift < 0 or 50*shift > scale*(x-a):
                break
            kept.pop()
        kept.append((x, y))
    return kept


def silhouette(vertices, faces, axis):
    """Build one exterior XZ polygon from a body's projected face edges.

    Work on an exact common binary lattice. The source floats have power
    of two denominators. At each vertex station, include *all* edges
    spanning that station, even when both their endpoints are elsewhere.
    Round interpolation outwards with integer floor and ceiling.
    """
    coords = [(v[axis], v[2-axis]) for v in vertices]
    scale = max(val.as_integer_ratio()[1] for p in coords for val in p)
    points = [(int(x*scale), int(y*scale)) for x, y in coords]
    events = sorted({x for x, y in points})
    if len(events) < 2:
        return None
    index = {x: i for i, x in enumerate(events)}
    lo, hi = [None]*len(events), [None]*len(events)
    for x, y in points:
        j = index[x]
        if lo[j] is None or y < lo[j]:
            lo[j] = y
        if hi[j] is None or y > hi[j]:
            hi[j] = y
    edges = set()
    for a, b, c in faces:
        for i, j in ((a, b), (b, c), (c, a)):
            edges.add((min(i, j), max(i, j)))
    remaining = 250000
    for i, j in edges:
        (a, b), (c, d) = sorted((points[i], points[j]))
        # Vertical edges have both extrema at their one vertex station.
        if a == c:
            continue
        first, last = index[a]+1, index[c]
        remaining -= last-first
        if remaining < 0:
            return None
        span = c-a
        for k in range(first, last):
            num = b*span+(d-b)*(events[k]-a)
            lo[k] = min(lo[k], num//span)
            hi[k] = max(hi[k], -(-num//span))
    if any(a == b for a, b in zip(lo[1:-1], hi[1:-1])):
        return None
    # Within a consecutive pair of events every projected edge is affine.
    # An edge between the two closed ranges stays between the connecting
    # chords throughout. A triangle is filled between its edges. Keeping
    # the entire body Y interval covers even the interiors of solid meshes.
    bottom = _chain(zip(events, lo), +1, scale)
    top = _chain(zip(events, hi), -1, scale)
    if lo[-1] == hi[-1]:
        top.pop()
    if lo[0] == hi[0]:
        top = top[1:]
    lower, upper = min(lo)/scale, max(hi)/scale

    def world(x, y, sign):
        # An interpolated integer may now use more than 53 bits. In that
        # case one further float step outwards bounds the conversion error.
        value = y/scale
        if value*scale != y:
            value = math.nextafter(value, sign*math.inf)
        return x/scale, max(lower, min(upper, value))

    poly = [world(x, y, -1) for x, y in bottom] + [world(x, y, 1) for x, y in reversed(top)]
    if axis == 2:
        poly = [(y, x) for x, y in reversed(poly)]
    return poly if 3 <= len(poly) <= 1024 else None


def verify_edges(vertices, faces, polygon, axis):
    """Check the final floats independently of construction and simplification.

    Slice the emitted polygon at all its corners and all source vertices.
    On each intervening interval the lower and upper bounds and the source
    edge are affine. Exact endpoint comparisons prove the *whole* edge.
    A single missed edge, reversed chain or gap invalidates the pack.
    """
    source = [(v[axis], v[2-axis]) for v in vertices]
    outline = polygon if axis == 0 else [(z, x) for x, z in reversed(polygon)]
    scale = max(n.as_integer_ratio()[1] for p in source+outline for n in p)
    points = [(int(x*scale), int(y*scale)) for x, y in source]
    border = [(int(x*scale), int(y*scale)) for x, y in outline]
    stations = sorted({x for x, y in border})
    if (len(stations) < 2 or stations[0] != min(x for x, y in points)
            or stations[-1] != max(x for x, y in points)):
        raise ValueError("changed outline span")
    last = next(i for i, point in enumerate(border) if point[0] == stations[-1])
    low, high = border[:last+1], border[last+1:][::-1]
    # A shared tip belongs to both chains but is emitted only once.
    if not high or high[0][0] != stations[0]:
        high.insert(0, low[0])
    if high[-1][0] != stations[-1]:
        high.append(low[-1])

    def section(chain):
        xs = [x for x, y in chain]
        if xs != sorted(set(xs)):
            raise ValueError("non-monotone outline")

        def sample(x):
            i = min(bisect_right(xs, x)-1, len(xs)-2)
            (a, b), (c, d) = chain[i:i+2]
            return b*(c-x)+d*(x-a), c-a
        return sample

    bottom, top = section(low), section(high)
    cuts = {x: (bottom(x), top(x)) for x in set(stations).union(x for x, y in points)}
    if any(a*d >= c*b for (a, b), (c, d) in (cuts[x] for x in stations[1:-1])):
        raise ValueError("crossed outline")

    def contains(x, y, denominator):
        (a, b), (c, d) = cuts[x]
        if a*denominator > b*y or c*denominator < d*y:
            raise ValueError("outline excludes a source edge")

    for x, y in points:
        contains(x, y, 1)
    for face in faces:
        for i, j in zip(face, face[1:]+face[:1]):
            (a, b), (c, d) = sorted((points[i], points[j]))
            for x in stations[bisect_right(stations, a):bisect_left(stations, c)]:
                contains(x, b*(c-x)+d*(x-a), c-a)


def replacements(layer, source):
    """Rank a bounded local sample, leaving all uncertain outlines unchanged.

    At most 18 broad hulls per tile enter the comparison. Use the smaller
    valid silhouette and keep the six largest absolute improvements meeting
    the five percent cutoff. An analytic bound, bridge, tree, road or other
    unreviewed class is never eligible for a weaker veto.
    """
    x, z = layer["tileXZ"]
    if source["tileXZ"] != [x, z]:
        raise ValueError("different placement tile")
    bodies = {f"world_{x}_{z}.cdr|{p['ordinal']}@{b['offset']}": b
              for p in source["placements"] for b in p.get("bodies", ())}
    candidates = [(area(f["polygon"]), f) for f in layer["features"]
                  if f["kind"] in ("building", "rock")]
    candidates.sort(key=lambda pair: -pair[0])
    refined = []
    for original, feature in candidates[:18]:
        if original < 100:
            break
        ident = feature["id"]
        body = bodies[ident]
        if body["kind"] not in objects.MESHES or body["shape"] != "hkpMoppBvTreeShape":
            continue
        # Reproduce the original polygon, XYZ ranges and source mesh checks
        # before replacing any footprint. Stable IDs link the optional layer.
        check, _ = objects._geometry(body, ident, feature["name"], feature["kind"])
        if encode(check) != encode(feature):
            raise ValueError("object and mesh disagree")
        points, faces = body["vertices"], body["faces"]
        choices = []
        for axis in (0, 2):
            poly = silhouette(points, faces, axis)
            if poly:
                choices.append((area(poly), axis, poly))
        if not choices:
            continue
        size, axis, poly = min(choices)
        if not 0 < size < .95*original:
            continue
        record = dict(id=ident, tileXZ=[x, z], axis="x" if axis == 0 else "z",
                      originalSha256=sha(encode(feature)), meshSha256=sha(encode([points, faces])),
                      triangles=len(faces))
        refined.append((original-size, dict(feature, polygon=poly), record))
    for _, feature, record in sorted(refined, key=lambda row: -row[0])[:6]:
        body = bodies[feature["id"]]
        verify_edges(body["vertices"], body["faces"], feature["polygon"],
                     0 if record["axis"] == "x" else 2)
        yield feature, record


def pack(*, links=False, hubs=False, passages=False, landmarks=False):
    """Verify the selected atlas snapshots and source indexes before use."""
    features, records = [], []
    extra = {}
    if sum((links, hubs, passages, landmarks)) > 1:
        raise ValueError("select one outline inventory per pass")
    if links or hubs or passages or landmarks:
        # Each later survey has a separate output and object set. A later
        # survey also binds the prior atlas digests without reissuing them.
        for name, enabled, root, atlas_pin, index_pin, object_pin in (
                ("link", links, objects.LINK_ROOT, LINK_ATLAS_SHA256, objects.LINK_INDEX_SHA256,
                 objects.LINK_TILES_SHA256),
                ("hub", hubs, objects.HUB_ROOT, HUB_ATLAS_SHA256, objects.HUB_INDEX_SHA256,
                 objects.HUB_TILES_SHA256),
                ("passage", passages, objects.PASSAGE_ROOT, PASSAGE_ATLAS_SHA256,
                 objects.PASSAGE_INDEX_SHA256, objects.PASSAGE_TILES_SHA256),
                ("landmark", landmarks, objects.LANDMARK_ROOT, atlas.LANDMARK_SHA256,
                 objects.LANDMARK_INDEX_SHA256, objects.LANDMARK_TILES_SHA256)):
            extra[name+"Sha256"] = atlas_pin
            extra[name+"ObjectsSha256"] = object_pin
            if enabled:
                surveys = [(root, atlas_pin, index_pin, object_pin)]
                break
    else:
        surveys = [(objects.ROOT, atlas.INDEX_SHA256, objects.INDEX_SHA256, objects.TILES_SHA256),
                   (objects.REGION_ROOT, atlas.REGION_SHA256, objects.REGION_INDEX_SHA256,
                    objects.REGION_TILES_SHA256)]
    maximum = 0
    for directory, atlas_pin, index_pin, object_pin in surveys:
        index = json.loads(read(directory / "atlas.json", MIB, atlas_pin))
        root = directory / "objects"
        source = root / "source-v2"
        files = json.loads(read(source / "index.json", MIB, index_pin))["files"]
        pins = [[*row["tileXZ"], row["objectsSha256"]] for row in index["tiles"]]
        if sha(encode(pins)) != object_pin:
            raise ValueError("changed object set")
        maximum += 6*len(pins)
        for x, z, digest in pins:
            key = f"{x}_{z}"
            layer = json.loads(read(root / (key+".json"), 16*MIB, digest))
            if (layer["tileXZ"] != [x, z] or layer["provenance"]["sourceIndexSha256"] != index_pin
                    or layer["provenance"]["sourceSha256"] != files[key]["rawSha256"]):
                raise ValueError("changed placement origin")
            doc = inventory(source / (key+".json.gz"), files[key])
            for feature, record in replacements(layer, doc):
                features.append(feature)
                records.append(record)
    if not 1 <= len(set(f["id"] for f in features)) == len(features) <= maximum <= 450:
        raise ValueError("invalid outline selection")
    proof = dict(source="RiftWorld", frame=atlas.FRAME, build=atlas.BUILD,
                 adventureSha256=atlas.INDEX_SHA256, regionSha256=atlas.REGION_SHA256,
                 adventureObjectsSha256=objects.TILES_SHA256,
                 regionObjectsSha256=objects.REGION_TILES_SHA256,
                 records=records, coverage="partial", **objects.OFFLINE, **extra)
    return encode(dict(schema=SCHEMA, features=features, provenance=proof))


def publish(path, raw, expected, *, verify):
    """Replay exactly or create one new layer. Never replace an installed file."""
    if (not 0 < len(raw) <= LIMIT or sha(raw) != expected or path.is_symlink()
            or path.resolve() != path.absolute()):
        raise ValueError("unexpected outline bytes or destination")
    if verify:
        if read(path, LIMIT) != raw:
            raise ValueError("changed installed outlines")
    else:
        with path.open("xb") as stream:
            stream.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="recheck the installed outlines")
    survey = parser.add_mutually_exclusive_group()
    survey.add_argument("--links", action="store_true", help="select connecting tiles only")
    survey.add_argument("--hubs", action="store_true", help="select remaining quest hub tiles only")
    survey.add_argument("--passages", action="store_true", help="select hub connectors only")
    survey.add_argument("--landmarks", action="store_true", help="select exterior landmark tiles only")
    args = parser.parse_args()
    path, digest = OUT, LAYER_SHA256
    if args.links:
        path, digest = LINK_OUT, LINK_LAYER_SHA256
    elif args.hubs:
        path, digest = HUB_OUT, HUB_LAYER_SHA256
    elif args.passages:
        path, digest = PASSAGE_OUT, PASSAGE_LAYER_SHA256
    elif args.landmarks:
        path, digest = LANDMARK_OUT, atlas.LANDMARK_OUTLINE_SHA256
    try:
        raw = pack(links=args.links, hubs=args.hubs, passages=args.passages, landmarks=args.landmarks)
        publish(path, raw, digest, verify=args.verify)
    except (OSError, EOFError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.exit(2, f"Zone outlines refused. {exc}\n")
    print(path, len(raw), digest)


if __name__ == "__main__":
    main()
