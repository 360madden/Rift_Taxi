"""Bounded offline search around a tree when both parallel lanes failed.

TreeSearch proposes short, angled XZ guides on a single ordinary route
arm. The caller supplies the same local terrain profile and swept actor
checks used while moving. No files, game state or inputs. A proposal is
never executable on its own. RejoinPolicy must validate the whole return
including the station, neighboring arms, bridges and mandatory stop.
"""
import heapq
from itertools import pairwise
import math

from .contracts import TraceError
from .steering import _xz_distance


_STEPS = ((1,0),(1,1),(1,-1),(0,1),(0,-1),(-1,1),(-1,-1),(-1,0))
# Intermediate headings can follow a hillside or the side of a branch
# where a perpendicular move and a diagonal would both hit. These longer
# edges still undergo every terrain cut and both sets of short sweeps.
_OBLIQUE = _STEPS + ((1,2),(1,-2),(-1,2),(-1,-2),(2,1),(2,-1),(-2,1),(-2,-1))


class TreeSearch:
    """One small search budget shared by all clear exits of this obstruction."""

    def __init__(self, profile, height, sweep):
        self.profile, self.height, self.sweep = profile, height, sweep
        self.remaining = 4800

    def _clear(self, a, b):
        """Reject steep, missing or obstructed edges before comparing costs.

        A diagonal can clip a tiny, steep triangle. Sample at terrain
        knots AND at the nominal .30-unit steps from each heading change.
        The full candidate still gets the independent follower checks.
        """
        distance = _xz_distance(a, b)
        if distance < .01 or abs(b[1]-a[1]) > .5*distance + 1e-8:
            return False
        try:
            profile = self.profile([a,b])
            if not isinstance(profile, (list, tuple)) or not 2 <= len(profile) <= 20:
                return False
            for nominal in (False, True):
                for left, right in pairwise([a,b] if nominal else profile):
                    length = _xz_distance(left, right)
                    if length < 1e-7 or abs(right[1]-left[1]) > .5*length + 1e-8:
                        return False
                    steps = math.ceil(length/.30)
                    previous = left
                    for k in range(1, steps+1):
                        self.remaining -= 1
                        if self.remaining < 0:
                            return False
                        t = min(k*.30/length, 1.) if nominal else k/steps
                        pos = tuple(u+(v-u)*t for u,v in zip(left,right))
                        if nominal and t < 1.:
                            pos = pos[0], self.height(pos[0], pos[2]), pos[2]
                        self.sweep(previous, pos)
                        previous = pos
        except TraceError:
            return False
        return True

    def candidates(self, start, origin, end, advance, available_back, *, oblique=False, terminal=False):
        """Return a smoothed candidate, then the original chain if different.

        The lattice stays inside three units of the centerline and only
        backs up over the current arm. The rounded end cap prevents cutting
        diagonally outside the radius while stepping away from a trunk.
        Never extend the goal or change its support height to find a path.
        """
        if not 1.5 <= advance <= 12. or self.remaining <= 0:
            return
        distance = _xz_distance(origin, end)
        if distance < .01 or abs(distance-advance) > 1e-5:
            return
        dx, dz = (end[0]-origin[0])/distance, (end[2]-origin[2])/distance
        # A single exit just before the stop reserve has less turning room.
        # Sample it more closely inside the same lateral radius, backwards
        # allowance and per-obstruction sweep budget.
        spacing, sides = (.5, 6) if terminal else (.75, 4)
        columns = math.ceil(advance/spacing)
        low = -int(min(available_back, 2.25)/spacing)
        steps = _OBLIQUE if oblique else _STEPS

        def position(i, j):
            # Leave .02 of lateral tolerance for turn settlement.
            along = i*advance/columns if i >= 0 else i*spacing
            side = j*(2.98/sides)
            if along < 0 and along**2+side**2 > 2.998**2:
                return None
            x = origin[0]+dx*along-dz*side
            z = origin[2]+dz*along+dx*side
            try:
                return x, self.height(x,z), z
            except TraceError:
                return None

        # At most 20 x 9 sites, or 29 x 13 for the single terminal attempt.
        # The modest goal bias prefers a short
        # practical way out. It does not certify a globally shortest path.
        goal = (columns,0)
        points = {(0,0): start, goal: end}
        queue = [(0.,0.,0,0)]
        parent = {(0,0): None}
        cost = {(0,0): 0.}
        while queue and self.remaining > 0:
            _, total, i, j = heapq.heappop(queue)
            if total != cost[i,j]:
                continue
            if (i,j) == goal:
                break
            a = points[i,j]
            for u,v in steps:
                r, s = i+u, j+v
                if not low <= r <= columns or abs(s) > sides:
                    continue
                if (r,s) not in points:
                    points[r,s] = position(r,s)
                b = points[r,s]
                if b is None:
                    continue
                new_cost = total+_xz_distance(a,b)
                if new_cost >= cost.get((r,s), math.inf)-1e-8 or not self._clear(a,b):
                    continue
                cost[r,s], parent[r,s] = new_cost, (i,j)
                priority = new_cost+1.15*_xz_distance(b,end)
                heapq.heappush(queue, (priority,new_cost,r,s))
        else:
            return

        path = []
        cursor = goal
        while cursor is not None:
            path.append(points[cursor])
            cursor = parent[cursor]
        path.reverse()
        simple = [path[0]]
        i = 0
        while i < len(path)-1:
            for j in range(len(path)-1, i, -1):
                if j == i+1 or self.remaining > 0 and self._clear(path[i],path[j]):
                    simple.append(path[j])
                    i = j
                    break
        yield simple
        if simple != path:
            yield path
