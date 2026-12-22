"""Rehearse an exported Taxi plan offline with the existing corridor model.

Run python -m rift_taxi.plan_rehearsal PLAN.json --out TRACE.json.
Only the plan file is read. Heights between points are interpolated, never
surveyed. An explicit encounter scenario supplies synthetic health, without
issuing commands or claiming combat success. No physical controls are used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .contracts import TraceError, _read_bounded
from .corridor_follow import Corridor
from .journey_safety import TravelSafety
from .route_plan import MAX_BYTES, loads_plan
from .simulation import _bounded_number
from .watch_journey import ACTOR, OUTCOMES, _health, rehearse


SCENARIOS = ("pause", *OUTCOMES)
MAX_SAMPLES = 8000
MAX_RESULT_BYTES = 4 << 20


def rehearse_plan(path: str | Path, *, scenario="pause", half_width=1.0) -> dict:
    """Read one bounded snapshot for both the rehearsal and the plan digest."""
    raw = _read_bounded(Path(path), MAX_BYTES, "route plan")
    return rehearse_bytes(raw, scenario=scenario, half_width=half_width)


def rehearse_bytes(raw: bytes, *, scenario="pause", half_width=1.0) -> dict:
    """Return a bounded model trace with seconds and zero-based target point indices."""
    if type(raw) is not bytes:
        raise TraceError("expected the original route plan bytes")
    if scenario not in SCENARIOS:
        raise TraceError("unknown encounter scenario")
    width = _bounded_number(half_width, "half width", .25, 4.)
    plan = loads_plan(raw)  # Hash and parse the same byte snapshot.
    points = plan["points"]
    targets = [i for i, p in enumerate(points) if p["kind"] in ("hard_stop", "destination")]
    missing = [i for i, p in enumerate(points) if p["xyz"][1] is None]
    samples, events, settled = [], [], []
    xyz, yaw = points[0]["xyz"], None

    def record(time, state, reason, released):
        row = dict(time=round(time, 6), pointIndex=target, xyz=list(xyz), state=state)
        samples.append(dict(row, yaw=yaw, released=released))
        if not events or (events[-1]["state"], events[-1]["pointIndex"]) != (state, target):
            events.append(dict(row, reason=reason))

    def finish(status, reason):
        elapsed = samples[-1]["time"] if samples else 0.
        if not events or events[-1]["state"] != status:
            events.append(dict(time=elapsed, pointIndex=target, xyz=list(xyz), state=status, reason=reason))
        return dict(schema="taxi.plan-rehearsal/1", classification="OFFLINE_MODEL_ONLY",
                    planSha256=hashlib.sha256(raw).hexdigest(), scenario=scenario, halfWidth=width,
                    status=status, reason=reason, elapsedSeconds=elapsed, requiredStops=targets,
                    settledStops=settled, missingHeightIndices=missing, samples=samples, events=events,
                    gameInputSent=False, physicalQualification=False, worldCollisionVerified=False,
                    combatOutcomeVerified=False, requiresFreshQualification=True, executionEligible=False)

    previous, offset = 0, 0.
    for target in targets:
        # End a corridor only at an obligation. Its successor starts at the
        # measured model pose, including residual position error and heading.
        guides = [xyz, *(p["xyz"] for p in points[previous + 1:target + 1])]
        if any(p[1] is None for p in guides):
            return finish("blocked", "unknown-height")
        try:
            corridor = Corridor(guides, width)
        except TraceError as exc:
            return finish("blocked", str(exc))
        walk = rehearse(corridor, initial_yaw=yaw, trace=True)
        reasons = {event["time"]: event["reason"] for event in walk["events"]}
        dt = walk["stepSeconds"]
        for row in walk["samples"]:
            if len(samples) >= MAX_SAMPLES:
                return finish("blocked", "sample-budget")
            xyz, yaw = row["xyz"], row["yaw"]
            state = "settled" if row["state"] == "arrived" else row["state"]
            reason = "settled-stop" if state == "settled" else reasons.get(row["time"])
            record(offset + row["time"], state, reason, row["released"])
        if walk["status"] != "arrived":
            return finish(walk["status"], walk["reason"])
        if not samples[-1]["released"] or samples[-1]["state"] != "settled":
            return finish("blocked", "unverified-stop")
        settled.append(target)
        previous = target
        offset = samples[-1]["time"] + dt

        if points[target]["action"] == "fight":
            if scenario == "pause":
                return finish("paused", "fight-not-modeled")
            # Test a separate stationary encounter after verified release.
            # The scenario controls observations. Only the safety policy can
            # clear a hold. A terminal fault ends the entire rehearsal.
            safety = TravelSafety(ACTOR, max_gap_seconds=2 * dt)
            for i in range(MAX_SAMPLES - len(samples)):
                health = _health(offset + i * dt, i * dt, scenario, released=True)
                decision = safety.update(health)
                state = {"hold": "holding", "move": "quiet", "stop": "stopped"}[decision]
                record(health.tick, state, safety.reason, health.released)
                if decision == "stop":
                    return finish("stopped", safety.reason)
                if decision == "move":
                    offset = samples[-1]["time"] + dt
                    break
            else:
                return finish("blocked", "sample-budget")
    return finish("arrived", "settled-destination")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rehearse a saved Taxi route offline.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS, default="pause")
    parser.add_argument("--half-width", type=float, default=1., help="assumed corridor half width in source units")
    parser.add_argument("--out", type=Path, help="new JSON trace file, otherwise print the trace")
    args = parser.parse_args(argv)
    try:
        report = rehearse_plan(args.plan, scenario=args.scenario, half_width=args.half_width)
        text = json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n"
        if len(text) > MAX_RESULT_BYTES:  # ASCII JSON, including the final newline
            raise TraceError("rehearsal exceeds 4 MiB")
        if args.out:
            with args.out.open("xb") as stream:
                stream.write(text.encode("ascii"))
            print(json.dumps({k: v for k, v in report.items() if k not in ("samples", "events")}))
        else:
            print(text, end="")
        return 0 if report["status"] == "arrived" else 1
    except (OSError, TraceError) as exc:
        parser.exit(2, f"Cannot rehearse the plan. {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
