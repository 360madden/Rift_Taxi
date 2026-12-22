"""Local surface queries for the offline Watch simulator, in source XYZ.

No files, game or input access. Test a sampled footprint against indexed
triangles and conservative cylinder-core boxes. This is a model of available
surfaces, not continuous collision detection or native Havok simulation.
"""
from collections import defaultdict
from math import floor, hypot

RADIUS = .40
HEIGHT = 1.80
STEP = .30
# A one-unit cell is slightly wider than a footprint. Smaller cells
# shorten each of the five floor scans without changing probe locations.
CELL = 1.


class Blocked(Exception):
    """A motion sample lacks support or intersects model geometry."""


def clip(poly, height, above):
    """Clip a convex 3D face against one horizontal character boundary."""
    result = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        inside_a = a[1] >= height if above else a[1] <= height
        inside_b = b[1] >= height if above else b[1] <= height
        if inside_a:
            result.append(a)
        if inside_a != inside_b:
            t = (height-a[1]) / (b[1]-a[1])
            result.append(tuple(i+t*(j-i) for i, j in zip(a, b)))
    return result


def overlaps(poly, x, z):
    """Circle vs convex projection, including edge-on vertical wall faces."""
    left = right = False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        u, v = b[0]-a[0], b[2]-a[2]
        dx, dz = x-a[0], z-a[2]
        length2 = u*u + v*v
        t = min(1., max(0., (u*dx+v*dz)/length2)) if length2 else 0.
        if hypot(dx-u*t, dz-v*t) <= RADIUS:
            return True
        cross = u*dz-v*dx
        left |= cross > 0
        right |= cross < 0
    return left != right


class Surface:
    """Keep the original body name on every support and obstruction."""

    def __init__(self, course):
        self.boxes = course["boxes"]
        self.bounds = course["bounds"]
        self.cells = defaultdict(list)
        for name, faces in course["meshes"].items():
            for tri in faces:
                a, b, c = tri
                u, v, w = (b[i]-a[i] for i in range(3))
                s, t, r = (c[i]-a[i] for i in range(3))
                det = u*r-w*s
                # Upward winding, slope <= 45 degrees. Walls and ceilings
                # are still indexed even when they cannot supply a floor.
                plane = None
                if det < -1e-10 and hypot(v*r-w*t, u*t-v*s) <= -det:
                    plane = (u, v, w, s, t, r, det)
                lo = tuple(map(min, zip(*tri)))
                hi = tuple(map(max, zip(*tri)))
                # Inflate buckets to include every footprint probe at seams.
                def span(i):
                    return range(floor((lo[i]-RADIUS)/CELL), floor((hi[i]+RADIUS)/CELL)+1)
                for i in span(0):
                    for j in span(2):
                        self.cells[i, j].append((lo, hi, name, tri, plane))

    @staticmethod
    def support(rows, x, y, z):
        """Choose the highest step-reachable floor. Never snap down a cliff."""
        best = None
        for lo, hi, name, tri, plane in rows:
            if not plane or not (lo[0] <= x <= hi[0] and lo[2] <= z <= hi[2]):
                continue
            u, v, w, s, t, r, det = plane
            a = tri[0]
            dx, dz = x-a[0], z-a[2]
            f, g = (dx*r-dz*s)/det, (dz*u-dx*w)/det
            if f < -1e-8 or g < -1e-8 or 1-f-g < -1e-8:
                continue
            h = a[1]+v*f+t*g
            if abs(y-h) <= STEP and (best is None or h > best[0]):
                best = h, name
        if best is None:
            raise Blocked("no-support")
        return best

    def stand(self, x, y, z):
        """Return floor height and body name or reject this discrete pose."""
        low, high = self.bounds
        if not (low[0]+RADIUS <= x <= high[0]-RADIUS and
                low[2]+RADIUS <= z <= high[2]-RADIUS):
            raise Blocked("outside-course")
        rows = self.cells.get((floor(x/CELL), floor(z/CELL)), ())
        h, name = self.support(rows, x, y, z)
        if h < low[1] or h+HEIGHT > high[1]:
            raise Blocked("outside-course")
        for dx, dz in ((RADIUS, 0), (-RADIUS, 0), (0, RADIUS), (0, -RADIUS)):
            self.support(rows, x+dx, h, z+dz)
        for body, (lo, hi) in self.boxes.items():
            # The cylinder cannot touch a box beyond its radius on
            # either axis. Retain the circular test at corners.
            if (lo[0]-x > RADIUS or x-hi[0] > RADIUS
                    or lo[2]-z > RADIUS or z-hi[2] > RADIUS):
                continue
            if hi[1] > h+STEP and lo[1] < h+HEIGHT and hypot(
                    max(lo[0]-x, 0, x-hi[0]), max(lo[2]-z, 0, z-hi[2])) <= RADIUS:
                raise Blocked(body)
        for lo, hi, body, tri, _ in rows:
            if (hi[1] <= h+STEP or lo[1] >= h+HEIGHT or
                    hi[0] < x-RADIUS or lo[0] > x+RADIUS or
                    hi[2] < z-RADIUS or lo[2] > z+RADIUS):
                continue
            slab = clip(clip(tri, h+STEP, True), h+HEIGHT, False)
            if overlaps(slab, x, z):
                raise Blocked(body)
        return h, name
