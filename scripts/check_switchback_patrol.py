"""Create and verify a private switchback fixture on the local Watch map.

Run python -B -m scripts.check_switchback_patrol. Waypoints sample the source
terrain. Disk obstacles, attackers and emergency protection are synthetic.
"""

from itertools import pairwise
import json
import math
from pathlib import Path

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface
from scripts.check_patrol_reinforcements import _margin
from scripts.check_patrol_waves import _negative, _safe, require


FOLDER = Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"
NAME = "Switchback patrol"
ROAD = ((7208, 3040), (7178, 3040), (7178, 3048), (7194, 3048),
        (7206, 3048), (7204, 3056), (7168, 3056))
HAIRPIN = (tuple((7178+i, z, .6) for z in (3040, 3048) for i in range(7))
           + tuple((7178, z, .6) for z in range(3041, 3048)))
CORNER = (tuple((7206-i, 3048, .6) for i in range(6))
          + tuple((7206-i/math.sqrt(17), 3048+4*i/math.sqrt(17), .6) for i in range(1, 6)))


def plan(data, surface):
    names = ("Watch lane", "West turn", "Return lane", "Guard post", "East turn",
             "South turn", "Trail approach")
    points = []
    for i, (name, (x, z)) in enumerate(zip(names, ROAD)):
        kind = "hard_stop" if i == 3 else "destination" if i == len(ROAD)-1 else "guide"
        points.append(dict(name=name, xyz=[x, surface.height_at(x, z), z], kind=kind,
                           action="fight" if i == 3 else "travel", radius=4 if i == 3 else None))
    return route_plan.validate_plan(dict(schema="taxi.route-plan/1", name=NAME, zone="Silverwood",
        mapId=data["mapId"], mapSha256=data["mapSha256"], intent="travel_and_defend",
        axisOrder=["x", "y", "z"], upAxis="y", points=points, requiresFreshQualification=True,
        executionEligible=False))


def _case(expired):
    starts = (6., 41.05 if expired else 37.05)
    delays = (.5, 2., 4.) if expired else (.5, 2.)
    return dict(hostiles=4, waves_per_fight=4 if expired else 3, prolonged=True,
                damage_per_second=7, emergency=True, last_stand=True,
                heal_response=False, emergency_response=expired, attack_at=starts,
                wave_at=tuple(t+d for t in starts for d in delays), blockers=HAIRPIN+CORNER)


FAILED = _case(False)
EXPIRED = _case(True)


def _verify(report, case):
    _safe(report)
    rows = {r["time"]: r for r in report["samples"]}
    holds = report["holds"]
    casts = report["simulatedActions"]
    require(report["status"] == "arrived" and report["settledStops"] == [3, 6]
            and report["resumes"] == report["recoveries"] == len(holds) == 3
            and not report["unusedAttacks"] and not report["unusedWaves"]
            and len(report["lastStands"]) == len(report["defenses"]) == len(report["emergencies"]) == 3,
            "incomplete switchback")
    expired = case["emergency_response"]
    reason = "emergency-expired" if expired else "emergency-health-loss"
    for h, heal, shield, stand in zip(holds, report["defenses"], report["emergencies"], report["lastStands"]):
        t, clear = stand["time"], stand["clearedAt"]
        require("confirmedAt" not in heal and shield["reason"] == "recovery-unconfirmed"
                and shield["time"] == heal["time"]+1 and stand["reason"] == reason
                and (t == shield["deadline"] if expired else t < shield["deadline"]),
                "unexpected primary or emergency outcome")
        require(stand["remaining"] == 2 and rows[t]["lastStand"] and rows[t]["released"]
                and rows[t]["health"] == stand["health"] and t < clear <= stand["deadline"]
                and not rows[clear]["combat"] and rows[clear]["health"] == stand["healthAtClear"]
                and stand["healthAtClear"] < stand["health"]
                and all(s["xyz"] == stand["xyz"] and not s["movement"] for tick, s in rows.items()
                        if t <= tick <= clear), "invalid last stand")
        actions = [a for a in casts if h["start"] <= a["time"] < h["end"]]
        require(len(actions) == 2*case["waves_per_fight"] and actions[-1]["remaining"] == 0
                and actions[-2]["time"] < t < actions[-1]["time"] < clear
                and all(rows[a["time"]]["released"] for a in actions)
                and all(b["time"]-a["time"] >= .999999 for a, b in pairwise(actions)),
                "unverified final strike")
    joins = report["rejoins"]
    require([j["bends"] for j in joins] == [2, 1], "missed switchback")
    for j, t in zip(joins, case["attack_at"]):
        end = rows[j["settledAt"]]
        require(j["tight"] and j["reroute"] and j["time"] < t < j["settledAt"]
                and "W" in rows[round(t-.05, 2)]["movement"] and rows[t]["combat"]
                and end["released"] and not end["movement"] and end["pointIndex"] == j["pointIndex"]
                and math.dist(end["xyz"][::2], j["anchor"][::2]) <= .05, "incomplete tight turn")
    margin = math.inf
    for a, b in pairwise(report["samples"]):
        p, q = a["xyz"], b["xyz"]
        d = a["forwardSeconds"]*6
        angle = math.radians(a["yaw"]+a["turnDegrees"]/2)
        expected = p[0]-d*math.sin(angle), p[2]+d*math.cos(angle)
        require(math.dist(expected, q[::2]) < 1e-7 and bool(d) == ("W" in a["movement"]),
                "unexpected position change")
        if d:
            margin = min(margin, min(_margin(p, q, c) for c in case["blockers"]))
    require(margin > 0, "clipped a barrier")
    return dict(seconds=report["elapsedSeconds"], minHP=report["minimumHealth"],
                strikes=len(casts), lastStands=len(holds), minMarginXZ=round(margin, 5))


def check(folder):
    data = _map(folder)
    require(data["alternatingTriangles"], "verified terrain required")
    surface = RouteSurface(data)
    document = plan(data, surface)
    raw = route_plan.dumps_plan(document).encode()

    def run(options):
        return plan_rehearsal.rehearse_bytes(
            raw, scenario="recovered", surface_profile=surface.profile, height_at=surface.height_at,
            validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds, **options)

    require(run({})["status"] == "arrived", "plain route failed")
    results = dict(failed=_verify(run(FAILED), FAILED), expired=_verify(run(EXPIRED), EXPIRED))
    for label, change, reason in (
            ("disabled", dict(last_stand=False), "emergency-health-loss"),
            ("reinforced", dict(wave_at=(6.5, 8., 12.)), "last-stand-no-progress"),
            ("lowHP", dict(damage_per_second=12), "last-stand-health")):
        report = run(dict(FAILED, **change))
        _negative(report, "stopped", reason)
        require(not report["settledStops"] and "settledAt" not in report["rejoins"][0],
                "unexpected restart")
        results[label] = reason
    target = folder / (NAME + ".route.json")
    if target.exists():
        require(target.read_bytes() == raw, f"preserving existing edit at {target}")
    else:
        route_plan.save_plan(target, document)
    return dict(results, path=str(target), executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(check(FOLDER), indent=2))
