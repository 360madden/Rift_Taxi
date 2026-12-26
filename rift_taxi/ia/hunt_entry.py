"""Find a local, map-supported approach to an IA hunt circle.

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


def lane_bearing(start: Point, pos: Point, goal: Point, *, lookahead: float) -> float:
    """Look a short distance down the surveyed line, in radians from +X.

    Aiming only at a remote endpoint can allow several units of lateral
    drift before the heading error triggers a correction. Project onto
    the line, then aim the specified number of world units ahead. This
    never changes stopping distance or requires releasing at a waypoint.
    """
    length = horizontal(start, goal)
    dx, dz = (goal[0]-start[0])/length, (goal[2]-start[2])/length
    along = (pos[0]-start[0])*dx+(pos[2]-start[2])*dz
    aim = min(length, max(0., along)+lookahead)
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


class HuntBend:
    """One surveyed bend to the rim when a real face blocks the direct lane.

    Search only on stationary observations. No route means no proposal
    while the obstruction is present. During a hold the only permitted
    change is passing the bend on the way to the same fixed endpoint.
    """

    # At the running correction threshold (.13 rad), a five-unit lead
    # corrects a lateral offset of about .65. That fits in the .70 margin
    # between the surveyed radius (1.15) and the live sweep (.45).
    _LEAD = 5.

    def __init__(self):
        self._key = None
        self._bend: Point | None = None
        self._blocked = False

    @staticmethod
    def _subject(f: Frame) -> tuple | None:
        """Only an empty, usable hunt marker can request this advice."""
        if (f.kind in (Kind.KILL, Kind.DEFEND) and f.source == Source.MARKER
                and f.destination and f.destination[1] and 16 <= f.radius < 255
                and f.quest and f.objective and f.bound and f.reach and f.can_target
                and not (f.flags or f.action or f.target) and f.health >= 55):
            return (f.character, f.actor, f.epoch, f.zone, f.quest, f.objective,
                    f.kind, f.total, f.destination, f.radius, f.reach)
        return None

    def blocked(self, f: Frame, origin: Point, sight: SightGuide, *, radius: float,
                height: float, remaining: float) -> bool:
        """Keep ordinary navigation unless the direct body sweep hits a face.

        Exclude unknown ground, proxies and unverified floors as reasons
        to redirect. Test up to four lateral offsets per new observation.
        Both segments must fit the remaining path and the original scene.
        """
        pos, center, scene = f.position, f.destination, sight.scene
        subject = self._subject(f)
        if (subject is None or f.zone != sight.zone or not center
                or not f.radius < horizontal(origin, center) <= radius
                or horizontal(pos, center) <= f.radius or abs(pos[1]-origin[1]) >= height
                or not scene.matches(origin) or not scene.matches(pos)):
            return False
        key = scene, subject, origin, pos, remaining
        if key != self._key:
            self._key, self._subject_key, self._scene = key, subject, scene
            self._start, self._bend, self._passed = pos, None, False
            self._band = origin[1]-height, origin[1]+height
            # The first ray is the radial projection ten units inside
            # the hunt. No offsets or new objectives move that endpoint.
            self._end = next(_entries(origin, center, f.radius))
            self._blocked = self._clear(pos, self._end, .45) is False
            span = horizontal(pos, self._end)
            # Limit the turn between legs to about one radian. Even on
            # a long approach at most 36 candidates can be considered.
            self._offsets = iter(sign*n for n in range(1, min(18, int(.26*span))+1)
                                 for sign in (-1, 1))
        if not self._blocked or self._bend is not None:
            return self._blocked
        end = self._end
        du, dv = end[0]-pos[0], end[2]-pos[2]
        for _ in range(4):
            offset = next(self._offsets, None)
            if offset is None:
                break
            ratio = offset/math.hypot(du, dv)
            bend = pos[0]+du*.5+dv*ratio, 0., pos[2]+dv*.5-du*ratio
            if (horizontal(origin, bend) <= radius
                    and horizontal(pos, bend)+horizontal(bend, end) <= remaining
                    and self._clear(pos, bend, 1.15) and self._clear(bend, end, 1.15)):
                self._bend = bend
                break
        return True

    def _clear(self, a: Point, b: Point, width: float) -> bool | None:
        return self._scene.clearance(a[::2], b[::2], width, height_band=self._band)

    def covered(self, f: Frame) -> bool:
        """An area approach can never delay a shot or designate a recipient."""
        return False

    def room(self, f: Frame, course: float | None, speed: float) -> bool:
        """Require a clear braking distance along the actual motion chord."""
        if (not self._bend or course is None or self._subject(f) != self._subject_key
                or not self._scene.matches(f.position)):
            return False
        x, y, z = f.position
        end = x+.32*speed*math.cos(course), y, z+.32*speed*math.sin(course)
        return self._clear(f.position, end, .45) is True

    def steer(self, f: Frame, goal: Point, stop_at: float) -> tuple[float, float]:
        """Steer through the corner without releasing W or skipping a barrier."""
        bend, pos = self._bend, f.position
        if not bend or goal != f.destination or self._subject(f) != self._subject_key:
            return 0., 0.
        end = self._end
        if not self._passed:
            gap = horizontal(pos, bend)
            if gap > 3.5:
                course = lane_bearing(self._start, pos, bend, lookahead=self._LEAD)
                return course, gap+horizontal(bend, end)
            # Cut the corner only if the actual feet can join the second
            # lane safely. No alternate route is computed while moving.
            if not self._clear(pos, end, .60):
                return 0., 0.
            self._start, self._passed = pos, True
        left = min(horizontal(pos, end)-1.5, horizontal(pos, goal)-stop_at)
        if left <= 0.:
            return 0., 0.
        return lane_bearing(self._start, pos, end, lookahead=self._LEAD), left


class HuntEntry:
    """Retain one fixed approach for an unchanged area, including shared kills."""

    def __init__(self):
        self._key = None
        self._rays = iter(())
        self.point: Point | None = None

    def inside(self, f: Frame, origin: Point, sight: SightGuide, *, limit: float,
               height: float, remaining: float) -> Point | None:
        """Survey the unfinished part of an already authorized uphill search.

        The caller validates the hunt and computes its minimum distance
        from the center. A descending floor can make the *center* look
        too steep before reaching even that limit. Project once from the
        original landing. Require the entire remaining chord to be open,
        including both sides of every cell boundary. Never buy a new leg
        from a change of counter, progress, position or quest stage.
        """
        pos, center, scene = f.position, f.destination, sight.scene
        if (f.zone != sight.zone or not center or not 0. < limit < horizontal(pos, center)
                or horizontal(origin, center) > f.radius or horizontal(pos, center) > f.radius
                or not scene.matches(origin) or not scene.matches(pos)):
            return None
        span = horizontal(origin, center)
        if span <= limit:
            return None
        along = (span-limit)/span
        point = (origin[0]+along*(center[0]-origin[0]), 0.,
                 origin[2]+along*(center[2]-origin[2]))
        band = origin[1]-height, origin[1]+height
        if (horizontal(pos, point) > min(remaining, span-limit)
                or scene.clearance(pos[::2], point[::2], 1., height_band=band) is not True):
            return None
        self._key, self.point = None, point
        return point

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
