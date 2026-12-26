"""Predict a local IA spell line using a static, partial scene.

Scene.predict takes the two observed feet in source XYZ and returns a
model estimate with its first obstruction. No camera, facing angle, game
response, ability readiness or previous miss participates in a ray.
Scene.lane separately rejects bad approach segments. Neither observation
grants input, proves ground support or certifies the server's collision.
The caller supplies immutable two-unit terrain cells and spatial bins.
There are no files, clocks, OS APIs or game calls in this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
from typing import Callable, Iterable

from .geometry import Surface, XZ, XYZ, _clip, _cuts, _side, _tiles, interpolate


@dataclass(frozen=True, slots=True)
class Cell:
    """One complete two-unit square in XZ, node order 00, 20, 02, 22.

    The exact diagonal is +1 for 00 to 22, -1 for 20 to 02. A zero
    represents an older survey retaining the corners without the split.
    """
    a: float
    b: float
    c: float
    d: float
    split: int = 0

    def heights(self, x: float, z: float) -> tuple[float, float]:
        """Both possible heights at a point in local [0,2] coordinates.

        Preserve diagonal order across a segment for grade tests. Mixing
        its low end on one diagonal with its high end on the other can
        invent a cliff over an arbitrarily short movement.
        """
        u, v = .5*x, .5*z
        plane = self.a + u*(self.b-self.a) + v*(self.c-self.a)
        bend = self.a-self.b-self.c+self.d
        first = plane + min(u, v)*bend
        second = plane + max(0., u+v-1.)*bend
        return (second if self.split < 0 else first, first if self.split > 0 else second)


@dataclass(frozen=True, slots=True)
class View:
    """Geometric evidence only. Distance is along the central ray."""
    state: str
    reason: str
    distance: float | None = None
    # A low sill can leave an opening for the center, both sides and
    # upper body. A single visible point above cover is insufficient.
    window: bool = False
    # Part of the target can be visible with little vertical clearance
    # along the centerline. Prefer a better angle on approach,
    # but do not count this as a definite block or delay self-defense.
    screened: bool = False


def _overlap(a: XYZ, delta: XYZ, bounds) -> bool:
    """Closed slab intersection on the finite segment, including parallel axes."""
    lo, hi = 0., 1.
    for axis in range(3):
        d = delta[axis]
        u, v = bounds[axis]-a[axis], bounds[axis+3]-a[axis]
        if not d:
            if u > 0 or v < 0:
                return False
        else:
            left, right = u/d, v/d
            lo, hi = max(lo, min(left, right)), min(hi, max(left, right))
            if lo > hi:
                return False
    return True


def _intersection(a: XYZ, d: XYZ, face: Surface) -> float | None:
    """Double-sided Möller–Trumbore segment fraction. -1 means ambiguous.

    Both faces on a common edge can legitimately report the same hit.
    Keep endpoints and edges, exclude the backward and infinite rays.
    A proxy bound only marks uncertainty. Likewise a coplanar triangle
    inside the segment envelope is insufficient for a definite veto.
    """
    if not _overlap(a, d, face.bounds):
        return None
    if face.box_bound:
        return -1.
    p, q, r = face.points
    ux, uy, uz = q[0]-p[0], q[1]-p[1], q[2]-p[2]
    vx, vy, vz = r[0]-p[0], r[1]-p[1], r[2]-p[2]
    dx, dy, dz = d
    hx, hy, hz = dy*vz-dz*vy, dz*vx-dx*vz, dx*vy-dy*vx
    det = ux*hx+uy*hy+uz*hz
    x, y, z = a[0]-p[0], a[1]-p[1], a[2]-p[2]
    sx, sy, sz = y*uz-z*uy, z*ux-x*uz, x*uy-y*ux
    depth = vx*sx+vy*sy+vz*sz
    if abs(det) < 1e-10:
        return -1. if abs(depth) < 1e-10 else None
    u = (x*hx+y*hy+z*hz)/det
    v = (dx*sx+dy*sy+dz*sz)/det
    t = depth/det
    if u >= -1e-9 and v >= -1e-9 and u+v <= 1.+1e-9 and -1e-9 <= t <= 1.+1e-9:
        return min(1., max(0., t))
    return None


def _shallow(face: Surface) -> bool:
    if face.box_bound or face.label == "tree":
        return False
    a, b, c = face.points
    u, v, w = b[0]-a[0], b[1]-a[1], b[2]-a[2]
    i, j, k = c[0]-a[0], c[1]-a[1], c[2]-a[2]
    area = abs(w*i-u*k)
    return area >= 1e-6 and math.hypot(v*k-w*j, u*j-v*i) <= .70*area


def _submerged_edge(a: Surface, b: Surface, rear: XZ, center: XZ, floor: float) -> bool:
    """Does the rear-to-center segment cross an exact shared edge below ground?"""
    shared = set(a.points).intersection(b.points)
    if len(shared) != 2:
        return False
    p, q = shared
    u, v = p[::2], q[::2]
    left, right = _side(rear, center, u), _side(rear, center, v)
    if left*right >= 0 or _side(u, v, rear)*_side(u, v, center) >= 0:
        return False
    return p[1]+(q[1]-p[1])*left/(left-right) < floor


def _contact(lo: float, hi: float) -> float:
    """First contact of a linear clearance with zero on a closed unit piece."""
    if lo <= 0:
        return 0.
    if hi > 0:
        return math.inf
    return lo/(lo-hi)


class Scene:
    """A bounded view of already admitted geometry, without an action channel.

    Cell and bin keys are even coordinates at the low corner, including
    on the negative side of zero. Cached values belong to this scene
    alone. No result survives a scene change.
    """
    def __init__(self, ground: Callable[[int, int], Cell | None],
                 surfaces: Callable[[int, int], Iterable[Surface]]):
        self.cell = lru_cache(8192)(ground)
        self.faces = lru_cache(8192)(lambda x, z: tuple(surfaces(x, z)))

    def floor(self, p: XZ) -> tuple[float, float] | None:
        """Return the local terrain interval, excluding holes and clipped cells."""
        x, z = 2*math.floor(p[0]/2), 2*math.floor(p[1]/2)
        if c := self.cell(x, z):
            values = c.heights(p[0]-x, p[1]-z)
            return min(values), max(values)
        return None

    def matches(self, point: XYZ) -> bool:
        """Allow survey rounding, foot offsets and small steps. Exclude decks.

        An earlier physical recording has offsets up to .32 near a raised
        platform. A broad floor interval is ambiguous on steep ground.
        """
        h = self.floor((point[0], point[2]))
        return bool(h and h[1]-h[0] <= .6 and h[0]-.55 <= point[1] <= h[1]+.55)

    def _pieces(self, a: XZ, b: XZ):
        """Split at every cell edge and both diagonals. Sample the interior.

        Heights and ray are linear on each piece. Evaluate BOTH sides of
        a shared edge with their own cell heights, including a seam.
        """
        last, p = 0., a
        for t in _cuts(a, b)[1:]:
            if t-last < 1e-12 and t != 1.:
                continue
            q = b if t == 1. else interpolate(a, b, t)
            x, z = 2*math.floor((p[0]+q[0])/4), 2*math.floor((p[1]+q[1])/4)
            c = self.cell(x, z)
            if not c:
                yield None
                return
            yield (last, t, p, q, c.heights(p[0]-x, p[1]-z), c.heights(q[0]-x, q[1]-z),
                   self.faces(x, z))
            p, last = q, t

    def _ray(self, a: XYZ, b: XYZ) -> View:
        """Compare exact finite triangle hits with the earliest terrain crossing."""
        d = b[0]-a[0], b[1]-a[1], b[2]-a[2]
        nearest, reason, uncertain = math.inf, "", ""
        seen = set()
        for piece in self._pieces(a[::2], b[::2]):
            if piece is None:
                return View("unknown", "missing terrain")
            start, end, _, _, h0, h1, faces = piece
            low, high = a[1]+d[1]*start, a[1]+d[1]*end
            # A veto must survive either split on every ambiguous cell.
            f = _contact(low-h0[0], high-h1[0])
            g = _contact(low-h0[1], high-h1[1])
            if min(f, g) <= 1.:
                if max(f, g) <= 1.:
                    t = start+(end-start)*max(f, g)
                    if t < nearest:
                        nearest, reason = t, "terrain"
                else:
                    uncertain = "terrain split"
            for face in faces:
                if face in seen:
                    continue
                seen.add(face)
                t = _intersection(a, d, face)
                if t is None:
                    continue
                if t < 0:
                    uncertain = "approximate obstacle"
                elif t < nearest:
                    nearest, reason = t, face.label
        if reason:
            return View("blocked", reason, math.dist(a, b)*nearest)
        return View("uncertain", uncertain) if uncertain else View("open", "no modeled obstruction")

    def predict(self, start: XYZ, end: XYZ, *, elevated: bool = False) -> View:
        """Test observed XYZ before predicting cover between two units.

        The nominal height of 1.2 is a model. Test lower and upper body
        points independently of camera position. Offset sideways by two
        grid increments to reject grazing contacts. One uncertain or
        contradictory sample cannot suppress an ordinary shot. Elevated
        allows a measured enemy in combat above a known cell, never an
        actor, a hypothetical firing position or a below-ground endpoint.
        """
        if not all(math.isfinite(v) for v in (*start, *end)):
            return View("unknown", "invalid coordinates")
        dx, dz = end[0]-start[0], end[2]-start[2]
        span = math.hypot(dx, dz)
        if span < .25 or math.dist(start, end) > 96.:
            return View("unknown", "outside local sight interval")
        floor = self.floor(end[::2])
        airborne = elevated and floor and end[1] > floor[1]+.55
        if not self.matches(start) or not (airborne or self.matches(end)):
            return View("unknown", "unmatched floor")
        x, y, z = start
        u, v, w = end
        first = self._ray((x, y+1.2, z), (u, v+1.2, w))
        if first.state in ("unknown", "uncertain"):
            return first
        for height, offset in ((1.65, 0.), (1.2, 2/64), (1.2, -2/64), (1., 0.)):
            sx, sz = -offset*dz/span, offset*dx/span
            check = self._ray((x+sx, y+height, z+sz), (u+sx, v+height, w+sz))
            if check.state != first.state:
                # A clear side ray after a blocked head and chest can
                # mean a hanging edge. A clear head instead needs both
                # waist and chest corroboration. Keep both predictions
                # uncertain so they never veto an emergency response.
                screened = (first.state == "blocked" and check.state == "open"
                            and self._ray((x, y+1.4, z), (u, v+1.4, w)).state == "blocked"
                            and (height == 1.2 or self._ray((x, y+1., z), (u, v+1., w)).state == "blocked"))
                window = first.state == "open" and height == 1. and check.state == "blocked"
                if window:
                    # Check halfway between the waist and chest before
                    # relying on a narrow gap over a low lip. A higher
                    # floor elsewhere must not create clearance.
                    base = min(y, self.floor((x, z))[0])
                    tip = v if airborne else min(v, floor[0])
                    mid = self._ray((x, base+1.1, z), (u, tip+1.1, w))
                    screened = mid.state == "blocked"
                    reserve = 1.2-1/64
                    # Retain space for a small settling translation when
                    # emerging from behind a post. Only shift the shooter.
                    window = mid.state == "open" and all(
                        self._ray((x-dz*r/span, base+reserve, z+dx*r/span),
                                  (u, tip+reserve, w)).state == "open"
                        for r in (0., -.18, .18))
                return View("uncertain", "partial cover", first.distance, window, screened)
        return View(first.state, first.reason, first.distance, first.state == "open")

    def footing(self, point: XYZ) -> frozenset[Surface]:
        """Recognize a small connected ramp already beneath the observed feet.

        Static platforms can sit just above the height grid. Require an
        actual downward triangle hit at the current actor, then only walk
        across shared edges of low, shallow triangles. This is local to
        one departure. No proxy, separate ledge, tree or high deck joins.
        All faces still participate in every shot.
        """
        return self._support(point, lambda face: all(self.matches(q) for q in face.points))

    def departure_lane(self, point: XYZ, end: XZ, radius: float, *, trailing: bool = False) -> bool:
        """Test a single short sweep off the ramp already beneath the actor.

        A corner *behind* the feet can disqualify an entire face for
        general routing. Here clip each triangle to the swept body and
        keep the same ±.55 height limit against every touched ground
        cell. The local set cannot be reused for pathfinding or firing.
        """
        start = point[::2]
        if not 0. < radius <= .45 or not 0. < math.dist(start, end) <= 4.:
            return False
        low, high = math.inf, -math.inf
        for key in _tiles(start, end, radius):
            cell = self.cell(*key)
            if not cell:
                return False
            low = min(low, cell.a, cell.b, cell.c, cell.d)
            high = max(high, cell.a, cell.b, cell.c, cell.d)

        def local(face: Surface) -> bool:
            # Height interpolation cannot leave the corner extrema on
            # either diagonal. Use the most restrictive limits, retaining
            # even a thin part of a high face if it enters either end cap.
            return (face.touches(start, end, radius, high-.55, low+.55)
                    and not face.touches(start, end, radius, low+.55, math.inf)
                    and not face.touches(start, end, radius, -math.inf, high-.55))

        if high-low >= 1.1:
            return False
        support = self._support(point, local)
        if (trailing and not support and low == high and low <= point[1] <= low+.13
                and radius < math.dist(start, end)):
            support = self._trailing_face(start, end, radius, low, local)
        return bool(support and self.lane(start, end, radius, support))

    def _trailing_face(self, start: XZ, end: XZ, radius: float, floor: float,
                       eligible: Callable[[Surface], bool]) -> frozenset[Surface]:
        """Prove that a single descending ramp crosses flat ground behind us.

        The rear of the body still overlaps after the center has cleared
        the seam. Require actual overlap behind us and a measured hit
        below ground at the center. No further contact after one radius.
        """
        nearby = {face for key in _tiles(start, start, radius) for face in self.faces(*key)}
        touched = {face for face in nearby if face.touches(start, start, radius, floor, floor+2.75)}
        if len(touched) != 1:
            return frozenset()
        face, = touched
        if (not _shallow(face) or any(math.dist(start, q[::2]) > 7. for q in face.points)
                or not eligible(face)):
            return frozenset()
        rise = .70*radius
        factor = radius/math.dist(start, end)
        rear, ahead = interpolate(start, end, -factor), interpolate(start, end, factor)
        if (face.touches(ahead, end, radius, floor, math.inf)
                or face.touches(start, end, radius, floor+rise, math.inf)):
            return frozenset()
        back = _intersection((rear[0], floor, rear[1]), (0., rise, 0.), face)
        feet = start[0], floor, start[1]
        down = 0., -rise, 0.
        center = _intersection(feet, down, face)
        if back is None or back <= 0:
            # An oblique departure may leave only a side of the heel
            # touching. Every exposed vertex must lie strictly behind
            # the center. By convexity every point is then receding.
            # Require the center on this same face for this test.
            dx, dz = end[0]-start[0], end[1]-start[1]
            exposed = _clip(face.points, floor, 1)
            if (center is None or not exposed or any(
                    dx*(x-start[0])+dz*(z-start[1]) >= -1e-8 for x, _, z in exposed)):
                return frozenset()
        if center is None:
            # A triangle edge can split the two hits. Only one exact
            # neighbor may establish the submerged center. It never
            # joins the exemption and still participates in collision.
            neighbors = [other for other in nearby if other.label == face.label
                         and _shallow(other) and _submerged_edge(face, other, rear, start, floor)]
            if len(neighbors) != 1 or not eligible(neighbors[0]):
                return frozenset()
            center = _intersection(feet, down, neighbors[0])
        if center is None or center <= 0:
            return frozenset()
        return frozenset(touched)

    def _support(self, point: XYZ, eligible: Callable[[Surface], bool]) -> frozenset[Surface]:
        """Flood only shallow edge neighbors of a triangle hit underfoot."""
        p = point[::2]
        if not self.matches(point) or self.lane(p, p, .45):
            return frozenset()
        nearby = {face for key in _tiles(p, p, 4.) for face in self.faces(*key)}
        if len(nearby) > 1500:
            return frozenset()
        links = {}
        support = set()
        x, y, z = point
        for face in nearby:
            if not _shallow(face):
                continue
            a, b, c = face.points
            if any(math.dist(p, q[::2]) > 7. for q in face.points) or not eligible(face):
                continue
            # A few hundredths of a unit separate the observed feet
            # from the top of the static body on a recorded ramp.
            depth = _intersection((x, y+.03, z), (0., -.16, 0.), face)
            if depth is not None and depth >= 0.:
                support.add(face)
            for edge in ((a, b), (b, c), (c, a)):
                links.setdefault(frozenset(edge), set()).add(face)
        queue = list(support)
        while queue:
            if len(support) > 48:
                return frozenset()
            a, b, c = queue.pop().points
            for edge in ((a, b), (b, c), (c, a)):
                adjacent = links[frozenset(edge)]-support
                queue.extend(adjacent)
                support.update(adjacent)
        return frozenset(support)

    def lane(self, a: XZ, b: XZ, radius: float, support=frozenset()) -> bool:
        """Reject apparent walls, high grades and gaps along a short approach.

        A flat firing line can pass above a barrier the body cannot cross.
        Use swept horizontal caps and the full 2.2-unit actor height over
        every linear piece. No inferred water, jumping or alternate floor.
        """
        return self.clearance(a, b, radius, support) is True

    def clearance(self, a: XZ, b: XZ, radius: float, support=frozenset(), *,
                  height_band: tuple[float, float] | None = None) -> bool | None:
        """True for a clear lane, False for body contact with a modeled face.

        Unknown cells, steep or uncertain ground and approximate bounds
        cannot establish either result. A planner needs positive clearance.
        A steering correction away from a wall needs actual face contact.
        A long search can additionally require every terrain piece to
        stay within a fixed Y interval, including both sides of seams.
        """
        previous = None
        for piece in self._pieces(a, b):
            if piece is None:
                return None
            _, _, p, q, h0, h1, _ = piece
            if height_band is not None:
                # Both diagonals are linear here. Check their extrema
                # and reject discontinuities between neighboring cells
                # even when each cell on its own appears level.
                if (min(*h0, *h1) < height_band[0] or max(*h0, *h1) > height_band[1]
                        or (previous and max(*previous, *h0)-min(*previous, *h0) > .40)):
                    return None
                previous = h1
            if (max(abs(h0[0]-h1[0]), abs(h0[1]-h1[1])) > .70*math.dist(p, q)+1e-8
                    or max(abs(h0[0]-h0[1]), abs(h1[0]-h1[1])) > .40):
                return None
            low, high = min(*h0, *h1), max(*h0, *h1)+2.2
            if support:
                # Keep head clearance even at the top of a raised ramp.
                high += .55
            for tile in _tiles(p, q, radius):
                if self.cell(*tile) is None:
                    return None
                for face in self.faces(*tile):
                    if support and face in support:
                        continue
                    if face.touches(p, q, radius, low, high):
                        return None if face.box_bound else False
        return True
