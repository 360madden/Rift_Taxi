"""Check the two saved private patrols from local bytes, without editing them.

Run python -B -m scripts.check_patrol_waves after scripts.plan_bridge_patrol.
Only the inert rehearsal supplies keys and attackers. Coordinates use XZ
for horizontal distance, source Y for height and seconds for modeled time.
"""

from itertools import groupby, pairwise
import json
import math
from pathlib import Path

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.contracts import TraceError, _read_bounded
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface


# Absolute simulation seconds, spaced for different numbers of cooldowns.
# The third Silver knock occurs at a planned stop. The final two bridge
# knocks follow the ridge tangent on outbound and returning crossings.
SILVER = dict(hostiles=6, attack_at=(4., 21.5, 51., 74., 100., 117., 139.),
              displacements=((4.25, 0, 2), (21.75, 1.4, 1.4), (38.75, 1.4, -1.4)))
BRIDGE = dict(hostiles=4, attack_at=(4., 20.5, 48., 70., 94., 110., 131., 181., 196.5, 215.5, 230.),
              displacements=((4.25, 0, 2), (20.75, 1.4, 1.4),
                             (181.25, -1.8, .024795792326684822),
                             (215.75, 1.8, -.024795792326684822)))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _waves(report, count, attacks, stops):
    """Check the roster and each released cast against the observation stream."""
    rows = {s["time"]: s for s in report["samples"]}
    actions = report["simulatedActions"]
    require([s["time"] for s in rows.values() if s["ability"]] == [a["time"] for a in actions],
            "action samples disagree")
    planned, surprises, seen = [], [], set()
    for token, sequence in groupby(actions, key=lambda a: a["encounter"]):
        group = list(sequence)
        first = group[0]
        require(token not in seen, "duplicate wave")
        seen.add(token)
        if first["planned"]:
            planned.append(first["pointIndex"])
        else:
            surprises.append(first["time"])
        roster = set()
        remaining, previous = count, -math.inf
        for a in group:
            t = a["time"]
            s = rows[t]
            require(a["pointIndex"] == s["pointIndex"] == first["pointIndex"]
                    and a["planned"] == first["planned"] and a["xyz"] == s["xyz"]
                    and a["binding"] == "4" and a["ability"] == s["ability"] == "sweeping-strike"
                    and t-previous >= 1-1e-8 and s["combat"] and s["released"]
                    and not s["movement"] and s["hostilesLeft"] == a["remaining"],
                    "invalid strike or cooldown")
            targets = set(a["targets"])
            require(a["attackers"] == remaining and len(targets) == len(a["targets"]) == min(remaining, 2)
                    and targets.isdisjoint(roster), "wave roster mismatch")
            roster.update(targets)
            remaining -= len(targets)
            require(a["remaining"] == remaining, "incorrect survivor count")
            previous = t
        require(remaining == 0, "unfinished wave")
    require(planned == stops and len(surprises) == len(attacks)
            and all(0 <= t-a <= .051 for a, t in zip(attacks, surprises)), "missed encounter")
    require(report["resumes"] == report["recoveries"] == len(seen), "missing recovery")
    return len(seen)


def _motion(report, surface, knocks):
    """Independently integrate commanded XZ and account for all position jumps."""
    samples = report["samples"]
    applied = report["displacements"]
    require(len(applied) == len(report["rejoins"]) == len(knocks), "missing displacement or rejoin")
    jumps = {d["time"]: d for d in applied}
    rows = {s["time"]: s for s in samples}
    errors = []
    for (t, dx, dz), d, rejoin in zip(knocks, applied, report["rejoins"]):
        x, _, z = d["fromXYZ"]
        require(t == d["time"] and math.dist((x+dx, z+dz), d["xyz"][::2]) < 1e-7
                and d["fromXYZ"] == rejoin["anchor"] and d["xyz"] == rejoin["xyz"]
                and t <= rejoin["time"], "incorrect displacement or anchor")
        begin = rows[rejoin["time"]]
        end = rows.get(rejoin.get("settledAt"))
        require(end and end["time"] > begin["time"] and begin["xyz"] == d["xyz"]
                and rows[t]["pointIndex"] == rejoin["pointIndex"] == end["pointIndex"]
                and begin["returnTo"] == rejoin["anchor"] and end["released"] and not end["movement"],
                "missing settled return")
        miss = math.dist(end["xyz"][::2], rejoin["anchor"][::2])
        require(miss <= .05 and abs(miss-rejoin["missXZ"]) < 1e-8,
                "never returned to the interruption")
        errors.append(miss)
    distance = grade = 0.
    for a, b in pairwise(samples):
        x, y, z = a["xyz"]
        level = surface.height_at(x, z)
        require(level is not None and abs(level-y) <= .001, "unsupported observation")
        if b["time"] in jumps:
            d = jumps[b["time"]]
            require(d["xyz"] == b["xyz"] and d["fromXYZ"] == a["xyz"]
                    and not a["movement"] and b["combat"] and b["released"], "unexplained knock")
            continue
        length = 6*a["forwardSeconds"]
        angle = math.radians(a["yaw"] + a["turnDegrees"]/2)
        expect = (x-length*math.sin(angle), z+length*math.cos(angle))
        require(math.dist(expect, b["xyz"][::2]) < 1e-7 and bool(length) == ("W" in a["movement"]),
                "uncommanded position change")
        if length:
            surface.validate_sweep(a["xyz"], b["xyz"])
            for p, q in pairwise(surface.profile([a["xyz"], b["xyz"]])):
                grade = max(grade, abs(p[1]-q[1])/math.dist(p[::2], q[::2]))
        distance += length
    x, y, z = samples[-1]["xyz"]
    level = surface.height_at(x, z)
    require(level is not None and abs(level-y) <= .001 and grade <= .50, "unsupported finish or grade")
    return dict(movementXZ=round(distance, 3), maxRejoinMissXZ=round(max(errors), 4),
                maxGrade=round(grade, 5))


def _safe(report):
    require(report["releasedAtEnd"] and report["requiresFreshQualification"]
            and not any(report[k] for k in ("gameInputSent", "physicalQualification",
                                            "executionEligible", "worldCollisionVerified",
                                            "combatOutcomeVerified")), "not an inert released trace")
    first_quiet = None
    danger = False
    for tick, s in enumerate(report["samples"]):
        require(s["time"] == tick/20, "missing observation")
        if s["combat"] or s["health"] != 100:
            danger, first_quiet = True, None
        elif danger and first_quiet is None:
            first_quiet = s["time"]
        if s["movement"] and danger:
            require(first_quiet is not None and s["time"] >= first_quiet+2, "unsafe movement resume")
            danger = False


def _success(report, plan, surface, count, attacks, knocks, deck=None):
    _safe(report)
    stops = [i for i, p in enumerate(plan["points"]) if p["kind"] != "guide"]
    require(report["status"] == "arrived" and not report["unusedAttacks"]
            and not report["unusedDisplacements"] and report["settledStops"] == stops,
            f"patrol incomplete ({report['reason']})")
    waves = _waves(report, count, attacks, stops[:-1])
    proof = _motion(report, surface, knocks)
    if deck:
        a, b = deck[0], deck[-1]
        slope = (b[2]-a[2])/(b[0]-a[0])
        offsets = [abs(z-a[2] - slope*(x-a[0])) for x, y, z in
                   (r["xyz"] for r in report["samples"]) if a[0] <= x <= b[0]]
        groups = {s["encounter"] for s in report["simulatedActions"]
                  if a[0] <= s["xyz"][0] <= b[0]}
        require(len(groups) == 4 and max(offsets) <= .12, "unexpected ridge crossing")
        proof.update(onDeck=len(groups), maxRidgeOffset=round(max(offsets), 5))
    return dict(seconds=report["elapsedSeconds"], hostilesPerWave=count, waves=waves,
                strikes=len(report["simulatedActions"]), rejoins=len(knocks), **proof)


def _negative(report, status, reason, resumes=0):
    _safe(report)
    require(report["status"] == status and report["reason"] == reason
            and report["resumes"] == resumes and not report["samples"][-1]["movement"]
            and report["lastObservedRelease"],
            f"expected {status} {reason}, got {report['status']} {report['reason']}")
    return reason


def check(folder):
    data = _map(folder)
    require(data["alternatingTriangles"] and data["deck"] and data["bridgeMesh"],
            "verified terrain, bridge mesh and deck required")
    surface = RouteSurface(data)

    def rehearse(raw, scenario="recovered", **options):
        return plan_rehearsal.rehearse_bytes(
            raw, scenario=scenario, surface_profile=surface.profile, height_at=surface.height_at,
            validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds, **options)

    def snapshot(name, case, deck=None):
        raw = _read_bounded(folder / (name + ".route.json"), route_plan.MAX_BYTES, name)
        plan = route_plan.loads_plan(raw)
        require(plan["mapId"] == data["mapId"] and plan["mapSha256"] == data["mapSha256"],
                "patrol does not match the local terrain")
        report = rehearse(raw, **case)
        return raw, _success(report, plan, surface, case["hostiles"], case["attack_at"],
                             case["displacements"], deck)

    silver, land = snapshot("Silver Landing patrol", SILVER)
    bridge, crossing = snapshot("Bridge patrol", BRIDGE, data["deck"]["center"])
    # Ambush a forward step on the correction itself. The arrival still
    # belongs to the original hold, even if the return is interrupted.
    again = dict(hostiles=6, attack_at=(4., 9.85), displacements=SILVER["displacements"][:1])
    interrupted = rehearse(silver, **again)
    require(len(interrupted["rejoins"]) == 1, "duplicated interrupted correction")
    anchor, = interrupted["rejoins"]
    before = next(s for s in interrupted["samples"] if s["time"] == 9.80)
    require(anchor["time"] < 9.85 < anchor["settledAt"] and "W" in before["movement"],
            "second wave missed the forward correction")
    returning = _success(interrupted, route_plan.loads_plan(silver), surface, 6,
                         again["attack_at"], again["displacements"])
    # A second displacement during that correction cannot reuse its proof.
    twice = rehearse(silver, **dict(again, displacements=(*again["displacements"], (10.05, 0, 1.4))))
    require(twice["elapsedSeconds"] == 10.05 and "settledAt" not in twice["rejoins"][0],
            "second knock completed a stale correction")
    rejected = [_negative(twice, "stopped", "pose-jump", 1)]
    # A missing hit confirmation cannot clear the roster or permit a repeat.
    persistent = rehearse(silver, "persistent", hostiles=6, attack_at=(4.,),
                          displacements=SILVER["displacements"][:1])
    require(len(persistent["simulatedActions"]) == 1
            and persistent["simulatedActions"][0]["remaining"] == 6, "unconfirmed repeat")
    rejected.append(_negative(persistent, "stopped", "recovery-timeout"))
    for raw, case, n, knock, reason, resumes in (
            (silver, SILVER, 1, (4.25, 0, 3.05), "rejoin-too-far", 0),
            (silver, SILVER, 2, (38.75, -1.4, 1.4), "past-stop-plane", 2),
            (bridge, BRIDGE, 8, (181.25, 0, .5), "missing-ground", 11)):
        earlier = tuple(k for k in case["displacements"] if k[0] < knock[0])
        report = rehearse(raw, hostiles=case["hostiles"], attack_at=case["attack_at"][:n],
                          displacements=(*earlier, knock))
        require(report["elapsedSeconds"] == knock[0] and len(report["rejoins"]) == len(earlier),
                "unsafe displacement was not blocked immediately")
        rejected.append(_negative(report, "blocked", reason, resumes))
    try:
        rehearse(silver, hostiles=6, displacements=((.25, 0., 2.),))
    except TraceError as exc:
        require("combat" in str(exc), "unexpected displacement rejection")
        rejected.append("outside-combat")
    else:
        raise ValueError("accepted a displacement outside combat")
    return dict(silver=land, bridge=crossing, interruptedReturn=returning,
                rejected=rejected, executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(check(Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"),
                     indent=2))
