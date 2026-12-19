"""Offline Watch temple to Tavril Plaza, using only a local Taxi course.

This is an independent continuous test course derived from staged historical
samples. Original stop labels remain in the source package. No game reader,
sender, live authorization or synthetic graph reclassification is involved.
"""
import argparse
from collections import Counter, deque
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path

from .contracts import Point
from .steering import _angle_delta, _lookahead_point, _project, _segments, _xz_distance
from .watch_surface import Blocked, Surface, RADIUS, STEP, HEIGHT

# Byte identity covers every imported vertex, the source chain, source
# convention, historical route, classification and STOP=true. A different
# export needs independent review before adding support.
COURSE_SHA = "3dbbe3334cc201afc625131d760b58759befac26643c8069cb41b1109ca06581"
DT = .02
IDLE = "-"
SETTLE = 15
DECK = "p0384-body02"


def load_course(path):
    with path.open("rb") as stream:
        raw = stream.read(4 * 1024**2)
    if hashlib.sha256(raw).hexdigest() != COURSE_SHA:
        raise ValueError("Unrecognized Watch course")
    return json.loads(raw)


def guides(course):
    """Author a new through-run. Never execute the historical stop itinerary."""
    route = course["route"]
    return tuple(Point(label, "destination" if i == len(route["heights"])-1 else "guide",
                       (x, h, z)) for i, ((label, x, z), h) in
                 enumerate(zip(route["waypoints"], route["heights"])))


def scan(surface, start, end, y):
    """Walk a candidate chord in <= 0.10 unit increments, carrying floor Y."""
    steps = max(1, math.ceil(_xz_distance(start, end)*10))
    for i in range(1, steps+1):
        t = i/steps
        x = start[0]+(end[0]-start[0])*t
        z = start[2]+(end[2]-start[2])*t
        y, _ = surface.stand(x, y, z)
    return y


def detour(surface, points):
    """Try both sides of an obstructing core box, keeping all original guides.

    This limited local planner leaves unknown obstructions for the runtime
    collision stop. Only an actually sampled, connected bypass is eligible.
    """
    y, _ = surface.stand(*points[0].xyz)
    result, changes = [points[0]], []
    for a, b in zip(points, points[1:]):
        try:
            y = scan(surface, a.xyz, b.xyz, y)
        except Blocked as reason:
            name = str(reason)
            if name not in surface.boxes:
                return points, []
            lo, hi = surface.boxes[name]
            # Offset along the chord normal beyond the projected box width.
            length = _xz_distance(a.xyz, b.xyz)
            nx, nz = (a.xyz[2]-b.xyz[2])/length, (b.xyz[0]-a.xyz[0])/length
            cx, cz = (hi[0]+lo[0])/2, (hi[2]+lo[2])/2
            width = (abs(nx)*(hi[0]-lo[0])+abs(nz)*(hi[2]-lo[2]))/2
            choices = []
            for sign in (-1, 1):
                offset = sign*(width+RADIUS+.65)
                via = (cx+nx*offset, y, cz+nz*offset)
                try:
                    mid = scan(surface, a.xyz, via, y)
                    end = scan(surface, via, b.xyz, mid)
                    cost = _xz_distance(a.xyz, via)+_xz_distance(via, b.xyz)
                    choices.append((cost, (via[0], mid, via[2]), end))
                except Blocked:
                    continue
            if not choices:
                return points, []
            _, via, y = min(choices)
            changes.append(dict(body=name, viaXYZ=via))
            result.append(Point("Bypass "+name, "guide", via))
        result.append(b)
    return tuple(result), changes


@dataclass(frozen=True)
class Model:
    """Constant held-key response. Rates are historical estimates in source units."""
    speed: float = 6.4
    turn: float = 180.
    delay_ms: int = 60
    heading_offset: float = 0.

    def __post_init__(self):
        if not (3 <= self.speed <= 9 and 90 <= self.turn <= 240 and
                type(self.delay_ms) is int and 0 <= self.delay_ms <= 400 and
                self.delay_ms % 20 == 0 and -180 <= self.heading_offset <= 180):
            raise ValueError("Use speed 3–9, turn 90–240, delay 0–400 in 20 ms steps, offset ±180")


def advance(pos, yaw, keys, model):
    """Integrate one zero-order hold exactly, with no analog key strengths.

    Internal yaw is atan2(Z,X), matching Taxi steering. Subtract 90 degrees
    for the recorded RIFT atan2(-X,Z) convention. A decreases yaw, D increases.
    """
    delta = model.turn*DT*(("D" in keys)-("A" in keys))
    half = math.radians(delta)/2
    distance = model.speed*DT if "W" in keys else 0.
    chord = distance*math.sin(half)/half if half else distance
    angle = math.radians(yaw)+half
    x, y, z = pos
    return (x+chord*math.cos(angle), y, z+chord*math.sin(angle)), (yaw+delta)%360


def command(pos, yaw, pending, model, points, arc, progress, previous):
    """Predict outstanding requests before aiming. Predictions cannot grant
    progress or arrival. The plant tests every actual displacement separately.
    """
    for keys in pending:
        pos, yaw = advance(pos, yaw, keys, model)
    along, _ = _project(points, arc, pos, progress, min(arc[-1], progress+5))
    if arc[-1]-along < 1 and _xz_distance(pos, points[-1].xyz) <= .18:
        return IDLE
    target = _lookahead_point(points, arc, along+2.35)
    desired = math.degrees(math.atan2(target[2]-pos[2], target[0]-pos[0]))
    delta = _angle_delta(desired, yaw)
    # Quantize to whole ticks. Keep running through ordinary bends and use
    # turn-only recovery for a severely misaligned initial heading.
    # Hysteresis prevents back-and-forth one-tick taps on near-straights.
    # Start a turn at three ticks of heading error, finish within half a
    # tick once committed. This models held keys, not a minimum OS pulse.
    threshold = .5 if previous in ("WA", "WD", "A", "D") else 3.
    turn = "" if abs(delta) <= threshold*model.turn*DT else ("D" if delta > 0 else "A")
    return ("W" if abs(delta) < 75 else "") + turn


def simulate(course, model=Model(), bypass=True):
    """Run at 50 Hz until stationary arrival, collision, deviation or timeout."""
    surface = Surface(course)
    points, changes = guides(course), []
    if bypass:
        points, changes = detour(surface, points)
    arc, total = _segments(points)
    start, goal = points[0].xyz, points[-1].xyz
    y, body = surface.stand(*start)
    pos = start[0], y, start[2]
    yaw = (math.degrees(math.atan2(points[1].xyz[2]-pos[2],
                                   points[1].xyz[0]-pos[0]))+model.heading_offset)%360
    queue = deque([IDLE]*(model.delay_ms//20))
    progress = peak = 0.
    quiet = 0
    status, reason = "blocked", "time-limit"
    samples, bodies = [], Counter()
    # Gate the crossing on actual deck support in three ordered sections.
    gates = (("ramp", 7230), ("crown", 7284), ("landing", 7340))
    witnessed = []

    def record(tick, requested, applied):
        samples.append(dict(tick=tick, xyz=pos, yaw=yaw, request=requested, keys=applied,
                            body=body, progress=progress))

    record(0, IDLE, IDLE)
    for tick in range(1, 4501):
        requested = command(pos, yaw, queue, model, points, arc, progress, samples[-1]["request"])
        queue.append(requested)
        keys = queue.popleft()
        candidate, heading = advance(pos, yaw, keys, model)
        try:
            # No teleporting between samples. Substep even the fastest W
            # setting to keep probes at most 0.09 source units apart.
            h = pos[1]
            for fraction in (.5, 1.):
                p, q = ((1-fraction)*pos[i]+fraction*candidate[i] for i in (0, 2))
                h, support = surface.stand(p, h, q)
        except Blocked as error:
            reason = str(error)
            record(tick, requested, keys)
            break
        pos, yaw, body = (candidate[0], h, candidate[2]), heading, support
        progress, error = _project(points, arc, pos, progress, min(total, progress+.40))
        peak = max(peak, error)
        bodies[body] += 1
        if body == DECK and len(witnessed) < len(gates):
            label, x = gates[len(witnessed)]
            if abs(pos[0]-x) < .25:
                witnessed.append(dict(section=label, tick=tick, xyz=pos))
        record(tick, requested, keys)
        if error > 2.:
            reason = "off-course"
            break
        quiet = quiet+1 if keys == IDLE and all(k == IDLE for k in queue) else 0
        if quiet >= SETTLE:
            if len(witnessed) != len(gates):
                reason = "missing-deck-witness"
            elif total-progress > .30 or _xz_distance(pos, goal) > .30 or abs(h-goal[1]) > .30:
                reason = "outside-arrival-tolerance"
            else:
                status, reason = "model-arrived", None
            break
    # Simulated STOP cancels all queued work immediately, including on faults.
    # The extra terminal event has zero duration and is excluded from duty.
    queue.clear()
    record(tick, IDLE, IDLE)
    active = samples[1:-1]
    forward = sum("W" in f["keys"] for f in active)
    simultaneous = sum(f["keys"] in ("WA", "WD") for f in active)
    presses = sum(k in b["keys"] and k not in a["keys"]
                  for a, b in zip(samples, active) for k in "AD")
    return dict(schema="taxi.watch-replay/1", classification="OFFLINE_SIMULATION_ONLY",
                gameInputSent=False, physicalQualification=False, productionInputAuthorized=False,
                corridorClearanceVerified=False, sourceBuild=course["sourceBuild"],
                model=dict(dt=DT, speed=model.speed, turn=model.turn, delayMs=model.delay_ms,
                           headingOffset=model.heading_offset, radius=RADIUS, height=HEIGHT, step=STEP),
                route=[dict(name=p.name, xyz=p.xyz) for p in points], detours=changes,
                witnesses=witnessed, supportTicks=dict(bodies), status=status, reason=reason,
                metrics=dict(seconds=tick*DT, forwardDuty=forward/tick, runningTurnSeconds=simultaneous*DT,
                             turnPresses=presses, progressXZ=progress, routeXZ=total, maxTrackError=peak,
                             finalXZ=_xz_distance(pos, goal), finalY=abs(pos[1]-goal[1]),
                             quietSeconds=quiet*DT), samples=samples)


def replay_html(course, run, direct):
    """Embed private static model evidence. No HTTP server or external assets."""
    data = dict(meshes=course["meshes"], boxes=course["boxes"], runs=[run, direct])
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("watch_replay.html").read_text(encoding="utf-8")
    return template.replace("__WATCH_DATA__", raw)


def sweep(course):
    """Development grid, not an independent holdout or a live calibration."""
    results = []
    for speed in (6.1, 6.4, 6.63):
        for turn in (165., 180., 195.):
            for delay in (0, 60, 200):
                for offset in (-30., 0., 30.):
                    run = simulate(course, Model(speed, turn, delay, offset))
                    results.append({k: run[k] for k in ("model", "status", "reason", "metrics")})
    return dict(classification="OFFLINE_SIMULATION_ONLY", courseSHA256=COURSE_SHA,
                arrived=sum(r["status"] == "model-arrived" for r in results), cases=results)


def rehearse(path, model, output):
    """Write a fresh run and its control. Never replace earlier evidence."""
    course = load_course(path)
    run = simulate(course, model)
    direct = simulate(course, model, bypass=False)
    output.mkdir(parents=True)
    for file, result in (("journey.json", run), ("original-line.json", direct)):
        result["courseSHA256"] = COURSE_SHA
        with (output / file).open("x", encoding="utf-8") as stream:
            json.dump(result, stream, allow_nan=False)
    with (output / "replay.html").open("x", encoding="utf-8") as stream:
        stream.write(replay_html(course, run, direct))
    return course, run, direct


def main(argv=None):
    """Rehearse one local package, retaining the original-line negative control."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("course", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="New private output directory")
    parser.add_argument("--speed", type=float, default=6.4)
    parser.add_argument("--turn", type=float, default=180.)
    parser.add_argument("--delay-ms", type=int, default=60)
    parser.add_argument("--heading-offset", type=float, default=0.)
    parser.add_argument("--sweep", action="store_true", help="Also run the fixed 81-case grid")
    args = parser.parse_args(argv)
    try:
        model = Model(args.speed, args.turn, args.delay_ms, args.heading_offset)
        course, run, direct = rehearse(args.course, model, args.out)
        print(json.dumps({k: v for k, v in run.items() if k not in ("samples", "route")}, indent=2))
        print("Original line:", direct["status"], direct["reason"])
        if args.sweep:
            grid = sweep(course)
            (args.out / "grid.json").write_text(json.dumps(grid, allow_nan=False), encoding="utf-8")
            print("Grid arrivals:", grid["arrived"], "/", len(grid["cases"]))
        return int(run["status"] != "model-arrived")
    except (Blocked, ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
