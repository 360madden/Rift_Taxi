"""A bounded second bridge surface for the offline terrain worker.

DeckStrip consumes only a pinned local supplement, never a saved plan.
Rows delimit regions of support, not heights. Use the exact upward faces
inside the rows, the higher of terrain and deck at the two landfalls and
the original obstacle checks outside. No I/O or game dependency.
"""
from collections import defaultdict
from itertools import pairwise
import math

from .contracts import TraceError


def face_height(face, x, z):
    """Interpolate a source triangle, including both ends of shared edges."""
    p, q, r = face
    u, v = q[0]-p[0], q[2]-p[2]
    a, b = r[0]-p[0], r[2]-p[2]
    det = u*b-v*a
    if abs(det) < 1e-12:
        return None
    s, t = ((x-p[0])*b-(z-p[2])*a)/det, (u*(z-p[2])-v*(x-p[0]))/det
    if min(s, t, 1-s-t) >= -1e-9:
        return p[1]+s*(q[1]-p[1])+t*(r[1]-p[1])
    return None


class DeckStrip:
    # Source triangle margin is just over .05. Include it on top of the
    # movement half-width, including when a step straddles a row boundary.
    PAD = .401

    def __init__(self, layer):
        self.z = layer["z"]
        self.step = layer["step"]
        self.rows = layer["rows"]
        self.end = self.z + len(self.rows)*self.step
        self.left = min(a for a, _ in self.rows)
        self.right = max(b for _, b in self.rows)
        self.proxies = frozenset(layer["proxies"])
        self.floor = defaultdict(list)
        self.sides = defaultdict(list)
        for group, faces in ((self.floor, layer["triangles"]), (self.sides, layer["walls"])):
            for face in faces:
                zs = [p[2] for p in face]
                for j in range(math.floor(min(zs)-1), math.floor(max(zs)+1)+1):
                    group[j].append(face)

    def near(self, x, z, reach=0.):
        return (self.left-reach <= x <= self.right+reach
                and self.z-reach <= z <= self.end+reach)

    def covers(self, x, z, dx=PAD, dz=PAD):
        if (x-dx < self.left or x+dx > self.right
                or z-dz < self.z or z+dz > self.end):
            return False
        first = math.floor((z-dz-self.z)/self.step)
        last = math.ceil((z+dz-self.z)/self.step)
        return all(a <= x-dx and x+dx <= b for a, b in self.rows[first:last])

    def sweep(self, a, b):
        """Never waive a structure for a partial or diagonal crossing."""
        x, z = (a[0]+b[0])*.5, (a[2]+b[2])*.5
        if not self.near(x, z, 1):
            return False
        if self.covers(x, z, self.PAD+abs(a[0]-b[0])*.5, self.PAD+abs(a[2]-b[2])*.5):
            return True
        if any(self.covers(u, v) for u, v in ((a[0], a[2]), (b[0], b[2]), (x, z))):
            raise TraceError("outside measured deck strip")
        return False

    def height(self, x, z):
        return max((h for f in self.floor.get(math.floor(z), ())
                    if (h := face_height(f, x, z)) is not None), default=None)

    def cuts(self, a, b, cuts, terrain):
        """Add face intersections and exact exchanges of the higher floor.

        Ground is affine between the caller's lattice cuts. Intersect each
        clipped deck plane with it separately, so a triangle endpoint over
        a bank cannot introduce an artificial height between two floors.
        """
        x, z = a[0], a[2]
        dx, dz = b[0]-x, b[2]-z
        if not self.near(x+dx*.5, z+dz*.5, math.hypot(dx, dz)*.5):
            return
        lo, hi = sorted((z, b[2]))
        faces = {id(f): f for k in range(math.floor(max(lo, self.z)), math.floor(min(hi, self.end))+1)
                 for f in self.floor.get(k, ())}
        for face in faces.values():
            for p, q in pairwise([*face, face[0]]):
                u, v = q[0]-p[0], q[2]-p[2]
                det = dx*v-dz*u
                if abs(det) < 1e-12:
                    continue
                t = ((p[0]-x)*v-(p[2]-z)*u)/det
                s = ((p[0]-x)*dz-(p[2]-z)*dx)/det
                if 0 < t < 1 and -1e-9 <= s <= 1+1e-9:
                    cuts.add(t)
        for left, right in pairwise(sorted(cuts)):
            mid = (left+right)*.5
            xx, zz = x+mid*dx, z+mid*dz
            if not self.near(xx, zz):
                continue
            for f in self.floor.get(math.floor(zz), ()):
                if face_height(f, xx, zz) is None:
                    continue
                gaps = []
                for t in (left, right):
                    u, v = x+t*dx, z+t*dz
                    y, g = face_height(f, u, v), terrain(u, v)
                    if y is None or g is None:
                        break
                    gaps.append(y-g)
                if len(gaps) == 2 and gaps[0]*gaps[1] < 0:
                    cuts.add(left+(right-left)*gaps[0]/(gaps[0]-gaps[1]))
