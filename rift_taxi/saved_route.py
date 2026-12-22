"""Stateful saved-route decisions from successive pose and combat frames.

SavedRoute.update returns one motion intent and at most one defensive action.
The caller must supply same-frame observations, release on silence, and own
actuation. This module opens no device and cannot authorize physical input.
"""
from dataclasses import dataclass
import math

from .contracts import TraceError
from .corridor_follow import Corridor, CorridorFollower, Intent, _xyz
from .journey_safety import HealthSample, TravelSafety
from .route_plan import load_plan, validate_plan
from .simulation import _bounded_number


@dataclass(frozen=True)
class CombatFrame:
    """Optional evidence from the same observation as the health sample.

    hostile_xyz is a verified attacking hostile. Reach and ability readiness
    are independent of the user's planned area radius. An empty search needs
    explicit confirmation before a planned encounter can be skipped.
    """
    hostile_xyz: tuple | None = None
    in_reach: bool = False
    ready: bool = False
    area_clear: bool = False
    encounter_id: str | None = None


@dataclass(frozen=True)
class Decision:
    motion: Intent
    target: int
    ability: str | None = None
    # Midpoint prediction for a single forward step. It is never an observation.
    next_xyz: tuple | None = None


class SavedRoute:
    """Follow mandatory spans in order, retaining feedback across interruptions.

    Optional local callbacks supply a terrain profile per span, ground height
    at XZ and an additional check on each predicted forward sweep. Validators
    raise TraceError on refusal. Missing support never falls back to a chord.
    """

    @classmethod
    def from_file(cls, path, identity, **kwargs):
        return cls(load_plan(path), identity, **kwargs)

    def __init__(self, plan, identity, *, half_width=1., surface_profile=None,
                 height_at=None, validate_sweep=None):
        document = validate_plan(plan)
        for callback in (surface_profile, height_at, validate_sweep):
            if callback is not None and not callable(callback):
                raise TraceError("invalid surface callback")
        self.surface_profile = surface_profile
        self.height_at = height_at
        self.validate_sweep = validate_sweep
        self.points = document["points"]
        self.defend = document["intent"] == "travel_and_defend"
        self.width = _bounded_number(half_width, "half width", .25, 4.)
        self.identity = identity
        self.targets = [i for i, p in enumerate(self.points) if p["kind"] != "guide"]
        self.settled = []
        self.target = self.targets[0]
        self.guard = TravelSafety(identity, max_gap_seconds=.1)
        self.follower = self.terminal = self.station = None
        self.waiting = self.engaged = self.spent = False
        self.previous = 0
        self.was_moving = False
        self.seen = set()
        self.cleared = False

    def _end(self, state, reason):
        self.terminal = Decision(Intent(state, reason), self.target)
        return self.terminal

    def _corridor(self, guides):
        if self.surface_profile is None:
            return Corridor(guides, self.width)
        # Validate each source height before profiling. Even a 6 cm offset
        # can look like a cliff at the next grid cut. The plan and measured
        # actor XYZ remain untouched, including at intermediate hard stops.
        guides = [(x, self._ground(x,y,z), z) for x,y,z in guides]
        profile = self.surface_profile(guides.copy())
        if type(profile) not in (list, tuple) or not 2 <= len(profile) <= 4096:
            raise TraceError("invalid-surface-profile")
        # A measured start can be slightly above or below the surface knot.
        # Anchor the reference profile at ground level without moving the
        # actor, altering a later guide or inventing a near-vertical segment.
        if self.height_at is None:
            x, y, z = guides[0]
            level = _xyz(profile[0])[1]
            if abs(level-y) > .10:
                raise TraceError("unsupported-start-height")
            guides[0] = (x, level, z)
        return Corridor(guides, self.width, profile=profile)

    def _ground(self, x, y, z):
        if self.height_at is None:
            return y
        height = self.height_at(x, z)
        if height is None:
            raise TraceError("missing-ground")
        height = _bounded_number(height, "ground height", -1e6, 1e6)
        if abs(height-y) > .10:
            raise TraceError("outside-ground-support")
        return height

    def _forward(self, xyz, yaw, motion, start_height):
        travel = self.follower.speed*motion.forward_seconds
        mid = math.radians(yaw+motion.turn_degrees/2)
        x, z = xyz[0]-travel*math.sin(mid), xyz[2]+travel*math.cos(mid)
        path = self.follower.path
        arc, _ = path.project((x,xyz[1],z), self.follower.progress, travel)
        end = (x, self._ground(x, path.at(arc)[1], z), z)
        if self.height_at is not None and self.validate_sweep is None:
            # Check the actual swept segment between supported endpoints.
            # The closest reference chord can switch abruptly at a corner.
            self._ground((xyz[0]+x)/2, (start_height+end[1])/2, (xyz[2]+z)/2)
        if self.validate_sweep is not None:
            result = self.validate_sweep(xyz, end)
            if result is not None and result is not True:
                raise TraceError("unsafe-sweep")
        return end

    def _strike(self, sample, combat, planned):
        """Require a confirmed release frame before issuing the one-shot intent."""
        token = combat.encounter_id
        # A new verified encounter can arrive during healing. An ID change
        # alone, a second damage event or a cooldown refresh cannot rearm.
        if (self.spent and not (self.cleared and token and sample.attacked)
                or token in self.seen or self.was_moving or not (planned or self.defend) or not sample.released
                or not (sample.combat or sample.attacked) or not sample.target
                or not combat.in_reach or not combat.ready or combat.hostile_xyz is None):
            return None
        if planned:
            point = self.points[self.target]
            if math.dist(combat.hostile_xyz[::2], point["xyz"][::2]) > point["radius"]:
                return None
        self.spent = True
        self.cleared = False
        if token is not None:
            self.seen.add(token)
        return "sweeping-strike"

    def update(self, xyz, yaw, sample: HealthSample, combat=CombatFrame()):
        """Consume one 50 ms frame. No terminal outcome can be rearmed."""
        if self.terminal:
            return self.terminal
        gate = self.guard.update(sample)
        if gate == "stop":
            return self._end("stopped", self.guard.reason)
        try:
            xyz = _xyz(xyz)
            yaw = _bounded_number(yaw, "yaw", -360., 360.)
            if type(combat) is not CombatFrame or any(type(v) is not bool for v in
                    (combat.ready, combat.in_reach, combat.area_clear)):
                raise TraceError("invalid-combat-frame")
            if combat.encounter_id is not None and (type(combat.encounter_id) is not str
                    or not combat.encounter_id.strip() or len(combat.encounter_id) > 128):
                raise TraceError("invalid-encounter")
            if combat.hostile_xyz is not None:
                _xyz(combat.hostile_xyz)
                if not (sample.combat or sample.attacked):
                    raise TraceError("attacker-without-combat")
            if combat.area_clear and (combat.hostile_xyz is not None or sample.combat
                                      or sample.attacked or sample.target):
                raise TraceError("contradictory-combat-frame")
        except TraceError:
            return self._end("stopped", "invalid-observation")
        try:
            start_height = self._ground(*xyz)
        except TraceError as exc:
            return self._end("blocked", str(exc).strip() or "unsupported-ground")
        if self.spent and combat.area_clear:
            self.cleared = True

        if self.station is not None:
            if not sample.released:
                return self._end("stopped", "release-failed")
            if math.dist(xyz, self.station) > .10:
                return self._end("blocked", "displaced-at-stop")
            end = self.points[self.target]["xyz"]
            if (self.follower.path.end_room(xyz) < .01 or math.dist(xyz[::2], end[::2]) > .30
                    or abs(end[1]-xyz[1]) > .10):
                return self._end("blocked", "outside-settled-stop")
            if self.waiting:
                if (combat.hostile_xyz is not None and
                        math.dist(combat.hostile_xyz[::2], end[::2]) <= self.points[self.target]["radius"]):
                    self.engaged = True
                if gate == "hold":
                    return Decision(Intent("holding", self.guard.reason), self.target,
                                    self._strike(sample, combat, True))
                if not self.engaged and not combat.area_clear:
                    if sample.tick-self.arrival_tick >= 12:
                        return self._end("stopped", "area-unconfirmed")
                    return Decision(Intent("holding", "checking-area"), self.target)
                self.waiting = self.spent = False
                return Decision(Intent("quiet", "encounter-clear"), self.target)
            # Another attack between settlement and departure must still
            # suppress the next span and any final arrival declaration.
            if gate == "hold":
                return Decision(Intent("holding", self.guard.reason), self.target,
                                self._strike(sample, combat, False))
            if self.target == self.targets[-1]:
                return self._end("arrived", "settled-destination")
            self.previous = self.target
            self.target = self.targets[len(self.settled)]
            self.station = self.follower = None

        if self.follower is None:
            # The initial start must agree with the file. Later spans use
            # the actual settled pose, never a teleport to a nominal stop.
            start = xyz if self.previous else self.points[0]["xyz"]
            guides = [start, *(p["xyz"] for p in self.points[self.previous+1:self.target+1])]
            if any(p[1] is None for p in guides):
                return self._end("blocked", "unknown-height")
            if not self.previous and math.dist(xyz, start) > .30:
                return self._end("blocked", "wrong-start")
            try:
                self.follower = CorridorFollower(self._corridor(guides), self.identity)
            except TraceError as exc:
                return self._end("blocked", str(exc).strip() or "invalid-surface-profile")

        motion = self.follower.update(xyz, yaw, sample)
        if motion.state in ("stopped", "blocked"):
            return self._end(motion.state, motion.reason)
        if motion.state == "holding":
            ability = self._strike(sample, combat, False)
            self.was_moving = False
            return Decision(motion, self.target, ability)
        if gate != "move":
            return self._end("stopped", "safety-disagreement")
        self.spent = False
        self.was_moving = bool(motion.forward or motion.turn_degrees)
        if motion.state == "arrived":
            if abs(xyz[1]-self.points[self.target]["xyz"][1]) > .10:
                return self._end("blocked", "outside-settled-stop")
            self.station, self.arrival_tick = xyz, sample.tick
            self.settled.append(self.target)
            self.waiting = self.points[self.target]["action"] == "fight"
            self.engaged = False
            return Decision(Intent("settled", "settled-stop"), self.target)
        if motion.forward:
            try:
                return Decision(motion, self.target, next_xyz=self._forward(xyz, yaw, motion, start_height))
            except TraceError as exc:
                return self._end("blocked", str(exc).strip() or "unsafe-sweep")
        return Decision(motion, self.target)
