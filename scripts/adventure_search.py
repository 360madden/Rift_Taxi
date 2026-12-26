"""Find candidate XZ guides for an offline adventure practice trail.

Search consumes an existing RouteSurface (source XYZ, Y up). It never
opens the client or rebuilds terrain. The lattice and simplifier are only
proposals. adventure_trails must run the actual follower in *each*
direction, including swept motion, before offering a trip to the editor.
"""
from __future__ import annotations

import heapq
from itertools import pairwise
import math

from rift_taxi.contracts import TraceError


# Distances are horizontal source units. Allow an explicitly named approach
# when the pin is under a building or off the supported layer. Local trails
# must also stay close enough to make the referenced place meaningful.
APPROACH = 24
LOCAL_RADIUS = 96
_NEIGHBORS = [(x, z, math.hypot(x, z)) for x in (-2, 0, 2) for z in (-2, 0, 2) if x or z]


def nearby(center, radius):
    """Visit the pin first, then even terrain vertices by increasing offset."""
    x, z = center
    yield center
    ring = [(u, v) for u in range(2*math.ceil((x-radius)/2), math.floor(x+radius)+1, 2)
            for v in range(2*math.ceil((z-radius)/2), math.floor(z+radius)+1, 2)
            if 0 < math.hypot(x-u, z-v) <= radius]
    yield from sorted(ring, key=lambda p: math.dist(p, center))


def along(a, b, point):
    """Signed advance from a along the pin-to-pin bearing, in XZ units."""
    return sum((p-u)*(v-u) for u, v, p in zip(a, b, point))/math.dist(a, b)


def separation(a, b):
    """Minimum useful progress for two distant, explicitly named banks."""
    return max(24., .2*math.dist(a, b))


class Search:
    """Bounded weighted A* on the exported two-unit terrain lattice.

    The model can leave a straight guide chord while steering. Prefer
    low grades and fewer bends. A new search can exclude locations where
    one direction failed in motion. These are planning hints only.
    """

    def __init__(self, surface, *, hillside=False, shared=None, narrow=False, footprints=False):
        self.surface = surface
        # Endpoint and spot checks are independent of the steering hints.
        # Share only on this immutable source surface within a connection.
        self._footprint = surface.validate_footprint if footprints else None
        if shared is not None and (shared.surface is not surface or shared._footprint != self._footprint):
            raise TraceError("cannot reuse another surface's trail checks")
        self._points = {} if shared is None else shared._points
        self._banks = {}
        self.avoid = []
        self.hillside = hillside
        self.narrow = narrow
        self.failure = ""

    def _sweep(self, a, b):
        """The extra ground-only footprint test never replaces a movement check."""
        self.surface.validate_sweep(a, b)
        if self._footprint:
            self._footprint(a, b)

    def point(self, pos):
        """Reject unsupported or obstructed spots before proposing a leg."""
        if pos not in self._points:
            x, z = pos
            y = self.surface.height_at(x, z)
            result = None
            if y is not None:
                try:
                    point = x, y, z
                    self._sweep(point, point)
                    result = point
                except TraceError:
                    pass
            self._points[pos] = result
        return self._points[pos]

    def visible(self, a, b):
        """Check the chord, optionally retaining lateral room on a hillside.

        A lattice diagonal can trace the exact edge of a cliff. Even tiny
        changes in heading can then enter a much steeper adjacent face.
        Keep adjacent edges available for tight turns, but check both
        sides of longer shortcuts on the more conservative search pass.
        """
        if not self._chord(a, b):
            return False
        length = math.dist(a, b)
        if self.hillside and length >= 3:
            for side in (-.13, .13):
                u, v = (a[1]-b[1])*side/length, (b[0]-a[0])*side/length
                if not self._chord((a[0]+u, a[1]+v), (b[0]+u, b[1]+v)):
                    return False
        return True

    def _chord(self, a, b):
        """Check the support profile and short sweeps along a proposed chord.

        Split at every triangle cut *before* subdividing, so a tiny section
        of unsupported ground or steep hillside cannot be sampled away.
        The real follower will also check motion away from this chord.
        """
        p, q = self.point(a), self.point(b)
        if p is None or q is None or a == b:
            return False
        if self.avoid:
            u, v = b[0]-a[0], b[1]-a[1]
            for x, z in self.avoid:
                t = min(1., max(0., ((x-a[0])*u + (z-a[1])*v)/(u*u+v*v)))
                if math.hypot(x-a[0]-t*u, z-a[1]-t*v) < 2.:
                    return False
        try:
            for start, end in pairwise(self.surface.profile([p, q])):
                length = math.dist(start[::2], end[::2])
                if abs(end[1]-start[1]) > .5*length:
                    return False
                previous = start
                count = math.ceil(length)
                for k in range(1, count+1):
                    point = end if k == count else tuple(
                        s+(e-s)*k/count for s, e in zip(start, end))
                    try:
                        self._sweep(previous, point)
                    except TraceError as error:
                        # A one-unit sweep overestimates the clearance
                        # needed beside fences and small props. Try the
                        # follower's actual 6 units/s × .05 s step before
                        # excluding this chord. All substeps must pass.
                        if not self.narrow or not str(error).startswith("mapped obstacle "):
                            raise
                        steps = math.ceil(math.dist(previous[::2], point[::2])/.30)
                        at = previous
                        for i in range(1, steps+1):
                            after = point if i == steps else tuple(
                                s+(e-s)*i/steps for s, e in zip(previous, point))
                            self._sweep(at, after)
                            at = after
                    previous = point
        except TraceError:
            return False
        return True

    def _bank(self, pos, u, v, step):
        """Reject a cliff edge when nearby parallel grades exceed 47%.

        Probe one eighth of a source unit on either side. This modest
        offset is a search preference informed by failed hillside runs,
        never a substitute for the real grade and motion checks.
        """
        key = pos, u, v
        if key in self._banks:
            return self._banks[key]
        height = self.surface.height_at
        for side in (-.125, .125):
            x, z = pos[0]-v*side/step, pos[1]+u*side/step
            a, b, mid = height(x, z), height(x+u, z+v), height(x+u/2, z+v/2)
            if None in (a, b, mid) or max(abs(a-mid), abs(b-mid)) > .47*step/2:
                self._banks[key] = False
                return False
        self._banks[key] = True
        return True

    def _anchors(self, center, *, radius):
        """Return lattice connectors and their endpoint preferences.

        An off-grid pin gets a checked connector when possible. Otherwise
        the mesh vertex itself is an approach, with its own distance cost.
        Never include a fictitious leg from a blocked pin to that vertex.
        """
        exact = self.point(center)
        choices = {}
        for pos in nearby(center, radius):
            if any(v % 2 for v in pos) or not self.point(pos):
                continue
            if self.avoid and any(math.dist(pos, p) < 3.5 for p in self.avoid):
                continue
            distance = math.dist(center, pos)
            if exact and 0 < distance <= 4 and self.visible(center, pos):
                choices[pos] = (distance, center)
            else:
                # A second search can use the banks of a wide river.
                # Favor close endpoints on that pass as well, but allow
                # meaningful movement towards a connected shoreline.
                choices[pos] = ((6 if radius == APPROACH else 2)*distance, pos)
        return choices

    def find(self, start, end, *, limit=40000, wide=False):
        """Return a chain of XZ tuples, or [] on exhaustion.

        Use multiple origins and destinations for disconnected pin areas.
        The sixfold approach cost strongly favors preserving real pins.
        It is a preference, never a claim of globally minimal offsets.
        """
        self.failure = ""
        radius = LOCAL_RADIUS if wide else APPROACH
        starts = self._anchors(start, radius=radius)
        goals = self._anchors(end, radius=radius)
        if wide and starts and goals and math.dist(start, end) < 2*radius+separation(start, end):
            # Overlapping bank areas can produce a zero-length solution
            # at a common vertex. Reserve a strip between the two closest
            # supported approaches. Only a checked trail can span it.
            def nearest(options, a, b):
                point = min(options.values(), key=lambda row: math.dist(a, row[1]))[1]
                return along(a, b, point)

            left, right = nearest(starts, start, end), nearest(goals, end, start)
            room = (math.dist(start, end)-separation(start, end)-left-right)/2
            starts = {p: row for p, row in starts.items() if along(start, end, row[1]) <= left+room}
            goals = {p: row for p, row in goals.items() if along(end, start, row[1]) <= right+room}
        if not starts or not goals:
            self.failure = "no start approach" if not starts else "no end approach"
            return []
        pending, cost, parent = [], {}, {}
        visited = set()

        def offer(pos, before, price):
            if price < cost.get(pos, math.inf):
                parent[pos], cost[pos] = before, price
                heapq.heappush(pending, (price+1.16*math.dist(pos, end), pos))

        for pos, (price, _) in starts.items():
            offer(pos, None, price)
        best, finish = math.inf, None
        while pending and len(visited) < limit:
            priority, pos = heapq.heappop(pending)
            if priority >= best:
                break
            if pos in visited:
                continue
            visited.add(pos)
            if pos in goals and cost[pos]+goals[pos][0] < best:
                finish, best = pos, cost[pos]+goals[pos][0]
            x, z = pos
            y = self.point(pos)[1]
            for u, v, step in _NEIGHBORS:
                to = (x+u, z+v)
                price = cost[pos]+step
                if to in visited or price >= cost.get(to, math.inf):
                    continue
                if self.avoid and any(math.dist(to, p) < 3.5 for p in self.avoid):
                    continue
                target = self.point(to)
                if not target or abs(target[1]-y) > .5*step:
                    continue
                # A two-unit aligned edge can only cross a triangle
                # diagonal at its midpoint. Full swept checks follow.
                mid = self.point((x+u//2, z+v//2))
                if not mid:
                    continue
                grade = 2*max(abs(mid[1]-y), abs(target[1]-mid[1]))/step
                if grade > .5 or self.hillside and (grade > .465 or not self._bank(pos, u, v, step)):
                    continue
                bend = 0 if parent[pos] in (None, (x-u, z-v)) else .65
                offer(to, pos, price + 2*step*grade**2 + bend)
        if finish is None:
            self.failure = "search budget" if len(visited) >= limit else "no lattice connection"
            return []
        chain = [finish]
        while parent[chain[-1]] is not None:
            chain.append(parent[chain[-1]])
        chain.reverse()
        first, last = starts[chain[0]][1], goals[finish][1]
        if first != chain[0]:
            chain.insert(0, first)
        if last != finish:
            chain.append(last)
        return chain

    def simplify(self, chain):
        """Skip guides only across individually checked support and sweeps.

        Exponential probing then bisection bounds repeated scans of long
        easy stretches. A blocked adjacent edge invalidates this proposal.
        """
        result = [chain[0]]
        index = 0
        while index < len(chain)-1:
            good, probe = index, index+1
            while self.visible(chain[index], chain[probe]):
                good = probe
                if probe == len(chain)-1:
                    break
                probe = min(len(chain)-1, index+2*(probe-index))
            while probe-good > 1:
                mid = (good+probe)//2
                if self.visible(chain[index], chain[mid]):
                    good = mid
                else:
                    probe = mid
            if index == good:
                # A single raster path can clip several unrelated props.
                # Discover those obstructions together before replanning
                # instead of repeating the same route for each new prop.
                if self.narrow:
                    blocked = [a for a, b in pairwise(chain[index:]) if not self._chord(a, b)]
                    self.avoid.extend(blocked or [chain[index]])
                else:
                    self.avoid.append(chain[index])
                return []
            result.append(chain[good])
            index = good
        return result

    def detours(self, path, stopped):
        """Offer small changes near a failed sweep, keeping both pins fixed.

        A smooth follower can clip the inside of a bend or wander slightly
        from a long chord. Project its last safe pose onto the guide line.
        Try moving one nearby bend, then adding a lateral guide. Every new
        edge must pass the support and swept checks in its own right. The
        caller still has to re-run the entire trip in both directions.
        """
        def projection(a, b):
            u, v = b[0]-a[0], b[1]-a[1]
            t = ((stopped[0]-a[0])*u + (stopped[1]-a[1])*v)/(u*u+v*v)
            t = max(0., min(1., t))
            return a[0]+t*u, a[1]+t*v

        edges = [(i, projection(a, b)) for i, (a, b) in enumerate(pairwise(path)) if a != b]
        if not edges:
            return
        j, p = min(edges, key=lambda edge: math.dist(stopped, edge[1]))
        i = min((j, j+1), key=lambda index: math.dist(path[index], p))
        if 0 < i < len(path)-1 and math.dist(path[i], p) < 4:
            a, b, c = path[i-1:i+2]
            if self.visible(a, c):
                yield path[:i] + path[i+1:]
            for radius in (1, 2, .5, 3, 4, 6, 8):
                for u, v, _ in _NEIGHBORS:
                    q = b[0]+radius*u/2, b[1]+radius*v/2
                    if (min(math.dist(a, q), math.dist(q, c)) > 1
                            and self.visible(a, q) and self.visible(q, c)):
                        yield path[:i] + [q] + path[i+1:]
        a, b = path[j:j+2]
        length = math.dist(a, b)
        for side in (1, -1, 2, -2, 3, -3, 4, -4, 6, -6, 8, -8):
            q = p[0]+side*(a[1]-b[1])/length, p[1]+side*(b[0]-a[0])/length
            if (min(math.dist(a, q), math.dist(q, b)) > 1
                    and self.visible(a, q) and self.visible(q, b)):
                yield path[:j+1] + [q] + path[j+1:]
