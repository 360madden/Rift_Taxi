"""Ground-only margin checks for offline survey trails.

A centerline can step along a bank with one corner in the lake. Extend
each movement box .35 XZ units on all sides, as for tree collisions, and
require dry triangles throughout. This is an extra conservative screen on
the authored ground trails. It cannot provide a deck or infer the extent
of a decorative pond. No files, game state or surface reconstruction.
"""
from functools import lru_cache
import math

from .contracts import TraceError


def _minimum(cell, u0, u1, v0, v1):
    """Lowest Y inside a closed rectangle clipped to one source cell.

    Both triangles have affine height. All extrema lie on the rectangle
    corners or where the shared diagonal enters/leaves the rectangle. On
    odd parity the diagonal is u+v=1, elsewhere it is u=v.
    """
    a, b, c, d, odd = cell

    def value(u, v):
        share = max(0., u+v-1) if odd else min(u,v)
        return a+(b-a)*u+(c-a)*v+(a-b-c+d)*share

    low = min(value(u0,v0),value(u1,v0),value(u0,v1),value(u1,v1))
    left = max(u0, 1-v1 if odd else v0)
    right = min(u1, 1-v0 if odd else v1)
    if left <= right:
        low = min(low, value(left,1-left if odd else left), value(right,1-right if odd else right))
    return low


class GroundMargin:
    """Small per-surface cell cache shared by A* and sampled motion.

    The callback captures grid tables only. It never holds a RouteSurface
    or an application-wide index alive. Regular cells cache just True.
    Check the clipped portion only for cells touching a water threshold.
    """

    def __init__(self, grids, index, lattices, default_level):
        if len(lattices) != 1:
            raise TraceError("expected one ground lattice")
        step, x0, z0 = next(iter(lattices))
        if not math.isfinite(step) or step < 1.:
            raise TraceError("unsupported ground spacing")
        self.step, self.x0, self.z0 = step, x0, z0
        # A shared edge uses the higher threshold whichever tile supplies
        # the height. Keep closed tile extents in lattice coordinates, so
        # a raised lake level cannot flood a strip outside that tile.
        lakes = []
        for g,_ in grids:
            level = g.get("waterReviewY")
            if level is not None and (default_level is None or level > default_level):
                left, top = (g["xMin"]-x0)/step, (g["zMin"]-z0)/step
                lakes.append((level,left,top,left+g["cols"]-1,top+g["rows"]-1))
        highest = max((row[0] for row in lakes), default=default_level)

        @lru_cache(maxsize=16384)
        def cell(i, j):
            # Resolve ownership by interior point. A seam vertex alone
            # cannot authorize any part of a missing neighboring square.
            x, z = x0+(i+.5)*step, z0+(j+.5)*step
            choices = grids if index is None else index.get((math.floor(x/256),math.floor(z/256)), ())
            for g, holes in choices:
                col = math.floor((x-g["xMin"])/step)
                row = math.floor((z-g["zMin"])/step)
                width = g["cols"]
                if not (0 <= col < width-1 and 0 <= row < g["rows"]-1):
                    continue
                if row*(width-1)+col in holes:
                    continue
                k = col+row*width
                values = tuple(g["heights"][k+t] for t in (0,1,width,width+1))
                if any(v is None or not math.isfinite(v) for v in values):
                    continue
                low = min(values)
                if highest is None or low > highest+1e-8:
                    return True
                checks = []
                if default_level is not None and low <= default_level+1e-8:
                    checks.append((default_level,0.,0.,1.,1.))
                for level,left,top,right,bottom in lakes:
                    if low <= level+1e-8 and left <= i+1 and i <= right and top <= j+1 and j <= bottom:
                        checks.append((level,max(0.,left-i),max(0.,top-j),min(1.,right-i),min(1.,bottom-j)))
                if not checks:
                    return True
                return (*values,(col+row)&1), checks
            return None

        self.cell = cell

    def check(self, a, b):
        """Inspect the complete box of a caller-bounded one-unit step."""
        x1 = (min(a[0],b[0])-.35-self.x0)/self.step
        x2 = (max(a[0],b[0])+.35-self.x0)/self.step
        z1 = (min(a[2],b[2])-.35-self.z0)/self.step
        z2 = (max(a[2],b[2])+.35-self.z0)/self.step
        # Include grazing at the exact boundary. This matches the actor
        # box and preserves the higher cutoff at a shared shoreline.
        for i in range(math.ceil(x1)-1, math.floor(x2)+1):
            for j in range(math.ceil(z1)-1, math.floor(z2)+1):
                cell = self.cell(i,j)
                if cell is True:
                    continue
                if cell is None:
                    raise TraceError("unsupported terrain edge")
                heights, checks = cell
                for level,left,top,right,bottom in checks:
                    u0,u1 = max(left,x1-i), min(right,x2-i)
                    v0,v1 = max(top,z1-j), min(bottom,z2-j)
                    if u0 <= u1 and v0 <= v1 and _minimum(heights,u0,u1,v0,v1) <= level+1e-8:
                        raise TraceError("possible-water")
