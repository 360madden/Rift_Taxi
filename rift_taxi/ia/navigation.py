"""Short, observed approaches inside a single, visually checked IA scene.

This module plans one bounded input at a time. The driver must recheck
identity, owner, actual objective and release before every edge. No input
or map lookup occurs here. Course is inferred from our own translation in
the X,Z plane. It is never published as a body yaw, LivePose, walkable
route or terrain guarantee. Y is vertical. Times are monotonic seconds.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .guard import Guard, Stop
from .link import Frame, Kind, Point, Source

_RADIUS = 210.
_HEIGHT = 24.
_PATH = 320.


class ApproachStop(Stop):
    """Motion feedback ended the trial while the status grid was still valid.

    The caller may record a separate late group event only after confirming
    release. Identity, deadline, manual and worker stops never use this type.
    """


def horizontal(start: Point, end: Point) -> float:
    return math.hypot(end[0]-start[0], end[2]-start[2])


def area_distance(frame: Frame) -> float | None:
    """Horizontal gap to an area. The byte value 255 can be saturated."""
    if frame.source == Source.MARKER and frame.destination and 0 < frame.radius < 255:
        return max(0., horizontal(frame.position, frame.destination)-frame.radius)
    return None


def _area_entry(frame: Frame, origin: Point) -> Point | None:
    """A search point eight units inside a distant circle on the admission bearing.

    The center may lie beyond our local scene. Never substitute the near
    edge for a point, travel, escort, unknown task or placement. Keep the
    entry fixed across steps and detours, even after the center comes into
    range. An area does not prove the presence of any usable unit.
    """
    center = frame.destination
    gap = area_distance(frame)
    if (center is None or gap is None or gap == 0 or frame.radius <= 8
            or frame.combat or frame.secure or not frame.bound
            or not (frame.kind in (Kind.KILL, Kind.DEFEND) or frame.named_interaction)):
        return None
    distance = horizontal(origin, center)
    length = distance-frame.radius+8.
    if (not 0 < length <= _RADIUS or not center[1]
            or abs(center[1]-origin[1]) > min(_HEIGHT, max(4., .45*length))):
        return None
    # The center's elevation is a filter. It cannot describe the ground
    # at the rim. Use the existing unknown-height marker convention here.
    fraction = length/distance
    return (origin[0]+(center[0]-origin[0])*fraction, 0.,
            origin[2]+(center[2]-origin[2])*fraction)


def _angle(delta: float) -> float:
    return math.atan2(math.sin(delta), math.cos(delta))


@dataclass(frozen=True)
class Move:
    key: str
    seconds: float
    reason: str

    def __post_init__(self) -> None:
        if self.key not in ("W", "A", "D") or not .03 <= self.seconds <= .40:
            raise ValueError("invalid approach step")


@dataclass(frozen=True)
class _Area:
    """The same stationary search area must support every offset step."""
    objective: int
    kind: Kind
    center: Point
    radius: int

    @classmethod
    def search(cls, frame: Frame) -> _Area | None:
        if (frame.source == Source.MARKER and frame.destination
                and frame.kind in (Kind.KILL, Kind.DEFEND) and frame.objective
                and frame.bound and frame.reach and 16 <= frame.radius < 255
                and not (frame.blocked or frame.secure or frame.combat or frame.casting)
                and horizontal(frame.position, frame.destination) < frame.radius):
            return cls(frame.objective, frame.kind, frame.destination, frame.radius)
        return None


@dataclass(frozen=True)
class _Bypass:
    area: _Area
    point: Point
    limit: float


@dataclass(frozen=True)
class _Pending:
    origin: Point
    move: Move
    released: float
    duration: float
    area: _Area | None


class Navigator:
    """Learn turn direction, turn rate and speed from post-release positions.

    Each turn needs a new, short W displacement before trusting course again.
    The first turn is a probe. Even if the user's keys are reversed the
    signed course difference then updates the model. Stationary or strafing
    turns cannot supply evidence of a change in forward course.
    """

    def __init__(self):
        self._pending: _Pending | None = None
        self._rest: tuple[float, Point] | None = None
        self._slope = False
        self._rise: tuple[_Area, float, float, float] | None = None
        self._bypass: _Bypass | None = None
        self._bypasses = 0
        self._course: float | None = None
        self._changed: tuple[float, float] | None = None
        self._rate = math.pi  # initial hypothesis in rad/s, never a pose
        self._measured = False
        self._speed = 6.0
        self._expires = 0.
        self._stalled = 0
        self._detour = False
        self._failed_turns = 0
        self._origin: Point | None = None
        self.travelled = 0.
        self.recoveries = 0

    @property
    def settling(self) -> bool:
        """An issued movement still needs its post-release measurements."""
        return self._pending is not None

    def sent(self, frame: Frame, move: Move, released: float, duration: float) -> None:
        """Record only an accepted and released move, using actual held time."""
        if self._pending or not 0 < duration <= .52:
            raise Stop("unresolved or excessively delayed movement")
        self._pending = _Pending(frame.position, move, released, duration, _Area.search(frame))
        self._rest = None

    def _climb(self, area: _Area, pos: Point, course: float, moved: float, rise: float) -> None:
        """Use two aligned, settled uphill steps to leave a steepening approach.

        A short W can gain less than the absolute fall threshold on each
        sample yet lead straight into a wall. Try a short traverse across
        the measured incline while still on stable ground. Neither a unit
        nor the journal's center moves to this point.
        """
        previous = self._rise
        self._rise = area, course, moved, rise
        if not previous:
            return
        prior, bearing, run, gain = previous
        # Weight by displacement. A first step can straddle level and
        # sloped ground, and the next is shorter on purpose.
        if (prior != area or abs(_angle(bearing-course)) > .30
                or (rise <= .5*moved and gain <= .5*run) or gain+rise <= .45*(run+moved)):
            return
        if self._bypass or self._bypasses >= 2 or self.recoveries >= 5:
            raise ApproachStop("persistent climb across search area")
        if self._origin is None:
            raise ApproachStop("no admission point for terrain recovery")
        desired = math.atan2(area.center[2]-pos[2], area.center[0]-pos[0])
        side = 1 if _angle(desired-course) >= 0 else -1
        # If the approach is already off its original line, continue
        # around the same flank. Cutting back across the line can spend
        # the whole traverse just returning to the foot of the obstacle.
        axis = math.atan2(area.center[2]-self._origin[2], area.center[0]-self._origin[0])
        offset = ((pos[2]-self._origin[2])*math.cos(axis)
                  - (pos[0]-self._origin[0])*math.sin(axis))
        if abs(offset) > 1. and abs(_angle(axis-course)) < math.pi/3:
            side = 1 if offset > 0 else -1
        width = 10. + self._bypasses*5.
        for sign in (side, -side):
            # A little back from perpendicular keeps the probe off the
            # uphill line. Re-measure every turn, including reversed keys.
            angle = course + sign*math.radians(96)
            point = pos[0]+width*math.cos(angle), pos[1], pos[2]+width*math.sin(angle)
            if (horizontal(point, self._origin) < _RADIUS-1.
                    and horizontal(point, area.center) < area.radius-1.):
                self._bypass = _Bypass(area, point, self.travelled+width+5.)
                self._bypasses += 1
                self.recoveries += 1
                self._rise = None
                return
        raise ApproachStop("no room to turn across search area")

    def observe(self, frame: Frame, now: float) -> bool:
        """Wait at least one publication interval after releasing a control.

        A ceiling on the sum of observed steps and a separate radius from
        admission limit oscillation and displacement even with no progress.
        """
        pos = frame.position
        if self._origin is None:
            self._origin = pos
        area = _Area.search(frame)
        if self._bypass and self._bypass.area != area:
            self._bypass = None
        if self._rise and self._rise[0] != area:
            self._rise = None
        if horizontal(pos, self._origin) > _RADIUS or abs(pos[1]-self._origin[1]) > _HEIGHT:
            raise Stop("left the trial area")
        pending = self._pending
        if pending is None:
            return True
        origin, duration = pending.origin, pending.duration
        moved = horizontal(pos, origin)
        if self.travelled + moved > _PATH:
            raise Stop("trial path limit reached")
        height = abs(pos[1]-origin[1])
        if height > max(.85, moved*.85):
            raise ApproachStop("unsafe grade or fall")
        if pending.move.key == "W" and moved > .6 + 12*duration:
            raise ApproachStop("implausible speed for a walking approach")
        if pending.move.key != "W" and moved > Guard.max_idle_displacement:
            raise ApproachStop("movement during a turn, check strafe bindings")

        # W-up can precede the last reported translation by several game
        # samples, especially downhill. Require a stationary pair before
        # attributing the full distance to this step or starting another.
        # At 1/64-unit quantization .06 permits a little jitter on all axes.
        elapsed = now - pending.released
        if elapsed > .60:
            raise ApproachStop("movement did not settle after release")
        if elapsed < .04:
            return False
        if self._rest is None or math.dist(self._rest[1], pos) > .06:
            self._rest = now, pos
            return False
        if elapsed < .14 or now-self._rest[0] < .075:
            return False
        self._pending = self._rest = None
        self.travelled += moved
        if pending.move.key != "W":
            # Retain a rise through a small correction. The next W
            # must independently confirm that the bearings still align.
            if self._course is not None:
                signed = duration if pending.move.key == "D" else -duration
                self._changed = self._course, signed
            self._course = None
            self._detour = False
            return True
        if moved < max(.14, .7*duration):
            self._rise = None
            self._course = self._changed = None
            self._stalled += 1
            if self._stalled >= 3 or self.recoveries >= 5:
                raise ApproachStop("approach obstructed")
            self._detour = True
            self.recoveries += 1
            return True
        # Reduce exposure on uneven ground before the hard grade limit.
        # Each later step still needs its own stability and fall checks.
        self._slope = height > moved*.45
        self._stalled = 0
        self._speed = min(10., max(3., .6*self._speed+.4*moved/duration))
        course = math.atan2(pos[2]-origin[2], pos[0]-origin[0])
        rise = pos[1]-origin[1]
        if area and pending.area == area and rise > max(.1, .3*moved):
            self._climb(area, pos, course, moved, rise)
        else:
            self._rise = None
        if self._changed:
            previous, signed = self._changed
            self._changed = None
            rate = _angle(course-previous)/signed
            if .5 <= abs(rate) <= 7.5:
                # Short turns incur higher relative timing error. Smooth
                # those only after a direction has actually been measured.
                if self._measured and self._rate*rate > 0:
                    rate = .70*self._rate + .30*rate
                self._rate, self._measured, self._failed_turns = rate, True, 0
            else:
                self._failed_turns += 1
                if self._failed_turns >= 2:
                    raise ApproachStop("two turns without reliable course feedback")
        self._course, self._expires = course, now+3.
        return True

    def approach(self, frame: Frame, now: float, *, stop_at: float,
                 face: bool = False, search_area: bool = False) -> Move | None:
        """Aim at the latest eligible location, and step only as far as needed.

        face allows a short direction measurement after a rejected in-range
        cast. Zero height on a marker is unknown. Markers with infeasible
        elevation or beyond the local scene do not justify blind travel.
        """
        dest, pos = frame.destination, frame.position
        if self._pending or not dest or not frame.objective or frame.casting:
            return None
        if (search_area and frame.source == Source.MARKER and self._origin is not None
                and horizontal(self._origin, dest) > _RADIUS):
            dest = _area_entry(frame, self._origin)
            if dest is None:
                return None
            stop_at = 2.
        distance = horizontal(pos, dest)
        if distance > _RADIUS or distance < .8 or (distance <= stop_at and not face):
            return None
        # Never start toward a fixed marker known to be outside the
        # admission envelope. Check against the initial scene, even
        # when the local slope is gentle. A zero map height is unknown.
        if frame.source == Source.MARKER and self._origin is not None:
            if (horizontal(dest, self._origin) > _RADIUS
                    or (dest[1] != 0 and abs(dest[1]-self._origin[1]) > _HEIGHT)
                    or self.travelled + distance - stop_at > _PATH):
                return None
        if ((frame.source != Source.MARKER or dest[1] != 0)
                and abs(dest[1]-pos[1]) > max(4., .45*distance)):
            return None
        bypass = self._bypass
        if bypass and search_area and bypass.area == _Area.search(frame):
            span = horizontal(pos, bypass.point)
            if span <= 1.:
                self._bypass = None
            elif (self.travelled+span > bypass.limit
                  or self.travelled+span+horizontal(bypass.point, dest)-stop_at > _PATH):
                raise ApproachStop("insufficient room for a bounded traverse")
            else:
                dest, distance, stop_at = bypass.point, span, .9
        if self._detour:
            # At most two redirects per obstruction. Second tries the
            # opposite side. Both require a measured translation to proceed.
            return Move("D", .19, "clear obstruction") if self._stalled == 1 else Move(
                "A", .37, "try opposite side")
        if self._course is None or now > self._expires:
            self._course = None
            return Move("W", .10 if self._bypass else .14, "measure forward course")
        desired = math.atan2(dest[2]-pos[2], dest[0]-pos[0])
        error = _angle(desired-self._course)
        if abs(error) > (.34 if face or distance < 7 else .19):
            time_to_turn = error/self._rate
            # Avoid aliasing an unknown turn speed past +/- pi. Observe
            # again after each correction instead of queuing more turns.
            cap = .28 if self._measured else .19
            return Move("D" if time_to_turn > 0 else "A",
                        min(cap, max(.045, abs(time_to_turn)*.94)), "correct course")
        if distance <= stop_at:
            return None
        cap = .14 if self._slope else .25 if self._bypass else .38
        reason = "cross incline" if self._bypass else "close distance"
        return Move("W", min(cap, max(.075, (distance-stop_at)/self._speed)), reason)
