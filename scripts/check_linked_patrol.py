"""Create and verify linked switchbacks on the local Watch map.

Run python -B -m scripts.check_linked_patrol. Waypoints sample the source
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
NAME = "Linked switchbacks"
ROAD = ((7208, 3038), (7180, 3038), (7180, 3045), (7196, 3045), (7196, 3052),
        (7168, 3052), (7140, 3052), (7140, 3045), (7156, 3045), (7156, 3038),
        (7132, 3038))


def _chain(points):
    """Lay overlapping disks at one-unit intervals on the designed road."""
    disks = []
    for (x, z), (u, v) in pairwise(points):
        n = round(math.hypot(u-x, v-z))
        disks.extend((x+i*(u-x)/n, z+i*(v-z)/n, .7) for i in range(n))
    return (*disks, (*points[-1], .7))


FIRST = _chain(((7186, 3038), *ROAD[1:5], (7190, 3052)))
WEST = _chain(((7146, 3052), *ROAD[6:8], (7144, 3045)))
EAST = _chain(((7152, 3045), *ROAD[8:10], (7150, 3038)))
SECOND = WEST + EAST
FULL = _chain(((7146, 3052), *ROAD[6:10], (7150, 3038)))


def plan(data, surface):
    points = []
    for i, (x, z) in enumerate(ROAD):
        name = {0: "Watch lane", 5: "Central post", 10: "Western end"}.get(i, f"Bend {i}")
        kind = "hard_stop" if i == 5 else "destination" if i == len(ROAD)-1 else "guide"
        points.append(dict(name=name, xyz=[x, surface.height_at(x, z), z], kind=kind,
                           action="fight" if i == 5 else "travel", radius=4 if i == 5 else None))
    return route_plan.validate_plan(dict(
        schema="taxi.route-plan/1", name=NAME, zone="Silverwood",
        mapId=data["mapId"], mapSha256=data["mapSha256"], intent="travel_and_defend",
        axisOrder=["x", "y", "z"], upAxis="y", points=points,
        requiresFreshQualification=True, executionEligible=False))


def _case(expired, *starts):
    delays = (.5, 2., 4.) if expired else (.5, 2.)
    return dict(hostiles=4, waves_per_fight=4 if expired else 3, prolonged=True,
                damage_per_second=7, heal_response=False, emergency=True, emergency_response=expired,
                last_stand=True, reinforce=True, late_hostiles=2, attack_at=starts,
                wave_at=tuple(t+d for t in starts for d in delays), blockers=FIRST+SECOND)


FAILED = _case(False, 6.05, 47.95, 68.4)
EXPIRED = _case(True, 6.05, 52.0, 74.45)
DOUBLE = dict(_case(True, 6.05, 52.), blockers=FIRST+FULL)


def _verify(report, case, turns):
    _safe(report)
    rows = {s["time"]: s for s in report["samples"]}
    holds = report["holds"]
    late = report["reinforcements"]
    count = len(case["attack_at"])+1
    require(report["status"] == "arrived" and report["settledStops"] == [5, 10]
            and report["resumes"] == report["recoveries"] == len(holds) == count
            and not report["unusedAttacks"] and not report["unusedWaves"]
            and len(report["lastStands"]) == len(report["emergencies"]) == len(late) == count,
            "incomplete patrol")
    reason = "emergency-expired" if case["emergency_response"] else "emergency-health-loss"
    for hold, stand, group in zip(holds, report["lastStands"], late):
        t, clear = group["time"], stand["clearedAt"]
        require(stand["reason"] == reason and abs(t-stand["time"]-.4) < 1e-8
                and stand["deadline"] == group["deadline"] and t < clear <= stand["deadline"]
                and 4*group["reserve"] > group["maximum"]
                and group["before"] == rows[t]["health"] > group["reserve"],
                "invalid reinforcement reserve or deadline")
        require(rows[t]["lastStand"] and rows[t]["released"] and not rows[t]["ability"]
                and group["count"] == rows[t]["reinforced"] == stand["remaining"] == 2
                and group["remaining"] == rows[t]["hostilesLeft"] == 4
                and not rows[clear]["combat"] and rows[clear]["health"] == stand["healthAtClear"],
                "lost reinforcement or unverified clear")
        actions = [a for a in report["simulatedActions"] if hold["start"] <= a["time"] < hold["end"]]
        require(len(actions) == 2*case["waves_per_fight"]+1
                and all(rows[a["time"]]["released"] for a in actions)
                and all(b["time"]-a["time"] >= .999999 for a, b in pairwise(actions))
                and [a["remaining"] for a in actions if t < a["time"] < clear] == [2, 0]
                and actions[-1]["encounter"] == group["encounter"], "unsafe repeat")
    joins = report["rejoins"]
    require(tuple(j["switchbacks"] for j in joins) == turns, "missed switchback")
    for j, t in zip(joins, case["attack_at"]):
        end = rows[j["settledAt"]]
        require(j["tight"] and j["reroute"] and j["bends"] == 2*j["switchbacks"]
                and j["time"] < t < j["settledAt"] and rows[t]["combat"]
                and "W" in rows[round(t-.05, 2)]["movement"]
                and end["released"] and not end["movement"]
                and end["pointIndex"] == j["pointIndex"] == rows[t]["pointIndex"]
                and math.dist(end["xyz"][::2], j["anchor"][::2]) <= .05,
                "unverified switchback return")
    require(all(r == .7 for _, _, r in case["blockers"]), "missing barrier allowance")
    margin = math.inf
    for a, b in pairwise(report["samples"]):
        p, q = a["xyz"], b["xyz"]
        d = a["forwardSeconds"]*6
        heading = math.radians(a["yaw"]+a["turnDegrees"]/2)
        expected = p[0]-d*math.sin(heading), p[2]+d*math.cos(heading)
        require(math.dist(expected, q[::2]) < 1e-7 and bool(d) == ("W" in a["movement"]),
                "uncommanded movement")
        if d:
            margin = min(margin, min(_margin(p, q, c) for c in case["blockers"]))
    require(margin > 0, "clipped barrier")
    return dict(seconds=report["elapsedSeconds"], minHP=report["minimumHealth"],
                strikes=len(report["simulatedActions"]), reinforced=len(late),
                advanceXZ=[round(j["advanceXZ"], 2) for j in joins],
                minimumReserve=min(g["reserve"] for g in late), marginXZ=round(margin, 6),
                marginOverPointSix=round(margin+.1, 6))


def check(folder):
    data = _map(folder)
    require(data["alternatingTriangles"], "verified terrain required")
    surface = RouteSurface(data)
    document = plan(data, surface)
    payload = route_plan.dumps_plan(document).encode()

    def run(case):
        return plan_rehearsal.rehearse_bytes(
            payload, scenario="recovered", bridge_bounds=surface.bridge_bounds,
            height_at=surface.height_at, surface_profile=surface.profile,
            validate_sweep=surface.validate_sweep, **case)

    require(run({})["status"] == "arrived", "plain patrol failed")
    results = dict(failed=_verify(run(FAILED), FAILED, (2, 1, 1)),
                   expired=_verify(run(EXPIRED), EXPIRED, (2, 1, 1)),
                   double=_verify(run(DOUBLE), DOUBLE, (2, 2)))
    for key, change, reason in (
            ("disabled", dict(reinforce=False), "last-stand-reinforced"),
            ("tooMany", dict(late_hostiles=3), "last-stand-no-progress"),
            ("lowHP", dict(damage_per_second=10), "last-stand-health")):
        refusal = run(dict(FAILED, **change))
        _negative(refusal, "stopped", reason)
        require(not refusal["reinforcements"] and not refusal["settledStops"]
                and "settledAt" not in refusal["rejoins"][0], "unsafe restart")
        results[key] = reason
    target = folder / (NAME + ".route.json")
    if target.exists():
        require(target.read_bytes() == payload, f"preserving existing edit at {target}")
    else:
        route_plan.save_plan(target, document)
    return dict(results, path=str(target), executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(check(FOLDER), indent=2))
