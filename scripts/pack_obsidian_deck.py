"""Rebuild the bounded Obsidian Bridge strip from pinned local surveys.

Run python -B -m scripts.pack_obsidian_deck [--verify]. Reads only Taxi's
existing offline build-1182 world-space inventory, floor and reviewed draft.
The draft chooses a neighborhood, never a height or walkability. A fixed
private supplement feeds the desktop simulator. No asset decoding, game
connection, travel beyond the two landings or live collision claim.
"""
import argparse
from collections import defaultdict
from functools import lru_cache
from itertools import combinations, pairwise
import json
import math

from rift_taxi import adventure_layers as atlas
from rift_taxi.deck_strip import face_height
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface, _bounds, _intersects
from scripts import pack_adventure_objects as objects
from scripts.pack_zone_outlines import publish


ROOT = objects.ROOT.parent
GUIDE = "8e39dee597612ed0b8c1f35d39e27c408a288fa7bf12a80dabe4193e81400615"
OFFSETS = {32464: 90, 14656: 52, 77664: 79}
STEP = .25


def _walkable(face):
    """Upward only, with at most 50% grade in any horizontal direction."""
    a, b, c = face
    u, v, w = (q-p for p, q in zip(a, b))
    i, j, k = (q-p for p, q in zip(a, c))
    normal = w*i-u*k
    return normal > 0 and math.hypot(v*k-w*j, u*j-v*i) <= .5*normal


def _largest(faces):
    """Full-edge adjacency, never a nearby vertex across a gap."""
    edges = defaultdict(set)
    for f in faces:
        if _walkable(f):
            for a, b in pairwise(f+f[:1]):
                edges[tuple(sorted((a,b)))].add(f)
    unseen = {f for group in edges.values() for f in group}
    groups = []
    while unseen:
        todo = [unseen.pop()]
        group = set(todo)
        while todo:
            f = todo.pop()
            for a, b in pairwise(f+f[:1]):
                more = edges[tuple(sorted((a,b)))] & unseen
                todo.extend(more)
                group.update(more)
                unseen.difference_update(more)
        groups.append(group)
    return max(groups, key=len, default=set())


def _overlap(a,b):
    """Positive projected area between upward faces, ignoring common edges."""
    for poly, other in ((a,b),(b,a)):
        for p,q in pairwise(poly+poly[:1]):
            if all((r[0]-p[0])*(q[2]-p[2])-(r[2]-p[2])*(q[0]-p[0]) <= 1e-10 for r in other):
                return False
    return True


def _boundary(faces):
    edges = defaultdict(list)
    for f in faces:
        for a,b in pairwise(f+f[:1]):
            edges[tuple(sorted((a,b)))].append((a,b))
    exposed = []
    for edge, uses in edges.items():
        if len(uses) == 1:
            exposed.append(edge)
        elif len(uses) != 2 or uses[0] != uses[1][::-1]:
            raise ValueError("ambiguous deck seam")
    if any(_overlap(a,b) for a,b in combinations(faces, 2)):
        raise ValueError("overlapping walking floors")
    return exposed


def _cell(x, z, terrain, faces, edges):
    """Conservative certificate on a whole .25 square, not point probes.

    This lattice divides the two-unit grid exactly. A ground diagonal can
    only coincide with a subcell diagonal. All extrema are at the corners.
    Unpaired deck edges must be buried in the terrain throughout the cell.
    With no folds, the upper floor is then continuous and has bounded grade.
    """
    r = STEP/2
    radius = math.sqrt(2)*r
    heights = [terrain(x+u,z+v) for u in (-r,r) for v in (-r,r)]
    if None in heights:
        return None
    a,b,c,d = heights
    steep = math.hypot(max(abs(a-b),abs(c-d)), max(abs(a-c),abs(b-d))) > STEP*.5
    deck = max((y for f in faces if (y:=face_height(f,x,z)) is not None), default=None)
    for p,q in edges:
        dx,dz = q[0]-p[0],q[2]-p[2]
        t = min(1.,max(0.,((x-p[0])*dx+(z-p[2])*dz)/(dx*dx+dz*dz)))
        if math.hypot(x-p[0]-t*dx,z-p[2]-t*dz) > radius+1e-8:
            continue
        # The nearest point on the finite edge is within radius of
        # every point on its clipped portion (orthogonal projection).
        if p[1]+t*(q[1]-p[1])+.5*radius > min(heights)-1e-6:
            return None
    if steep and (deck is None or deck-.5*radius <= max(heights)):
        return None
    mid = terrain(x,z)
    if mid is None:
        return None
    floor = mid if deck is None else max(mid,deck)
    return floor if floor-.5*radius > 820 else None


def _spans(path, faces, walls, surface):
    """Keep only the contiguous supported interval around each guide row."""
    edges = _boundary(faces)
    terrain = lru_cache(maxsize=32768)(surface.terrain)
    rows, retained = [], set()
    first, end = path[0][1]-1, path[-1][1]+1
    for j in range(round((end-first)/STEP)):
        top = first+j*STEP
        z = top+STEP/2
        (a,b),(c,d) = next((u,v) for u,v in pairwise(path) if z<=v[1] or v==path[-1])
        target = a+(c-a)*min(1,max(0,(z-b)/(d-b)))
        near = [f for f in faces if min(p[2] for p in f)<=top+STEP and max(p[2] for p in f)>=top]
        lips = [e for e in edges if min(p[2] for p in e)<=z+STEP and max(p[2] for p in e)>=z-STEP]
        ix = math.floor(target/STEP)
        cells = {}
        for sign in (-1,1):
            for k in range(ix if sign>0 else ix-1, ix+sign*7, sign):
                y = _cell((k+.5)*STEP,z,terrain,near,lips)
                if y is None:
                    break
                cells[k] = y
        if ix not in cells:
            raise ValueError("unsupported bridge guide")
        left, right = min(cells)*STEP, (max(cells)+1)*STEP
        rows.append([left,right])
        # Preserve all nonwalking faces within reach of a swept box.
        # A 1.01 step plus the .401 corner and half a subcell diagonal
        # can change Y by < .88 at 50% grade. Add .1 height tolerance
        # and .051 face margin. The worker clips the actual box again.
        box = [(left,right),(min(cells.values())-1.1,max(cells.values())+3.1),(top,top+STEP)]
        for index, (bounds, face) in enumerate(walls):
            if bounds[2][0] > top+STEP or bounds[2][1] < top:
                continue
            if index not in retained and all(m<=v and n>=u for (m,n),(u,v) in zip(bounds,box)):
                if _intersects(face,box):
                    retained.add(index)
    return first, rows, [walls[k][1] for k in sorted(retained)]

def pack():
    index = json.loads(objects.read(objects.SOURCE/"index.json", objects.MIB, objects.INDEX_SHA256))
    tile = "13056_3328"
    entry = index["files"][tile]
    source = objects.inventory(objects.SOURCE/(tile+".json.gz"), entry)
    draft = json.loads(objects.read(ROOT/"qa/obsidian-guide-1182-v3.json", 4096, GUIDE))
    path = draft["guide"]
    if (source["build"] != draft["build"] or draft["source"] != objects.INDEX_SHA256
            or source["build"] != atlas.BUILD or source["frame"] != atlas.FRAME
            or any(a[1]>=b[1] for a,b in pairwise(path))):
        raise ValueError("unexpected bridge inputs")
    x,z = source["tileXZ"]
    data = _map(ROOT,region=(x,z,x+256,z+256))
    grid, = (g for g in data["terrain"] if (g["xMin"],g["zMin"]) == (x,z))
    if (data.get("adventureSha256") != atlas.INDEX_SHA256 or not data["alternatingTriangles"]
            or grid["step"] != 2 or grid.get("waterReviewY",820) != 820 or data["waterReviewY"] != 820
            or not all(x+2<=u<=x+254 and z+2<=v<=z+254 for u,v in path)):
        raise ValueError("bridge requires its full source grid")
    faces, walls, proxies, selected = [], [], [], {}
    for ordinal in (0,2,3):
        placement = source["placements"][ordinal]
        expected = "obsidian_bridge" if ordinal==0 else "platform"
        if placement["ordinal"] != ordinal or placement["name"] != "N_J_ember_isle_"+expected+"_01":
            raise ValueError("unexpected bridge or platform placement")
        for body in placement["bodies"]:
            offset = body["offset"]
            proxies.append(f"world_{tile}.cdr|{ordinal}@{offset}")
            if body["kind"] != "triangle-surface-inspection" or not 0<=body["margin"]<=.051:
                raise ValueError("unexpected bridge collision shape")
            triangles = [tuple(tuple(body["vertices"][i]) for i in f) for f in body["faces"]]
            top = set()
            if ordinal == 0 and offset in OFFSETS:
                top = _largest(triangles)
                selected[offset] = len(top)
            for f in triangles:
                bounds = _bounds(f)
                if bounds[0][0]>x+256 or bounds[0][1]<x:
                    continue
                if f in top:
                    faces.append(f)
                else:
                    walls.append((bounds,f))
    if (selected != OFFSETS or len(set(proxies)) != 24
            or not set(proxies) <= {f["id"] for f in data["features"]}):
        raise ValueError("unexpected structural inventory")
    first, rows, walls = _spans(path,faces,walls,RouteSurface(data))
    if any(u<x or v>x+256 for u,v in rows):
        raise ValueError("strip extends beyond the source survey")
    provenance = dict(**atlas.OFFLINE, build=atlas.BUILD, frame=atlas.FRAME, zone=draft["zone"],
                      adventureSha256=atlas.INDEX_SHA256, sourceSha256=entry["rawSha256"],
                      indexSha256=objects.INDEX_SHA256, guideSha256=GUIDE, coverage="partial",
                      projectedFaces=selected, actorRadius=.35, sourceMargin=.051)
    return objects.encode(dict(schema=atlas.DECK_SCHEMA, provenance=provenance, proxies=proxies,
                               z=first,step=STEP,rows=rows,triangles=faces,walls=walls,guide=path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="compare the existing private strip byte for byte")
    args = parser.parse_args()
    raw = pack()
    publish(ROOT/atlas.DECK_NAME, raw, atlas.DECK_SHA256, verify=args.verify)
    print(atlas.DECK_NAME,len(raw),objects.sha(raw))


if __name__ == "__main__":
    main()
