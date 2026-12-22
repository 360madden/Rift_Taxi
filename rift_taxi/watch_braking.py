"""Infer stopping travel from delivered positions and requested W edges only.

Acceleration and braking are estimated shapes, not physical calibration.
The plant's parameters, packets in flight and applied key times are private.
"""
from collections import Counter, deque
from dataclasses import dataclass
import math
from statistics import median

from .steering import _xz_distance
from .watch_dynamics import DT

QUIET_RADIUS = .035


def _ramp_time(elapsed, ramp):
    """Integrated fraction of cruise speed, in ticks of cruise travel."""
    if elapsed <= 0:
        return 0.
    if elapsed < ramp:
        return .5*elapsed*elapsed/ramp
    return elapsed - .5*ramp


def _weights(curves, step, lag, braking):
    """Score plausible step responses under unknown actuation lag.

    Both curves have a straight segment with intercept delay + ramp/2.
    For each possible ramp, that intercept gives the nearest integer key
    delay. Compare the transition itself to disambiguate candidates.
    During a stop, the distance remaining is the same ramp in reverse.
    Do not collapse sparse measurements to a single fitted curve. Each
    stop can have a different lag, but the brake ramp is shared. These
    scores are steering heuristics, not calibrated probabilities.
    """
    # 10–400 ms ramps. Express distances as ticks of travel at cruise.
    losses = {i*.5: 0. for i in range(1, 41)}
    for curve in curves:
        points = [(t, distance/step) for t, distance in curve]
        intercept = (points[0][1]+points[0][0] if braking else
                     median(t-x for t, x in points if t >= 14))
        for ramp in losses:
            delay = max(0, round(intercept - .5*ramp))
            # Allow 50 ms of key lag uncertainty and a broad 120 ms
            # spread around the nominal ramp. A .12-tick error is about
            # .015 units at nominal speed (position noise and curvature).
            cost = ((delay-lag)/2.5)**2 + ((ramp-3.)/6)**2
            for t, distance in points:
                dt = delay+ramp-t if braking else t-delay
                cost += ((distance - _ramp_time(dt, ramp))/.12)**2
            losses[ramp] += cost
    best = min(losses.values())
    return [(ramp, math.exp(-.5*(cost-best))) for ramp, cost in losses.items()
            if cost-best < 13.]


@dataclass(frozen=True, slots=True)
class PulseResponse:
    """Straight displacement from rest through the end of the coast."""
    step: float
    # (relative weight, acceleration ticks, braking ticks), best first.
    shapes: tuple

    def _distance(self, ticks, accel, brake):
        # A short tap can end before cruise. Both time to rest and
        # initial coasting speed scale with the peak speed fraction.
        peak = min(1., ticks/accel)
        return self.step*(_ramp_time(ticks, accel) + .5*brake*peak*peak)

    def travel(self, ticks):
        return self._distance(ticks, *self.shapes[0][1:])

    def bounds(self, ticks):
        distances = [self._distance(ticks, a, b) for _, a, b in self.shapes]
        return min(distances), max(distances)

    def landing_fraction(self, ticks, gap, radius):
        """Share of fit weight that lands within a safe horizontal radius.

        The estimate assumes the requested duration. It cannot predict the
        next pair of key delays and does not replace the measured stop.
        """
        inside = sum(w for w, a, b in self.shapes
                     if abs(self._distance(ticks, a, b)-gap) <= radius)
        return inside/sum(w for w, _, _ in self.shapes)

    def refit(self, requested, measured):
        """Reweight ramps using one *settled* displacement in source units.

        A requested pulse can stretch or shrink when the two key edges
        encounter different delays. Score each shape over possible actual
        holds. Keep 70% weight on an unchanged hold and spread the rest
        over differences between two independent ±3 tick delays. Ordered
        edges imply at least one tick. This is a steering heuristic, with
        no access to the simulated key channel or incident timing settings.
        """
        durations = Counter({requested: .7})
        for delta in range(-6, 7):
            durations[max(1, requested+delta)] += .3*(7-abs(delta))/49
        evidence = []
        for weight, a, b in self.shapes:
            # Allow .018 units of position error. A small floor prevents
            # one outlying displacement from rejecting every shape.
            score = sum(p*math.exp(-.5*((measured-self._distance(k, a, b))/.018)**2)
                        for k, p in durations.items())
            evidence.append((weight*(.001+score), a, b))
        evidence.sort(reverse=True)
        best = evidence[0][0]
        return PulseResponse(self.step, tuple((w/best, a, b) for w, a, b in evidence
                                              if w > .002*best))

    def duration(self, target):
        """Prefer a small shortfall to another reversal across the goal.

        Overshooting the aim point carries 50% more weight. Continuing
        forward for another tap is cheaper than turning around again.
        """
        def loss(ticks):
            total = 0.
            for w, a, b in self.shapes:
                error = self._distance(ticks, a, b)-target
                total += w*error*error*(1.5 if error > 0 else 1.)
            return total
        return min(range(1, 15), key=loss)


class BrakeHistory:
    """Measure W starts and releases without trusting a single late pose.

    The effective stopping distance includes the delay before braking.
    A release followed quickly by another W must never teach a long coast.
    """
    def __init__(self):
        self.travel_seconds = None
        self.rise = self.fall = None
        self.stops = deque(maxlen=3)
        self.restart()

    def restart(self):
        self.pressed = self.released = self.before = self.rest = None
        self.samples = []

    def launch(self, tick, before):
        self.restart()
        self.pressed, self.before = tick, before

    def release(self, tick, before):
        self.restart()
        self.released, self.before = tick, before
        self.fall = None

    def observe(self, obs, speed):
        if self.before is None or obs.tick <= self.before.tick:
            return
        tick = self.released if self.pressed is None else self.pressed
        if obs.tick <= tick:
            # A packet captured before W-up can still arrive during braking.
            self.before = obs
            return
        elapsed = obs.tick-tick
        if self.samples and elapsed <= self.samples[-1][0]:
            return
        if elapsed > 60:  # No reliable stop after 1.2 s. Abandon this fit.
            self.restart()
            return
        self.samples.append((elapsed, obs.xyz))
        if self.pressed is not None:
            if elapsed >= 24:
                # Follow the observed path through an early turn. The
                # displacement chord would misread curvature as a slow start.
                self.rise = []
                last, length = self.before.xyz, 0.
                for t, p in self.samples:
                    distance = _xz_distance(last, p)
                    if distance > QUIET_RADIUS:
                        length += distance
                        last = p
                    self.rise.append((t, length))
                self.restart()
            return
        if self.rest is None or _xz_distance(self.rest.xyz, obs.xyz) > QUIET_RADIUS:
            self.rest = obs
        if elapsed < 20 or obs.tick-self.rest.tick < 8:
            return
        age = self.released-self.before.tick
        travel = _xz_distance(self.before.xyz, obs.xyz)/speed - age*DT
        if 0 <= travel <= .40:
            self.travel_seconds = travel
            self.fall = [(t, _xz_distance(p, obs.xyz))
                         for t, p in [(-age, self.before.xyz), *self.samples]]
            self.stops.append(self.fall)
        self.restart()

    def response(self, speed, lag):
        if not self.rise or not self.fall:
            return None
        step = speed*DT
        accel = _weights([self.rise], step, lag, False)
        brake = _weights(self.stops, step, lag, True)
        # A pair below 1/500 of the strongest fit adds little signal.
        shapes = [(x*y, a, b) for a, x in accel for b, y in brake if x*y > .002]
        shapes.sort(key=lambda s: -s[0])
        return PulseResponse(step, tuple(shapes))

    def adjustment(self, forecast, lead):
        """Blend the previous stop with the nominal model, limiting the change."""
        if self.travel_seconds is None:
            return 0.
        speed = forecast.speed
        step = DT*speed
        # A sampled threshold is crossed about half a tick after reaching
        # it. Remove that quantization and the existing lead before blending.
        prior = speed*(forecast.lag*DT + forecast.nominal.brake_ms/2000) + lead - .5*step
        difference = self.travel_seconds*speed - prior
        return max(-min(lead, step), min(2*step, .5*difference))
