"""Offline support and collision queries for pinned world survey exports.

RouteSurface consumes validated source XYZ data, never a game session.
The ground and elevated bridge share XZ. Resolve only the central crossing
strip and fail closed outside it. Static geometry is not live clearance.
"""
from collections import defaultdict, OrderedDict
from itertools import pairwise
import math

from .adventure_layers import SURVEY_KEYS
from .contracts import TraceError
from .deck_approach import Approach
from .deck_strip import DeckStrip
from .ground_margin import GroundMargin


def _bounds(points):
    return tuple((min(v), max(v)) for v in zip(*points))


def _inside(x, z, box, pad=0.):
    return (box[0][0]-pad <= x <= box[0][1]+pad and
            box[-1][0]-pad <= z <= box[-1][1]+pad)


def _near_polygon(x, z, polygon, radius):
    """Closed outline plus a conservative horizontal margin."""
    inside = False
    a, b = polygon[-1]
    for c, d in polygon:
        u, v = c-a, d-b
        s = min(1., max(0., ((x-a)*u+(z-b)*v)/(u*u+v*v or 1.)))
        if math.hypot(x-a-s*u, z-b-s*v) <= radius:
            return True
        if (b > z) != (d > z) and x < a+u*(z-b)/v:
            inside = not inside
        a, b = c, d
    return inside


def _intersects(face, box):
    """Clip a triangle against six box planes. Edge contact counts."""
    for axis, (low, high) in enumerate(box):
        for bound, sign in ((low, 1), (high, -1)):
            clipped = []
            prev = face[-1]
            for point in face:
                a, b = sign*(prev[axis]-bound), sign*(point[axis]-bound)
                if (a < 0) != (b < 0):
                    clipped.append(tuple(p+(q-p)*a/(a-b) for p, q in zip(prev, point)))
                if b >= 0:
                    clipped.append(point)
                prev = point
            if not clipped:
                return False
            face = clipped
    return True


class RouteSurface:
    """A ground grid plus optional deck, structural faces and mapped obstacles.

    Half-width .35 and height 2 are explicit offline envelope assumptions.
    A .05 foot allowance avoids treating contact as a vertical obstruction.
    """
    def __init__(self, data):
        self._source = data
        self._pins = self._identity(data)
        self.grids = [(g, set(g.get("invalidCells", ()))) for g in data["terrain"]]
        self._near = self._index_grids()
        self._margin = None
        # Every cell edge and both diagonals occur on the same lattice
        # in adjacent source tiles. Intersect each distinct lattice once.
        self._lattices = {}
        for g, _ in self.grids:
            step = g["step"]
            key = (step, g["xMin"] % step, g["zMin"] % step)
            self._lattices.setdefault(key, g)
        self.water_review_y = data.get("waterReviewY")
        # Only grids with an independently identified, higher water
        # reference add to the base cutoff. Keep both shores local.
        self._lakes = [(g["xMin"], g["xMin"]+(g["cols"]-1)*g["step"],
                        g["zMin"], g["zMin"]+(g["rows"]-1)*g["step"],
                        g["waterReviewY"]) for g, _ in self.grids
                       if g.get("waterReviewY") is not None]
        self.bridges = []
        self._bridge_index = defaultdict(list)
        self.strip = DeckStrip(data["obsidian"]) if data.get("obsidian") else None
        self.approaches = tuple(Approach(p) for p in data.get("deckApproach", {}).values())
        self.objects = defaultdict(list)
        for f in data.get("features", []):
            poly = f["polygon"]
            box = _bounds(poly)
            if f["kind"] == "bridge":
                entry = box, poly, f.get("outlineOnly", False), f.get("id")
                self.bridges.append(entry)
                # A whole world of unrelated bridges shouldn't be tested
                # per steering sample. Include a one-unit full sweep halo.
                for i in range(math.floor((box[0][0]-1)/32), math.floor((box[0][1]+1)/32)+1):
                    for j in range(math.floor((box[1][0]-1)/32), math.floor((box[1][1]+1)/32)+1):
                        self._bridge_index[i,j].append(entry)
            elif f["kind"] in ("building", "rock", "bound") or f["name"].lower().startswith("fence"):
                for i in range(math.floor((box[0][0]-1)/8), math.floor((box[0][1]+1)/8)+1):
                    for j in range(math.floor((box[1][0]-1)/8), math.floor((box[1][1]+1)/8)+1):
                        self.objects[i,j].append((box, f))
        self.faces = []
        self.deck = None
        self.structures = defaultdict(list)
        mesh = data.get("bridgeMesh")
        if mesh and data.get("deck"):
            self.deck = data["deck"]
            self.faces = [(_bounds(t), t) for t in self.deck["triangles"]]
            surface = {tuple(map(tuple,t)) for _, t in self.faces}
            for body in mesh["bodies"]:
                for index, indices in enumerate(body["faces"]):
                    face = tuple(tuple(body["vertices"][i]) for i in indices)
                    if body["offset"] == 31472 and face in surface:
                        surface.remove(face)
                        continue
                    box = _bounds(face)
                    for i in range(math.floor(box[0][0]-1), math.floor(box[0][1]+1)+1):
                        self.structures[i].append((box, face, body["offset"], index))
            if surface:
                raise TraceError("deck selection does not match structural mesh")

        # A projected tree outline can include branches well above the
        # actor's head. Index the *body* bounds first, then fetch individual
        # triangles only on a near approach. Repeated steps in the same
        # trail share that work. A UI trunk outline is never a solid here.
        self.trees = defaultdict(list)
        self.tree_faces = OrderedDict()
        for body in (data.get("treeMesh") or {}).get("bodies", ()):
            bounds = _bounds(body["vertices"])
            # A sweep travels at most 1.01 units. From its midpoint the
            # 0.35-unit envelope therefore fits within a one-unit halo.
            for i in range(math.floor((bounds[0][0]-1)/8), math.floor((bounds[0][1]+1)/8)+1):
                for j in range(math.floor((bounds[2][0]-1)/8), math.floor((bounds[2][1]+1)/8)+1):
                    self.trees[i,j].append((bounds, body))

    @staticmethod
    def _identity(data):
        return tuple(data.get(k) for k in ("mapSha256","treeSha256","boundsSha256",
                                           "waterReviewY",*SURVEY_KEYS))

    def matches(self, data):
        """Only reuse a prepared index for its original, unmodified map snapshot."""
        return self._source is data and self._pins == self._identity(data)

    def _index_grids(self):
        # Preserve input priority on seams. Include both the minimum and
        # maximum vertices, even when a tile ends at an exact multiple.
        lookup = defaultdict(list)
        budget = 4096
        for grid, holes in self.grids:
            x, z, step = grid["xMin"], grid["zMin"], grid["step"]
            a, b = math.floor(x/256), math.floor(z/256)
            c = math.floor((x+(grid["cols"]-1)*step)/256)
            d = math.floor((z+(grid["rows"]-1)*step)/256)
            budget -= (c-a+1)*(d-b+1)
            if budget < 0:
                return None  # Very coarse generic grids use the original scan.
            for i in range(a, c+1):
                for j in range(b, d+1):
                    lookup[i,j].append((grid, holes))
        return lookup

    def _tree_contact(self, x, z, box):
        """Find a tree face touching the swept XYZ volume, including low limbs.

        Use the same conservative rectangular sweep and foot allowance
        as the bridge. Source meshes can be open. Never fill the volume
        between disconnected faces, or assume the full crown is a trunk.
        """
        def overlaps(bounds):
            return all(lo <= b and hi >= a for (lo,hi),(a,b) in zip(bounds, box))

        for bounds, body in self.trees.get((math.floor(x/8),math.floor(z/8)), ()):
            if not overlaps(bounds):
                continue
            key = body["id"]
            if key not in self.tree_faces:
                triangles = (tuple(body["vertices"][i] for i in indices) for indices in body["faces"])
                self.tree_faces[key] = [(_bounds(face), face) for face in triangles]
                if len(self.tree_faces) > 128:
                    self.tree_faces.popitem(last=False)
            else:
                self.tree_faces.move_to_end(key)
            if any(overlaps(bb) and _intersects(face, box) for bb, face in self.tree_faces[key]):
                # The recovery planner recognizes this prefix and can
                # search for a supported way around the obstruction.
                raise TraceError("mapped obstacle tree " + key)

    @property
    def bridge_bounds(self):
        """Projected bridge footprints excluded from forward shortcuts."""
        return tuple(entry[0] for entry in self.bridges)

    def terrain(self, x, z):
        """Exact source triangle height, retaining missing cells."""
        candidates = self.grids if self._near is None else self._near.get(
            (math.floor(x/256), math.floor(z/256)), ())
        for g, holes in candidates:
            u, v = (x-g["xMin"])/g["step"], (z-g["zMin"])/g["step"]
            w, h = g["cols"], g["rows"]
            if not (0 <= u <= w-1 and 0 <= v <= h-1):
                continue
            i, j = min(int(u), w-2), min(int(v), h-2)
            if j*(w-1)+i in holes:
                continue
            k = i+j*w
            a,b,c,d = (g["heights"][k+t] for t in (0,1,w,w+1))
            if None in (a,b,c,d):
                continue
            u, v = u-i, v-j
            share = max(0.,u+v-1) if (i+j)&1 else min(u,v)
            return a+(b-a)*u+(c-a)*v+(a-b-c+d)*share
        return None

    def _deck_y(self, x, z):
        for box, (p,q,r) in self.faces:
            if not _inside(x,z,box,1e-8):
                continue
            u,v = q[0]-p[0],q[2]-p[2]
            a,b = r[0]-p[0],r[2]-p[2]
            det = u*b-v*a
            s,t = ((x-p[0])*b-(z-p[2])*a)/det, (u*(z-p[2])-v*(x-p[0]))/det
            if min(s,t,1-s-t) >= -1e-8:
                return p[1]+s*(q[1]-p[1])+t*(r[1]-p[1])
        return None

    def height_at(self, x, z):
        # Resolve the actual walking layer before comparing to the local
        # water reference. The bed beneath a supported deck is irrelevant.
        y = self._floor(x, z)
        if self._low(x, z, y):
            return None
        return y

    def _low(self, x, z, y):
        """Apply the more restrictive threshold on a shared lake edge."""
        if y is None:
            return False
        if self.water_review_y is not None and y <= self.water_review_y:
            return True
        for left, right, top, bottom, level in self._lakes:
            if y <= level and left <= x <= right and top <= z <= bottom:
                return True
        return False

    def possible_water(self, x, z):
        return self._low(x, z, self._floor(x, z))

    def _floor(self, x, z):
        ground = self.terrain(x,z)
        on_strip = self.strip and self.strip.covers(x, z)
        crossing = False
        for box, poly, outline_only, key in self._bridge_index.get((math.floor(x/32),math.floor(z/32)), ()):
            if _inside(x,z,box) and _near_polygon(x,z,poly,1e-8):
                if on_strip and key in self.strip.proxies:
                    continue
                if any(key in p.proxies and p.covers(x,z) for p in self.approaches):
                    continue
                if outline_only:
                    return None
                crossing = True
        if on_strip:
            if crossing or ground is None:
                return None
            y = self.strip.height(x,z)
            return ground if y is None else max(y,ground)
        if not crossing:
            return ground
        if not self.deck or ground is None:
            return None
        a,b = self.deck["center"][0], self.deck["center"][-1]
        t = (x-a[0])/(b[0]-a[0])
        # The ridge trial has only .152 units of spare separation at
        # the nearest moving bounds. Do not grant the full guide width.
        if abs(z-a[2]-t*(b[2]-a[2])) > .12:
            return None
        y = self._deck_y(x,z)
        if y is None:
            return ground if t < .001 or t > .999 else None
        return max(y,ground)

    def _cuts(self, a, b):
        """Split chords at grid edges, diagonals and projected deck edges."""
        x,z = a[0],a[2]
        dx,dz = b[0]-x,b[2]-z
        if math.hypot(dx,dz) > 2048:
            raise TraceError("surface leg too long")
        cuts = {0.,1.}
        for g in self._lattices.values():
            h = g["step"]
            u,v = x-g["xMin"],z-g["zMin"]
            for start, delta in ((u,dx),(v,dz),(u+v,dx+dz),(u-v,dx-dz)):
                if abs(delta) < 1e-9:
                    continue
                lo,hi = sorted((start,start+delta))
                for k in range(math.floor(lo/h)+1, math.ceil(hi/h)):
                    cuts.add((k*h-start)/delta)
        mx, mz, reach = x+dx/2, z+dz/2, math.hypot(dx,dz)/2
        if self.strip:
            self.strip.cuts(a,b,cuts,self.terrain)
        sources = (self._bridge_index.get((math.floor(mx/32),math.floor(mz/32)), ())
                   if reach <= 1 else self.bridges)
        near = [(poly, only) for box, poly, only, _ in sources if _inside(mx,mz,box,reach)]
        if not near:
            return sorted(t for t in cuts if 0<=t<=1)
        deck_near = any(not only for _, only in near)
        faces = [f for _,f in self.faces] if deck_near else []
        for face in faces+[[(x,0,z) for x,z in p] for p,_ in near]:
            for p,q in pairwise([*face,face[0]]):
                u,v = q[0]-p[0],q[2]-p[2]
                det = dx*v-dz*u
                if abs(det)<1e-10:
                    continue
                t = ((p[0]-x)*v-(p[2]-z)*u)/det
                s = ((p[0]-x)*dz-(p[2]-z)*dx)/det
                if 0<t<1 and 0<=s<=1:
                    cuts.add(t)
        if not deck_near:
            return sorted(cuts)
        # Both planes are linear between edge cuts. Their intersection
        # is the actual bank/deck handover, slightly inside each tip.
        previous = None
        for t in sorted(cuts):
            u,v = x+t*dx,z+t*dz
            ground,deck = self.terrain(u,v), self._deck_y(u,v)
            gap = None if ground is None or deck is None else deck-ground
            if previous is not None and gap is not None and previous*gap < 0:
                cuts.add(start+(t-start)*previous/(previous-gap))
            previous,start = gap,t
        return sorted(t for t in cuts if 0<=t<=1)

    def profile(self, guides):
        """Preserve guide coordinates and reject holes or wrong-height layers."""
        out = [tuple(guides[0])]
        for a,b in pairwise(guides):
            dx,dz = b[0]-a[0],b[2]-a[2]
            for t,v in pairwise(self._cuts(a,b)):
                x,z = a[0]+t*dx,a[2]+t*dz
                y = self.height_at(x,z)
                mid = a[0]+(v+t)*dx/2, a[2]+(v+t)*dz/2
                if y is None or self.height_at(*mid) is None:
                    if self.possible_water(x,z) or self.possible_water(*mid):
                        raise TraceError("possible-water")
                    raise TraceError("unsupported-surface")
                if not t and abs(a[1]-y) > .1:
                    raise TraceError("wrong-surface-height")
                if min(math.dist(p[::2],(x,z)) for p in (out[-1],b)) > 1e-5:
                    out.append((x,y,z))
                if len(out)>4096:
                    raise TraceError("surface profile too long")
            end = self.height_at(b[0],b[2])
            if end is None and self.possible_water(b[0], b[2]):
                raise TraceError("possible-water")
            if end is None or abs(end-b[1]) > .1:
                raise TraceError("wrong-surface-height")
            out.append(tuple(b))
        return out

    def validate_footprint(self, a, b):
        """Extra dry-ground requirement for a published adventure trail.

        Call alongside validate_sweep, including on the actual steering
        steps. A bank or a bridge outline cannot grant terrain under the
        whole body. Deliberate Guardian deck journeys use their own model.
        """
        if not math.hypot(b[0]-a[0], b[2]-a[2]) <= 1.01:
            raise TraceError("oversize ground footprint")
        self._ground_width(a, b, walking_deck=False)

    def validate_motion(self, a, b):
        """Use survey-width checks on actual movement in the offline editor.

        Retain the original sweep as the first authority on floor, slope,
        tree and deck contact. A new or edited plan gets the same bank and
        missing-edge protection as a checked ground trail. Older maps do
        not necessarily have the common lattice required for this test.
        """
        self.validate_sweep(a,b)
        if self._source.get("adventureSha256"):
            self._ground_width(a, b, walking_deck=True)

    def _approach(self, x, z, a, b):
        """Use dry structure tests only outside the measured deck.

        At each bank a sweep can fit both surveys. The surveyed deck
        distinguishes the walking surface from walls and rails, whereas
        a dry-only sweep must treat the same floor triangles as solid.
        """
        if not self.approaches:
            return None
        dx,dz = abs(a[0]-b[0])*.5,abs(a[2]-b[2])*.5
        if self.strip and self.strip.covers(x,z,dx+self.strip.PAD,dz+self.strip.PAD):
            return None
        for p in self.approaches:
            if p.covers(x,z,dx,dz):
                return p
        return None

    def _ground_width(self, a, b, *, walking_deck):
        """Screen the body at the shore, even if only a corner touches.

        A verified structural crossing has its own floor. Do not compare
        that deck to the riverbed. Its exception never applies to a second
        overlapping outline, nor to a ground-only trail check.
        """
        x, z = (a[0]+b[0])/2, (a[2]+b[2])/2
        # .35*sqrt(2)+1.01/2 < 1.01. The actual rectangle's farthest
        # corner is < 1, within the bridge index's one-unit halo.
        pad = math.hypot(.35+abs(b[0]-a[0])/2, .35+abs(b[2]-a[2])/2)
        deck_contact = False
        approach = self._approach(x,z,a,b)
        on_strip = self.strip and not approach and self.strip.sweep(a,b)
        if on_strip and not walking_deck:
            raise TraceError("bridge-near-ground-trail")
        for box, polygon, outline, key in self._bridge_index.get((math.floor(x/32),math.floor(z/32)), ()):
            if _inside(x,z,box,pad) and _near_polygon(x,z,polygon,pad):
                if on_strip and key in self.strip.proxies:
                    continue
                if approach and key in approach.proxies:
                    continue
                if outline or not walking_deck or not self.faces:
                    raise TraceError("bridge-near-ground-trail")
                deck_contact = True
        if not deck_contact and not on_strip:
            if self._margin is None:
                self._margin = GroundMargin(self.grids, self._near, self._lattices, self.water_review_y)
            self._margin.check(a,b)

    def validate_sweep(self, a, b):
        """Check support, local grade and structural clearance on the actual step.

        Steering may cut inside a bend. A valid centerline profile cannot
        certify those off-line triangles. Compare successive support samples
        on each grid or deck face, independently of the actor's height error.
        """
        if math.dist(a[::2],b[::2]) > 1.01:
            raise TraceError("oversize movement sweep")
        heights = [a[1],b[1]]
        dx,dz = b[0]-a[0],b[2]-a[2]
        steep = False
        for left,right in pairwise(self._cuts(a,b)):
            previous = None
            for t in (left,(left+right)/2,right):
                x,z = a[0]+t*dx,a[2]+t*dz
                y = self.height_at(x,z)
                if y is None and self.possible_water(x,z):
                    raise TraceError("possible-water")
                if y is None or not math.isfinite(y) or abs(y-a[1]-t*(b[1]-a[1])) > .1:
                    raise TraceError("unsupported movement sweep")
                if previous is not None:
                    u,h,v = previous
                    # Do not drop short cuts or divide by a near-zero run.
                    # At the inclusive 50% limit allow only roundoff from
                    # the two interpolated heights, in source Y units.
                    rounding = 8*math.ulp(max(1.,abs(y),abs(h)))
                    if abs(y-h) > .5*math.hypot(x-u,z-v) + rounding:
                        steep = True
                previous = x,y,z
                heights.append(y)
        # Missing ground or inconsistent height still takes priority.
        if steep:
            raise TraceError("excessive-sweep-grade")
        x,z = (a[0]+b[0])/2,(a[2]+b[2])/2
        pad = .35+math.dist(a[::2],b[::2])/2
        low, high = min(heights)+.05,max(heights)+2.
        approach = self._approach(x,z,a,b)
        on_strip = self.strip and not approach and self.strip.sweep(a,b)
        if on_strip or approach:
            # Retain source-face contact even on dry cells where the top
            # of a structure sits underneath the floor. A sloping sweep
            # can bring the lower edge of the movement box near a face.
            expanded = [(min(a[k],b[k])-.401, max(a[k],b[k])+.401) for k in (0,2)]
            expanded.insert(1,(low-.051,high+.051))
            walls = approach.walls if approach else self.strip.sides
            if any(_intersects(f, expanded) for f in walls.get(math.floor(z), ())):
                raise TraceError("obsidian bridge obstruction")
        for bounds,f in self.objects.get((math.floor(x/8),math.floor(z/8)), ()):
            if approach and f.get("id") in approach.proxies:
                continue
            if on_strip and f.get("id") in self.strip.proxies:
                continue
            if (f["ymax"]>=low and f["ymin"]<=high and _inside(x,z,bounds,pad)
                    and _near_polygon(x,z,f["polygon"],pad)):
                raise TraceError("mapped obstacle "+f["name"])
        box = [(min(a[k],b[k])-.35,max(a[k],b[k])+.35) for k in (0,2)]
        box.insert(1,(low,high))
        if self.trees:
            self._tree_contact(x,z,box)
        for bounds,face,body,index in self.structures.get(math.floor(x), ()):
            if any(c>v or d<u for (c,d),(u,v) in zip(bounds,box)):
                continue
            if _intersects(face,box):
                raise TraceError(f"bridge obstruction {body}/{index}")
