"""Taxi's local feedback loop for one continuous, bounded walking corridor.

CorridorFollower.update consumes one ordered pose/health observation and
returns the next motion intent. The caller owns the clock and the observation
source. This module does no I/O, does not accept game credentials or handles,
and cannot grant physical input permission. Only ordinary guides and the
final destination are supported. Mandatory passages and hard stops belong
to the constraint planner and must never be silently converted to guides.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from .contracts import Point, TraceError
from .journey_safety import HealthSample, TravelSafety
from .simulation import _bounded_number
from .steering import _angle_delta, _lookahead_point, _project, _segments, _xz_distance


def bearing(start, end):
    """Taxi's yaw is zero along +Z and increases towards -X, in degrees."""
    return math.degrees(math.atan2(start[0]-end[0], end[2]-start[2]))


def _xyz(value):
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        raise TraceError("missing XYZ")
    return tuple(_bounded_number(x, "coordinate", -1e6, 1e6) for x in value)


@dataclass(frozen=True)
class Intent:
    """One feedback interval. Zero forward and zero turn release all movement."""
    state: str
    reason: str
    forward: bool = False
    turn_degrees: float = 0.
    forward_seconds: float = 0.


class Corridor:
    """A single connected XZ path with an explicit Y profile and tube radius.

    Width is a bound on root tracking, never a claim that a collision mesh
    is complete. The supplied profile may refine the straight guide chords
    with terrain knots. It must reproduce the guides in order on those chords.
    """
    def __init__(self, guides, half_width, *, profile=None):
        if not 2 <= len(guides) <= 500:
            raise TraceError("corridor size")
        self.width = _bounded_number(half_width, "half width", .25, 4.)
        self.guides = tuple(_xyz(p) for p in guides)
        points = self.guides if profile is None else profile
        if not 2 <= len(points) <= 4096:
            raise TraceError("profile size")
        self.points = tuple(Point(str(i), "destination" if i == len(points)-1 else "guide", _xyz(p))
                            for i, p in enumerate(points))
        self.arc, self.length = _segments(self.points)
        for i, (a, b) in enumerate(zip(self.points, self.points[1:])):
            span = self.arc[i+1]-self.arc[i]
            if span < 1e-7 or abs(a.xyz[1]-b.xyz[1]) > .5*span:
                raise TraceError("disconnected or excessively steep elevation profile")
        self.stations = [0.]
        if math.dist(self.at(0.), self.guides[0]) > 1e-5:
            raise TraceError("wrong guide origin")
        for a, b in zip(self.guides, self.guides[1:]):
            length = _xz_distance(a, b)
            end = self.stations[-1]+length
            if length < 1e-5 or math.dist(self.at(end), b) > 1e-5:
                raise TraceError("profile differs from guide path")
            self.stations.append(end)
        if abs(self.stations[-1]-self.length) > 1e-5:
            raise TraceError("unexpected profile extension")

    def at(self, arc):
        return _lookahead_point(self.points, self.arc, min(arc, self.length))

    def project(self, xyz, previous, step):
        """Clip projection to local travel, including corner cutting inside the tube.

        At a bend the nearest segment can switch discontinuously. Two radii
        cover both projection offsets. A parallel return or nearby endpoint
        farther along the route cannot win a global nearest-point search.
        """
        return _project(self.points, self.arc, xyz, max(0., previous-self.width),
                        min(self.length, previous+step+2*self.width))

    def end_room(self, xyz):
        """Signed XZ distance before the final guide's perpendicular stop plane."""
        a, b = self.guides[-2:]
        return sum((b[i]-xyz[i])*(b[i]-a[i]) for i in (0, 2))/_xz_distance(a, b)


class CorridorFollower:
    """One destination, one actor, one latched outcome. No per-guide stop.

    Speed and angular rate are source units/second and degrees/second.
    The nominal interval sizes the forward sweep and the turn command.
    Elapsed observation time independently bounds acceptable displacement.
    """
    _arrival_radius = .30

    def __init__(self, path: Corridor, identity: str, *, speed=6., yaw_rate=172., interval=.05,
                 rejoin=None):
        self._identity, self._policy = identity, rejoin
        self._returning = self._displaced = self._resume_arc = self._held_arc = None
        self.path = path
        self.speed = _bounded_number(speed, "speed", 1., 10.)
        self.rate = _bounded_number(yaw_rate, "yaw rate", 60., 360.)
        self.dt = _bounded_number(interval, "interval", .01, .1)
        self.safety = TravelSafety(identity, max_gap_seconds=2*self.dt)
        self.progress = self.error = self.peak_error = 0.
        self._previous = self._held = self._terminal = self._settled = None
        self._release_at = None
        self._aligning = self._no_turn = 0.
        self._started = False
        self._high_water = self._driving = self._last_advance = 0.
        self.intent = Intent("ready", "initial")

    @property
    def active(self):
        """Only the short correction owns prediction while route progress is frozen."""
        return self._returning or self

    @property
    def rejoin_anchor(self):
        if self._returning is not None:
            return self._returning.rejoin_anchor
        return self._held if self._displaced is not None else None

    @property
    def rejoin_advance(self):
        return self._returning.rejoin_advance if self._returning is not None else 0.

    @property
    def rejoin_bypass(self):
        return self._returning is not None and self._returning.rejoin_bypass

    @property
    def rejoin_bends(self):
        return self._returning.rejoin_bends if self._returning is not None else 0

    @property
    def rejoin_tight(self):
        return self._returning is not None and self._returning.rejoin_tight

    @property
    def rejoin_switchbacks(self):
        return self._returning.rejoin_switchbacks if self._returning is not None else 0

    @property
    def rejoin_turn_exits(self):
        return self._returning.rejoin_turn_exits if self._returning is not None else ()

    def bypass(self, reason):
        """Replace a rejected ordinary forward intent with a release, never a step."""
        if (not isinstance(reason, str) or not reason.startswith("mapped obstacle ")
                or self._policy is None or self._terminal or self._returning or not self.intent.forward):
            raise TraceError("invalid-obstacle-bypass")
        xyz = self._previous[1]
        try:
            self._returning = self._policy.follower(
                self.path, self.progress, xyz, xyz, self._identity, speed=self.speed,
                yaw_rate=self.rate, interval=self.dt, forward_from=self.progress, obstacle=reason)
        except TraceError as exc:
            self._end("blocked", str(exc) or "unsafe-bypass")
            raise
        self._held = self._displaced = xyz
        self._held_arc = self.progress
        self._started = False
        return self._wait("settling", "obstacle-bypass")

    def _recover(self, xyz, yaw, sample, action):
        if self.intent.reason == "obstacle-bypass" and math.dist(xyz, self._displaced) > .02:
            return self._end("blocked", "bypass-start-drift")
        if self._settled is not None and not sample.released:
            return self._end("stopped", "arrival-release-failed")
        if self._returning is None:
            try:
                if self._displaced is None or math.dist(xyz, self._displaced) > .10:
                    if not (sample.attacked or sample.combat):
                        return self._end("blocked", "displaced-during-hold")
                    if _xz_distance(self._previous[1], xyz) > 3. + 1e-9:
                        return self._end("blocked", "rejoin-too-far")
                    if self._held is None:
                        self._held, self._held_arc = self._previous[1], self.progress
                    self._policy.preflight(self.path, self.progress, self._held, xyz)
                    self._displaced = xyz
                else:
                    self._policy.check(self.path, self.progress, self._held, xyz)
                self._previous = (sample.tick, xyz, yaw)
                self._settled = self._release_at = None
                self._started = False
                if action == "hold":
                    return self._wait("holding", self.safety.reason)
                self._returning = self._policy.follower(
                    self.path, self.progress, self._held, xyz, self._identity,
                    speed=self.speed, yaw_rate=self.rate, interval=self.dt,
                    forward_from=self._held_arc)
            except TraceError as exc:
                return self._end("blocked", str(exc) or "unsafe-rejoin")
        move = self._returning.update(xyz, yaw, sample)
        if move.state in ("blocked", "stopped"):
            return self._end(move.state, move.reason)
        if (move.state == "holding") != (action == "hold"):
            return self._end("stopped", "safety-disagreement")
        if move.state != "arrived":
            self.intent = move
            return move
        # Completion of this short leg is not completion of the original span.
        self._previous = (sample.tick, xyz, yaw)
        if self.rejoin_advance:
            # Credit only the measured station after the released settlement.
            self._resume_arc = self.progress = self._returning.settled_arc
            self._high_water, self._last_advance = self.progress, self._driving
        else:
            self._resume_arc = self._held_arc
        self._held = self._displaced = self._returning = None
        self._aligning = self._no_turn = 0.
        return self._wait("settling", "rejoined")

    def _end(self, state, reason):
        self._terminal = self.intent = Intent(state, reason)
        return self.intent

    def _wait(self, state, reason):
        self.intent = Intent(state, reason)
        return self.intent

    def update(self, xyz, yaw, sample: HealthSample) -> Intent:
        """Use measured position for progress and require released, settled arrival."""
        if self._terminal is not None:
            return self._terminal
        action = self.safety.update(sample)
        if action == "stop":
            return self._end("stopped", self.safety.reason)
        try:
            xyz = _xyz(xyz)
            yaw = _bounded_number(yaw, "yaw", -360., 360.)
        except TraceError:
            return self._end("stopped", "invalid-pose")

        last = self._previous
        elapsed = sample.tick-last[0] if last else 0.
        if not last and math.dist(xyz, self.path.at(self.progress)) > .30:
            return self._end("blocked", "wrong-start")
        jump = last and _xz_distance(last[1], xyz) > 1.35*self.speed*elapsed+.04
        displaced = self._held is not None and math.dist(xyz, self._held) > .10
        if self._policy is not None and (self._displaced is not None
                or (sample.attacked or sample.combat) and (jump or displaced)):
            return self._recover(xyz, yaw, sample, action)
        if jump:
            return self._end("stopped", "pose-jump")
        if self.intent.state == "aligning":
            self._aligning += elapsed
            self._no_turn = (self._no_turn+elapsed if abs(_angle_delta(yaw, last[2])) < .1 else 0.)
            if self._no_turn >= .75 or self._aligning >= 4.:
                return self._end("blocked", "no-heading-progress")
        if self.intent.forward:
            self._driving += elapsed
            self._aligning = self._no_turn = 0.
        self._previous = (sample.tick, xyz, yaw)
        if self._resume_arc is not None:
            arc = self._resume_arc
            self.error = _xz_distance(xyz, self.path.at(arc))
        else:
            arc, self.error = self.path.project(xyz, self.progress, self.speed*elapsed)
        self.peak_error = max(self.peak_error, self.error)
        if self.error > self.path.width or abs(xyz[1]-self.path.at(arc)[1]) > .10:
            return self._end("blocked", "outside-corridor")

        # Never spend a stale movement intent after combat. Even if health
        # recovers, a displaced actor must be independently re-routed.
        if self._settled is not None and not sample.released:
            # Combat cannot hide a failed release from the last approach.
            return self._end("stopped", "arrival-release-failed")
        if displaced:
            return self._end("blocked", "displaced-during-hold")
        if action == "hold":
            if self._held is None:
                self._held, self._held_arc = xyz, arc
            self._settled = self._release_at = None
            # Combat can rotate the actor without changing XYZ. Require a
            # new launch heading at the observed pose on the next clear step.
            self._started = False
            return self._wait("holding", self.safety.reason)
        self._held = None
        self.progress = max(self.progress, arc)
        if self.progress >= self._high_water+.05:
            self._high_water, self._last_advance = self.progress, self._driving
        if self._driving-self._last_advance > .75:
            return self._end("blocked", "no-progress")

        end = self.path.guides[-1]
        remaining = self.path.length-self.progress
        on_final = self.progress >= self.path.stations[-2]
        if (on_final or remaining <= .30) and self.path.end_room(xyz) < .01:
            return self._end("blocked", "past-stop-plane")
        if (remaining <= self._arrival_radius and _xz_distance(xyz, end) <= self._arrival_radius
                and abs(xyz[1]-end[1]) <= .10):
            # The first arrival sample may still represent the last W step.
            # Require fresh released observations spanning a quiet interval.
            if self._settled is not None:
                if math.dist(xyz, self._settled) > .02:
                    return self._end("blocked", "arrival-drift")
            else:
                self._settled = xyz
            if sample.released and self._release_at is None:
                self._release_at = sample.tick
            if self._release_at is not None and sample.tick >= self._release_at+.20:
                return self._end("arrived", "settled-destination")
            return self._wait("settling", "destination")
        if self._settled is not None:
            return self._end("blocked", "left-destination")

        return self._steer(xyz, yaw, remaining, on_final)

    def _steer(self, xyz, yaw, remaining, on_final):
        # Look roughly one minimum turn radius ahead. On a nearly centered
        # straight use its tangent to avoid alternating left/right corrections.
        look = min(remaining, 1.08*self.speed/math.radians(self.rate))
        target = self.path.at(self.progress+look)
        on_path = self.path.at(self.progress)
        desired = bearing(xyz, target)
        if self.error <= .09 and _xz_distance(on_path, target) >= look-1e-7:
            tangent = bearing(on_path, target)
            if abs(_angle_delta(tangent, desired)) < 4.:
                desired = tangent
        delta = _angle_delta(desired, yaw)
        turn = min(self.rate*self.dt, max(-self.rate*self.dt, delta))
        if abs(turn) < self.rate*.010:
            turn = 0.
        # A poor initial heading should be corrected before launching W.
        # Through normal bends, steer concurrently without a guide stop.
        if abs(delta) > 80. or not self._started and abs(delta) > 12.:
            self.intent = Intent("aligning", "heading", False, turn)
            return self.intent

        # The distance to the nearest point of a polyline is 1-Lipschitz.
        # Both ends plus half the step bound every intervening XZ position
        # in this midpoint model. A projected guide alone never clears a step.
        step = self.speed*self.dt
        if on_final:
            # A full last step can land *past* the ramp even inside the
            # destination disk. Bound the commanded travel by remaining
            # longitudinal room, keeping twice the 0.01 observation reserve.
            step = min(step, self.path.end_room(xyz)-.02)
            if step <= 0.:
                return self._end("blocked", "no-terminal-room")
        return self._advance(xyz, yaw, step, turn)

    def _advance(self, xyz, yaw, step, turn):
        mid = math.radians(yaw+turn/2.)
        predicted = (xyz[0]-step*math.sin(mid), xyz[1], xyz[2]+step*math.cos(mid))
        _, error = self.path.project(predicted, self.progress, step)
        if max(self.error, error)+step/2 > self.path.width:
            return self._end("blocked", "predicted-corridor-exit")
        self._resume_arc = None
        self._started = True
        self.intent = Intent("moving", "tracking", True, turn, step/self.speed)
        return self.intent
