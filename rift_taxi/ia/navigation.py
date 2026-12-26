"""Observed approaches inside a single, visually checked IA scene.

This module plans one bounded input at a time. The driver must recheck
identity, owner, actual objective and release before every edge. No input
or map lookup occurs here. Course is inferred from our own translation in
the X,Z plane. It is never published as a body yaw, LivePose, walkable
route or terrain guarantee. Y is vertical. Times are monotonic seconds.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from .guard import Guard, Stop
from .hunt_entry import HuntBend, HuntEntry, lane_bearing, lane_matches
from .link import Frame, Kind, Point, Source
from .steering import (FLANK_LIMIT, Contact, Slide, approach_state, close_attacker, fixed_approach,
                       high_marker_turn, horizontal, opening, same_range_refusal, search_turn,
                       slope_deflection, wrap_angle)

if TYPE_CHECKING:
    from .cover import SightGuide


_RADIUS = 210.
_HEIGHT = 24.
_PATH = 320.
# Leave six units of the measured height budget in reserve when
# searching the near side of a hunt whose center is above the scene.
_SEARCH_HEIGHT = .75*_HEIGHT
# Keep the original ceiling on one unresolved approach. Multiple
# completed stages can warrant more detours within the *same* radius,
# distance and time limits. Never grant more than three full allowances.
_STAGE_RECOVERIES = 5
_TRIAL_RECOVERIES = 3 * _STAGE_RECOVERIES
# Larger angles need a stationary correction on an ordinary approach.
# The wide, open running case at the end of ForwardRun can allow more.
_BEND = 1.35


class ApproachStop(Stop):
    """Motion feedback ended the trial while the status grid was still valid.

    The caller may record a separate late group event only after confirming
    release. Identity, deadline, manual and worker stops never use this type.
    """


def area_distance(frame: Frame) -> float | None:
    """Horizontal gap to an area. The byte value 255 can be saturated."""
    if frame.source == Source.MARKER and frame.destination and 0 < frame.radius < 255:
        return max(0., horizontal(frame.position, frame.destination)-frame.radius)
    return None


def _uphill_hunt_stop(frame: Frame, origin: Point) -> float | None:
    """Remaining XZ distance to the real marker at the end of a local search.

    A hunt's center height is not the ground elevation at the rim. A
    broad uphill area can overlap the player even when its center is
    too high. Limit radial progress to what an ordinary .45 grade would
    cover on three quarters of the height budget. Require a band at
    least eight units inside the circle and two units short of the
    grade cutoff. Recomputing from the admission position keeps the
    endpoint fixed through turns, selections and counter changes.
    """
    center = frame.destination
    if (not center or not center[1] or frame.source != Source.MARKER
            or frame.kind not in (Kind.KILL, Kind.DEFEND) or not 16 <= frame.radius < 255
            or not frame.bound or not frame.can_target or not frame.reach or frame.target
            or frame.flags or frame.action or frame.health < 55
            or abs(frame.position[1]-origin[1]) >= _SEARCH_HEIGHT):
        return None
    span, rise = horizontal(origin, center), center[1]-origin[1]
    if rise <= _HEIGHT or span > _RADIUS:
        return None
    remaining = max(span-_SEARCH_HEIGHT/.45, rise/.45+2.)
    return remaining if remaining <= frame.radius-8. and remaining < span else None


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

    @staticmethod
    def combat_marker(frame: Frame) -> bool:
        """A point for a placed tool also uses MARKER, but has no search circle."""
        return frame.source == Source.MARKER and frame.kind in (Kind.KILL, Kind.DEFEND)

    @classmethod
    def search(cls, frame: Frame) -> _Area | None:
        if (cls.combat_marker(frame) and frame.destination and frame.objective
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


@dataclass
class _Turn:
    """Signed actual hold time since the last measured course.

    Only stationary turns on an unchanged goal can guide further travel.
    A recently uncovered shot can retain an aim-only reference during
    braking. A new displacement is still required to measure the rate.
    """
    before: float
    held: float
    released: float
    intent: tuple | None = None
    aim_only: tuple | None = None


@dataclass(frozen=True)
class _Pending:
    origin: Point
    move: Move
    released: float
    duration: float
    area: _Area | None
    intent: tuple
    running: bool = False
    stalled_run: bool = False
    facing: float | None = None


class ApproachGuide(Protocol):
    """Optional field or local firing-position advice.

    Advice can change a bearing or flag cover. It must not replace the
    selected unit, task marker, range check, frame or measured movement.
    A missing path must raise ApproachStop rather than fall back to W.
    """

    def covered(self, frame: Frame) -> bool: ...

    def room(self, frame: Frame, course: float | None, speed: float) -> bool:
        """Can a running course measurement fit before the next obstacle?"""
        ...

    def steer(self, frame: Frame, goal: Point, stop_at: float) -> tuple[float, float]:
        """Return a direction (radians, +X toward +Z) and remaining walking distance."""
        ...


class Navigator:
    """Learn turn direction, turn rate and speed from post-release positions.

    Without stationary facing each turn needs a new displacement to
    establish forward course. With it, settled bearings can calibrate a
    turn without a W probe. Neither path invents distance from rotation.
    A reversed key layout is learned through the signed angular change.
    """

    def __init__(self, *, guide: ApproachGuide | None = None, mapped_hunts: bool = True,
                 survey_search: bool = True):
        self._field = guide
        self._entry = HuntEntry() if mapped_hunts else None
        self._survey_search = mapped_hunts and survey_search
        self._bend = HuntBend() if self._survey_search else None
        self._lane: HuntBend | None = None
        self.sight: SightGuide | None = None
        # The admitted scene can also veto a drifting forward hold
        # when the originally straight approach needed no detour.
        self.clearance: SightGuide | None = None
        self._pending: _Pending | None = None
        self._settling_path: list[Frame] = []
        self._leg: tuple[Frame, Point, float, float | None] | None = None
        self._running: ForwardRun | None = None
        self._rest: tuple[float, Point] | None = None
        self._slope = False
        self._rise: tuple[_Area, float, float, float] | None = None
        self._bypass: _Bypass | None = None
        self._bypasses = 0
        self._course: float | None = None
        self._changed: _Turn | None = None
        self._rate = math.pi  # initial hypothesis in rad/s, never a pose
        self._measured = False
        self.facing: float | None = None  # fresh for one stationary decision only
        self._speed = 6.0
        self._expires = 0.
        self._stalled = 0
        self._detour = False
        self._obstruction: tuple | None = None
        self._contact: Contact | None = None
        self._last_wall: Contact | None = None
        self._failed_turns = 0
        self._origin: Point | None = None
        self.travelled = 0.
        self.recoveries = 0
        self._prior_recoveries = 0

    @property
    def guide(self) -> ApproachGuide | None:
        """Local cover advice is transient. The full field is offline only."""
        return self.sight or self._field or self._lane

    @property
    def can_recover(self) -> bool:
        """Check the current stage and the cumulative trial independently."""
        return (self.recoveries < _TRIAL_RECOVERIES
                and self.recoveries - self._prior_recoveries < _STAGE_RECOVERIES)

    def next_stage(self) -> None:
        """Retire past obstacles only after Pilot corroborates progress.

        Do not erase telemetry, stalled probes, pending releases, an
        active detour or any of the absolute motion limits.
        """
        self._prior_recoveries = self.recoveries

    @property
    def settling(self) -> bool:
        """An issued movement still needs its post-release measurements."""
        return self._pending is not None

    @property
    def settling_forward(self) -> bool:
        """A translated XYZ may still be newer than the visible grid."""
        return bool(self._pending and self._pending.move.key == "W")

    def _at_rest(self, pos: Point, now: float) -> bool:
        """Test the second position without consuming the pending move.

        Both the pre-read gate and observe() use the same two-publication
        rule. A first position is recorded only by observe(), after the
        path, strafe, grade, release-time and displacement checks.
        """
        return (self._pending is not None and self._rest is not None
                and .14 <= now-self._pending.released <= .60
                and now-self._rest[0] >= .075 and math.dist(self._rest[1], pos) <= .06)

    def wait_for_turn(self, frame: Frame, now: float) -> bool:
        """Defer a stationary pose until this frame could settle an A/D tap.

        The driver must still feed every waiting frame to observe(), even
        on timeout. Keep the before-turn heading for signed calibration.
        """
        return (self._pending is not None and self._pending.move.key in ("A", "D")
                and not self._at_rest(frame.position, now))

    def sent(self, frame: Frame, move: Move, released: float, duration: float) -> None:
        """Record only an accepted and released move, using actual held time."""
        self._settling_path.clear()
        run, self._running = self._running, None
        if run and run.distance >= .28:
            # The measured arc is already accounted for. Only the tail
            # between the last sample and settling remains to be measured.
            if (self._pending or move.key != "W" or frame != run.start
                    or not 0 <= released-run.observed <= .35 or not 0 < duration):
                raise Stop("unresolved or excessively delayed running movement")
            self.travelled += run.distance
            if (self.sight is not None and self._changed and self._measured
                    and 0. <= released-self._changed.released <= .30
                    and not self.sight.covered(run.last)
                    and approach_state(frame) == approach_state(run.last)):
                # Sight can open between a running turn and the first
                # straight chord. Retain that recent turn for a limited
                # stationary aim on the exact same unit. No yaw is written.
                self._changed.aim_only = approach_state(run.last)
            self._pending = _Pending(run.last.position, move, released,
                                     released-run.observed+.12, _Area.search(run.last),
                                     approach_state(frame), True, run.stalled(released), self.facing)
            self._rest = None
            return
        if self._pending or not 0 < duration <= .52:
            raise Stop("unresolved or excessively delayed movement")
        self._pending = _Pending(frame.position, move, released, duration, _Area.search(frame),
                                 approach_state(frame), facing=self.facing)
        self._rest = None

    def begin_run(self, frame: Frame, move: Move, now: float) -> ForwardRun | None:
        """Only a fresh eligible forward proposal can start a continuous leg."""
        leg, self._leg = self._leg, None
        if not leg or move.key != "W" or frame != leg[0] or self._pending or self._running:
            return None
        self._running = ForwardRun(self, frame, leg[1], leg[2], now, retry_limit=leg[3])
        return self._running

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
        if (prior != area or abs(wrap_angle(bearing-course)) > .30
                or (rise <= .5*moved and gain <= .5*run) or gain+rise <= .45*(run+moved)):
            return
        if self._bypass or self._bypasses >= 2 or not self.can_recover:
            raise ApproachStop("persistent climb across search area")
        if self._origin is None:
            raise ApproachStop("no admission point for terrain recovery")
        desired = math.atan2(area.center[2]-pos[2], area.center[0]-pos[0])
        side = 1 if wrap_angle(desired-course) >= 0 else -1
        # If the approach is already off its original line, continue
        # around the same flank. Cutting back across the line can spend
        # the whole traverse just returning to the foot of the obstacle.
        axis = math.atan2(area.center[2]-self._origin[2], area.center[0]-self._origin[0])
        offset = ((pos[2]-self._origin[2])*math.cos(axis)
                  - (pos[0]-self._origin[0])*math.sin(axis))
        if abs(offset) > 1. and abs(wrap_angle(axis-course)) < math.pi/3:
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
        # A bend belongs to one proposal or hold. It has to qualify
        # again before the next action, including after an ambush.
        self._lane = None
        pos = frame.position
        if self._origin is None:
            self._origin = pos
        area = _Area.search(frame)
        if self._changed and self._changed.intent != approach_state(frame):
            self._changed.intent = None
        if self._changed and self._changed.aim_only != approach_state(frame):
            self._changed.aim_only = None
        # An ordinary stalled approach can start outside the circle.
        # The in-area condition belongs only to an active search flank.
        left_search = self._contact and _Area.combat_marker(frame) and not area
        # Moving the goal invalidates a turn's intent above. Only an
        # observed grade can retain the same world-space escape point,
        # after checking the patrol separately on the latest sample.
        grade = self._contact is not None and self._contact.grade_target is not None
        if grade and self._contact.track_patrol(frame):
            self._obstruction = approach_state(frame)
        elif self._obstruction is not None and (grade or left_search or self._obstruction != approach_state(frame)):
            self._obstruction = self._contact = self._last_wall = None
            self._detour, self._stalled = False, 0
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
        if self._slope and pending.move.key == "W" and not pending.running:
            self._settling_path.append(frame)
        if elapsed < .04:
            return False
        if not self._at_rest(pos, now):
            if self._rest is None or math.dist(self._rest[1], pos) > .06:
                self._rest = now, pos
            return False
        self._pending = self._rest = None
        self.travelled += moved
        # A delayed last translation or changed objective cancels a
        # suspected stall. A confirmed halt needs no extra press of W
        # into the same wall. Charge the ordinary failed-step budget.
        stalled_run = pending.stalled_run and moved < .08 and pending.intent == approach_state(frame)
        if pending.running and not stalled_run:
            # Course and grade came from the latest in-motion samples.
            # Using the chord from DOWN to UP would undo a running turn.
            if moved > .3 and height > moved*.45:
                self._slope = True
            return True
        if pending.move.key != "W":
            # Retain a rise through a small correction. The next W
            # must independently confirm that the bearings still align.
            signed = duration if pending.move.key == "D" else -duration
            if pending.facing is not None and self.facing is not None:
                # Stationary turns can measure a sign without sending W.
                # Keep the measured translation history separate. Never
                # infer a displacement from a change in orientation.
                self._changed = None
                self._turn_response(wrap_angle(self.facing-pending.facing)/signed)
            elif self._course is not None:
                intent = pending.intent if pending.intent == approach_state(frame) else None
                self._changed = _Turn(self._course, signed, pending.released, intent)
            elif self._changed:
                # Measure against the entire signed turn, including
                # a bounded second correction before the first W probe.
                if signed*self._changed.held > 0:
                    self._changed.held += signed
                else:
                    self._changed = None
            self._course = None
            self._detour = bool(self._detour and self._contact and pending.intent == approach_state(frame)
                                and self._contact.after_turn(pending.move.key, duration))
            return True
        if moved < max(.14, .7*duration):
            self._rise = None
            if pending.intent != approach_state(frame):
                # A different task stopped the step. Lack of movement
                # says nothing about the new approach.
                self._course = self._changed = None
                return True
            # The starting sample indicates the steering mode, never
            # the current direction at the end of a curved run.
            self._note_contact(frame, now, stalled_run=stalled_run, stationary=pending.facing is not None)
            self._course = self._changed = None
            self._stalled += 1
            if self._stalled >= 3 or not self.can_recover:
                raise ApproachStop("approach obstructed")
            self._detour = True
            self.recoveries += 1
            return True
        if self._grade_contact(frame, pending, now):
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
        self._measure_course(course, now)
        return True

    def _grade_contact(self, frame: Frame, pending: _Pending, now: float) -> bool:
        """Avoid calibrating a turn from a downhill slide on a ranged retry.

        After a rejected shot W can run against a building while the client
        reports an oblique downhill translation. There was no A/D input.
        Redirect on the observed side, retaining the usual retry allowance,
        obstruction budget and immediate cancellation on a changed target.
        """
        goal, course = frame.destination, self._course
        if (not self._slope or self.guide or self._contact or self._bypass
                or self._changed or not self._measured or course is None or now > self._expires
                or frame.source != Source.OBJECTIVE or not fixed_approach(frame) or not goal
                or frame.action not in (1, 2, 3, 4) or frame.reach < 12
                or not 7. <= horizontal(pending.origin, goal) <= frame.reach+.03):
            return False
        x, _, z = pending.origin
        if abs(wrap_angle(math.atan2(goal[2]-z, goal[0]-x)-course)) > .34:
            return False
        bend = slope_deflection(pending.origin, course, self._settling_path, pending.intent)
        if bend is None:
            return False
        if not self.can_recover:
            raise ApproachStop("grade recovery budget exhausted")
        # Follow the observed tangent with a small outward angle. A fixed
        # perpendicular retreat can waste the remaining retry distance
        # before clearing even a short face. The lateral aim stays inside
        # the same eight-unit allowance as other contacts. Do not reuse
        # the distorted displacement as the basis for a turn measurement.
        x, y, z = frame.position
        # Aim 2.5 units clear of the tangent across a normal 6.4-unit
        # flank. This leaves room for error in a short observed chord.
        span = .8*FLANK_LIMIT
        correction = abs(bend)+math.asin(2.5/span)
        angle = course+math.copysign(correction, bend)
        point = x+span*math.cos(angle), y, z+span*math.sin(angle)
        self._contact = Contact(frame.position, course, self.travelled+FLANK_LIMIT, now+8., point,
                                "D" if self._rate*bend > 0 else "A", min(.77, correction/abs(self._rate)),
                                grade_target=frame)
        self._obstruction, self._detour = pending.intent, True
        self._course = self._rise = None
        self._stalled = 0
        self.recoveries += 1
        return True

    def _note_contact(self, frame: Frame, now: float, *, stalled_run: bool, stationary=False) -> None:
        """Require prior travel toward a stationary selected unit or tool point.

        A marker at unknown height, a short alignment probe, or a player
        already in combat cannot start a new lateral search. The explicit
        offline guide has separate information and must repair its own path.
        """
        self._obstruction = approach_state(frame)
        pos, goal = frame.position, frame.destination
        if self._contact and self._stalled:
            self._contact.note_slide(pos)
        elif self._contact:
            # We translated, then hit another surface on the same flank.
            # Give the corner more space within the existing allowance.
            self._contact.widen()
        if (self.guide is not None or self._contact or self._stalled or not goal
                or (self._slope and not (self._measured and self._origin))
                or not fixed_approach(frame) or horizontal(pos, goal) < 7.):
            return
        bearing = math.atan2(goal[2]-pos[2], goal[0]-pos[0])
        # A turn can end at a wall before the new heading is known.
        # In that case use only the measured closing progress from the
        # run. A short step still requires a recent aligned course.
        if not stalled_run and (self._course is None or now > self._expires
                                or abs(wrap_angle(self._course-bearing)) > .5):
            return
        self._contact = Contact(pos, bearing, self.travelled+FLANK_LIMIT, now+8., stationary=stationary)
        if self._measured and self._origin:
            # A selected unit has a stable identity. The nearest placement
            # marker can switch as we walk and has no unit to bind. Keep
            # the previous side for those site searches.
            gap = horizontal(pos, goal) if frame.target else math.inf
            # A previous stall is useful for one detour and a short
            # return approach. Never extend its actual movement allowance.
            previous = self._last_wall
            if previous and (now >= previous.expires or self.travelled >= previous.limit+6.):
                previous = None
            self._contact.plan_turn(self._origin, self._rate, gap=gap, previous=previous,
                                    slope=self._slope)
            if not self._slope:
                self._last_wall = self._contact

    def seek_opening(self, first: Frame, second: Frame, frame: Frame, now: float, *, final: bool) -> None:
        """Consider a different line after facing a stationary target did not help.

        Only spend part of the existing ranged retry budget. A close
        attack, combat, a changing button or a moving target retains
        ordinary feedback handling. Missing a hit alone does not tell
        us the type, direction or extent of an obstruction.
        """
        pos, goal = frame.position, frame.destination
        budget = min(8., frame.reach/3.)
        course = self.facing if self.facing is not None else self._course if now <= self._expires else None
        # A stationary re-aim can skip the final W probe which used
        # to retire the first diagonal. A new rejected shot can spend
        # its own allowance once the previous path has less than a step
        # left. This never retires a physical obstacle or a live flank.
        prior = self._contact
        spent = (final and self.facing is not None and prior is not None
                 and prior.probe_reserve is not None and prior.probe_reserve > 0
                 and 0. <= prior.limit-self.travelled < .9 and now < prior.expires
                 and self._obstruction == approach_state(frame))
        # A medium-range spell can leave less than ten units after the
        # first sidestep. Preserve the second bearing while two full
        # strides still fit. Never offer this correction in melee.
        if (self.guide is not None or self._origin is None or self._pending or self._slope
                or (self._contact and not spent) or self._stalled or not self.can_recover
                or course is None or not goal
                or approach_state(first) != approach_state(frame) or approach_state(second) != approach_state(frame)
                or frame.source != Source.OBJECTIVE or not fixed_approach(frame)
                or not frame.action or frame.reach < 12
                or not min(10., 2*budget) <= math.dist(pos, goal) <= frame.reach+.03):
            return
        bearing = math.atan2(goal[2]-pos[2], goal[0]-pos[0])
        if abs(wrap_angle(course-bearing)) > .34:
            return
        aim = opening(self._origin, first.position, pos, goal, frame.reach, budget)
        if aim is None:
            return
        angle, length = aim.angle, aim.length
        point = pos[0]+length*math.cos(angle), pos[1], pos[2]+length*math.sin(angle)
        if horizontal(point, self._origin) < _RADIUS-1. and self.travelled+budget < _PATH:
            self._obstruction = approach_state(frame)
            self._contact = Contact(pos, bearing, self.travelled+budget, now+8., point)
            if aim.diagonal:
                # Reserve space for the short course probe below, in
                # addition to the running hold's 35 ms braking margin.
                # The final shot only needs an in-place correction.
                self._contact.probe_reserve = 0. if final else .35
            self.recoveries += 1

    def _flank(self, pos: Point, dest: Point, now: float, stop_at: float) -> Point | None:
        """Keep a measured sidestep long enough to avoid aiming straight back.

        This changes only the steering aim. Recheck the ordinary case's
        admission radius and travel envelope, then the original objective
        on each fresh sample. There is no claim about free space ahead.
        """
        contact = self._contact
        if not contact:
            return None
        if now >= contact.expires or self.travelled >= contact.limit:
            raise ApproachStop("approach obstructed after bounded lateral search")
        if contact.point is None and self._course is None:
            return None  # Wait for a measured displacement before choosing a side.
        point = contact.flank(pos, self._course, self.travelled)
        if point is None:
            self._contact = None
            return None
        span = horizontal(pos, point)
        # Only the near edge of the pass-through band needs to fit.
        # The total measured travel limit is still checked on every tick.
        if (self._origin is None or horizontal(point, self._origin) >= _RADIUS-1.
                or self.travelled+span-1.15 > contact.limit
                or self.travelled+span+horizontal(point, dest)-stop_at > _PATH):
            raise ApproachStop("insufficient room for obstruction recovery")
        return point

    def _measure_course(self, course: float, now: float) -> None:
        # Do not recalibrate from a turn made before a long stationary
        # fight. The new forward displacement still restores the course.
        turn, self._changed = self._changed, None
        # The observation window for this response begins with the
        # actual release, even if the turn used the last fresh course.
        if turn and 0. <= now-turn.released <= 3.:
            previous, signed = turn.before, turn.held
            self._turn_response(wrap_angle(course-previous)/signed)
        self._course, self._expires = course, now+3.

    def _turn_response(self, rate: float) -> None:
        """Learn either key layout, never swap it on a deflected chord."""
        if .5 <= abs(rate) <= 7.5 and (not self._measured or self._rate*rate > 0):
            if self._measured:
                rate = .70*self._rate + .30*rate
            self._rate, self._measured, self._failed_turns = rate, True, 0
        else:
            self._failed_turns += 1
            if self._failed_turns >= 2:
                raise ApproachStop("two turns without reliable course feedback")

    def aim(self, frame: Frame, now: float) -> Move | None:
        """Turn toward a ready enemy outside the recent direction of travel.

        An estimate can ask us to delay a cast. It cannot establish
        readiness, authorize a key, or substitute for movement feedback.
        Do not step into a wall just to learn heading before the first
        shot. A detour can leave us facing sideways when this retry's
        walking allowance is spent. The flank guides only travel. Aim
        at the actual recipient even while that flank is remembered.
        The next approach must still measure displacement.
        """
        goal, pos = frame.destination, frame.position
        # Check the actual recipient of a ready assist or interrupt too.
        # Pilot still applies ordinary target and combat eligibility before
        # issuing any turn and checks the interrupt again after settling.
        # With a fresh stationary bearing the grid error at 0.8 units is
        # under two degrees. Keep the more conservative travel-only gate
        # below and avoid aim corrections on nearly overlapping positions.
        if (self.facing is not None and goal and frame.target and frame.target_health and frame.bound
                and frame.source in (Source.OBJECTIVE, Source.ATTACKER, Source.ASSIST)
                and frame.action in (1, 2, 3, 4, 6)
                and not (frame.blocked or frame.casting or self._pending or self._stalled)
                and horizontal(pos, goal) >= .8):
            return self._stationary_aim(frame, goal)
        if (not self._measured or now > self._expires or self._pending or self._stalled
                or not fixed_approach(frame) or frame.source != Source.OBJECTIVE
                or frame.action not in (1, 2, 3, 4) or not goal or horizontal(pos, goal) < 1.5):
            return None
        return self._stationary_aim(frame, goal)

    def face_attacker(self, frame: Frame, now: float) -> Move | None:
        """Consider only an in-place turn after Pilot observes incoming damage.

        A behind-the-player target may never expose a usable ability. Do
        not require a failed cast first, or walk to guess a heading. Require
        a course AND a signed turn response measured on the approach.
        The ordinary cap on accumulated turning applies across releases.
        """
        goal = frame.destination
        if (not goal or not close_attacker(frame)
                or (self.facing is None and (not self._measured or now > self._expires))
                or self._pending or self._running or self._stalled or self._contact):
            return None
        if self.facing is not None:
            return self._stationary_aim(frame, goal)
        if self._course is not None:
            # The absence of a button alone says nothing about facing.
            # Skip small adjustments within the forward field of view.
            bearing = math.atan2(goal[2]-frame.position[2], goal[0]-frame.position[0])
            if abs(wrap_angle(bearing-self._course)) <= math.pi/3:
                return None
        return self._stationary_aim(frame, goal)

    def _stationary_aim(self, frame: Frame, goal: Point) -> Move | None:
        """Spend at most 2.45 modeled radians from a fresh forward course.

        A continuation must still point in the original direction and
        concern the same subject. The next shot requires its own live
        eligibility check. This cannot authorize walking on inferred yaw.
        """
        pos = frame.position
        if self.facing is not None:
            # Direct stationary observations are never integrated across
            # releases. A new tap needs an independently checked basis.
            error = wrap_angle(math.atan2(goal[2]-pos[2], goal[0]-pos[0])-self.facing)
            if abs(error) < .25:
                return None
            turn = error/self._rate
            return Move("D" if turn > 0 else "A",
                        min(.28 if self._measured else .19, max(.045, abs(turn)*.94)),
                        "face selected enemy")
        course, held = self._course, 0.
        if course is None:
            turn = self._changed
            if turn is None or approach_state(frame) not in (turn.intent, turn.aim_only):
                return None
            held = turn.held
            course = turn.before+self._rate*held
        angle = wrap_angle(math.atan2(goal[2]-pos[2], goal[0]-pos[0])-course)
        delta = angle/self._rate
        room = 2.45/abs(self._rate)-abs(held)
        if abs(angle) < .70 or room < .05 or held*delta < 0:
            return None
        return Move("D" if delta > 0 else "A", min(.28, room, .94*abs(delta)),
                    "face selected enemy")

    def covered(self, frame: Frame) -> bool:
        """Keep the original offline field limited to ordinary first shots."""
        if self.sight is not None:
            return self.sight.covered(frame)
        return bool(self.guide is not None and frame.source == Source.OBJECTIVE
                    and frame.target and frame.destination and frame.action in (1, 2, 3, 4)
                    and not (frame.combat or frame.secure or frame.casting)
                    and self.guide.covered(frame))

    def approach(self, frame: Frame, now: float, *, stop_at: float,
                 face: bool = False, search_area: bool = False) -> Move | None:
        """Aim at the latest eligible location, and step only as far as needed.

        face allows a short direction measurement after a rejected in-range
        cast. Zero height on a marker is unknown. Markers with infeasible
        elevation or beyond the local scene do not justify blind travel.
        """
        self._leg = self._lane = None
        dest, pos = frame.destination, frame.position
        if self._pending or not dest or not frame.objective or frame.casting:
            return None
        if search_area and frame.source == Source.MARKER and self._origin is not None:
            span = horizontal(self._origin, dest)
            rise = dest[1]-self._origin[1]
            if (self._entry and self.clearance and self.facing is not None
                    and self.guide is None and not face and _HEIGHT < rise <= .45*span
                    and _uphill_hunt_stop(frame, self._origin) is None):
                # A distant, elevated center can hide a reachable near
                # rim. Only a surveyed corridor qualifies here. Never
                # convert it to a point quest or raise the height limit.
                dest = self._entry.find(frame, self._origin, self.clearance, radius=_RADIUS,
                                        height=_SEARCH_HEIGHT, remaining=_PATH-self.travelled)
                if dest is None:
                    return None
                stop_at = 2.
            elif span > _RADIUS:
                dest = _area_entry(frame, self._origin)
                if dest is None:
                    return None
                stop_at = 2.
        distance = horizontal(pos, dest)
        covered = self.covered(frame)
        if distance > _RADIUS or distance < .8 or (distance <= stop_at and not face and not covered):
            return None
        # An inaccessible point stays inaccessible. For an eligible area
        # only, stop well short of a high center. Keep its actual XYZ for
        # grade, direction and continuity checks during the forward hold.
        if frame.source == Source.MARKER and self._origin is not None:
            if dest[1] and abs(dest[1]-self._origin[1]) > _HEIGHT:
                limit = _uphill_hunt_stop(frame, self._origin) if search_area else None
                if limit is None or distance <= limit:
                    return None
                stop_at = max(stop_at, limit)
                if (self._survey_search and self._entry and self.clearance and self.facing is not None
                        and not (face or self.guide or self._contact or self._bypass or self._stalled)
                        and abs(dest[1]-pos[1]) > max(4., .45*distance)):
                    # The marker's elevation no longer describes the
                    # remaining approach. Only survey the original inner
                    # search, stopping two units short of its radial cap.
                    dest = self._entry.inside(frame, self._origin, self.clearance, limit=stop_at,
                                              height=_SEARCH_HEIGHT, remaining=_PATH-self.travelled)
                    if dest is None:
                        return None
                    distance, stop_at = horizontal(pos, dest), 2.
                    if distance <= stop_at:
                        return None
            if (horizontal(dest, self._origin) > _RADIUS
                    or self.travelled + distance - stop_at > _PATH):
                return None
        if ((frame.source != Source.MARKER or dest[1] != 0)
                and abs(dest[1]-pos[1]) > max(4., .45*distance)):
            return None
        if self.facing is not None and face and distance <= stop_at and frame.action:
            return self._stationary_aim(frame, dest) if distance >= 1.5 else None
        # A W probe between each turn can circle a nearby attacker.
        # Only after a rejected cast, allow a brief stationary response
        # to this same engaged unit. An ongoing turn has its own short
        # deadline from the first release, never extended by another tap.
        if (face and (distance <= 6. or distance <= stop_at)
                and self._measured and frame.combat and not self._contact
                and frame.source in (Source.ATTACKER, Source.OBJECTIVE)
                and frame.action in (1, 2, 3, 4) and frame.target and frame.bound):
            turn = self._changed
            if ((self._course is not None and now <= self._expires)
                    or (turn and turn.intent == approach_state(frame) and 0. <= now-turn.released < 1.8)):
                return self._stationary_aim(frame, dest)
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
            if self.sight is not None and self.facing is None and self._stalled:
                # In an unmeasured head-on contact, opposite short probes
                # can both still point into the same face. Turn farther
                # with the second attempt. Do not buy another recovery.
                return Move("D", .39, "turn away from cover")
            if self._contact:
                if now >= self._contact.expires or self.travelled >= self._contact.limit:
                    raise ApproachStop("approach obstructed after bounded lateral search")
                duration = self._contact.remaining or 1.22/abs(self._rate)
                return Move(self._contact.turn, min(.39, duration), "clear obstruction")
            if self.guide is None and distance >= 7. and not self._slope:
                # Opposite small taps can both point into a head-on
                # obstruction, including a stall mid-turn without a
                # useful course. Spend the same two attempts on one
                # side, checking motion after EACH. Only _note_contact
                # can start a new flank after a measured approach.
                key = "D" if fixed_approach(frame) else None
                if search_area and self._measured and self._origin:
                    key = search_turn(frame, self._origin, self._rate) or key
                if key:
                    return Move(key, min(.39, 1.22/abs(self._rate)), "clear obstruction")
            # At most two redirects per obstruction. Second tries the
            # opposite side. Both require a measured translation to proceed.
            return Move("D", .19, "clear obstruction") if self._stalled == 1 else Move(
                "A", .37, "try opposite side")
        point = self._flank(pos, dest, now, stop_at)
        if self.sight is not None:
            # _flank still enforces and retires the live contact and
            # its original limits. Its *proxy point* must not replace
            # the recipient in a route checked against the real enemy.
            point = None
        # After a recovery turn the bearing to the target still points
        # into the obstacle. Give the new direction one short clearance
        # measurement before normal aiming resumes. No held run, no
        # extrapolation and no extra travel on a zero-budget retry.
        if (self.facing is not None and self._stalled and self._measured
                and self._course is None and not self._failed_turns
                and self.guide is None and self._obstruction == approach_state(frame)
                and distance-stop_at >= .9):
            return Move("W", min(.14, (distance-stop_at)/self._speed), "check clearance after turn")
        # Remember the smaller of the pilot's remaining allowance and
        # the arc the approach would have taken toward the real target.
        allowance = max(0., distance-stop_at) if face else None
        if point is not None:
            # A rejected spell has its own closing budget. Never let
            # an offset increase the remaining allowance for this retry.
            span = horizontal(pos, point)
            margin = .5 if self._contact.probe_reserve is not None else .95
            stop_at = max(margin, span-max(0., distance-stop_at)) if face else .95
            dest, distance = point, span
        # Preserve the real endpoint in the leg. A bend is pass-through
        # guidance only. It never becomes a target or an arrival condition.
        desired = math.atan2(dest[2]-pos[2], dest[0]-pos[0])
        open_run = True
        course = self.facing if self.facing is not None else self._course if now <= self._expires else None
        if (search_area and self._bend and self._origin and self.clearance and self.facing is not None
                and dest == frame.destination and not (face or self.guide or self._contact
                                                       or self._bypass or self._stalled or self._slope)
                and self._bend.blocked(frame, self._origin, self.clearance, radius=_RADIUS,
                                       height=_SEARCH_HEIGHT, remaining=_PATH-self.travelled)):
            self._lane = self._bend
        if self.guide is not None and not face:
            desired, remaining = self.guide.steer(frame, dest, stop_at)
            if self.sight is not None:
                remaining = min(remaining, self.sight.allowance(now, self.travelled))
                if self._contact:
                    remaining = min(remaining, self._contact.limit-self.travelled)
            if remaining <= 0.:
                return None
            distance = remaining+stop_at
        # Avoid probing into an obstacle midway through a reversal.
        # Use the signed response only to delay a run, never as measured
        # course. Each in-place correction still settles independently.
        turn = self._changed
        aligning = face and frame.action in (1, 2, 3, 4) and fixed_approach(frame)
        aligned_turn = False
        if self.facing is None and turn and self._measured and (not face or aligning):
            course = turn.before+self._rate*turn.held
            offset = wrap_angle(desired-course)
            if self.guide is not None:
                open_run = (abs(offset) < .35 or
                            (abs(offset) < 1.45 and self.guide.room(frame, None, 1.5*self._speed)))
                finish = not open_run
            elif aligning:
                # The two stationary turns can cover a wider angle than
                # a single tap. A fresh W observation is still required.
                finish = abs(offset) > .14
                aligned_turn = (self._contact is not None and turn.intent == approach_state(frame)
                                and abs(offset) < .40)
            elif self._contact and _Area.search(frame):
                # A short first turn may still point into the face. Finish
                # turning toward the measured flank before probing with W.
                finish = abs(offset) > .14
            else:
                finish = (not frame.action and abs(offset) > _BEND and distance > stop_at+2.
                          and not (self._stalled or self._slope or self._contact)
                          and fixed_approach(frame))
            # Cap total modeled rotation below pi to keep the next
            # signed course measurement unambiguous on either key layout.
            budget = 2.45/abs(self._rate)-abs(turn.held)
            if (finish and turn.intent == approach_state(frame) and now <= self._expires
                    and budget > .05 and self._rate*turn.held*offset > 0):
                return Move("D" if turn.held > 0 else "A",
                            min(.28, budget, max(.045, abs(offset/self._rate)*.94)),
                            "finish turn before forward probe")
        if self.guide is not None and not face:
            open_run = open_run and self.guide.room(frame, course, self._speed)
        # A narrow departure from a portal was checked toward the unit.
        # Align on the pad before W, especially when the first steering
        # response could have either sign. Never convert a blocked sweep
        # into a shorter forward probe on an unverified heading.
        exit_pad = self.sight is not None and self.sight.task_exit
        if exit_pad and self.facing is None:
            return None
        # A first facing check has zero travel allowance. After an
        # observed approach and calibrated turn we may keep the probe
        # down, subject to the usual fresh displacement on the next tick.
        retry = (aligning and (self._course is not None or aligned_turn) and now <= self._expires
                 and allowance is not None and allowance <= min(8., frame.reach/3.)+1e-6)
        if (open_run and not (self._bypass or self._slope or self._stalled or frame.secure or frame.combat)
                and distance > stop_at+2. and frame.health >= 55
                and (retry or (not face and (not frame.action or covered)))):
            # The explicit range correction is also distance-limited.
            # A steering arc must not spend more than the direct leg.
            budget = distance-stop_at if frame.range_refused else allowance if retry else None
            self._leg = frame, dest, stop_at, budget
        if self.facing is None and (self._course is None or now > self._expires):
            self._course = None
            probe = .055 if not open_run else .10 if self._bypass else .14
            if self.sight is not None and not open_run:
                # Under cover an unknown course can point into a wall.
                # Request just enough chord for the .14-unit check.
                probe = min(probe, max(.035, .20/self._speed))
            if ((face and frame.combat and distance <= stop_at)
                    or (aligning and turn and self._measured and distance-stop_at <= 1.5)):
                # Use a fraction of a step to reacquire a lost combat
                # heading or confirm a final alignment. A long probe
                # can cross cover or spend the remaining retry budget.
                # At five units/s a 40 ms probe gives .2 units, enough
                # to measure a settled chord after a known ranged turn.
                fast = (aligning and self.guide is None and frame.reach >= 12
                        and self._measured and self._speed >= 5.)
                probe = min(probe, .04 if fast else .06)
            return Move("W", probe, "measure forward course")
        error = wrap_angle(desired-(self.facing if self.facing is not None else self._course))
        if abs(error) > (.11 if exit_pad or not open_run else .34 if face or distance < 7 else .19):
            time_to_turn = error/self._rate
            # Avoid aliasing an unknown turn speed past +/- pi. Observe
            # again after each correction instead of queuing more turns.
            cap = .28 if self._measured else .19
            return Move("D" if time_to_turn > 0 else "A",
                        min(cap, max(.045, abs(time_to_turn)*.94)), "correct course")
        if distance <= stop_at or ((self._lane or exit_pad) and not open_run):
            return None
        if (self._survey_search and search_area and self.clearance and self.facing is not None
                and not (face or self.guide or self._contact or self._bypass or self._stalled)
                and dest == frame.destination and _Area.search(frame)
                and not self.clearance.search_room(frame, self.facing,
                                                   min(distance-stop_at, max(2.5, .38*self._speed)))):
            # A braked hold must not become a series of W taps into the
            # same wall. Keep the unit scan and target selection available.
            return None
        if (search_area and self.clearance is not None and self.guide is None
                and dest == frame.destination and distance-stop_at > 7. and abs(error) <= .19
                and self._measured and not (face or self._failed_turns or self._contact
                                           or self._bypass or self._stalled or self._slope)
                and self.can_recover and self.recoveries == self._prior_recoveries):
            # Only change an imminent straight W into one observed turn.
            # Keep the actual marker, the usual turn cap and the existing
            # stage budget. Recheck on a fresh frame before moving.
            duration = min(.28, .70/abs(self._rate))
            delta = self.clearance.marker_turn(frame, course, error, duration*abs(self._rate))
            if delta:
                self._leg = None
                self.recoveries += 1
                return Move("D" if delta*self._rate > 0 else "A",
                            duration, "avoid obstacle on search approach")
        cap = .11 if not open_run else .14 if self._slope else .25 if self._bypass else .38
        reason = "cross incline" if self._bypass else "close distance"
        return Move("W", min(cap, max(.075, (distance-stop_at)/self._speed)), reason)


class ForwardRun:
    """Steer one leg from measured motion. Never authorizes an input by itself.

    In motion, each new displacement justifies up to 200 ms. Startup
    allows two publication intervals for the first displacement on an
    open leg. This horizon is independent of the worker lease and the
    trial deadline. Sum measured segments to account for curved motion.
    """

    horizon = .20

    def __init__(self, nav: Navigator, frame: Frame, goal: Point, stop_at: float, now: float,
                 *, retry_limit: float | None = None):
        self.nav = nav
        self.start = self.last = frame
        self.goal = goal
        self._mapped_entry = bool(nav._lane or (nav._entry and nav._entry.point == goal
                                  and _Area.combat_marker(frame) and goal != frame.destination))
        self.stop_at = stop_at
        self.retry_limit = retry_limit
        self.observed = self.last_motion = now
        self.until = now+self.horizon
        # A 10 Hz status tick can arrive before the first translated
        # position. Only a distinct, still eligible first tick on an
        # open approach can unlock a second tick plus capture jitter.
        room = min(_PATH-nav.travelled, _RADIUS-horizontal(frame.position, nav._origin),
                   horizontal(frame.position, goal)-stop_at) if nav._origin is not None else 0.
        self._startup_limit = now+.26 if room > 4. else self.until
        self.distance = 0.
        self._turn_end = -math.inf
        self._from = frame.position
        self._turns: deque[float] = deque(maxlen=6)
        self._speed = nav._speed
        self._slide: Slide | None = None
        # Freeze the pre-turn speed only for a selected hunt target. The
        # regular speed estimate includes motion through the bend, which
        # may already be constrained by the very obstacle being tested.
        self._free_turn: tuple[tuple, float] | None = None

    def _edge_motion(self, area: _Area | None, previous: Frame, speed: float,
                     now: float) -> tuple[float, float, float] | None:
        """Find the observed course, signed correction and free speed.

        A search marker must still describe the same approach. A selected
        enemy must be outside reach or the same ready target of a bounded
        ranged retry. Both require adjacent publications and two compatible
        physical displacements. A rejected cast alone cannot show contact.
        """
        nav, frame = self.nav, self.last
        pos, goal = frame.position, frame.destination
        if (not goal or frame.flags
                or frame.health < 55 or nav.guide is not None or nav._contact or nav._bypass
                or not nav._measured or now > nav._expires or nav.travelled+self.distance < .8
                or horizontal(pos, goal) < 7.):
            return None
        if area:
            if (not goal[1] or frame.target or area != _Area.search(previous)
                    or approach_state(frame) != approach_state(self.start)):
                return None
        else:
            if (frame.source != Source.OBJECTIVE or not fixed_approach(frame) or frame.range_edge
                    or (frame.sequence-previous.sequence) % 65536 != 1
                    or approach_state(frame) != approach_state(previous)):
                return None
            if self.retry_limit is None:
                if frame.action or not frame.outside_reach or horizontal(pos, goal) < frame.reach+2.:
                    return None
            elif (frame.reach < 12 or frame.action not in (1, 2, 3, 4)
                  or approach_state(frame) != approach_state(self.start)
                  or math.dist(pos, goal) > frame.reach+.03):
                return None
        course, correction = nav._course, 0.
        if course is None:
            # The edge can interrupt a running turn before a single
            # unconstrained sample arrives. A selected unit may have
            # patrolled earlier in the run, but must have stayed put
            # since the turn began. The predicted bearing is only for
            # the projection test. Never store it as measured course.
            turn = nav._changed
            if not turn or turn.released != self._turn_end:
                return None
            course, correction = turn.before, turn.held*nav._rate
            if area:
                if abs(correction) > .20:
                    return None
            else:
                # At most ~53 degrees of modeled rotation and half a
                # second of ambiguity, including the settling interval.
                if (not self._free_turn or abs(correction) > .93
                        or now-self._turn_end > .50 or nav._failed_turns):
                    return None
                speed = self._free_turn[1]
        bearing = math.atan2(goal[2]-pos[2], goal[0]-pos[0])
        if not area and correction:
            # A quarter-second running bend may be only part of the
            # desired turn. Require it to be closing the angular error.
            error = wrap_angle(bearing-course)
            if correction*error <= 0 or abs(wrap_angle(error-correction)) > .60:
                return None
        elif abs(wrap_angle(bearing-course)) > .32:
            return None
        return course, correction, speed

    def _edge(self, area: _Area | None, previous: Frame, elapsed: float,
              speed: float, now: float) -> bool:
        """Check for sideways contact or a narrowing uphill approach.

        Preserve the last forward course while testing a second adjacent
        sample against the same free speed. A confirmed pair ends W.
        Reuse the ordinary contact lifetime, travel limit and intent checks
        so even a transient subject change cancels the turn during settling.
        """
        nav, frame = self.nav, self.last
        pos, goal = frame.position, frame.destination
        first, self._slide = self._slide, None
        motion = self._edge_motion(area, previous, speed, now)
        if motion is None or not goal or nav._origin is None:
            return False
        course, correction, speed = motion
        step = Slide.sample(previous.position, pos, course+correction,
                            first.speed if first else speed, elapsed)
        if step and not first:
            self._from = pos
            self._slide = step
            return True

        if first and step and step.confirms(first):
            # Turn along the edge and slightly away from it. Keep the
            # actual destination for all selection and goal checks.
            # For a wide bend the deflection is relative to the exit
            # direction. Limit the combined turn below a reversal.
            angle = step.angle+correction if area else step.angle
            offset = math.copysign(max(1.48, abs(angle)+.35), angle)
            if not area:
                offset = min(2.45, max(-2.45, offset+correction))
            direction = course+offset
        elif (area and not first and not correction and frame.can_target
              and nav.recoveries == nav._prior_recoveries):
            # One anticipatory traverse per stage, only before any
            # recovery on it. No detour for a lower or unknown marker.
            direction = high_marker_turn(nav._origin, previous.position, pos, goal, speed*self.horizon)
            if direction is None:
                return False
        else:
            return False
        self.until = now
        if not nav.can_recover:
            raise ApproachStop("search approach obstructed")
        point = pos[0]+6.4*math.cos(direction), pos[1], pos[2]+6.4*math.sin(direction)
        spent = nav.travelled+self.distance
        if (horizontal(point, nav._origin) >= _RADIUS-1.
                or (area and horizontal(point, goal) >= area.radius-1.)
                or spent+FLANK_LIMIT > _PATH):
            raise ApproachStop("no room to clear search obstruction")
        nav._obstruction = approach_state(frame)
        nav._contact = Contact(pos, course, spent+FLANK_LIMIT, now+8., point)
        if correction:
            # Deduct the actual preceding hold from the ordinary bounded
            # redirect. Reacquire a course by moving after the turn.
            offset = wrap_angle(direction-course)
            nav._contact.turn = "D" if offset*nav._rate > 0 else "A"
            nav._contact.remaining = min(.77, abs((offset-correction)/nav._rate))
            nav._detour = True
        nav.recoveries += 1
        return True

    def stalled(self, released: float) -> bool:
        """Recognize a possible stall only on a previously closing run.

        The ordinary forward lease must have nearly expired without
        motion *and* a distinct stationary observation must have arrived.
        Neither an input duration nor silence from the client is enough.
        Require later settled measurements before deciding on a turn.
        """
        target = self.start.destination
        return bool(self.nav.guide is None and fixed_approach(self.start) and target
                    and approach_state(self.start) == approach_state(self.last)
                    and self.distance >= .5 and released-self.last_motion >= .18
                    and self.observed-self.last_motion >= .06
                    and horizontal(self.start.position, target)-horizontal(self.last.position, target) >= .28)

    def turned(self, move: Move, released: float, duration: float) -> None:
        """Measure the new course only after the last turning sample."""
        nav = self.nav
        if not 0 < duration <= .32 or nav._course is None:
            raise ApproachStop("running turn response unavailable")
        nav._changed = _Turn(nav._course, duration if move.key == "D" else -duration, released)
        nav._course = None
        self._turn_end = released
        self._turns.append(self.distance)

    def advance(self, frame: Frame, now: float, *, turning: bool) -> Move | None:
        """Process one distinct, guard-accepted update with W held."""
        nav, pos, previous = self.nav, frame.position, self.last
        elapsed = (frame.clock-previous.clock) % 2**24 / 100.
        moved = horizontal(pos, previous.position)
        rise = pos[1]-previous.position[1]
        self.last, self.observed = frame, now
        self.distance += moved
        if (nav._origin is None or horizontal(pos, nav._origin) > _RADIUS
                or abs(pos[1]-nav._origin[1]) > _HEIGHT):
            raise Stop("left the trial area")
        if nav.travelled+self.distance > _PATH:
            raise Stop("trial path limit reached")
        if moved > .6+12*elapsed:
            raise ApproachStop("implausible speed for a walking approach")
        if abs(rise) > max(.85, .85*moved):
            raise ApproachStop("unsafe grade or fall")
        if (_Area.combat_marker(frame) and frame.destination and frame.destination[1]
                and frame.destination[1]-nav._origin[1] > _HEIGHT
                and abs(pos[1]-nav._origin[1]) >= _SEARCH_HEIGHT):
            self.until = now
            return None
        if now >= self.until or not 0 < elapsed <= self.horizon:
            self.until = now
            return None
        # A flank is valid only for the original stationary point or
        # inside the same confirmed search circle. Cancel on a subject
        # change even before the first moving tick.
        if nav._contact and (approach_state(frame) != nav._obstruction or now >= nav._contact.expires
                             or (_Area.combat_marker(frame) and not _Area.search(frame))
                             or nav.travelled+self.distance >= nav._contact.limit):
            self.until = now
            return None
        if self.retry_limit is not None:
            if self.start.range_refused:
                continuous = (same_range_refusal(self.start, frame)
                              and same_range_refusal(previous, frame))
            else:
                continuous = approach_state(frame) == approach_state(self.start)
            if not continuous or self.distance >= self.retry_limit:
                self.until = now
                return None
        if self._free_turn and (approach_state(frame) != self._free_turn[0]
                                or (frame.sequence-previous.sequence) % 65536 != 1):
            self._free_turn = None
            self._slide = None
        if moved < .08:
            self._slide = None
            # A frozen frame never gets here. Later stationary ticks
            # cannot extend the fixed limit or renew the worker lease.
            if (previous is self.start and abs(rise) < .08 and not frame.secure
                    and frame.destination == self.start.destination):
                self.until = self._startup_limit
            return None
        self.last_motion = now
        prior_speed = self._speed
        self._speed = min(10., max(3., self._speed*.65+.35*moved/elapsed))
        nav._speed = self._speed
        nav._stalled = 0
        # The new approach depends on positive map evidence. Unlike an
        # ordinary marker run it cannot continue across a coverage gap,
        # even along level ground. Recheck the actual chord through the
        # braking horizon before considering the downhill exception.
        if self._mapped_entry and (nav.clearance is None or not lane_matches(
                nav.clearance, previous.position, frame, self._speed, nav._origin, _SEARCH_HEIGHT)):
            self.until = now
            return None
        # Only a corroborated, straight descent can stay in stride. A
        # second rising segment can still request a lateral bypass.
        grade = abs(rise) > max(.14, .45*moved)
        area = _Area.search(frame)
        if grade and not (self._mapped_entry and rise < 0 and moved >= .28 and not turning):
            nav._slope = True
            if rise > 0 and area and area == _Area.search(previous):
                bearing = math.atan2(pos[2]-previous.position[2], pos[0]-previous.position[0])
                nav._climb(area, pos, bearing, moved, rise)
            self.until = now
            return None
        nav._rise = None
        # Compare unit positions with unit positions. The temporary
        # lateral aim is deliberately several units from the real goal.
        goal = self.goal if frame.source == Source.MARKER or nav._contact else frame.destination
        if (goal is None or frame.destination is None or frame.combat or frame.secure or frame.health < 55
                or (frame.action and self.retry_limit is None and not nav.covered(frame))
                or (goal[1] and abs(goal[1]-pos[1]) > max(4., .45*horizontal(pos, goal)))
                or (frame.source != Source.MARKER and previous.destination
                    and horizontal(previous.destination, frame.destination) > 3.)):
            self.until = now
            return None
        gap = horizontal(pos, goal)
        stop_at = self.stop_at
        # Stop to select when the real area enters likely range. A
        # temporary flank is never an NPC. A real unit appearing during
        # the traverse still interrupts W through can_continue().
        if not nav._contact and not self._mapped_entry and frame.can_target and _Area.combat_marker(frame):
            probe = max(stop_at, min(35., frame.reach*.9))
            if horizontal(self.start.position, goal) > probe+2.:
                stop_at = probe
        if nav.guide is not None:
            desired, remaining = nav.guide.steer(frame, goal, stop_at)
            if remaining <= 0.:
                self.until = now
                return None
            gap = remaining+stop_at
        elif self._mapped_entry:
            desired = lane_bearing(self.start.position, pos, goal, lookahead=max(6., 1.5*self._speed))
        else:
            desired = math.atan2(goal[2]-pos[2], goal[0]-pos[0])
        room = min(_PATH-nav.travelled-self.distance, _RADIUS-horizontal(pos, nav._origin))
        if nav.sight is not None:
            room = min(room, nav.sight.allowance(now, nav.travelled+self.distance))
        if nav._contact:
            room = min(room, nav._contact.limit-nav.travelled-self.distance)
        # Aim a little inside the usable range. The final hold may be
        # shorter than a single UI period. Never extrapolate another leg.
        left = min(room-.8, gap-max(.85, stop_at-.55))
        if self.retry_limit is not None:
            # Limit arc length even when the endpoint moves to a flank.
            # The usual margin into range cannot extend a spell retry.
            if nav._contact and nav._contact.probe_reserve is not None:
                # The bearing is pass-through guidance. The measured
                # travel limit and the usual braking margin still apply.
                left = room-nav._contact.probe_reserve
            left = min(left, self.retry_limit-self.distance)
        self.until = now+min(self.horizon, max(0., left/self._speed-.035))
        if nav._contact:
            self.until = min(self.until, nav._contact.expires)
        if (not self._mapped_entry and nav.guide is None and nav.clearance is not None and moved >= .14
                and not nav.clearance.straight_room(frame, previous.position, self._speed,
                                                    departure=nav._survey_search and nav.facing is not None)):
            # Brake now. Keep processing this observation so a first
            # straight probe still teaches us which way we were facing.
            # As usual a turn or slide cannot teach a straight course.
            self.until = now
        if turning or now-self._turn_end < .12:
            # A short chord through a running turn is not a new calibrated
            # course. It can still veto travel toward a modeled obstacle.
            if nav.guide is not None:
                chord = math.atan2(pos[2]-previous.position[2], pos[0]-previous.position[0])
                if not nav.guide.room(frame, chord, self._speed):
                    self.until = now
            self._from = pos
            self._slide = None
            return None
        if (area or frame.source == Source.OBJECTIVE) and self._edge(area, previous, elapsed, prior_speed, now):
            return None
        baseline = horizontal(self._from, pos)
        if baseline < .32:
            return None
        course = math.atan2(pos[2]-self._from[2], pos[0]-self._from[0])
        self._from = pos
        nav._measure_course(course, now)
        if self.until <= now:
            return None  # wait for settlement before any new steering
        error = wrap_angle(desired-course)
        if nav.guide is not None and not nav.guide.room(frame, course, self._speed):
            self.until = now
            return None
        # A reversal or a very close goal needs the established stationary
        # turn probe. For modest bends keep W down, then observe the arc
        # before considering another adjustment, including reversed keys.
        # A wider turn needs room for the measured speed, observation
        # delay and a correction if the turn convention is reversed.
        bend = 1.95 if min(room, left) > self._speed*2. and not area else _BEND
        if abs(error) > bend:
            self.until = now
        elif (previous is self.start and self.retry_limit is not None and nav.facing is not None
              and not nav._contact and abs(wrap_angle(desired-nav.facing)) < .13
              and abs(error) <= .13+math.atan2(math.sqrt(2.)/64, baseline)):
            # We set out already aligned. Endpoint rounding alone can put
            # the first short chord just across the steering threshold.
            # Keep the current W lease and check the next projection before
            # issuing a turn. No deadline or travel limit is extended.
            return None
        elif (left > 2.5 and gap > 4. and now-self._turn_end > .25
              and abs(error) > max(.13, math.atan2(.35, gap))):
            # Many corrections are normal over a long winding leg. A
            # cluster with little forward travel warrants a fresh probe.
            if len(self._turns) == self._turns.maxlen and self.distance-self._turns[0] < 8.:
                self.until = now
                return None
            delta = error/nav._rate
            # A measured correction may span more than one publication,
            # but never extends its own forward or steering authority.
            limit = .25
            if not nav._measured:
                # Until we know the sign, the first tap can increase the
                # error. Spend at most half the remaining angle at the
                # nominal turn rate, with the same minimum tap as below.
                margin = bend - abs(error)
                limit = min(.13, max(.04, .5*margin/abs(nav._rate)))
            self._free_turn = None
            if (frame.source == Source.OBJECTIVE and nav._measured and not nav._failed_turns
                    and not nav._contact and fixed_approach(frame) and frame.outside_reach
                    and not frame.action and .80 <= moved/(elapsed*self._speed) <= 1.20):
                self._free_turn = approach_state(frame), self._speed
            return Move("D" if delta > 0 else "A",
                        min(limit, max(.04, abs(delta)*.91)), "steer while running")
        return None
