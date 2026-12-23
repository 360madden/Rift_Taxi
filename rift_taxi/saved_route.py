"""Stateful saved-route decisions from successive pose and combat frames.

SavedRoute.update returns one motion intent and at most one defensive action.
The caller must supply same-frame observations, release on silence, and own
actuation. This module opens no device and cannot authorize physical input.
"""
from dataclasses import dataclass, replace
from itertools import pairwise
import math

from .contracts import TraceError
from .corridor_follow import Corridor, CorridorFollower, Intent, _xyz, bearing
from .steering import _angle_delta, _xz_distance
from .corridor_rejoin import RejoinPolicy, _approach_step, _box, _overlap
from .journey_safety import HealthSample, TravelSafety
from .route_plan import load_plan, validate_plan
from .simulation import _bounded_number


class _ProfileMismatch(TraceError):
    """Known ground at a different height from the projected centerline."""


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


class _SavedFollower(CorridorFollower):
    """Keep sharp reversals and opted-in hillside bends on their own leg."""

    def __init__(self, path, identity, *, tight_bends=False, blocked_at=None, **options):
        super().__init__(path, identity, **options)
        self._look = 1.08*self.speed/math.radians(self.rate)
        self._bends = []
        self.tight_indices = []
        # A bridge anywhere near the motion still vetoes tighter steering
        # for this entire mandatory span. A distant bridge inside a long
        # route's enclosing rectangle need not suppress every hillside turn.
        if tight_bends and self._policy.bridges:
            tight_bends = not self._near_bridge()
        for i, (a, b, c) in enumerate(zip(path.guides, path.guides[1:], path.guides[2:]), 1):
            delta = _angle_delta(bearing(b, c), bearing(a, b))
            if abs(delta) >= 100.:
                self._bends.append((i, False))
            elif tight_bends and self._needs_careful_turn(i, a, b, c, delta, blocked_at):
                self._bends.append((i, True))
                self.tight_indices.append(i)

    def _near_bridge(self):
        """Include every guide arm and corner, allowing for off-line motion.

        A normal step, including a cut across a bend, must stay within
        path.width of the profile. The profile follows the original guide
        chords. Reserve the full three-unit displacement from any point in
        that tube, .05 observation tolerance, .35 body clearance and two
        more movement steps for the turn probes. A correction has its own
        independent bridge veto and still uses all the original bounds.
        """
        pad = self.path.width + 3. + .40 + 2*self.speed*self.dt + 1e-8
        extent = _box(self.path.guides, pad)
        nearby = [box for box in self._policy.bridges if _overlap(extent, box)]
        if nearby:
            for edge in pairwise(self.path.guides):
                # Closed, overlapping rectangles include both sides of
                # every apex and the full extent of diagonal arms.
                arm = _box(edge, pad)
                if any(_overlap(arm, box) for box in nearby):
                    return True
        return False

    def _needs_careful_turn(self, index, a, b, c, delta, blocked_at):
        """Choose careful steering on a bank or near a previous blocked step.

        A collision can occur on level ground when the lookahead skips
        over a short first arm. A prior failure in this same span can
        request a tighter turn, never advance progress or grant clearance.
        """
        # Even a slight turn can enter a steeper triangle. Ignore only
        # angles too small for the controller's shortest turn interval.
        if abs(delta) <= self.rate*.010:
            return False
        step = self.speed*self.dt
        arm = min(_xz_distance(a, b), _xz_distance(b, c))
        # Reserve room to approach and depart. Only use a failed pose
        # within one lookahead plus two normal movement steps of the apex.
        if (blocked_at is not None and arm >= 3*step
                and _xz_distance(b, blocked_at) <= self._look+2*step):
            return True
        if arm < 4*step:
            return False
        look = min(self._look, arm)
        # Positive yaw rotates +Z toward -X. Offset the tangent towards
        # the inside of the turn, using its bisector exactly at the apex.
        start = bearing(a, b)
        for fraction, heading in ((0., start+delta/2), (-.5, start), (.5, start+delta),
                                  (-.75, start), (.75, start+delta)):
            at = self.path.stations[index]+fraction*look
            u, _, v = self.path.at(at)
            # A shallow bank may leave the height band only after several
            # steering frames. Stay within the corridor and this arm.
            for side in (min(step, self.path.width), min(2*step, self.path.width)):
                offset = math.copysign(side, delta)
                x = u-offset*math.cos(math.radians(heading))
                z = v-offset*math.sin(math.radians(heading))
                y = self._policy.height_at(x, z)
                if y is None:
                    continue
                y = _bounded_number(y, "ground height", -1e6, 1e6)
                arc, _ = self.path.project((x, y, z), at, side)
                if abs(y-self.path.at(arc)[1]) > .10:
                    return True
        return False

    def _steer(self, xyz, yaw, remaining, on_final):
        # Normal lookahead can aim back down the returning arm before
        # reaching the apex. Approach it on foot, then rotate in place.
        for n, (i, tight) in enumerate(self._bends):
            station = self.path.stations[i]
            distance = station-self.progress
            if distance < (-1e-7 if tight else -.05):
                continue
            if distance > self._look:
                break
            bend, after = self.path.guides[i], self.path.guides[i+1]
            gap = _xz_distance(xyz, bend)
            minimum = self.speed*.010
            at_bend = gap <= (minimum if tight else max(.05, minimum))
            if tight and distance <= 1e-7 and not at_bend:
                # An observation or a completed correction has already
                # reached this station. Never turn back to collect a guide.
                continue
            delta = _angle_delta(bearing(xyz, after if at_bend else bend), yaw)
            if tight:
                # Divide the remaining rotation and approach into equal
                # intervals. Clipping full pulses can otherwise leave a
                # sub-millisecond remainder on a sloped triangle edge.
                if abs(delta) > self.rate*.010:
                    turn = delta/math.ceil(abs(delta)/(self.rate*self.dt))
                    self.intent = Intent("aligning", "terrain-turn", False, turn)
                    return self.intent
            elif abs(delta) > 2.:
                turn = min(self.rate*self.dt, max(-self.rate*self.dt, delta))
                self.intent = Intent("aligning", "sharp-turn", False, turn)
                return self.intent
            if at_bend:
                # Normal lookahead could reach beyond the next apex and
                # cut across a short switchback. Let its own approach
                # decide the next step, only for consecutive guide IDs.
                if n+1 < len(self._bends) and self._bends[n+1][0] == i+1:
                    continue
                break
            limit = self.speed*self.dt
            # Split the last two movements instead of issuing a residual
            # pulse shorter than the controller's 10 ms minimum.
            step = gap/math.ceil(gap/limit) if tight else _approach_step(gap, limit, minimum)
            return self._advance(xyz, yaw, step, 0.)
        return super()._steer(xyz, yaw, remaining, on_final)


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
                 height_at=None, validate_sweep=None, bridge_bounds=(), tight_bends=False,
                 turn_hint=None, tree_guides=()):
        document = validate_plan(plan)
        for callback in (surface_profile, height_at, validate_sweep):
            if callback is not None and not callable(callback):
                raise TraceError("invalid surface callback")
        self.surface_profile = surface_profile
        self.height_at = height_at
        self.validate_sweep = validate_sweep
        self.rejoin = (RejoinPolicy(surface_profile, height_at, validate_sweep, bridge_bounds=bridge_bounds)
                       if all(callable(f) for f in (surface_profile,height_at,validate_sweep)) else None)
        if type(tight_bends) is not bool:
            raise TraceError("expected a boolean tight bends option")
        if tight_bends and self.rejoin is None:
            raise TraceError("tight bends require terrain and collision checks")
        self.tight_bends = tight_bends
        self.tight_guides = []
        self.station_return = self.landing = None
        self.points = document["points"]
        self.defend = document["intent"] == "travel_and_defend"
        # An offline preflight may supply temporary interior guides. Never
        # splice them into the document, stop indices or combat schedule.
        if (type(tree_guides) is not tuple or len(tree_guides) > 10
                or tree_guides and (not self.rejoin or self.defend or len(self.points) != 2)):
            raise TraceError("tree guides require a single mapped travel leg")
        self.tree_guides = tuple(_xyz(p) for p in tree_guides)
        self.width = _bounded_number(half_width, "half width", .25, 4.)
        self.identity = identity
        self.targets = [i for i, p in enumerate(self.points) if p["kind"] != "guide"]
        self.turn_hint = None
        if turn_hint is not None:
            if (not tight_bends or not isinstance(turn_hint, tuple) or len(turn_hint) != 2
                    or type(turn_hint[0]) is not int or turn_hint[0] not in self.targets):
                raise TraceError("invalid turn hint")
            self.turn_hint = (turn_hint[0], _xyz(turn_hint[1]))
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
            raise _ProfileMismatch("outside-ground-support")
        return height

    @property
    def rejoin_anchor(self):
        """The interrupted XYZ while actively driving a correction."""
        if self.station_return is not None:
            return self.station
        return self.follower.rejoin_anchor if self.follower is not None else None

    def _forward(self, xyz, yaw, motion, start_height):
        active = self.station_return or self.follower.active
        travel = active.speed*motion.forward_seconds
        mid = math.radians(yaw+motion.turn_degrees/2)
        x, z = xyz[0]-travel*math.sin(mid), xyz[2]+travel*math.cos(mid)
        path = active.path
        arc, error = path.project((x,xyz[1],z), active.progress, travel)
        if max(active.error,error)+travel/2 > path.width:
            raise TraceError("predicted-corridor-exit")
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

    def _track(self, xyz, yaw, motion, height):
        """At a sloped corner, try one shorter, independently swept pulse.

        The nearest guide can change across a step. Never relax the height
        tolerance or retry missing support, rejected sweeps or return legs.
        """
        try:
            end = self._forward(xyz, yaw, motion, height)
        except _ProfileMismatch:
            f = self.follower
            travel = f.speed*motion.forward_seconds
            if (self.rejoin is None or f.active is not f or motion.forward_seconds < .049
                    # Include the half pulse itself in the approach window.
                    or not any(abs(s-f.progress) <= 2.5*travel for s in f.path.stations[1:-1])):
                raise
            turn = motion.turn_degrees/2
            motion = replace(motion, reason="terrain-half-step",
                             turn_degrees=turn if abs(turn) >= f.rate*.010 else 0.,
                             forward_seconds=motion.forward_seconds/2)
            end = self._forward(xyz, yaw, motion, height)
            f.intent = motion
        return Decision(motion, self.target, next_xyz=end)

    def _return_to_station(self, xyz, yaw, sample, combat, gate, start_height):
        """Recover a fight stop without re-counting it or advancing its cursor."""
        path = self.follower.path
        if path.end_room(xyz) < .01:
            return self._end("blocked", "past-stop-plane")
        if self.station_return is None:
            if not self.rejoin or not sample.released:
                return self._end("blocked", "displaced-at-stop")
            if self.landing is None or math.dist(self.landing,xyz) > .10:
                if not (sample.combat or sample.attacked):
                    return self._end("blocked", "displaced-at-stop")
                if self.landing is not None and math.dist(self.landing[::2],xyz[::2]) > 3.:
                    return self._end("blocked", "rejoin-too-far")
                # Check the measured knock immediately. Build the follower
                # again after quiet so stale clearance cannot authorize W.
                self.rejoin.preflight(path, self.follower.progress, self.station, xyz)
                self.landing = xyz
            if gate == "hold":
                ability = self._strike(sample, combat, self.waiting)
                self.engaged |= ability is not None
                return Decision(Intent("holding", self.guard.reason), self.target, ability)
            if self.waiting and not (self.engaged or combat.area_clear):
                return self._end("blocked", "area-unconfirmed")
            self.waiting = self.spent = False
            self.station_return = self.rejoin.follower(
                path, self.follower.progress, self.station, xyz, self.identity)
        motion = self.station_return.update(xyz, yaw, sample)
        if motion.state in ("blocked","stopped"):
            return self._end(motion.state, motion.reason)
        if motion.state == "holding":
            ability = self._strike(sample, combat, False)
            self.was_moving = False
            return Decision(motion, self.target, ability)
        if gate != "move":
            return self._end("stopped", "safety-disagreement")
        self.was_moving = bool(motion.forward or motion.turn_degrees)
        self.spent = False
        if motion.state == "arrived":
            self.station_return = self.landing = None
            return Decision(Intent("quiet", "station-rejoined"), self.target)
        end = self._forward(xyz, yaw, motion, start_height) if motion.forward else None
        if end is not None and path.end_room(end) < .01:
            return self._end("blocked", "past-stop-plane")
        return Decision(motion, self.target, next_xyz=end)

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
            if self.landing is not None or math.dist(xyz, self.station) > .10:
                try:
                    return self._return_to_station(xyz, yaw, sample, combat, gate, start_height)
                except TraceError as exc:
                    return self._end("blocked", str(exc) or "unsafe-station-return")
            if not sample.released:
                return self._end("stopped", "release-failed")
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
            guides = [start, *self.tree_guides, *(p["xyz"] for p in self.points[self.previous+1:self.target+1])]
            if any(p[1] is None for p in guides):
                return self._end("blocked", "unknown-height")
            if not self.previous and math.dist(xyz, start) > .30:
                return self._end("blocked", "wrong-start")
            try:
                # Nearby rooms or a return after a fight can reuse XZ.
                # Bind the refusal to its original mandatory stop.
                blocked_at = (self.turn_hint[1] if self.turn_hint and self.turn_hint[0] == self.target
                              else None)
                self.follower = _SavedFollower(self._corridor(guides), self.identity,
                                               rejoin=self.rejoin, tight_bends=self.tight_bends,
                                               blocked_at=blocked_at)
                # Record selected geometry, never a claim of reaching it.
                if not self.tree_guides:
                    self.tight_guides.extend(self.previous+i for i in self.follower.tight_indices)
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
                return self._track(xyz, yaw, motion, start_height)
            except TraceError as exc:
                # The rejected W was never sent. Only a named obstacle on
                # an ordinary span permits planning another path. The next
                # observation must confirm release before any turn or step.
                if (self.rejoin is not None and not self.tree_guides and self.follower.active is self.follower
                        and str(exc).startswith("mapped obstacle ")):
                    try:
                        pause = self.follower.bypass(str(exc))
                    except TraceError as refusal:
                        return self._end("blocked", str(refusal) or "unsafe-bypass")
                    self.was_moving = False
                    return Decision(pause, self.target)
                return self._end("blocked", str(exc).strip() or "unsafe-sweep")
        return Decision(motion, self.target)
