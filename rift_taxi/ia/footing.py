"""Whole-footprint floor check for offline Instant Adventure room rehearsals.

LevelFloor receives selected world-space floor triangles (XYZ, Y up) from
one reviewed room. No file reads, map decoding, game calls or input. This
is an extra reason to reject a passage. A filled projection cannot establish
step continuity, identify a live platform or override an unsupported edge.
"""
from __future__ import annotations

import math

from .geometry import Surface, XYZ, XZ, _clip, _side, _touches
from .sight import _intersection

# Match the 0.55 m approach body with an extra 20 cm around the feet.
_RADIUS = .75


def _valid(p: XYZ) -> bool:
    """Keep clipping in the local world range and reject NaN and overflow."""
    return len(p) == 3 and all(type(v) in (int, float) and abs(v) <= 100_000 for v in p)


def _area(points: list[XZ]) -> float:
    """Twice the signed area using a local origin for small, distant features."""
    return math.fsum(_side(points[0], a, b) for a, b in zip(points[1:], points[2:]))


def _split(poly, a, b):
    """Partition one convex XZ polygon on the directed line through a and b."""
    left, right = [], []
    p = poly[-1]
    d = _side(a, b, p)
    for q in poly:
        e = _side(a, b, q)
        if (d < 0 < e) or (e < 0 < d):
            t = d/(d-e)
            cut = (p[0]+t*(q[0]-p[0]), p[1]+t*(q[1]-p[1]))
            left.append(cut)
            right.append(cut)
        if e >= 0:
            left.append(q)
        if e <= 0:
            right.append(q)
        p, d = q, e
    return left, right


def _subtract(poly, face):
    """Keep only convex pieces outside a counter-clockwise support polygon.

    Points outside any one edge cannot be in the face. Only the inside
    piece needs testing against the next edge. On a miss keep the original
    polygon to avoid fragmenting the remaining search needlessly.
    """
    outside = []
    inside = poly
    for a, b in zip(face[-1:]+face, face):
        if a == b:
            continue
        inside, rest = _split(inside, a, b)
        if len(inside) < 3 or _area(inside) <= 1e-12:
            return [poly]
        if len(rest) >= 3 and _area(rest) > 1e-12:
            outside.append(rest)
    return outside


def _upward(face: Surface) -> bool:
    """Use the signed world normal. A ceiling cannot support an approach."""
    a, b, c = face.points
    x, y, z = (v-u for u, v in zip(a, b))
    i, j, k = (v-u for u, v in zip(a, c))
    up = z*i-x*k
    return up > 0 and math.hypot(y*k-z*j, x*j-y*i) <= .45*up


class LevelFloor:
    """Additional coverage evidence for short passages in a level room."""

    def __init__(self, faces: tuple[Surface, ...], *, work_limit: int = 4096):
        if type(work_limit) is not int or not 1 <= work_limit <= 4096:
            raise ValueError("invalid floor work limit")
        if len(faces) > 4096 or any(f.box_bound or not all(map(_valid, f.points)) for f in faces):
            raise ValueError("floor requires world-space triangles")
        self._limit = work_limit
        self.faces = tuple(f for f in faces if _upward(f))

    def heights(self, p: XYZ) -> tuple[float, ...]:
        """Return all local upward heights under the feet for a separate
        grounding check. A numerically ambiguous ray supplies no witness.
        """
        if not _valid(p):
            return ()
        x, y, z = p
        result = []
        for surface in self.faces:
            hit = _intersection((x, y-.5, z), (0., 1., 0.), surface)
            if hit is not None:
                if hit < 0:
                    return ()
                result.append(y-.5+hit)
        return tuple(result)

    def covers(self, start: XYZ, end: XYZ, *, stair: bool = False) -> bool:
        """Check the continuous swept disk, including both circular caps.

        Start with a rectangle larger than the sweep. After subtracting
        each floor polygon, discard parts away from the actual sweep.
        This also handles a stationary disk at an interaction position.
        """
        if type(stair) is not bool or not _valid(start) or not _valid(end):
            return False
        y = (start[1]+end[1])/2
        a, b = (start[0], start[2]), (end[0], end[2])
        rise = end[1]-start[1]
        if stair:
            span = math.dist(a, b)
            if not 0 < abs(rise) <= .45*span:
                return False
            dx, dz = (b[0]-a[0])/span, (b[1]-a[1])/span
            grade = rise/span
        elif abs(rise) > .2:
            return False
        x, z = min(a[0], b[0])-1., min(a[1], b[1])-1.
        u, v = max(a[0], b[0])+1., max(a[1], b[1])+1.
        gaps = [[(x, z), (u, z), (u, v), (x, v)]]
        candidates = []
        for surface in self.faces:
            left, low, near, right, high, far = surface.bounds
            if right < x or left > u or far < z or near > v:
                continue
            # Clip in XYZ first. A sloping triangle can contribute to only
            # part of the footprint even when its XZ bounds enclose it.
            piece = surface.points
            if stair:
                # Flatten relative to the line through both landings.
                # This affine shear preserves XZ and the triangle edges.
                # A flat floor several metres below cannot bridge a hole.
                piece = [(px, py+rise/2-grade*((px-a[0])*dx+(pz-a[1])*dz), pz)
                         for px, py, pz in piece]
                low, high = min(p[1] for p in piece), max(p[1] for p in piece)
            if low > y+.5 or high < y-.5:
                continue
            if low < y-.5:
                piece = _clip(piece, y-.5, 1)
            if piece and high > y+.5:
                piece = _clip(piece, y+.5, -1)
            if len(piece) < 3:
                continue
            face = [(p[0], p[2]) for p in reversed(piece)]
            area = _area(face)
            if area > 1e-12:
                candidates.append((area, face))
        # Cover the largest patches first to avoid splitting the same
        # region for each small detail on top of an already filled deck.
        work = self._limit
        for _, face in sorted(candidates, reverse=True):
            # Count polygon pairs instead of elapsed time so the same
            # budget gives identical decisions during a busy replay.
            work -= len(gaps)
            if work < 0:
                return False
            gaps = [part for poly in gaps for part in _subtract(poly, face)
                    if _touches(part, a, b, _RADIUS)]
            if not gaps:
                return True
        return False
