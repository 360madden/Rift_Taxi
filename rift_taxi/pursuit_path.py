"""Offline, dry-ground movement for Instant Adventure search and pursuit.

Ground samples a prepared RouteSurface in source XYZ (Y up). Its paths
are simulated positions, not unverified guides to join with a shortcut.
A finite lattice can miss narrow passages. A failed query returns no
partial move. No game, input, files, or live collision evidence.
"""
import heapq
import math

from .adventure_search import LEASH
from .contracts import TraceError
from .corridor_follow import _xyz


# A one-unit grid gives four straight or six diagonal sweeps per edge.
# Cap popped candidates, including rejected ones, for repeatable replay.
_NEIGHBORS = tuple((i, j, math.hypot(i, j)) for i in (-1, 0, 1)
                   for j in (-1, 0, 1) if i or j)
_MAX_EDGES = 1200


class Ground:
    """A single survey snapshot plus optional synthetic vertical disks.

    Blockers are (x, z, radius) in source units. The added .35 is the
    player radius, matching RouteSurface's horizontal margin. Never reuse
    a path after a blocker or target moves without a fresh decision.
    """

    def __init__(self, surface, blockers=()):
        self.surface = surface
        self.blockers = tuple(_xyz(row) for row in blockers)
        if any(radius < 0 for _, _, radius in self.blockers):
            raise TraceError("negative practice blocker radius")

    def _blocked(self, a, b):
        # Test the nearest point of the whole chord. Checking samples
        # alone misses glancing contact between two otherwise clear feet.
        dx, dz = b[0]-a[0], b[2]-a[2]
        length2 = dx*dx + dz*dz
        for x, z, radius in self.blockers:
            u, v = x-a[0], z-a[2]
            t = min(1., max(0., (u*dx+v*dz)/length2)) if length2 else 0.
            if math.hypot(u-t*dx, v-t*dz) <= radius+.35:
                return True
        return False

    def point(self, x, z):
        """Resolve an occupiable foot position, never snap a missing cell."""
        try:
            x, _, z = _xyz((x, 0, z))
            p = [x, self.surface.height_at(x, z), z]
            if p[1] is None or not math.isfinite(p[1]) or self._blocked(p, p):
                return None
            self.surface.validate_sweep(p, p)
            self.surface.validate_footprint(p, p)
            return p
        except TraceError:
            return None

    def _steps(self, a, b, marker):
        """Emit exactly the checked intervals, excluding the known start."""
        if self._blocked(a, b):
            return []
        dx, dz = b[0]-a[0], b[2]-a[2]
        n = max(1, math.ceil(math.hypot(dx, dz)/.25))
        result = []
        try:
            previous = a
            for i in range(1, n+1):
                # Preserve the exact shared vertex at every turn. Resolve
                # interior heights from the survey, even on short edges.
                if i == n:
                    p = b
                else:
                    x, z = a[0]+dx*i/n, a[2]+dz*i/n
                    p = [x, self.surface.height_at(x, z), z]
                if p[1] is None or (marker is not None and math.dist(p, marker) > LEASH):
                    return []
                # Endpoint Y can include a small survey tolerance. Keep
                # that tolerance from authorizing a vertical step.
                run = math.dist(previous[::2], p[::2])
                if abs(p[1]-previous[1]) > .5*run + 1e-8:
                    return []
                # validate_sweep cuts each interval at triangle boundaries
                # to catch local grades even when endpoint heights agree.
                self.surface.validate_sweep(previous, p)
                self.surface.validate_footprint(previous, p)
                result.append(p)
                previous = p
        except TraceError:
            return []
        return result

    def line(self, a, b, *, marker=None):
        """Return a checked straight XZ approach including both ends or []."""
        return self._route(a, b, marker, detour=False)

    def path(self, a, b, *, marker=None):
        """Try a direct approach first, then a bounded dry-ground detour."""
        return self._route(a, b, marker, detour=True)

    def _route(self, a, b, marker, *, detour):
        try:
            a, b = list(_xyz(a)), list(_xyz(b))
            if marker is not None:
                marker = _xyz(marker)
                if max(math.dist(a, marker), math.dist(b, marker)) > LEASH:
                    return []
        except TraceError:
            return []
        # Even a return to the trail without a marker is a local query.
        span = math.dist(a[::2], b[::2])
        if span > 2*LEASH:
            return []
        for p in (a, b):
            ground = self.point(p[0], p[2])
            if ground is None or abs(p[1]-ground[1]) > .1:
                return []
        if not span:
            return [a] if a == b else []
        direct = self._steps(a, b, marker)
        if direct:
            return [a, *direct]
        return self._detour(a, b, marker, span) if detour else []

    def _detour(self, a, b, marker, span):
        """Goal-biased A* with lazy edge checks and no partial results.

        Pay for a sweep only when its edge leads the queue. A failed edge
        leaves the node open to approaches from a different direction.
        Freeze the first checked path to each node. This favors quick
        local replanning over a globally shortest route.
        """
        origin = (0, 0)
        points = {origin: a}
        reached = {origin: (None, [a])}
        queue = [(0., 0., origin, None)]
        for _ in range(_MAX_EDGES):
            if not queue:
                break
            _, cost, node, parent = heapq.heappop(queue)
            if parent is not None:
                if node in reached:
                    continue
                if node not in points:
                    points[node] = self.point(a[0]+node[0], a[2]+node[1])
                here = points[node]
                if here is None:
                    continue
                steps = self._steps(points[parent], here, marker)
                if not steps:
                    continue
                reached[node] = parent, steps
                # The goal need not coincide with a grid vertex. Only
                # try short final connectors to bound each expansion.
                if math.dist(here[::2], b[::2]) <= 2.:
                    tail = [] if here == b else self._steps(here, b, marker)
                    if tail or here == b:
                        return _join(reached, node, tail)
            for i, j, length in _NEIGHBORS:
                x, z = node[0]+i, node[1]+j
                if (x, z) in reached:
                    continue
                distance = math.hypot(b[0]-a[0]-x, b[2]-a[2]-z)
                total = cost+length
                # Also bound travel around an obstruction. A fixed
                # allowance gives short pursuits room to clear a trunk.
                if total+distance <= 2*span+12:
                    heapq.heappush(queue, (total+1.25*distance, total, (x, z), node))
        return []


def _join(reached, node, tail):
    """Recover the checked steps without skipping or repeating a turn."""
    parts = [tail]
    while node is not None:
        node, steps = reached[node]
        parts.append(steps)
    return [p for part in reversed(parts) for p in part]
