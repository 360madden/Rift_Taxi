"""Local numerical geometry shared by IA sight and offline field checks.

All functions are pure. Unitless source XYZ has vertical Y. XZ is the
horizontal projection. Surface.touches clips a triangle to a swept body
band. It does not measure ray depth. Use Scene.predict for spell lines.
No map files, process access, input, pathfinding or client authority.
"""
from __future__ import annotations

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


def _tiles(a, b, margin):
    """Yield the two-unit cells touched by a conservative swept rectangle."""
    for i in range(math.floor((min(a[0], b[0])-margin)/2), math.floor((max(a[0], b[0])+margin)/2)+1):
        for j in range(math.floor((min(a[1], b[1])-margin)/2), math.floor((max(a[1], b[1])+margin)/2)+1):
            yield 2*i, 2*j
