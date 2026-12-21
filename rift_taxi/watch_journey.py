"""Offline, single-command West–Watch rehearsal with interruptions.

Run `python -m rift_taxi.watch_journey GUIDE --attack-at 7 --attack-at 38`.
The only external resource is the caller's checked local guide. The driver
models simultaneous steering and walking, not keyboard input. It simulates
health over time to exercise Taxi's response to combat. It does not run a
combat routine, claim a kill or start a client. --out writes a new JSON trace.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from .contracts import TraceError
from .corridor_follow import Corridor, CorridorFollower, bearing
from .journey_safety import HealthSample
from .journey_entry import entry_station
from .simulation import _bounded_number
from .steering import _angle_delta, _xz_distance
from .watch_guide import load_watch_guide, verify_coverage


GUIDE_SHA256 = "8cb0d7df4c657a3684eac52fda35cde74dd1ba159b79d5d387ee8bfe87859190"
OUTCOMES = ("recovered", "persistent", "death", "stop", "stale", "release-failed")
ACTOR = "offline-watch"


def _health(tick, attack_age, outcome, released):
    """An independent scenario clock, never a resume signal to the controller.

    In the recovery scenario combat ends after 0.8 seconds, and health
    recovers separately after 1.2 seconds. Taxi decides how long to wait.
    Other scenarios withhold that recovery or inject a terminal fault.
    """
    active = attack_age is not None
    late = active and attack_age > 0
    fighting = active and (outcome == "persistent" or attack_age < .8)
    dead = late and outcome == "death"
    hurt = active and (fighting or attack_age < 1.2)
    return HealthSample(tick, ACTOR, 0 if dead else 88 if hurt else 100, 100,
                        fighting, dead, fighting, released and not (late and outcome == "release-failed"),
                        active and attack_age == 0, late and outcome == "stop",
                        not (late and outcome == "stale"))


def rehearse(path: Corridor, *, attack_at=(), outcome="recovered", speed=6., yaw_rate=172.,
             initial_yaw=None, start_xyz=None, trace=False):
    """Drive the local policy from a midpoint plant, never advancing by guide index.

    `attack_at` is an ordered sequence of along-route XZ distances. An
    interruption freezes the physical model at its measured position. The
    driver does not rewind, put the actor on the line, or skip the next bend.
    Model Y follows the approved guide's elevation profile at the nearest
    local station. This is an assumption, not a terrain or deck collision test.
    """
    if outcome not in OUTCOMES or len(attack_at) > 32:
        raise TraceError("invalid encounter schedule")
    attacks = [_bounded_number(a, "attack station", 0., path.length) for a in attack_at]
    if any(b <= a for a, b in zip(attacks, attacks[1:])):
        raise TraceError("attack stations must increase")
    follower = CorridorFollower(path, ACTOR, speed=speed, yaw_rate=yaw_rate)
    dt, xyz = follower.dt, path.guides[0]
    yaw = (bearing(xyz, path.guides[1]) if initial_yaw is None else
           _bounded_number(initial_yaw, "initial yaw", -180., 180.))
    if start_xyz is not None:
        if initial_yaw is None:
            raise TraceError("a mid-route start requires its measured Taxi heading")
        station = entry_station(path, start_xyz, yaw, max_lateral=min(path.width, .30), max_elevation=.10)
        if attacks and attacks[0] < station:
            raise TraceError("attack station precedes the selected start")
        follower.progress = station
        xyz = tuple(start_xyz)
    projected = start_station = follower.progress
    distance = 0.
    samples, events = [], []
    attack_tick = None
    injected = resumes = eligible = held = turn_changes = 0
    forward = overlap = 0.
    last_turn = 0
    previous = follower.intent
    status, reason = "blocked", "journey-budget"
    # Enough for the bounded course at minimum speed and several combats.
    # Exhaustion terminates, never retries or creates a new journey.
    for i in range(3600):
        tick = i*dt
        if attack_tick is None and injected < len(attacks) and projected >= attacks[injected]:
            attack_tick = i
            injected += 1
        age = (i-attack_tick)*dt if attack_tick is not None else None
        health = _health(tick, age, outcome, not (previous.forward or previous.turn_degrees))
        intent = follower.update(xyz, yaw, health)
        if intent.state != previous.state:
            events.append(dict(time=tick, station=projected, state=intent.state, reason=intent.reason,
                               xyz=xyz, health=health.current))
        if trace:
            samples.append(dict(time=tick, xyz=xyz, yaw=yaw, station=projected,
                                crossTrack=follower.error, forward=intent.forward, turn=intent.turn_degrees,
                                forwardSeconds=intent.forward_seconds,
                                state=intent.state, health=health.current, combat=health.combat,
                                released=health.released, fresh=health.fresh, attacked=health.attacked))
        if intent.state in ("arrived", "stopped", "blocked"):
            status, reason = intent.state, intent.reason
            break
        if previous.state == "holding" and intent.state != "holding":
            resumes += int(intent.forward or intent.turn_degrees != 0)
            attack_tick = None
        previous = intent
        held += int(intent.state == "holding")
        eligible += int(intent.state in ("moving", "aligning"))
        if intent.turn_degrees:
            overlap += intent.forward_seconds
            turn_changes += int(last_turn*intent.turn_degrees < 0.)
            last_turn = intent.turn_degrees

        # Advance only from the control decision. Steering changes heading
        # even in an initial alignment. The model convention is atan2(-X,Z).
        if intent.forward:
            forward += intent.forward_seconds
            travel = follower.speed*intent.forward_seconds
            mid = math.radians(yaw+intent.turn_degrees/2)
            nxt = (xyz[0]-travel*math.sin(mid), xyz[1], xyz[2]+travel*math.cos(mid))
            projected, _ = path.project(nxt, projected, travel)
            xyz = (nxt[0], path.at(projected)[1], nxt[2])
            distance += travel
        yaw = _angle_delta(yaw+intent.turn_degrees, 0.)

    # A scheduled event after arrival was not exercised. Never describe an
    # uneventful arrival as a successful recovery test.
    result = dict(schema="taxi.corridor-rehearsal/1", classification="OFFLINE_MODEL_ONLY",
                  status=status, reason=reason, routeXZ=path.length, startStationXZ=start_station, traveledXZ=distance,
                  progressXZ=projected, actualEndXYZ=xyz, destinationXYZ=path.guides[-1],
                  finalErrorXZ=_xz_distance(xyz, path.guides[-1]),
                  finalErrorY=abs(xyz[1]-path.guides[-1][1]), maxCrossTrack=follower.peak_error,
                  halfWidth=path.width, speed=follower.speed, yawRate=follower.rate, stepSeconds=dt,
                  elapsedSeconds=tick, forwardSeconds=round(forward, 9), eligibleSeconds=eligible*dt,
                  forwardDuty=round(forward/(eligible*dt), 9) if eligible else None,
                  runningTurnSeconds=round(overlap, 9), terminalRoomXZ=path.end_room(xyz),
                  steeringReversals=turn_changes, heldSeconds=held*dt, encounterOutcome=outcome,
                  encounters=injected, unexercisedAttacks=attacks[injected:], resumes=resumes,
                  events=events, gameInputSent=False, physicalQualification=False,
                  worldCollisionVerified=False, productionInputAuthorized=False)
    if trace:
        result["samples"] = samples
    return result


def main(argv=None):
    """Inspect a local Watch model. A blocked run or missed encounter exits 1."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("guide", type=Path)
    p.add_argument("--sha256", default=GUIDE_SHA256)
    p.add_argument("--attack-at", type=float, action="append", default=[], metavar="XZ")
    p.add_argument("--outcome", choices=OUTCOMES, default="recovered")
    p.add_argument("--speed", type=float, default=6.)
    p.add_argument("--yaw-rate", type=float, default=172.)
    p.add_argument("--initial-yaw", type=float)
    p.add_argument("--start-xyz", type=float, nargs=3, metavar=("X", "Y", "Z"))
    p.add_argument("--out", type=Path, help="new file for a detailed local replay")
    args = p.parse_args(argv)
    try:
        guide = load_watch_guide(args.guide, expected_sha256=args.sha256)
        path = Corridor(guide.points, guide.half_width-guide.radial, profile=guide.profile)
        result = rehearse(path, attack_at=args.attack_at, outcome=args.outcome, speed=args.speed,
                          yaw_rate=args.yaw_rate, initial_yaw=args.initial_yaw, start_xyz=args.start_xyz, trace=True)
        result["insideModeledStrips"] = verify_coverage(guide, (s["xyz"] for s in result["samples"]))
        if result["status"] == "arrived" and not result["insideModeledStrips"]:
            result.update(status="blocked", reason="outside-modeled-strips")
        result.update(guideSha256=guide.sha256, build=guide.build, zoneCandidate=guide.zone_candidate,
                      includesBridge=guide.includes_bridge, profileKnots=len(guide.profile))
        if args.out is not None:
            with args.out.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, allow_nan=False, separators=(",", ":"))
                stream.write("\n")
        print(json.dumps({k: v for k, v in result.items() if k not in ("samples", "events")},
                         indent=2, allow_nan=False))
        return 0 if result["status"] == "arrived" and not result["unexercisedAttacks"] else 1
    except (TraceError, OSError, ValueError, OverflowError) as exc:
        p.exit(2, f"Taxi refused the guide or scenario: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
