"""Small, local 3D approach graphs for offline adventure rehearsals.

Input passages are directed and require separate support evidence. Nothing
here extrapolates walkable terrain from two endpoints or imports the game
world. A known floor under an upper staircase does not connect the two.
Build once for a room. Replan only on a changed goal, passage or hazard.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

from .footing import LevelFloor
from .geometry import Surface
from .link import Point
from .steering import horizontal

# Model dimensions and clearances in metres. Uncalibrated for a live avatar.
_RADIUS = .55
_HEIGHT = 2.0
_FLOOR = 1.25


def _finite(point: Point) -> bool:
    return len(point) == 3 and all(math.isfinite(n) for n in point)


@dataclass(frozen=True)
class SearchArea:
    center: Point
    radius: float
    floor: float | None = None

    def __post_init__(self):
        if (not _finite(self.center) or not math.isfinite(self.radius) or self.radius < 0
                or (self.floor is not None and not math.isfinite(self.floor))):
            raise ValueError("invalid search area")

    def grounded(self, feet: Point, heights: tuple[float, ...]) -> SearchArea | None:
        """Test a search level using a local observation and a vertical probe.

        The caller supplies pose-matched static intersections at these
        exact feet, in this instance. Preserve the original marker. Multiple
        coincident triangles can describe one surface. Disagreement or a
        distant witness cannot move the search to another floor. These
        offline tolerances describe the replay, not live contact physics.
        """
        if (not _finite(feet) or horizontal(feet, self.center) > self.radius
                or not all(math.isfinite(h) for h in heights)):
            return None
        near = [h for h in heights if abs(h-feet[1]) <= .20]
        if not near or max(near)-min(near) > .05:
            return None
        return SearchArea(self.center, self.radius, min(near, key=lambda h: abs(h-feet[1])))


def assess_step(start: Point, end: Point, goal: Point, *, stair: bool,
                stable=True, intercepted=False) -> str:
    """Describe one observed segment. No result proves a collision.

    Evaluate only within one active objective and before advancing to
    another waypoint. A selected unit can explain a missed ground click.
    A horizontal move nearer the marker can still miss a lower target.
    """
    if not stable or not all(_finite(p) for p in (start, end, goal)):
        return "unsettled"
    if intercepted:
        return "selection"
    if math.dist(start, end) <= .20:
        return "no displacement"
    delta = horizontal(start, goal)-horizontal(end, goal)
    if delta < -.20:
        return "diverged"
    if (abs(end[1]-start[1]) > _FLOOR and
            (not stair or abs(goal[1]-end[1]) >= abs(goal[1]-start[1]))):
        return "changed floor"
    return "advanced" if delta > .20 else "no approach"


@dataclass(frozen=True)
class Edge:
    """One separately supplied passage, including any dynamic gate."""
    start: int
    end: int
    gate: str = ""
    stair: bool = False
    supported: bool = True
    width: float = 2.


@dataclass(frozen=True)
class Route:
    path: tuple[int, ...]
    distance: float


def _blocked(a: Point, b: Point, solids: tuple[Surface, ...], *, sight=False) -> bool:
    """Conservative swept body or an eye-level line over a short passage."""
    lo, hi = sorted((a[1], b[1]))
    radius, bottom, top = (0., 1., 1.6) if sight else (_RADIUS, 0., _HEIGHT)
    return any(shape.touches((a[0], a[2]), (b[0], b[2]), radius, lo+bottom, hi+top) for shape in solids)


def _aligned(a: Point, b: Point, c: Point) -> bool:
    """The last approach must include a straight lead-in to the first step."""
    lead = horizontal(a, b)
    return (lead >= 1.5 and abs(a[1]-b[1]) <= .4
            and (b[0]-a[0])*(c[0]-b[0])+(b[2]-a[2])*(c[2]-b[2])
            >= math.cos(math.radians(20))*lead*horizontal(b, c))


class Approach:
    """Dijkstra on (previous, current), retaining distinct stair entry angles.

    Bounds apply to a single encounter room, never a shard-wide object list.
    Static sweeps run during construction. Failed directed moves and current
    gate states belong to one attempt and cannot poison a subsequent visit.
    """

    def __init__(self, points: tuple[Point, ...], edges: tuple[Edge, ...],
                 solids: tuple[Surface, ...] = (), *, floor: LevelFloor | None = None):
        if (not 1 <= len(points) <= 256 or len(edges) > 1024 or len(solids) > 256
                or not all(_finite(p) for p in points)):
            raise ValueError("invalid approach graph")
        self.points = tuple(points)
        self.solids = tuple(solids)
        self._links: list[list[Edge]] = [[] for _ in points]
        # Optional floor review only removes candidates. Do this once per
        # room so standing, gate changes and replanning use the same result.
        self._safe = {i for i, p in enumerate(points) if not _blocked(p, p, self.solids)}
        if floor is not None:
            for i, p in enumerate(points):
                if i in self._safe and (SearchArea(p, 0.).grounded(p, floor.heights(p)) is None
                                        or not floor.covers(p, p)):
                    self._safe.remove(i)
        for e in edges:
            self._node(e.start)
            self._node(e.end)
            if not math.isfinite(e.width) or e.width < 0:
                raise ValueError("invalid passage width")
            a, b = points[e.start], points[e.end]
            span = horizontal(a, b)
            if (e.supported is not True or e.width <= 2*_RADIUS or span <= 0
                    or abs(a[1]-b[1]) > span*(.55 if e.stair else .12)
                    or _blocked(a, b, self.solids)
                    or (floor is not None and (e.start not in self._safe or e.end not in self._safe
                                               or not floor.covers(a, b, stair=e.stair)))):
                continue
            self._links[e.start].append(e)

    def _node(self, index: int):
        if type(index) is not int or not 0 <= index < len(self.points):
            raise ValueError("unknown approach point")

    def stands(self, target: Point, reach: float, *, hazards=(), screens=()) -> set[int]:
        """Candidate firing or interaction positions, never target identity."""
        if len(hazards) > 256 or len(screens) > 256:
            raise ValueError("too many current obstacles")
        if not _finite(target) or not math.isfinite(reach) or reach <= 0:
            return set()
        occluders = self.solids + tuple(screens)
        return {i for i in self._safe if abs((p := self.points[i])[1]-target[1]) <= _FLOOR
                and math.dist(p, target) <= reach and not _blocked(p, p, hazards)
                and not _blocked(p, target, occluders, sight=True)}

    def inside(self, areas: tuple[SearchArea, ...], *, visited=(), stands=None) -> set[int]:
        """Intersection of usable points, all current areas and optional range/LOS."""
        if len(areas) > 32:
            raise ValueError("too many active highlights")
        return {i for i in self._safe if (stands is None or i in stands) and i not in visited and any(
            abs(self.points[i][1]-(a.center[1] if a.floor is None else a.floor)) <= _FLOOR
            and horizontal(self.points[i], a.center) <= a.radius
            for a in areas)}

    def search(self, start: int, areas: tuple[SearchArea, ...], *, visited=(), history=(),
               stands=None, **conditions):
        """Use all matching highlights. History can save up to three metres.

        A visit to one point does not consume the rest of a large area.
        A lead outside the current circles or on another floor is ignored.
        """
        candidates = self.inside(areas, visited=visited, stands=stands)
        return self.plan(start, candidates, history=history, **conditions)

    def plan(self, start: int, goals: set[int], *, previous=None, gates=None, hazards=(),
             failed=(), history=()) -> Route | None:
        """Find the cheapest supported route. Return None when evidence is insufficient."""
        self._node(start)
        if len(hazards) > 256:
            raise ValueError("too many current hazards")
        if previous is not None:
            self._node(previous)
        for goal in goals:
            self._node(goal)
        if not goals or start not in self._safe or _blocked(self.points[start], self.points[start], hazards):
            return None
        gates = gates or {}
        root = (-1 if previous is None else previous, start)
        best = {root: 0.}
        parents = {}
        todo = [(0., root)]
        picked = None
        cost = math.inf
        while todo:
            distance, state = heapq.heappop(todo)
            if distance-3. >= cost:
                break
            if distance > best[state]:
                continue
            prev, cur = state
            score = distance-(3. if cur in history else 0.)
            if cur in goals and score < cost:
                picked, cost = state, score
            a = self.points[cur]
            for edge in self._links[cur]:
                step = (cur, edge.end)
                b = self.points[edge.end]
                if (step in failed or (edge.gate and gates.get(edge.gate) is not True)
                        or (edge.stair and (prev == -1 or not _aligned(self.points[prev], a, b)))):
                    continue
                new = distance+math.dist(a, b)
                if new < best.get(step, math.inf) and not _blocked(a, b, hazards):
                    parents[step], best[step] = state, new
                    heapq.heappush(todo, (new, step))
        if picked is None:
            return None
        path, length = [picked[1]], best[picked]
        while picked != root:
            picked = parents[picked]
            path.append(picked[1])
        return Route(tuple(reversed(path)), length)
