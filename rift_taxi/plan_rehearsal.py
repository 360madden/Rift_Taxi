"""Rehearse an exported Taxi plan offline with the existing corridor model.

Run python -m rift_taxi.plan_rehearsal PLAN.json --out TRACE.json.
The CLI interpolates authored heights. Python callers can supply an offline
surface model. An explicit encounter scenario supplies synthetic health, without
issuing commands or claiming combat success. No physical controls are used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from dataclasses import replace
from pathlib import Path

from .contracts import TraceError, _read_bounded
from .control import HeldInputController, LivePose, SessionBinding
from .corridor_follow import bearing
from .saved_route import CombatFrame, SavedRoute
from .offline_wave import WaveRoute
from .steering import _angle_delta
from .route_plan import MAX_BYTES, loads_plan
from .simulation import _bounded_number
from .watch_journey import ACTOR, OUTCOMES, _health


SCENARIOS = ("pause", *OUTCOMES)
MAX_SAMPLES = 8000
MAX_RESULT_BYTES = 4 << 20


class _MemoryKeys:
    """Inert key state for deterministic movement and release assertions."""
    def __init__(self):
        self.keys, self.edges = set(), 0

    def write_key(self, key, is_down):
        (self.keys.add if is_down else self.keys.discard)(key)
        self.edges += 1
        return True


def rehearse_plan(path: str | Path, *, scenario="pause", half_width=1.0, attack_at=(),
                  hostiles=1, displacements=(),
                  surface_profile=None, height_at=None, validate_sweep=None) -> dict:
    """Read one bounded snapshot for both the rehearsal and the plan digest."""
    raw = _read_bounded(Path(path), MAX_BYTES, "route plan")
    return rehearse_bytes(raw, scenario=scenario, half_width=half_width, attack_at=attack_at,
                          hostiles=hostiles, displacements=displacements,
                          surface_profile=surface_profile, height_at=height_at, validate_sweep=validate_sweep)


def rehearse_bytes(raw: bytes, *, scenario="pause", half_width=1.0, attack_at=(),
                   hostiles=1, displacements=(),
                   surface_profile=None, height_at=None, validate_sweep=None) -> dict:
    """Return a bounded model trace with seconds and zero-based target point indices."""
    if type(raw) is not bytes:
        raise TraceError("expected the original route plan bytes")
    if scenario not in SCENARIOS:
        raise TraceError("unknown encounter scenario")
    width = _bounded_number(half_width, "half width", .25, 4.)
    plan = loads_plan(raw)
    if type(hostiles) is not int or not 1 <= hostiles <= 6:
        raise TraceError("expected 1 to 6 hostile actors")
    knocks = []
    for event in displacements:
        if type(event) not in (tuple,list) or len(event) != 3 or len(knocks) >= 32:
            raise TraceError("expected at most 32 displacement triples")
        when = _bounded_number(event[0], "displacement time", 0, 400)
        dx,dz = (_bounded_number(v, "displacement", -20, 20) for v in event[1:])
        if (knocks and when <= knocks[-1][0]) or not (dx or dz):
            raise TraceError("use increasing times and nonzero displacements")
        knocks.append((when,dx,dz))
    if knocks and None in (height_at, surface_profile, validate_sweep):
        raise TraceError("displacements require terrain and collision checks")
    policy = WaveRoute if hostiles > 1 else SavedRoute
    route = policy(plan, ACTOR, half_width=width, surface_profile=surface_profile,
                   height_at=height_at, validate_sweep=validate_sweep)
    applied, rejoins = [], []
    points = route.points
    missing = [i for i, p in enumerate(points) if p["xyz"][1] is None]
    samples, events, actions = [], [], []
    xyz = tuple(points[0]["xyz"])
    yaw = bearing(xyz, points[1]["xyz"])
    dt = .05
    attacks = [_bounded_number(a, "attack time", 0, 400) for a in attack_at]
    if len(attacks) > 32 or any(a >= b for a, b in zip(attacks, attacks[1:])):
        raise TraceError("use at most 32 increasing attack times")
    index = resumes = 0
    interrupted = clear_seen = False
    start = strike_tick = None
    status, reason = "blocked", "sample-budget"
    target = route.target
    backend = _MemoryKeys()
    session = SessionBinding("offline", 1, 1, "0"*64, 1, ACTOR, plan["mapId"])
    tick = 0.
    # Apply every movement decision through the same gate as a held-key
    # driver. The only backend here records transitions in local memory.
    with HeldInputController(session, backend, clock=lambda: tick) as controller:
        for i in range(MAX_SAMPLES):
            tick = round(i*dt, 6)
            if route.waiting and start is None:
                if scenario == "pause":
                    status, reason = "paused", "fight-not-modeled"
                    break
                start = i
            new_hit = False
            while index < len(attacks) and tick >= attacks[index]:
                # Repeated damage during a single battle does not create
                # another encounter or reset the fault schedule. A new
                # attacker after an observed clear can interrupt healing.
                new_hit = True
                if start is None or (strike_tick is not None and clear_seen):
                    start = i
                    strike_tick = None
                index += 1
            # Recovery in this scenario depends on the simulated strike.
            # A withheld or out-of-range action cannot silently win a fight.
            age = None if start is None else (i-start)*dt
            outcome = scenario
            if start is not None and scenario in ("recovered", "pause"):
                survivors = hostiles > 1 and getattr(route, "members", None)
                outcome = "persistent" if strike_tick is None or survivors else "recovered"
                if outcome == "recovered":
                    age = (i-strike_tick)*dt
            health = _health(tick, age, outcome, not backend.keys)
            if new_hit:
                health = replace(health, attacked=True)
            combat = (CombatFrame(xyz, True, True, encounter_id=str(start)) if health.combat
                      else CombatFrame(area_clear=not health.attacked))
            clear_seen = combat.area_clear
            if xyz[1] is None:
                status, reason = "blocked", "unknown-height"
                break
            if hostiles > 1 and health.combat:
                route.observe_wave(str(start), xyz, hostiles, scenario in ("recovered","pause"))
            knocked = None
            if knocks and tick >= knocks[0][0]:
                if not health.combat:
                    raise TraceError("displacement requires an active combat frame")
                _,dx,dz = knocks.pop(0)
                x,z = xyz[0]+dx,xyz[2]+dz
                height = height_at(x,z)
                # No ground at the measured XZ must block the route. Leave
                # the last Y unchanged for the rejected observation only.
                landed = (x,xyz[1] if height is None else height,z)
                knocked = dict(time=tick, fromXYZ=list(xyz), xyz=list(landed))
                applied.append(knocked)
                xyz = landed
                if hostiles > 1:
                    route.observe_wave(str(start), xyz, hostiles, scenario in ("recovered","pause"))
            d = route.update(xyz, yaw, health, combat)
            motion, target = d.motion, d.target
            state = motion.state
            keys = []
            if motion.forward:
                keys.append("W")
            if motion.turn_degrees:
                keys.append("D" if motion.turn_degrees > 0 else "A")
            if state in ("stopped", "blocked", "arrived"):
                controller.stop(motion.reason)
            else:
                pose = LivePose(session, i+1, tick, xyz, yaw, True, True, tick)
                controller.apply(keys, pose)
            if backend.keys != set(keys):
                raise TraceError("offline movement gate mismatch")
            if state == "holding":
                interrupted = True
            elif interrupted and keys:
                resumes += 1
                interrupted = False
            if d.ability:
                if backend.keys or not health.released:
                    raise TraceError("combat without confirmed movement release")
                strike_tick = i
                actions.append(dict(time=tick, pointIndex=target, ability=d.ability,
                                    binding="4", planned=route.waiting, xyz=list(xyz)))
                if hostiles > 1:
                    actions[-1].update(route.hit)
            row = dict(time=tick, pointIndex=target, xyz=list(xyz), state=state)
            if hostiles > 1 and health.combat:
                row["hostilesLeft"] = len(route.members)
            if knocked:
                events.append(dict(row, state="displaced", reason="combat-displacement"))
            anchor = route.rejoin_anchor if state not in ("holding","blocked","stopped") else None
            # A second fight can pause the same correction. Count only a
            # measured arrival at the original anchor as a completed return.
            if anchor is not None and (not rejoins or "settledAt" in rejoins[-1]):
                rejoins.append(dict(time=tick, xyz=list(xyz), anchor=list(anchor), pointIndex=target))
                events.append(dict(row, state="rejoining", reason="return-to-interruption"))
            if anchor is not None:
                row["returnTo"] = list(anchor)
            if motion.reason in ("rejoined","station-rejoined"):
                goal = rejoins[-1]["anchor"]
                rejoins[-1].update(settledAt=tick, missXZ=math.dist(xyz[::2],goal[::2]))
                events.append(dict(row, state="rejoined", reason=motion.reason))
            turn_seconds = abs(motion.turn_degrees)/route.follower.rate if motion.turn_degrees else 0.
            samples.append(dict(row, yaw=yaw, released=health.released,
                                forwardSeconds=motion.forward_seconds, turnDegrees=motion.turn_degrees,
                                turnSeconds=turn_seconds,
                                movement=keys, ability=d.ability, health=health.current,
                                combat=health.combat))
            if not events or (events[-1]["state"], events[-1]["pointIndex"]) != (state, target):
                events.append(dict(row, reason=motion.reason))
            if d.ability:
                events.append(dict(row, state="sweeping-strike", reason="simulated-4"))
            if state in ("stopped", "blocked", "arrived"):
                status, reason = state, motion.reason
                break
            if start is not None and state != "holding":
                start = strike_tick = None
            # Integrate only admitted motion, using the same XYZ prediction
            # checked by the corridor and any optional ground/sweep callbacks.
            # Release each partial command at its own deadline. Otherwise
            # W would outlive the modeled braking step or a small final turn
            # would be applied for an entire observation interval.
            deadlines = {key: motion.forward_seconds if key == "W" else turn_seconds for key in keys}
            for duration in sorted(set(deadlines.values())):
                if duration < dt-1e-10:
                    tick = row["time"]+duration
                    controller.apply([k for k in keys if deadlines[k] > duration], pose)
            if "W" in keys:
                xyz = d.next_xyz
            yaw = _angle_delta(yaw+motion.turn_degrees, 0.)

    elapsed = samples[-1]["time"] if samples else 0.
    if not events or events[-1]["state"] != status:
        events.append(dict(time=elapsed, pointIndex=target, xyz=list(xyz), state=status, reason=reason))
    return dict(schema="taxi.plan-rehearsal/1", classification="OFFLINE_MODEL_ONLY",
                planSha256=hashlib.sha256(raw).hexdigest(), scenario=scenario, halfWidth=width,
                status=status, reason=reason, elapsedSeconds=elapsed, requiredStops=route.targets,
                settledStops=route.settled, missingHeightIndices=missing, samples=samples, events=events,
                simulatedActions=actions, resumes=resumes, recoveries=route.guard.resumes,
                hostiles=hostiles, displacements=applied, unusedDisplacements=knocks, rejoins=rejoins,
                unusedAttacks=attacks[index:], lastObservedRelease=samples[-1]["released"] if samples else None,
                movementEdges=backend.edges, releasedAtEnd=not backend.keys,
                gameInputSent=False, physicalQualification=False, worldCollisionVerified=False,
                combatOutcomeVerified=False, requiresFreshQualification=True, executionEligible=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rehearse a saved Taxi route offline.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS, default="pause")
    parser.add_argument("--hostiles", type=int, default=1, help="synthetic group size, 1 to 6")
    parser.add_argument("--attack-at", type=float, action="append", default=[],
                        help="inject an ambush at this elapsed second, repeatable")
    parser.add_argument("--half-width", type=float, default=1., help="assumed corridor half width in source units")
    parser.add_argument("--out", type=Path, help="new JSON trace file, otherwise print the trace")
    args = parser.parse_args(argv)
    try:
        report = rehearse_plan(args.plan, scenario=args.scenario, half_width=args.half_width,
                               attack_at=args.attack_at, hostiles=args.hostiles)
        text = json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n"
        if len(text) > MAX_RESULT_BYTES:  # ASCII JSON, including the final newline
            raise TraceError("rehearsal exceeds 4 MiB")
        if args.out:
            with args.out.open("xb") as stream:
                stream.write(text.encode("ascii"))
            print(json.dumps({k: v for k, v in report.items() if k not in ("samples", "events")}))
        else:
            print(text, end="")
        return 0 if report["status"] == "arrived" and not report["unusedAttacks"] else 1
    except (OSError, TraceError) as exc:
        parser.exit(2, f"Cannot rehearse the plan. {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
