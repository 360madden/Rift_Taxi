"""Prepare verified dry approaches to Obsidian Bridge on LEGION.

Run python -B -m scripts.pack_deck_approach [--verify]. Uses only existing
pinned world-space surveys and a reviewed private XZ proposal. Replaces
no grid and never decodes a source asset or communicates with a game.
"""
import argparse
from collections import defaultdict
from itertools import pairwise
import json
import math

from rift_taxi import adventure_layers as atlas
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface, _bounds, _intersects
from scripts import pack_adventure_objects as pa
from scripts import pack_east
from scripts.pack_zone_outlines import publish


ROOT = pa.ROOT.parent
SEED = "e87f96d7e4e9b519edc44b9e977ad8cf383d5fcfce33c43e217334353a349645"
OWNERS = {
    "north": (("13056_3328",(0,2)), ("13056_3072",(6,))),
    "south": (("13056_3328",(0,3)), ("13056_3584",(49,50,44,67)),
              ("13312_3840",(8,18)), ("13312_3584",(0,41))),
}


def _source(tag):
    if tag == "13312_3584":
        _, data = pack_east._sources()[pack_east.TILES.index((13312,3584))]
        return data, pa.sha(pa.encode(data))
    path, digest = ((pa.ISLAND_SOURCE, pa.ISLAND_INDEX_SHA256) if tag == "13056_3072" else
                    (pa.SOURCE, pa.INDEX_SHA256))
    index = json.loads(pa.read(path/"index.json", pa.MIB, digest))
    entry = index["files"][tag]
    data = pa.inventory(path/(tag+".json.gz"),entry)
    if data["frame"] != atlas.FRAME or data["build"] != atlas.BUILD:
        raise ValueError("mismatched approach source")
    return data, entry["rawSha256"]


def _candidate_cells(path):
    # Sample the neighborhood only to limit packing work. A cell never
    # qualifies through this sampling, only through the full test below.
    for a,b in pairwise(path):
        steps = math.ceil(math.dist(a,b)*2)
        for k in range(steps+1):
            i,j = (math.floor(4*(v+(w-v)*k/steps)) for v,w in zip(a,b))
            for x in range(i-7,i+8):
                for z in range(j-7,j+8):
                    yield x,z


def _rows(cells):
    groups = defaultdict(list)
    for i,j in cells:
        groups[j].append(i)
    result = []
    for j,cols in sorted(groups.items()):
        for i in sorted(cols):
            if result and result[-1][0] == j and result[-1][2] == i:
                result[-1][2] += 1
            else:
                result.append([j,i,i+1])
    return result


def _eligible(i,j,terrain,walls,*,open_sky=False):
    """Require a dry quarter square with full structural clearance.

    A quarter square divides a two-unit grid. Terrain diagonals can only
    traverse opposite corners, so extrema occur at its four vertices.
    Require the interior too, as boundary values cannot fill a missing cell.
    """
    x,z = i/4,j/4
    if terrain(x+.125,z+.125) is None:
        return False
    corners = [terrain(x+a,z+b) for a in (0,.25) for b in (0,.25)]
    if None in corners or min(corners)<=820:
        return False
    # Include .1 vertical tracking tolerance and the source margin in
    # excess of the .05 bottom offset. The worker also checks every
    # retained face against the whole expanded body box during movement.
    low = min(corners)-.101
    high = math.inf if open_sky else max(corners)+3.
    for bounds,face in walls:
        if bounds[1][1] < low or bounds[0][0]>x+.25 or bounds[0][1]<x:
            continue
        if bounds[2][0]>z+.25 or bounds[2][1]<z:
            continue
        if _intersects(face,[(x,x+.25),(low,high),(z,z+.25)]):
            return False
    return True


def _exterior(candidates, terrain, lookup):
    """Under an arch, require an unbroken dry route to open sky.

    Face clearance alone cannot distinguish a sealed hollow from a
    passage. Require a chain of edge-adjacent clear cells out of it.
    """
    clear, stack = set(), []
    for i,j in candidates:
        walls = lookup[i//16,j//16]
        if _eligible(i,j,terrain,walls):
            clear.add((i,j))
            if _eligible(i,j,terrain,walls,open_sky=True):
                stack.append((i,j))
    while stack:
        i,j = stack.pop()
        if (i,j) in clear:
            clear.remove((i,j))
            yield i,j
            stack.extend(((i-1,j),(i+1,j),(i,j-1),(i,j+1)))


def _part(name, guides, inventories, surface, ids):
    # Only the final stretch of the north approach uses these structures.
    path = guides[2:] if name=="north" else guides
    if not 2 <= len(path) <= 150 or any(not 0 < math.dist(a,b) <= 128 for a,b in pairwise(path)):
        raise ValueError("unexpected approach proposal")
    candidates = set(_candidate_cells(path))
    bins = {(i//16,j//16) for i,j in candidates}
    walls, proxies = [], []
    lookup = defaultdict(list)
    for tag,ordinals in OWNERS[name]:
        for index in ordinals:
            placement = inventories[tag]["placements"][index]
            if placement["ordinal"] != index or not placement.get("bodies"):
                raise ValueError("missing approach placement")
            for body in placement["bodies"]:
                if (body["kind"] not in ("triangle-surface-inspection","strict-shape")
                        or not body["faces"] or not 0<=body["margin"]<=.051):
                    raise ValueError("unexpected approach source body")
                proxies.append(f"world_{tag}.cdr|{index}@{body['offset']}")
                for face in body["faces"]:
                    tri = [body["vertices"][k] for k in face]
                    bounds = _bounds(tri)
                    # Keep full heights. Do not approximate the mesh with
                    # a hull or omit a high rail or a low structural rib.
                    (x,X),_,(z,Z) = bounds
                    keep = False
                    for a in range(math.floor(x/4)-1,math.floor(X/4)+1):
                        for b in range(math.floor(z/4)-1,math.floor(Z/4)+1):
                            if (a,b) in bins:
                                lookup[a,b].append((bounds,tri))
                                keep = True
                    if keep:
                        walls.append(tri)
    if not set(proxies)<=ids or not walls:
        raise ValueError("missing source structure")
    dry = {cell for cell in candidates if _eligible(*cell,surface.terrain,())}
    rows = _rows(_exterior(dry,surface.terrain,lookup))
    return dict(rows=rows,dry=_rows(dry),walls=walls,proxies=proxies,guide=guides)


def pack():
    seed = json.loads(pa.read(ROOT/"qa/obsidian-through-seed-1182.json",4096,SEED))
    data = _map(ROOT,region=(12980,3260,13580,4100))
    if (not data["alternatingTriangles"] or data["waterReviewY"]!=820
            or not data.get("obsidian") or data.get("islandSha256") != atlas.ISLAND_SHA256
            or data.get("eastSha256") != atlas.EAST_SHA256
            or any(g["step"] != 2 or g.get("waterReviewY",820)!=820
                   for g in data["terrain"] if 12800<=g["xMin"]<=13568 and 3072<=g["zMin"]<=4096)):
        raise ValueError("missing bridge survey")
    surface = RouteSurface(data)
    ids = {f["id"] for f in data["features"]}
    tags = sorted({tag for items in OWNERS.values() for tag,_ in items})
    inventories, receipts = {}, {}
    for tag in tags:
        inventories[tag],receipts[tag] = _source(tag)
    parts = {name:_part(name,seed[name],inventories,surface,ids) for name in OWNERS}
    provenance = dict(**atlas.OFFLINE, build=atlas.BUILD, frame=atlas.FRAME, zone="Ember Isle",
                      islandSha256=data["islandSha256"],obsidianSha256=data["obsidianSha256"],
                      eastSha256=data["eastSha256"],sourceSha256=receipts,guideSha256=SEED,coverage="partial")
    return pa.encode(dict(schema=atlas.APPROACH_SCHEMA,provenance=provenance,parts=parts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true",help="compare to the current installation")
    args = parser.parse_args()
    raw = pack()
    publish(ROOT/atlas.APPROACH_NAME,raw,atlas.APPROACH_SHA256,verify=args.verify)
    print(atlas.APPROACH_NAME,len(raw),pa.sha(raw))


if __name__ == "__main__":
    main()
