"""Find a local, map-supported entry to a distant IA hunt circle.

A journal marker describes an area, not the height of every point in it.
Only the navigator calls this search, while stationary. It supplies the
original admission and an already loaded local scene. The output is a
temporary XZ steering point, never a target, an input or quest evidence.
No files, game APIs, OS calls, clock or remote services are used.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from .link import Frame, Kind, Point, Source
from .steering import horizontal

if TYPE_CHECKING:
    from .cover import SightGuide


def lane_bearing(start: Point, pos: Point, goal: Point, speed: float) -> float:
    """Look a short distance down the surveyed line, in radians from +X.

    Aiming only at a remote endpoint can allow several units of lateral
    drift before the heading error triggers a correction. Project onto
    the line, then aim about 1.5 seconds ahead. This point never changes
    stopping distance or requires releasing forward at a waypoint.
    """
    length = horizontal(start, goal)
    dx, dz = (goal[0]-start[0])/length, (goal[2]-start[2])/length
    along = (pos[0]-start[0])*dx+(pos[2]-start[2])*dz
    aim = min(length, max(0., along)+max(6., 1.5*speed))
    return math.atan2(start[2]+aim*dz-pos[2], start[0]+aim*dx-pos[0])


def lane_matches(sight: SightGuide, previous: Point, f: Frame, speed: float,
                 origin: Point, height: float) -> bool:
    """Verify measured motion along a mapped approach before renewal.

    A missed collision or a fall can also look like a descent. Both
    observed feet must agree with the same floor, including the measured
    change in Y. Check the swept body through the renewal and braking
    horizon, without planning another route or extending any deadline.
    """
    pos, scene = f.position, sight.scene
    span = horizontal(previous, pos)
    drop = previous[1]-pos[1]
    if (sight.zone != f.zone or f.flags or f.action or f.target or f.health < 55
            or span < .14 or abs(drop) > .70*span
            or not scene.matches(previous) or not scene.matches(pos)):
        return False
    a, b = previous[::2], pos[::2]
    old, new = scene.floor(a), scene.floor(b)
    if not old or not new or abs(drop-(sum(old)-sum(new))*.5) > .09:
        return False
    scale = .27*speed/span
    end = b[0]+scale*(b[0]-a[0]), b[1]+scale*(b[1]-a[1])
    band = origin[1]-height, origin[1]+height
    return scene.clearance(a, end, .45, height_band=band) is True


def _entries(origin: Point, center: Point, radius: int):
    """Intersect a fan of rays with the near side of an inset circle.

    Scan straight ahead first. Try either side in roughly three-unit
    increments at the rim. Going deeper would spend travel allowance
    on a marker that is not a confirmed target. The two-unit braking
    margin still leaves eight units inside the original circle.
    """
    span = horizontal(origin, center)
    inset = radius-10.
    bearing = math.atan2(center[2]-origin[2], center[0]-origin[0])
    step = min(math.radians(5.), math.atan2(3., span-inset))
    for index in range(25):
        angle = (index+1)//2 * step * (1 if index%2 else -1)
        if abs(angle) > math.pi/6:
            return
        square = inset**2-(span*math.sin(angle))**2
        if square < 0.:
            return  # Every subsequent pair is farther from the circle.
        distance = span*math.cos(angle)-math.sqrt(square)
        # As for ordinary area entry, zero marks unknown destination Y.
        # Never substitute the marker's height for the local terrain.
        yield (origin[0]+distance*math.cos(bearing+angle), 0.,
               origin[2]+distance*math.sin(bearing+angle))


class HuntEntry:
    """Retain one fixed approach for an unchanged area, including shared kills."""

    def __init__(self):
        self._key = None
        self._rays = iter(())
        self.point: Point | None = None

    def find(self, f: Frame, origin: Point, sight: SightGuide, *, radius: float,
             height: float, remaining: float) -> Point | None:
        """Return only a positively checked approach, in source units.

        Keep the trial and height limits anchored to admission. A group
        kill, selection or turn cannot slide the destination farther away.
        Recheck the actual remaining lane after any movement. Look ahead
        along at most three new rays per stationary observation.
        """
        center, scene = f.destination, sight.scene
        if (f.zone != sight.zone or f.source != Source.MARKER or not center or not center[1]
                or f.kind not in (Kind.KILL, Kind.DEFEND) or not 16 <= f.radius < 255
                or not (f.bound and f.can_target and f.reach and f.objective)
                or f.target or f.action or f.flags or f.health < 55
                or abs(f.position[1]-origin[1]) >= height
                or horizontal(origin, center) <= f.radius
                or horizontal(f.position, center) <= f.radius-8.
                or not scene.matches(origin) or not scene.matches(f.position)):
            return None
        key = (scene, f.zone, f.quest, f.objective, f.kind, center, f.radius, origin)
        if self._key != key:
            self._key, self.point = key, None
            self._rays = _entries(origin, center, f.radius)
        band = origin[1]-height, origin[1]+height

        def clear(point: Point, width: float) -> bool:
            # Reject unknown cells and steep drops as well as walls. A
            # fresh line from the actual feet accounts for steering drift.
            return (horizontal(origin, point) <= radius
                    and horizontal(f.position, point) <= remaining
                    and scene.clearance(f.position[::2], point[::2], width,
                                        height_band=band) is True)

        if self.point is not None:
            if clear(self.point, .45):
                return self.point
            self.point = None
        for _ in range(3):
            point = next(self._rays, None)
            if point is None:
                break
            # Require extra lateral room at planning time. The much
            # shorter live braking check remains independent.
            if clear(point, 1.):
                self.point = point
                break
        return self.point
