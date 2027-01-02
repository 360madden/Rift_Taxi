"""Bounded, observation-driven guidance for offline IA field tests.

The guide can read an admitted Field and the same quantized positions,
goal and range as the IA driver. It cannot see private heading, controls,
other spawns or future objectives. No code here opens a game or chooses an
action. Failure to find a corridor is a stop, never a straight-line retry.
"""
from __future__ import annotations

from functools import lru_cache
import heapq
import math

from rift_taxi.ia.link import Frame, Point
from rift_taxi.ia.navigation import ApproachStop
from .geometry import Field, XZ, interpolate


def _xz(p: Point) -> XZ:
    return p[0], p[2]


class FieldGuide:
    """Route toward a usable stance, then steer through bends without releasing W."""

    def __init__(self, field: Field):
        self.field = field
        self.plans = 0
        self._key = None
        self._route = []
        self._buffer = 1.1
        self._seeking = None
        # Adjacent lattice edges recur during repairs and on the return
        # trip. Cache only the immutable field, never the observed player.
        self._edge = lru_cache(maxsize=32768)(field.blocked)

    def _cover(self, start, goal):
        # Each endpoint is quantized independently at 1/64 world unit.
        # Reserve two grid increments for horizontal and vertical error,
        # including the effect of sampling feet on a modest slope.
        return self.field.sight(start, goal, margin=2/64)

    def covered(self, frame: Frame) -> bool:
        # An early opening above the lip of a bank can be a poor place
        # to halt and turn for the next unit. If moving out of cover,
        # finish on stable footing. Do not displace a stationary
        # character with a clear first shot merely to optimize the slope.
        key = frame.objective, frame.target, frame.done
        p = _xz(frame.position)
        if self._cover(p, _xz(frame.destination)):
            self._seeking = key
            return True
        if self._seeking == key and not self._stance(p):
            return True
        self._seeking = None
        return False

    def room(self, frame, course, speed):
        """Reserve the time to observe a running turn and the following course."""
        p = _xz(frame.position)
        # Fresh displacement lets the driver brake at the next sample.
        # Allow extra space when the first key press must find a course.
        horizon = (.42 if course is None else .33)*speed
        if course is None:
            if self.field.blocked(p, p, horizon+.5):
                return False
            # A stationary footprint has no grade. Before a first
            # displacement check uphill and downhill as well as width.
            bearings = (i*math.pi/4 for i in range(8))
        else:
            bearings = (course, course-.13, course+.13)
        for angle in bearings:
            q = p[0]+horizon*math.cos(angle), p[1]+horizon*math.sin(angle)
            if self.field.blocked(p, q, .5):
                return False
        return True

    def _stance(self, node):
        """Avoid planning a firing position on a steep bank or a missing edge."""
        x, z = node
        y = self.field.terrain.height(node)
        for p in ((x-.5, z), (x+.5, z), (x, z-.5), (x, z+.5)):
            h = self.field.terrain.height(p)
            if h is None or abs(h-y) > .22:
                return False
        return True

    def _margin(self, p):
        # Leave space to turn during feedback delay. Near a wall the
        # actor may already be inside that buffer after a course probe.
        for width in (1.6, 1.1, .65, .35):
            if not self.field.blocked(p, p, width):
                return width
        raise ApproachStop("no buffered IA corridor at player")

    def _direct(self, p, goal, stop_at, width):
        """A clear approach can end short, including across a low obstacle."""
        gap = math.dist(p, goal)
        if gap <= stop_at:
            return not self._cover(p, goal) and (not self._seeking or self._stance(p))
        # Allow for the driver's final fraction of a step into range.
        stance = interpolate(p, goal, 1.-max(0., stop_at-.65)/gap)
        return not self.field.blocked(p, stance, width) and not self._cover(stance, goal)

    def _search(self, p, goal, stop_at, width):
        """A* on one-unit neighbors with continuous edge tests, never corner cutting.

        A node in range behind cover is not a terminal node. Use distance
        to the allowed circle as a lower bound and require clear sight at
        the actual endpoint. Expansion and travel caps bound sealed areas.
        """
        costs = {p: 0.}
        parent = {p: None}
        queue = [(0., 0., p)]
        visited = 0
        while queue and visited < 2400:
            _, cost, node = heapq.heappop(queue)
            if cost != costs[node]:
                continue
            visited += 1
            if (math.dist(node, goal) <= stop_at and self._stance(node)
                    and not self._cover(node, goal)):
                points = []
                while parent[node] is not None:
                    points.append(node)
                    node = parent[node]
                return points[::-1]
            x, z = map(round, node)
            for u in (x-1, x, x+1):
                for v in (z-1, z, z+1):
                    other = u, v
                    distance = cost+math.dist(node, other)
                    # Do not snap a fractional start to a nearly coincident
                    # grid point. That can hide an immediate sharp bend,
                    # leaving no reachable steering point after smoothing.
                    if node == p and distance < .3:
                        continue
                    if distance >= costs.get(other, math.inf) or distance > 100:
                        continue
                    if self._edge(node, other, width):
                        continue
                    costs[other], parent[other] = distance, node
                    estimate = max(0., math.dist(other, goal)-stop_at)
                    heapq.heappush(queue, (distance+estimate, distance, other))
        return None

    def _plan(self, p, goal, stop_at, width):
        """Keep a small local turn reserve instead of aiming at the closest wall."""
        self.plans += 1
        for margin in (1.1, .65, .35):
            if margin > width:
                continue
            if path := self._search(p, goal, stop_at, margin):
                self._buffer = margin
                return path
        raise ApproachStop("no buffered IA corridor to a usable stance")

    def steer(self, frame: Frame, goal: Point, stop_at: float) -> tuple[float, float]:
        """Return bearing and length to range, unrelated to objective credit."""
        p, dest = _xz(frame.position), _xz(goal)
        y = self.field.terrain.height(p)
        if y is None or abs(y-frame.position[1]) > .08:
            raise ApproachStop("model elevation disagrees with IA observation")
        key = frame.objective, frame.done, frame.target, frame.source, dest, stop_at
        if key != self._key:
            self._key, self._route = key, []
        width = self._margin(p)
        if self._direct(p, dest, stop_at, width):
            self._route = []
            return math.atan2(dest[1]-p[1], dest[0]-p[0]), max(0., math.dist(p, dest)-stop_at)

        # Reacquire the farthest visible part of the corridor. Do not
        # target the next grid vertex as a hard stop. The same code
        # runs at admission and during each eligible forward sample.
        for _ in range(2):
            if not self._route:
                self._route = self._plan(p, dest, stop_at, width)
            for i in reversed(range(len(self._route))):
                q = self._route[i]
                if math.dist(p, q) < .3 or self.field.blocked(p, q, min(width, self._buffer, 1.)):
                    continue
                del self._route[:i]
                length = math.dist(p, q) + sum(math.dist(a, b)
                                               for a, b in zip(self._route, self._route[1:]))
                return math.atan2(q[1]-p[1], q[0]-p[0]), length
            self._route = []
        raise ApproachStop("lost buffered IA corridor")
