"""Build a small optional set of terrain-independent XZ obstacle outlines.

Run python -B -m scripts.pack_zone_outlines from the Taxi checkout. Use
--verify for a read-only replay. Use --links, --hubs, --passages, --landmarks
or --islands for a later survey. Requires the selected private atlases and
retained build-1182 source inventories. Does not open a client or sibling
repository. The originals stay intact, including their full height ranges.

The convex hull of a large building can cover much of an exterior courtyard.
Keep one closed polygon per source body and all its projected triangles,
including roofs. These are conservative obstacles, never walking surfaces.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from fractions import Fraction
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
ISLAND_OUT = OUT.with_name("island-outlines.json")
# The earlier survey owns this outer wall at Atia. Keep the original tile
# and collision body pinned without embedding any of their coordinates.
_PILLAR_TILE = "6b094af744d44d481f20e243ead7eb66ea4a569f271bbee4b42764f2ec2173e3"
_PILLAR_HULL = "6357d57102a491ae559f635c104fdef834bb96848e317acafbd12f9c13c50164"
_PILLAR_MESH = "dfcc3a2042c92f72c2262b1e94dd231bc2c5a24a3b7dfdb0cf96ee9b47091d1c"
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


def pillar_gap(hull, vertices, faces):
    """Inset the outer side only between disjoint Z spans of full faces.

    Each span includes its entire projected triangle. No closed volume
    can intersect the empty slab without a boundary in that same slab.
    Keep a single connected polygon and verify every edge independently.
    """
    spans = []
    for a, b in sorted((min(vertices[i][2] for i in tri), max(vertices[i][2] for i in tri))
                       for tri in faces):
        if not spans or a > spans[-1][1]:
            spans.append([a, b])
        else:
            spans[-1][1] = max(b, spans[-1][1])
    gaps = [(p[1], q[0]) for p, q in zip(spans, spans[1:]) if q[0]-p[1] > 2]
    if not gaps:
        raise ValueError("no separated pillars")
    middle = (spans[0][0]+spans[-1][1])/2
    a, b = min(gaps, key=lambda pair: abs(sum(pair)/2-middle))
    border = [(z, x) for x, z in reversed(hull)]
    i = border.index(min(border))
    border = border[i:]+border[:i]
    j = border.index(max(border))
    low, high = border[:j+1], [border[0], *reversed(border[j:])]

    def right_edge(chain, z):
        for (u, x), (v, y) in zip(chain, chain[1:]):
            if u <= z <= v and u < v:
                fraction = (Fraction(z)-Fraction(u))/(Fraction(v)-Fraction(u))
                exact = Fraction(x)+fraction*(Fraction(y)-Fraction(x))
                value = float(exact)
                return math.nextafter(value, math.inf) if value < exact else value
        raise ValueError("outside pillar hull")

    # Keep the full original width at both ends. Retain a quarter-unit
    # strip on the far side to avoid a hole or a disconnected UI polygon.
    outer = [p for p in high if p[0] < a]
    outer.append((a, right_edge(high, a)))
    outer.extend((z, right_edge(low, z)+.25) for z in (a+.125, b-.125))
    outer.append((b, right_edge(high, b)))
    outer.extend(p for p in high if p[0] > b)
    polygon = [(x, z) for z, x in reversed(low+list(reversed(outer[1:-1])))]
    verify_edges(vertices, faces, polygon, 2)
    return polygon


def _atia():
    """Only the original, reviewed pillar body can receive this inset."""
    index = json.loads(read(objects.ROOT / "atlas.json", MIB, atlas.INDEX_SHA256))
    row, = (r for r in index["tiles"] if r["objectsSha256"] == _PILLAR_TILE)
    x, z = row["tileXZ"]
    key = f"{x}_{z}"
    layer = json.loads(read(objects.OBJECTS / (key+".json"), 16*MIB, _PILLAR_TILE))
    pins = json.loads(read(objects.SOURCE / "index.json", MIB, objects.INDEX_SHA256))["files"]
    doc = inventory(objects.SOURCE / (key+".json.gz"), pins[key])
    feature, = (f for f in layer["features"] if sha(encode(f)) == _PILLAR_HULL)
    ident = feature["id"]
    body, = (b for p in doc["placements"] for b in p.get("bodies", ())
             if f"world_{key}.cdr|{p['ordinal']}@{b['offset']}" == ident)
    vertices, faces = body["vertices"], body["faces"]
    if (doc["tileXZ"] != [x, z] or layer["tileXZ"] != [x, z]
            or layer["provenance"]["sourceSha256"] != pins[key]["rawSha256"]
            or feature["kind"] != "building" or body["kind"] not in objects.MESHES
            or body["shape"] != "hkpMoppBvTreeShape" or sha(encode([vertices, faces])) != _PILLAR_MESH
            or encode(objects._geometry(body, ident, feature["name"], "building")[0]) != encode(feature)):
        raise ValueError("changed island pillar source")
    polygon = pillar_gap(feature["polygon"], vertices, faces)
    return dict(feature, polygon=polygon), dict(
        id=ident, tileXZ=[x, z], axis="z", originalSha256=_PILLAR_HULL,
        meshSha256=_PILLAR_MESH, triangles=len(faces))


def pack(*, links=False, hubs=False, passages=False, landmarks=False, islands=False):
    """Verify the selected atlas snapshots and source indexes before use."""
    features, records = [], []
    extra = {}
    if sum((links, hubs, passages, landmarks, islands)) > 1:
        raise ValueError("select one outline inventory per pass")
    if links or hubs or passages or landmarks or islands:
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
                 objects.LANDMARK_INDEX_SHA256, objects.LANDMARK_TILES_SHA256),
                ("island", islands, objects.ISLAND_ROOT, atlas.ISLAND_SHA256,
                 objects.ISLAND_INDEX_SHA256, objects.ISLAND_TILES_SHA256)):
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
    if islands:
        feature, record = _atia()
        features.append(feature)
        records.append(record)
        maximum += 1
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
    survey.add_argument("--islands", action="store_true", help="select Ember Isle and Atia pillars")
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
    elif args.islands:
        path, digest = ISLAND_OUT, atlas.ISLAND_OUTLINE_SHA256
    try:
        raw = pack(links=args.links, hubs=args.hubs, passages=args.passages,
                   landmarks=args.landmarks, islands=args.islands)
        publish(path, raw, digest, verify=args.verify)
    except (OSError, EOFError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.exit(2, f"Zone outlines refused. {exc}\n")
    print(path, len(raw), digest)


if __name__ == "__main__":
    main()
