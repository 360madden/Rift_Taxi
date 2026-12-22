"""Integrated, strictly offline Watch driving experiment.

Inputs are a reviewed watch-course and a seeded synthetic environment.
No native readers/senders or live control gates are available in this loop.
Truth is used for scoring and collision only. The control channel sees
delayed captures and its own nominal model. Units are source XYZ and seconds.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, replace
import math

from .steering import _angle_delta, _project, _segments, _xz_distance
from .watch_driver import Driver, Policy, TUNED, bearing
from .watch_dynamics import (
    DT, IDLE, MAX_TICKS, MS, QUIET_TICKS, KeyChannel, Link, Motion, Response,
    Timing, TraceTiming, bounded, integrate,
)
from .watch_sim import COURSE_SHA, DECK, detour, guides, load_course
from .watch_surface import Blocked, Surface, HEIGHT, RADIUS, STEP
from .watch_traffic import SCENARIOS, encounters, smooth_static, visible


@dataclass(frozen=True, slots=True)
class Scenario:
    """All exogenous conditions. Policy search cannot modify these fields."""
    scene: str = "combined"
    seed: int = 1179
    response: Response = Response()
    timing: Timing = Timing()
    offset: float = 0.

    def __post_init__(self):
        if self.scene not in SCENARIOS:
            raise ValueError("unknown scenario")
        bounded(self.offset, "offset", -180, 180)
        bounded(self.seed, "seed", 0, 2**32-1, integer=True)
        if not isinstance(self.response, Response) or not isinstance(self.timing, Timing):
            raise ValueError("invalid scenario settings")

    def with_cadence(self, gaps):
        params = dict(asdict(self.timing), gaps_us=gaps)
        return replace(self, timing=TraceTiming(**params))

    @classmethod
    def from_dict(cls, row):
        timing = row["timing"]
        if "gaps_us" in timing:
            timing = TraceTiming(**dict(timing, gaps_us=tuple(timing["gaps_us"])))
        else:
            timing = Timing(**timing)
        return cls(**{**row, "response": Response(**row["response"]),
                      "timing": timing})


class Course:
    """Precompute immutable geometry for many independent repetitions."""
    def __init__(self, course, digest=None):
        self.data = course
        self.digest = digest
        self.surface = Surface(course)
        original = guides(course)
        self.points, self.detours = smooth_static(self.surface, *detour(self.surface, original))
        self.arc, self.total = _segments(self.points)
        start = self.points[0].xyz
        y, self.body = self.surface.stand(*start)
        self.start = (start[0], y, start[2])
        self.heading = bearing(start, original[1].xyz)

    @classmethod
    def open(cls, path):
        return cls(load_course(path), COURSE_SHA)


def step_world(surface, actors, tick, state, keys, response):
    """Integrate two half steps and test the real and injected geometry.

    Stops at the last supported point. A transient actor prevents penetration
    but does not inform the controller through any privileged channel.
    Zero translational velocity on contact models an inelastic obstruction.
    """
    least = math.inf
    for fraction in (.5, 1.):
        proposed = integrate(state, keys, response, DT/2)
        x, y, z = proposed.xyz
        h, body = surface.stand(x, y, z)
        xyz = (x, h, z)
        for actor in actors:
            box = actor.at(tick+fraction)
            if box:
                distance = box.clearance(xyz)
                least = min(least, distance)
                if distance <= 0:
                    # Advance to contact rather than bouncing a substep
                    # away on every tick of W into a wall. Resolve only the
                    # last partial interval, never step through the box.
                    lo, hi = 0., 1.
                    for _ in range(12):
                        fraction_hit = (lo+hi)*.5
                        query = tuple(a+fraction_hit*(b-a) for a, b in zip(state.xyz, xyz))
                        if box.clearance(query) <= 0:
                            hi = fraction_hit
                        else:
                            lo = fraction_hit
                    x, y, z = (a+lo*(b-a) for a, b in zip(state.xyz, xyz))
                    y, body = surface.stand(x, y, z)
                    return Motion((x, y, z), proposed.yaw, 0., 0., proposed.omega), body, box.name, 0.
        state = Motion(xyz, proposed.yaw, proposed.vx, proposed.vz, proposed.omega)
    return state, body, None, least


def percentile(values, fraction):
    return sorted(values)[max(0, math.ceil(len(values)*fraction)-1)] if values else None


def run(course, case=Scenario(), policy=TUNED, *, recovery=True, detail=True):
    """Deterministic simulation with independent truth and measured acceptance.

    Capture and decide at boundary t. Apply the ordered command for [t,t+1]
    and store its end pose at t+1. Tick zero is the initial state. Neither
    the motion queue nor the current pose crosses into Driver.step.
    """
    actors = encounters(course.points, case.scene, case.seed, case.response.speed)
    link = Link(case.timing, case.seed)
    channel = KeyChannel()
    driver = Driver(course.surface, course.points, policy, recovery)
    state = Motion(course.start, (course.heading+case.offset) % 360)
    body = course.body
    progress = peak = 0.
    frames, witnesses, contacts = [], [], []
    gates = (("ramp", 7230), ("crown", 7284), ("landing", 7340))
    support = Counter()
    previous = IDLE
    turn_last = ""
    forward = joint = quiet = turns = reversals = idle_breaks = waiting = 0
    heading_change = coast_distance = max_speed = 0.
    ages, residuals = [], []
    closest = math.inf
    contact = reason = None
    status = "blocked"
    request = keys = IDLE
    tick = 0

    def record(end, hit=None):
        if not detail:
            return
        obs = driver.latest
        frames.append(dict(tick=end, xyz=state.xyz, yaw=state.yaw, speed=state.speed,
                           omega=state.omega, velocity=(state.vx, state.vz),
                           estimatedLagMs=driver.forecast.lag*MS, estimatedSpeed=driver.forecast.speed,
                           request=request, keys=keys, body=body, progress=progress,
                           mode=driver.mode, hit=hit,
                           observedTick=obs.tick if obs else None,
                           observed=obs.xyz if obs else None, observedYaw=obs.yaw if obs else None,
                           seen=[box.name for box in obs.seen] if obs else [],
                           forecast=driver.estimate.xyz if driver.estimate else None,
                           traffic=[(b.name, b.lo, b.hi) for a in actors if (b := a.at(end))]))

    record(0)
    for tick in range(MAX_TICKS):
        # Late packets can still arrive during this fault. Their original
        # capture ticks must age normally, with no implicit rearm at recovery.
        blackout = case.scene == "blackout" and 400 <= tick < 460
        if tick == link.next_capture:
            link.capture(tick, state, visible(actors, tick, state.xyz), blackout)
        fresh = link.receive(tick)
        key_delay = link.delay()
        if not reason:
            request = driver.step(tick, fresh)
            if driver.latest is not None:
                ages.append(MS*(tick-driver.latest.tick))
                residuals.append(_xz_distance(state.xyz, driver.latest.xyz))
            if driver.reason:
                reason = driver.reason
            elif driver.done:
                # Truth cannot cause a success by itself. Reject even a
                # measured success if drift, latent input or wrong floor
                # would contradict the delivered evidence.
                if channel.queue or channel.applied != IDLE or quiet < QUIET_TICKS:
                    reason = "unsettled-truth"
                elif contacts:
                    reason = "arrival-with-contact"
                elif len(witnesses) != len(gates):
                    reason = "missing-deck-witness"
                elif (course.total-progress > .30
                      or _xz_distance(state.xyz, course.points[-1].xyz) > .30
                      or abs(state.xyz[1]-course.points[-1].xyz[1]) > .30):
                    reason = "arrival-truth-mismatch"
                else:
                    status = "model-arrived"
                    channel.stop()
                    break
        if reason:
            # Emergency STOP cancels future edges. Continue integrating any
            # residual inertia after release. A new packet cannot restart W.
            channel.stop()
            driver.mode = "stopped"
            request = IDLE
        keys = channel.step(tick, request, key_delay)
        before = state
        try:
            state, body, hit, clearance = step_world(course.surface, actors, tick, state,
                                                     keys, case.response)
        except Blocked as obstruction:
            # Static terrain cannot be crossed. Record a hard stop at the
            # last accepted pose, never teleport to the failed projection.
            reason = "surface:"+str(obstruction)
            driver.stop(tick, reason)
            channel.stop()
            state = Motion(before.xyz, before.yaw)
            hit, clearance = "static", 0.
        if hit and hit != contact:
            contacts.append(dict(tick=tick+1, name=hit))
        contact = hit
        closest = min(closest, clearance)
        progress, error = _project(course.points, course.arc, state.xyz, progress,
                                   min(course.total, progress+.40))
        peak = max(peak, error)
        outside = error > 4 and not reason
        if outside:
            reason = "outside-corridor"
        if body == DECK and len(witnesses) < len(gates):
            name, anchor = gates[len(witnesses)]
            if abs(state.xyz[0]-anchor) <= .25:
                witnesses.append(dict(section=name, tick=tick+1, xyz=state.xyz))
        support[body] += 1
        max_speed = max(max_speed, state.speed)
        if "W" in keys:
            forward += 1
            if keys != "W" and abs(_angle_delta(state.yaw, before.yaw)) > 1e-8:
                joint += 1
        else:
            coast_distance += _xz_distance(before.xyz, state.xyz)
            if "W" in previous and driver.mode in ("bypass", "driving"):
                idle_breaks += 1
        waiting += int(driver.mode == "yielding")
        angle = _angle_delta(state.yaw, before.yaw)
        heading_change += abs(angle)
        turn = keys[-1] if keys[-1] in "AD" else ""
        if turn and turn not in previous:
            turns += 1
            reversals += int(bool(turn_last and turn != turn_last))
            turn_last = turn
        quiet = quiet+1 if state.still and keys == IDLE and not channel.queue else 0
        previous = keys
        record(tick+1, hit)
        if outside:
            # This violation was discovered at the END of the interval.
            # Preserve the actual keys in it, then latch from the boundary.
            driver.stop(tick+1, reason)
            channel.stop()
        if reason and quiet >= QUIET_TICKS:
            tick += 1
            break
    else:
        tick = MAX_TICKS
        reason = reason or "time-limit"
        driver.stop(tick, reason)
        channel.stop()

    # This final event is zero-duration. Keep even a time-limit failure
    # auditable, including any nonzero velocity at the simulation cutoff.
    request = keys = IDLE
    record(tick)
    goal = course.points[-1].xyz
    delivered = len(channel.edges)-channel.cancelled
    delays = [(e["due"]-e["requested"])*MS for e in channel.edges[:delivered]]
    gaps = [(b[0]-a[0])*MS for a, b in zip(link.packets, link.packets[1:])]
    metrics = dict(seconds=tick*DT, forwardDuty=forward/max(1, tick),
                   runningTurnSeconds=joint*DT, turnPresses=turns,
                   reversals=reversals, turnDegrees=heading_change,
                   forwardBreaks=idle_breaks, coastDistance=coast_distance, maxSpeed=max_speed,
                   waitSeconds=waiting*DT, bypasses=len(driver.alternates),
                   estimatedLagMs=driver.forecast.lag*MS, estimatedSpeed=driver.forecast.speed,
                   corrections=driver.corrections, contactEpisodes=len(contacts),
                   minTrafficClearance=None if math.isinf(closest) else closest,
                   progressXZ=progress, routeXZ=course.total, maxTrackError=peak,
                   finalXZ=_xz_distance(state.xyz, goal), finalY=abs(state.xyz[1]-goal[1]),
                   quietSeconds=quiet*DT, maxAgeMs=max(ages, default=None),
                   ageP95Ms=percentile(ages, .95), keyP95Ms=percentile(delays, .95),
                   maxCaptureGapMs=max(gaps, default=None),
                   maxReadDifference=max(residuals, default=None))
    report = dict(schema="taxi.watch-dynamics/1", classification="OFFLINE_SIMULATION_ONLY",
                  gameInputSent=False, physicalQualification=False, productionInputAuthorized=False,
                  corridorClearanceVerified=False, courseSHA256=course.digest,
                  sourceBuild=course.data["sourceBuild"], scenario=asdict(case),
                  policy=policy.parameters(), recovery=recovery, status=status, reason=reason,
                  metrics=metrics, contacts=contacts, witnesses=witnesses,
                  events=driver.events, supportTicks=dict(support),
                  stopped=channel.latched and channel.applied == IDLE and not channel.queue,
                  cancelled=channel.cancelled, settled=state.still,
                  telemetry=dict(captures=link.captured, dropped=link.dropped,
                                 admitted=link.delivered, discarded=link.discarded,
                                 pending=len(link.pending)))
    if detail:
        report.update(samples=frames, packets=link.packets, edges=channel.edges,
                      route=[dict(name=p.name, xyz=p.xyz) for p in course.points],
                      detours=course.detours, model=dict(dt=DT, radius=RADIUS,
                                                        height=HEIGHT, step=STEP))
    return report
