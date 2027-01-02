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

from rift_taxi.ia.geometry import (_EPS, _cuts, _tiles, _touches, Surface, XZ, XYZ,
                                   interpolate)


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
