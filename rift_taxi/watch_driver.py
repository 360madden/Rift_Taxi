"""Feedback steering for the Watch dynamics experiment, entirely offline.

The controller accepts a clock, static route/geometry and delivered snapshots
only. It never sees actual velocity, the key queue, random stream, future
obstacles or the simulation's progress and success tests.
"""
from collections import deque
from dataclasses import asdict, dataclass, replace
import math
from statistics import median

from .steering import _angle_delta, _lookahead_point, _project, _segments, _xz_distance
from .watch_braking import BrakeHistory, QUIET_RADIUS
from .watch_dynamics import DT, IDLE, MAX_AGE, QUIET_TICKS, Motion, Response, bounded, integrate
from .watch_surface import Blocked
from .watch_traffic import MAX_BYPASSES, MAX_EVENTS, MAX_WAIT, bypass, safe_chord

# Leave room inside the independent 0.30-unit gate for measurement noise.
# The same radius is used to decide whether a one-tick correction is close
# enough to be worth considering after an observed overshoot.
ARRIVAL_RADIUS = .28
FORWARD_CONE = 75.


def bearing(start, end):
    return math.degrees(math.atan2(end[2]-start[2], end[0]-start[0]))


@dataclass(frozen=True, slots=True)
class Policy:
    """Only controller choices are tunable. No physics or acceptance limits."""
    near: float = 2.35
    far: float = 5.
    threshold: float = 8.
    lag: int = 2
    buffer: float = .95
    adaptive: bool = True
    brake_lead: float = .12
    trim_bias: float = .13
    trim_guard: bool = False
    check_bypass: bool = False
    learn_braking: bool = False
    learn_pulses: bool = False
    retry_feedback: bool = False
    # Longest original W request eligible for an extension, in ticks.
    retry_limit: int = 14
    aim_inside: bool = False

    def __post_init__(self):
        bounded(self.near, "near", 1.5, 4.)
        bounded(self.far, "far", self.near, 10.)
        bounded(self.threshold, "threshold", 3., 16.)
        bounded(self.lag, "lag", 0, 9, integer=True)
        bounded(self.buffer, "buffer", .5, 1.8)
        bounded(self.brake_lead, "brake_lead", 0., .26)
        bounded(self.trim_bias, "trim_bias", 0., .22)
        if type(self.adaptive) is not bool:
            raise ValueError("adaptive must be boolean")
        if type(self.trim_guard) is not bool:
            raise ValueError("trim_guard must be boolean")
        if type(self.check_bypass) is not bool:
            raise ValueError("check_bypass must be boolean")
        if type(self.learn_braking) is not bool:
            raise ValueError("learn_braking must be boolean")
        if type(self.learn_pulses) is not bool:
            raise ValueError("learn_pulses must be boolean")
        if type(self.retry_feedback) is not bool or self.retry_feedback and not self.learn_pulses:
            raise ValueError("retry_feedback must be boolean and requires learn_pulses")
        bounded(self.retry_limit, "retry_limit", 1, 14, integer=True)
        if type(self.aim_inside) is not bool or self.aim_inside and not self.retry_feedback:
            raise ValueError("aim_inside must be boolean and requires retry_feedback")

    def parameters(self):
        """Keep the first lab's policies byte-reproducible when loaded.

        Older eight-field policies have neither the measured overshoot
        guard nor detour rechecks. Include each extension when active so
        archived runs stay reproducible with their original policies.
        """
        values = asdict(self)
        if self.retry_limit == 14:
            del values["retry_limit"]
        for k in ("trim_guard", "check_bypass", "learn_braking", "learn_pulses",
                  "retry_feedback", "aim_inside"):
            if not values[k]:
                del values[k]
        return values


# The fixed predictor is a paired control. TUNED uses the manually reviewed
# 64-proposal search selection plus the subsequent feedback checks
# documented in WATCH_DYNAMICS.md. These profiles are for offline simulation
# only. Search results never modify either value on disk.
REFERENCE = Policy(adaptive=False)
PREVIOUS = Policy(near=2.526, far=7.599, threshold=7.256, lag=3, buffer=1.123,
                  brake_lead=.134, trim_bias=.068, trim_guard=True, check_bypass=True)
TUNED = replace(PREVIOUS, learn_braking=True, learn_pulses=True, retry_feedback=True,
                retry_limit=2, aim_inside=True)


class Forecast:
    """Re-anchor a nominal command simulation to the last measured pose.

    At tick t, history[t] includes exactly the first t *requested* intervals
    simulated without delay. With assumed delay L an observation at tick h
    corresponds to history[max(h-L, 0)]. Rotate the predicted displacement
    since that pose into measured coordinates. This compensates for sensor
    age and estimates the position when a new command will begin to act.
    """
    def __init__(self, policy):
        self.nominal = Response()
        self.lag = policy.lag
        self.adaptive = policy.adaptive
        self.scores = [abs(k-self.lag)*.7 for k in range(10)]
        self.turn_samples = 0
        self.speeds = deque(maxlen=25)
        self.speed = self.nominal.speed
        self.forward_ticks = 0
        self.history = [Motion((0., 0., 0.), 0.)]

    def commit(self, keys):
        self.forward_ticks = self.forward_ticks+1 if "W" in keys else 0
        self.history.append(integrate(self.history[-1], keys, self.nominal))

    def observe(self, old, new):
        """Estimate cruise speed and effective angular response lag online.

        Compare increments, not absolute yaw. Intervals wholly outside a
        turn cannot identify delay. Clip losses from unexpected turns and
        decay older evidence. This estimates a combined actuation and
        spin-up lag, not a measured network delay. No future reads needed.
        """
        if not self.adaptive or old is None:
            return
        delta = _angle_delta(new.yaw, old.yaw)
        if self.forward_ticks > len(self.history)-old.tick+15 and abs(delta) < 2.:
            speed = _xz_distance(new.xyz, old.xyz) / ((new.tick-old.tick)*DT)
            if 3. < speed < 9.:
                self.speeds.append(speed)
                if len(self.speeds) >= 4:
                    self.speed = median(self.speeds)
        if abs(delta) < .6 and all(abs(p.omega) < .01 for p in
                                   self.history[max(0,old.tick-9):new.tick+1]):
            return
        for k, cost in enumerate(self.scores):
            expected = _angle_delta(self.history[max(0,new.tick-k)].yaw,
                                    self.history[max(0,old.tick-k)].yaw)
            self.scores[k] = .97*cost + min(10., abs(expected-delta))
        self.turn_samples += 1
        if self.turn_samples >= 4:
            best = min(range(len(self.scores)), key=self.scores.__getitem__)
            if self.scores[self.lag]-self.scores[best] > 2.:
                self.lag = best

    def at_application(self, obs):
        old = self.history[max(0, obs.tick-self.lag)]
        now = self.history[-1]
        relative = _angle_delta(obs.yaw, old.yaw)
        c, s = math.cos(math.radians(relative)), math.sin(math.radians(relative))
        ratio = self.speed/self.nominal.speed
        dx, dz = (now.xyz[0]-old.xyz[0])*ratio, (now.xyz[2]-old.xyz[2])*ratio
        x, y, z = obs.xyz
        return Motion((x+dx*c-dz*s, y, z+dz*c+dx*s), (now.yaw+relative) % 360,
                      ratio*(c*now.vx-s*now.vz), ratio*(s*now.vx+c*now.vz), now.omega)

    def coast(self, state):
        """Predict where the character would stop after a new release."""
        speed = state.speed
        half_brake = .5*speed*self.nominal.brake_ms/(1000*self.nominal.speed)
        half_spin = .5*abs(state.omega)*self.nominal.spin_ms/(1000*self.nominal.turn)
        x, y, z = state.xyz
        return ((x+state.vx*half_brake, y, z+state.vz*half_brake),
                (state.yaw+state.omega*half_spin) % 360)


class Driver:
    """One bounded trip. Latched failures cannot silently reacquire movement."""
    def __init__(self, surface, points, policy, recovery=True):
        self.surface = surface
        self.points = points
        self.arc, self.total = _segments(points)
        self.goal = points[-1].xyz
        self.policy = policy
        self.forecast = Forecast(policy)
        self.braking = BrakeHistory() if policy.learn_braking or policy.learn_pulses else None
        self.pulse_model = None
        self.retry_model = self.prediction = None
        self.measured_taps = 0
        self.last_travel = 0.
        self.angled = None
        self.used_angle = False
        self.recovery = recovery
        self.latest = self.estimate = None
        self.progress = 0.
        self.previous = IDLE
        self.started = False
        self.mode = "acquiring"
        self.events = []
        self.alternates = []
        self.bypass = None
        self.alignment = None
        self.waiting = None
        self.last_box = {}
        self.moving = set()
        self.ignored = set()
        self.wait_count = self.corrections = 0
        self.approaching = set()
        self.turn_end = -100
        self.stuck = self.quiet = self.finishing = None
        self.straddled = False
        self.recheck_tick = None
        self.correct_since = self.pulse_start = None
        self.prior_pulse = None
        self.pulse_end = 0
        self.pulse_gain = 1.
        self.reason = None
        self.done = False

    def event(self, tick, kind, **fields):
        self.events.append(dict(tick=tick, kind=kind, **fields))

    def stop(self, tick, reason):
        if not self.reason:
            self.event(tick, "stop", reason=reason)
        self.mode, self.reason = "stopped", reason
        return IDLE

    def _observe(self, tick, obs):
        """Monotone measured progress and fail-closed telemetry gates."""
        old = self.latest
        if obs.tick > tick or obs.tick < 0 or not all(
                math.isfinite(x) for x in (*obs.xyz, obs.yaw)):
            return self.stop(tick, "invalid-reading")
        if old is not None and obs.tick <= old.tick:
            return
        if tick-obs.tick > MAX_AGE:
            return self.stop(tick, "stale-reading")
        elapsed = (obs.tick-old.tick)*DT if old else 0.
        if old and (_xz_distance(obs.xyz, old.xyz) > 9*elapsed+.30
                    or abs(_angle_delta(obs.yaw, old.yaw)) > 240*elapsed+7
                    or abs(obs.xyz[1]-old.xyz[1]) > 9*elapsed+.31):
            return self.stop(tick, "inconsistent-reading")
        self.latest = obs
        self.forecast.observe(old, obs)
        if self.braking:
            self.braking.observe(obs, self.forecast.speed)
        upper = min(self.total, self.progress+max(1., 14*elapsed+.5))
        self.progress, _ = _project(self.points, self.arc, obs.xyz, self.progress, upper)
        if self.bypass and self.progress >= self.bypass.end-.15:
            self.event(tick, "rejoin", name=self.bypass.name)
            self.bypass = None

        # Only proved continued displacement renews this watchdog. Repeated
        # samples of the same position cannot sustain W against a hidden wall.
        if "W" not in self.previous:
            self.stuck = None
        elif not self.stuck or _xz_distance(obs.xyz, self.stuck.xyz) > .25:
            self.stuck = obs
        elif obs.tick-self.stuck.tick >= 30:
            return self.stop(tick, "no-progress")

        if self.recovery and self.finishing is None:
            self._traffic(tick, obs)

    def _receding(self, box):
        """Verify separation from the path on two measured box positions."""
        old = self.last_box.get(box.name)
        if old is None or box.name not in self.moving:
            return False
        mid, _ = _project(self.points, self.arc, box.center, self.progress,
                          min(self.total, self.progress+18.))
        path = _lookahead_point(self.points, self.arc, mid)
        return box.clearance(path) > max(1.15, old.clearance(path)+.01)

    def _yield_to(self, tick, name):
        self.wait_count += 1
        if self.wait_count > MAX_EVENTS:
            self.stop(tick, "recovery-budget")
            return
        self.waiting = (name, tick, False)
        self.event(tick, "yield", name=name)

    def _traffic(self, tick, obs):
        """Choose a checked bypass for a stationary obstacle or yield.

        A moving crossing must clear before we resume. No expiration time
        is known. Two successive clear measurements are required, and all
        waits and detours share bounded budgets.
        """
        for box in obs.seen:
            prior = self.last_box.get(box.name)
            if prior is None:
                self.event(tick, "detected", name=box.name, captured=obs.tick)
            elif _xz_distance(prior.center, box.center) > .015:
                self.moving.add(box.name)
                if self.bypass and self.bypass.name == box.name:
                    # An already-scanned gap can vanish as soon as the
                    # original stationary obstacle starts moving.
                    self.event(tick, "invalidate", name=box.name)
                    self.ignored.discard(box.name)
                    self.bypass = None
                    self.last_box[box.name] = box
                    self._yield_to(tick, box.name)
                    return
        released = None
        if self.waiting:
            name, since, cleared = self.waiting
            present = next((b for b in obs.seen if b.name == name), None)
            # Require two distinct clear samples. A dropped packet is not
            # evidence that the obstacle disappeared. An object visibly
            # receding beyond the corridor also permits a restart.
            clear = present is None or self._receding(present)
            if not (clear and cleared):
                self.waiting = (name, since, clear)
                self.last_box.update({b.name: b for b in obs.seen})
                return
            # Clearance of one object does not clear the whole view. Scan
            # this same capture before committing even one forward tick.
            released = name
            self.waiting = None
        for box in sorted(obs.seen, key=lambda b: b.clearance(obs.xyz)):
            if box.name in self.ignored or self._receding(box):
                continue
            mid, _ = _project(self.points, self.arc, box.center, self.progress,
                              min(self.total, self.progress+18.))
            threat = box.clearance(_lookahead_point(self.points, self.arc, mid))
            moving = box.name in self.moving
            if threat > (3. if moving else .9):
                continue
            remaining = mid-self.progress
            if box.name not in self.last_box and remaining > 6.:
                continue  # Observe motion before choosing a side.
            alt = None
            if (not moving and not self.bypass and len(self.alternates) < MAX_BYPASSES
                    and remaining > 7.):
                # A late release can enlarge a very short turn. Allow
                # up to one extra tick of travel per tick of estimated
                # excess lag, and recheck both sides with that allowance.
                reserve = max(0, self.forecast.lag-4)*DT*self.forecast.speed
                margin = max(self.policy.buffer, 1.+reserve)
                alt = bypass(self.surface, self.points, self.arc, self.progress, obs.xyz,
                             box, obs.seen, margin)
            if alt:
                self.alternates.append(alt)
                self.bypass = alt
                self.alt_arc, _ = _segments(alt.points)
                self.alt_progress = 0.
                self.ignored.add(box.name)
                self.event(tick, "bypass", name=box.name,
                           points=[p.xyz for p in alt.points], clearance=alt.clearance)
            else:
                # Do not freeze a full sensor radius away from a crossing.
                # Approach until a conservative stopping envelope: 300 ms
                # pose age + 180 ms command delay + 200 ms average coasting
                # at max speed, plus margin. Extreme stalls can exceed it.
                # Use the delayed clearance, never the actor's future path.
                if box.clearance(obs.xyz) > 6.75:
                    if box.name not in self.approaching:
                        self.approaching.add(box.name)
                        self.event(tick, "approach", name=box.name)
                    continue
                if released:
                    self.event(tick, "cleared", name=released)
                    released = None
                self._yield_to(tick, box.name)
                break
        if released:
            self.event(tick, "resume", name=released)
        self.last_box.update({b.name: b for b in obs.seen})

    def _closing(self, box, pos, yaw):
        """Test whether a short continuation would consume the side margin.

        The path was scanned when the obstacle was detected. Inertial
        drift or a late steering release can still cut inside that path.
        Sample a straight continuation for the next sensor watchdog
        interval plus nominal braking. Permit an already close heading
        that increases separation. No access to actual key timing.
        """
        reach = self.forecast.speed*(MAX_AGE*DT+self.forecast.nominal.brake_ms/1000)
        distance = box.clearance(pos)
        if distance > reach+.30:
            return False
        if distance <= 0:
            return True
        steps = math.ceil(reach/.15)
        angle = math.radians(yaw)
        dx = math.cos(angle)*reach/steps
        dz = math.sin(angle)*reach/steps
        x, y, z = pos
        return any(box.clearance((x+i*dx, y, z+i*dz)) < min(.30, distance-.01)
                   for i in range(1, steps+1))

    def _realign(self, tick, pos, yaw):
        """Brake without suppressing the steering needed to recover clearance.

        A forecast may trigger a pause. Restart requires both a safe
        forecast and a measured heading captured after estimated release.
        The two-second limit bounds any single attempt at realignment.
        """
        if not self.bypass:
            self.alignment = None
            return False
        box = self.last_box[self.bypass.name]
        risk = self._closing(box, pos, yaw)
        if risk and self.alignment is None:
            self.alignment = tick
            self.event(tick, "realign", name=box.name)
        if self.alignment is None:
            return False
        if tick-self.alignment >= 100:
            self.stop(tick, "alignment-budget")
            return True
        if (not risk and self.latest.tick >= self.alignment+self.forecast.lag+2
                and not self._closing(box, self.latest.xyz, self.latest.yaw)):
            self.event(tick, "continue", name=box.name)
            self.alignment = None
            return False
        self.mode = "realigning"
        return True

    def _aim(self, pos, along):
        """Use a shorter steering arc on the approach to sharp corners."""
        points, arc = self.points, self.arc
        if self.bypass:
            points, arc = self.bypass.points, self.alt_arc
            self.alt_progress, _ = _project(points, arc, pos, self.alt_progress,
                                            min(arc[-1], self.alt_progress+2.))
            along = self.alt_progress
            if along+self.policy.near >= arc[-1]:
                return _lookahead_point(self.points, self.arc,
                                        self.bypass.end+along+self.policy.near-arc[-1])
            return _lookahead_point(points, arc, along+self.policy.near)
        near = _lookahead_point(points, arc, along+self.policy.near)
        far = _lookahead_point(points, arc, along+self.policy.far)
        if far == near:
            return near
        # Select lookahead from *path* curvature. A sideways error on a
        # straight path must not shorten the horizon and cause oscillation.
        base = _lookahead_point(points, arc, along)
        bend = abs(_angle_delta(bearing(base, near), bearing(near, far)))
        mix = min(1., max(0., (bend-6)/12))
        horizon = self.policy.near*mix+self.policy.far*(1-mix)
        return _lookahead_point(points, arc, along+horizon)

    def _record_pulse(self, duration, moved):
        """Collect corroboration separately from the initial ramp fit."""
        self.retry_model = (self.retry_model or self.pulse_model).refit(duration, moved)
        self.measured_taps += 1
        self.last_travel = moved

    def _angled_step(self, tick, origin, duration, gap):
        """Escape a pair of endpoints just outside the arrival circle.

        In the symmetric case each minimum tap travels twice the gap.
        A 60° offset leaves about 0.87 taps to go, so a final straight
        tap lands much nearer the center. Require measured and modeled
        evidence, room for two attempts and a supported path on both legs.
        The goal and all independent stop checks remain unchanged.
        """
        obs = self.latest
        move = self.last_travel
        if (self.used_angle or duration != 1 or self.corrections > 2
                or tick-self.correct_since >= 175 or move > .85
                or abs(.5*move-gap) > .06 or move < gap+.24
                or self.retry_model.travel(1) < gap+.18):
            return None
        if sum((origin[i]-self.goal[i])*(obs.xyz[i]-self.goal[i]) for i in (0, 2)) >= 0:
            return None
        heading = bearing(obs.xyz, self.goal)
        side = math.copysign(60., _angle_delta(obs.yaw, heading))
        x, y, z = obs.xyz
        for offset in (side, -side):
            yaw = math.radians(heading+offset)
            end = x+move*math.cos(yaw), y, z+move*math.sin(yaw)
            try:
                level, _ = safe_chord(self.surface, obs.seen, obs.xyz, end, y, .30)
                exit_y, _ = safe_chord(self.surface, obs.seen, end, self.goal, level, .30)
            except Blocked:
                continue
            if abs(exit_y-self.goal[1]) <= .30:
                self.used_angle = True
                return end, offset
        return None

    def _settle(self, tick):
        """Confirm a stopped position from multiple subsequent observations.

        A forecast may trigger braking but never arrival. If the character
        coasts outside tolerance, attempt at most four short realignments.
        """
        obs = self.latest
        self.mode = "settling"
        if obs.tick < self.finishing + 5:
            return IDLE
        gap = _xz_distance(obs.xyz, self.goal)
        if (not self.quiet or _xz_distance(obs.xyz, self.quiet.xyz) > QUIET_RADIUS
                or abs(_angle_delta(obs.yaw, self.quiet.yaw)) > 1.):
            self.quiet = obs
            self.straddled = False
            self.recheck_tick = None
        elif self.policy.learn_pulses:
            initial_inside = _xz_distance(self.quiet.xyz, self.goal) <= ARRIVAL_RADIUS
            self.straddled |= initial_inside != (gap <= ARRIVAL_RADIUS)
        # Keep a short margin beyond the acceptance interval because the
        # last fraction of an inertial stop can be below pose resolution.
        if obs.tick - self.quiet.tick < QUIET_TICKS+4:
            if tick-self.finishing >= 100:
                return self.stop(tick, "unsettled")
            return IDLE
        if abs(obs.xyz[1]-self.goal[1]) > .30:
            return self.stop(tick, "wrong-floor")
        if self.straddled:
            # A stationary estimate can flicker across the boundary.
            # Ask for exactly one more fresh capture on either side,
            # never keep sampling until a favorable reading appears.
            if self.recheck_tick is None:
                self.recheck_tick = obs.tick
                self.event(tick, "recheck", gap=gap)
            if obs.tick <= self.recheck_tick:
                return IDLE
        if gap <= ARRIVAL_RADIUS:
            self.done = True
            self.event(tick, "confirmed", captured=obs.tick, xyz=obs.xyz)
        elif self.corrections >= 4 or gap > 2.:
            return self.stop(tick, "arrival-miss")
        else:
            self.angled = None
            if self.pulse_start:
                origin, duration = self.pulse_start
                moved = _xz_distance(origin, obs.xyz)
                # Preserve the earlier bounded gain without a measured ramp.
                if not self.pulse_model:
                    ratio = moved/(duration*DT*self.forecast.speed)
                    self.pulse_gain = .75*self.pulse_gain + .25*min(1.45, max(.6, ratio))
                elif self.policy.retry_feedback:
                    self._record_pulse(duration, moved)
                    self.angled = self._angled_step(tick, origin, duration, gap)
                self.prior_pulse = self.pulse_start
                self.pulse_start = None
            if self.correct_since is None:
                self.correct_since = tick
                if self.policy.learn_pulses:
                    self.pulse_model = self.braking.response(self.forecast.speed, self.forecast.lag)
            self.corrections += 1
            self.event(tick, "correct", attempt=self.corrections)
            self.quiet = self.finishing = None
        return IDLE

    def _trim_ticks(self, gap):
        """Size a correction from *settled* measurements, in 20 ms ticks.

        A fast start and long coast can carry a two-tick pulse well beyond
        its nominal distance. The dot product turns negative after crossing
        the target plane. Avoid repeating the oversized request only when
        one nominal tick of travel could already reach the arrival circle.
        A larger gap needs a normal pulse even after a jitter-induced miss.
        """
        target = gap-self.policy.trim_bias
        self.prediction = self.pulse_model
        if self.angled:
            self.prediction = self.retry_model
            return 1, None
        if self.pulse_model:
            ticks = self.pulse_model.duration(target)
        else:
            per_tick = DT*self.forecast.speed*self.pulse_gain
            ticks = max(1, min(14, round(target/per_tick)))
        limit = 14
        within_one_tick = gap <= ARRIVAL_RADIUS+DT*self.forecast.speed
        if self.policy.trim_guard and self.prior_pulse and within_one_tick:
            start, prior_ticks = self.prior_pulse
            end = self.latest.xyz
            crossed = sum((start[k]-self.goal[k])*(end[k]-self.goal[k]) for k in (0, 2)) < 0
            if crossed and gap <= _xz_distance(start, self.goal)+QUIET_RADIUS:
                limit = max(1, prior_ticks-1)
        if self.measured_taps >= 2 and min(ticks, limit) <= self.policy.retry_limit:
            # Jitter can shorten even a cruise-length hold. Trust the
            # full-run response there. Only extend short taps, and keep
            # any repeat that would already reach the circle.
            repeat = (self.prior_pulse[1] == min(ticks, limit)
                      and abs(gap-self.last_travel) <= ARRIVAL_RADIUS)
            if not repeat:
                proposed = self.retry_model.duration(target)
                if min(proposed, limit) > min(ticks, limit):
                    self.prediction = self.retry_model
                    ticks = proposed
        if ticks > limit:
            return limit, ticks
        if self.policy.aim_inside and self.prediction:
            # A shorter tap can already land inside the circle and leaves
            # more room for a delayed release. On the first attempt only,
            # allow one tick more if the best fit predicts a shortfall
            # and the extra tick wins strong support across ramps.
            share = self.prediction.landing_fraction
            inner = ARRIVAL_RADIUS-.02
            if within_one_tick and ticks > 1 and share(ticks-1, gap, inner) >= .5:
                ticks -= 1
            elif (not self.measured_taps and ticks < limit and self.prediction.travel(ticks) < gap
                  and share(ticks, gap, inner) < 2/3 and share(ticks+1, gap, inner) >= .8):
                ticks += 1
        return ticks, None

    def _decide(self, tick, obs):
        if self.reason or self.done:
            return IDLE
        if obs is not None:
            self._observe(tick, obs)
        if self.reason:
            return IDLE
        if tick-(self.latest.tick if self.latest else 0) > MAX_AGE:
            return self.stop(tick, "stale-reading")
        if not self.latest:
            return IDLE
        self.estimate = self.forecast.at_application(self.latest)
        if self.waiting:
            self.mode = "yielding"
            if tick-self.waiting[1] >= MAX_WAIT:
                return self.stop(tick, "blocked-passage")
            return IDLE
        if self.finishing is not None:
            return self._settle(tick)
        if self.correct_since is not None and tick-self.correct_since > 350:
            return self.stop(tick, "correction-budget")
        if self.pulse_start:
            if tick < self.pulse_end:
                return "W"
            self.event(tick, "brake", correction=self.corrections)
            self.finishing = tick
            self.mode = "settling"
            return IDLE

        pos = self.estimate.xyz
        coast, yaw = self.forecast.coast(self.estimate)
        along, _ = _project(self.points, self.arc, pos, self.progress,
                            min(self.total, self.progress+6.))
        # Once alongside the goal, brake even if cross-track error would
        # otherwise cause a high-speed U-turn. Corrections start from rest.
        axis = math.radians(bearing(self.points[-2].xyz, self.goal))
        left = (self.goal[0]-coast[0])*math.cos(axis)+(self.goal[2]-coast[2])*math.sin(axis)
        if not self.corrections and self.total-along < 2.:
            lead = self.policy.brake_lead
            off_axis = False
            if self.policy.learn_braking:
                lead += self.braking.adjustment(self.forecast, lead)
                # A late turn can cut W before we cross the goal plane.
                # Settle on that release. Reopening W during the turn
                # would interrupt the stop and corrupt the coast estimate.
                off_axis = (self.forecast.forward_ticks >= 25
                            and _xz_distance(pos, self.goal) <= 1.5
                            and abs(_angle_delta(bearing(pos, self.goal), yaw)) >= FORWARD_CONE)
            if off_axis or _xz_distance(coast, self.goal) <= lead+.02 or left <= lead-.03:
                self.event(tick, "brake", forecast=coast)
                if off_axis:
                    self.events[-1]["offAxis"] = True
                if self.braking and self.braking.travel_seconds is not None:
                    self.events[-1].update(measuredStop=self.braking.travel_seconds,
                                           leadChange=lead-self.policy.brake_lead)
                self.finishing = tick
                self.mode = "settling"
                return IDLE
        self.mode = "bypass" if self.bypass else "driving"
        target = self._aim(pos, along)
        if self.corrections:
            target = self.angled[0] if self.angled else self.goal
            self.mode = "correcting"
        delta = _angle_delta(bearing(pos, target), yaw)
        ongoing = self.previous[-1] if self.previous[-1] in "AD" else ""
        turn = "D" if delta > 0 else "A"
        if ongoing:
            # Release near the target or on predicted reversal. Let the
            # previous key settle rather than alternating on jitter alone.
            if abs(delta) <= 1.9 or turn != ongoing:
                self.turn_end = tick
                turn = ""
        elif (abs(delta) < self.policy.threshold or tick-self.turn_end < 3 or
              self.latest.tick < self.turn_end+self.forecast.lag+2):
            turn = ""
        if self.corrections:
            # A late yaw reading during a short corrective W can cause a
            # full second turn. Finish rotating before the bounded pulse.
            if turn:
                return turn
            if self.latest.tick < self.turn_end+self.forecast.lag+3:
                return IDLE
            gap = _xz_distance(self.latest.xyz, self.goal)
            if self.policy.learn_pulses and gap <= ARRIVAL_RADIUS:
                # A later view after realignment may already be inside.
                # Keep this attempt charged and require a full new rest.
                self.event(tick, "recheck", gap=gap)
                self.finishing = tick
                self.mode = "settling"
                return IDLE
            duration, shortened = self._trim_ticks(gap)
            self.pulse_start = self.latest.xyz, duration
            self.pulse_end = tick+duration
            self.event(tick, "trim", ticks=duration, gap=gap, gain=self.pulse_gain)
            if self.prediction:
                self.events[-1].update(predictedTravel=self.prediction.travel(duration),
                                       travelBounds=self.prediction.bounds(duration))
                if self.prediction is self.retry_model:
                    self.events[-1].update(priorTravel=self.last_travel)
                if self.angled:
                    self.events[-1].update(offsetDegrees=self.angled[1])
            if shortened:
                self.events[-1]["shortenedFrom"] = shortened
            return "W"
        # The temple exit is narrow. A predicted turn alone cannot prove
        # the actual character has faced the exit. Wait for a fresh heading
        # within the initial cone before committing the first W.
        if not self.started:
            observed_error = _angle_delta(bearing(self.latest.xyz, target), self.latest.yaw)
            if abs(observed_error) > 35:
                self.mode = "aligning"
                return turn or IDLE
        if self.policy.check_bypass and self._realign(tick, pos, yaw):
            return IDLE if self.reason else (turn or IDLE)
        return (("W" if abs(delta) < FORWARD_CONE else "") + turn) or IDLE

    def step(self, tick, fresh):
        """Issue one command per interval. Nothing pending is read back."""
        request = self._decide(tick, fresh)
        if self.braking and not self.corrections:
            if "W" in request and "W" not in self.previous:
                if not self.started or self.braking.fall:
                    self.braking.launch(tick, self.latest)
                else:
                    self.braking.restart()
            elif "W" not in request and self.forecast.forward_ticks >= 25:
                self.braking.release(tick, self.latest)
        self.started |= "W" in request
        self.forecast.commit(request)
        self.previous = request
        return request
