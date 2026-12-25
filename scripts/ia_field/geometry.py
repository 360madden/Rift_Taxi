"""Read-only numerical field for offline Instant Adventure experiments.

Field.blocked sweeps an upright actor along a straight horizontal segment.
Field.sight checks a separate line between two chest heights. Coordinates
are source XYZ (Y up), paths are XZ. Only the standard library is used.

This small model has no gravity, steps, water, decks, dynamic actors or
game physics. It treats inspection surfaces as solid on both sides and
cylinder bounds as boxes. A clear result is local to those assumptions.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math

XZ = tuple[float, float]
XYZ = tuple[float, float, float]
_EPS = 1e-9


def interpolate(a: XZ, b: XZ, t: float) -> XZ:
    return a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1])


def _crossings(first, last):
    """Fractions at strictly internal, even grid lines in either direction."""
    lo, hi = sorted((first, last))
    for line in range(2*math.floor(lo/2)+2, math.ceil(hi), 2):
        yield (line-first)/(last-first)


def _cuts(a: XZ, b: XZ):
    """Split at cell edges AND both possible exported triangle diagonals.

    Every piece then lies in a single plane. An endpoint-only test can
    otherwise miss a ridge or incorrectly interpolate across a valley.
    """
    x, z = a
    u, v = b
    return sorted({0., 1., *_crossings(x, u), *_crossings(z, v),
                   *_crossings(x+z, u+v), *_crossings(x-z, u-v)})


@dataclass
class Terrain:
    """The checked two-unit mesh from pack_planner_geometry. No gap filling."""

    heights: dict
    cells: dict

    def height(self, p: XZ) -> float | None:
        """Use the two missing corners to identify the actual diagonal."""
        x, z = p
        i, j = 2*math.floor(x/2), 2*math.floor(z/2)
        halves = self.cells.get((i, j))
        if not halves or len(halves) != 2:
            return None
        u, v = (x-i)/2, (z-j)/2
        h = self.heights
        a, b, c, d = h[i, j], h[i+2, j], h[i, j+2], h[i+2, j+2]
        # Barycentric weight of the far corner. The other three
        # weights follow from the desired X, Z and their sum of one.
        w = max(0., u+v-1.) if (0, 0) in halves else min(u, v)
        return (1.-u-v+w)*a + (u-w)*b + (v-w)*c + w*d


def _clip(points, level, sign):
    """Sutherland-Hodgman clipping of one convex face by a horizontal plane."""
    result = []
    prev = points[-1]
    for p in points:
        inside = (p[1]-level)*sign >= 0
        if inside != ((prev[1]-level)*sign >= 0):
            t = (level-prev[1])/(p[1]-prev[1])
            result.append((prev[0]+t*(p[0]-prev[0]), level, prev[2]+t*(p[2]-prev[2])))
        if inside:
            result.append(p)
        prev = p
    return result


def _side(a, b, p):
    return (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])


def _near(p, a, b, squared):
    """Closed point/segment distance test, including zero-length edges."""
    dx, dz = b[0]-a[0], b[1]-a[1]
    length = dx*dx+dz*dz
    t = ((p[0]-a[0])*dx+(p[1]-a[1])*dz)/length if length else 0.
    t = min(1., max(0., t))
    return (p[0]-a[0]-t*dx)**2+(p[1]-a[1]-t*dz)**2 <= squared


def _touches(points, a, b, r):
    """Intersect the projected polygon with a segment and two round caps.

    A vertical triangle can project to one line or point. Check distance
    even when a signed-area test alone would be ambiguous. For disjoint
    planar segments a closest pair always includes an endpoint.
    """
    previous = points[-1]
    positive = negative = False
    squared = r*r + _EPS
    for p in points:
        left = _side(previous, p, a)
        positive |= left > 0
        negative |= left < 0
        if ((left*_side(previous, p, b) < 0 and
             _side(a, b, previous)*_side(a, b, p) < 0)
                or _near(a, previous, p, squared) or _near(b, previous, p, squared)
                or _near(p, a, b, squared)):
            return True
        previous = p
    # A start strictly inside a non-degenerate face can miss every edge.
    return positive != negative


@dataclass(frozen=True)
class Surface:
    """One world-space triangle, or a conservatively filled analytic bound."""

    label: str
    points: tuple[XYZ, ...]
    box_bound: bool = False

    @classmethod
    def box(cls, label: str, low: XYZ, high: XYZ):
        return cls(label, (low, high), True)

    def __post_init__(self):
        if len(self.points) != (2 if self.box_bound else 3) or not all(
                math.isfinite(v) for point in self.points for v in point):
            raise ValueError("invalid obstacle")
        x, y, z = zip(*self.points)
        object.__setattr__(self, "bounds", (min(x), min(y), min(z), max(x), max(y), max(z)))

    def touches(self, a: XZ, b: XZ, radius: float, low: float, high: float) -> bool:
        """Clip before projection, so a branch overhead need not block a walk."""
        x, y, z, u, v, w = self.bounds
        if (v < low or y > high or max(a[0], b[0])+radius < x or min(a[0], b[0])-radius > u
                or max(a[1], b[1])+radius < z or min(a[1], b[1])-radius > w):
            return False
        if self.box_bound:
            polygon = [(x, z), (u, z), (u, w), (x, w)]
        else:
            points = self.points
            if y < low:
                points = _clip(points, low, 1)
            if points and v > high:
                points = _clip(points, high, -1)
            polygon = [(x, z) for x, _, z in points]
        return bool(polygon) and _touches(polygon, a, b, radius)


@dataclass(frozen=True)
class Prism:
    """Fill an older survey's convex footprint over its full height.

    This can falsely block a real shot or walk through the edge of a
    boulder. Keep it distinct from mesh triangles in the field receipt.
    """

    label: str
    polygon: tuple[XZ, ...]
    low: float
    high: float

    def __post_init__(self):
        x, z = zip(*self.polygon)
        if (len(x) < 3 or self.high < self.low
                or not all(map(math.isfinite, (*x, *z, self.low, self.high)))):
            raise ValueError("invalid survey outline")
        object.__setattr__(self, "bounds", (min(x), self.low, min(z), max(x), self.high, max(z)))

    def touches(self, a: XZ, b: XZ, radius: float, low: float, high: float) -> bool:
        return self.high >= low and self.low <= high and _touches(self.polygon, a, b, radius)


def _tiles(a, b, margin):
    """Yield the two-unit cells touched by a conservative swept rectangle."""
    for i in range(math.floor((min(a[0], b[0])-margin)/2), math.floor((max(a[0], b[0])+margin)/2)+1):
        for j in range(math.floor((min(a[1], b[1])-margin)/2), math.floor((max(a[1], b[1])+margin)/2)+1):
            yield 2*i, 2*j


class Field:
    """Numerical collision model. Report the first rejected piece, never snap past it."""

    # Offline hypothesis from the older build's controller measurements.
    # The test cylinder includes the end caps' corners, unlike a capsule.
    radius = .25
    height = 2.20
    max_grade = .70

    def __init__(self, terrain: Terrain, surfaces):
        self.terrain = terrain
        self.bins = defaultdict(list)
        for surface in surfaces:
            x, _, z, u, _, w = surface.bounds
            for key in _tiles((x, z), (u, w), 0.):
                self.bins[key].append(surface)

    def blocked(self, a: XZ, b: XZ, radius: float = radius) -> str | None:
        return self._check(a, b, radius, False)

    def sight(self, a: XZ, b: XZ, *, margin=0.) -> str | None:
        """Model line of effect. Only the planner adds a quantization margin."""
        return self._check(a, b, margin, True)

    def _check(self, a, b, radius, ray):
        """Use the local Y range conservatively over each linear subsegment."""
        terrain = self.terrain
        y0, y1 = terrain.height(a), terrain.height(b)
        if y0 is None or y1 is None:
            return "unknown ground"
        p, y, last = a, y0, 0.
        for t in _cuts(a, b)[1:]:
            if t-last < 1e-12 and t != 1.:
                continue
            q = b if t == 1. else interpolate(a, b, t)
            h = y1 if t == 1. else terrain.height(q)
            if h is None:
                return "unknown ground"
            if ray:
                # Both ground and projectile are linear inside the piece.
                first = y0+1.2+(y1-y0)*last
                end = y0+1.2+(y1-y0)*t
                if first-radius <= y or end-radius <= h:
                    return "terrain"
                low, high = min(first, end)-radius, max(first, end)+radius
            else:
                if abs(h-y) > self.max_grade*math.dist(p, q)+_EPS:
                    return "grade"
                low, high = min(h, y), max(h, y)+self.height
            for tile in _tiles(p, q, radius):
                if len(terrain.cells.get(tile, ())) != 2:
                    return "unknown ground"
                for face in self.bins.get(tile, ()):
                    if face.touches(p, q, radius, low, high):
                        return face.label
            p, y, last = q, h, t
        return None
