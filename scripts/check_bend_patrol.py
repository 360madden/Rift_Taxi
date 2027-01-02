"""Check obstacle detours across original patrol bends during failed healing.

Run python -B -m scripts.check_bend_patrol. Both private plans are read
unchanged. Barriers, incoming attacks and mitigation are synthetic.
"""

from itertools import pairwise
import json
import math
from pathlib import Path

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.contracts import _read_bounded
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface
from scripts.check_patrol_reinforcements import _margin
from scripts.check_patrol_waves import _negative, _safe, require


# The four blocked stretches cross guides 1, 2–3, 22–24 and 39–40 respectively.
U = 1/math.sqrt(2)
ONE = tuple((7162.+i, 3050., .6) for i in range(7)) + tuple(
    (7162.-i*U, 3050.+i*U, .6) for i in range(1, 8))
TWO = (tuple((7140.+i*U, 3072.-i*U, .6) for i in range(9))
       + tuple((7140., 3072.+i, .6) for i in range(1, 5))
       + tuple((7140.-i*U, 3076.+i*U, .6) for i in range(1, 8)))
THREE = (tuple((6958.-i*U, 3252.+i*U, .6) for i in range(3))
         + tuple((6958.+i, 3252., .6) for i in range(1, 11))
         + tuple((6968.+i*2/3, 3252.-i*2/3, .6) for i in range(1, 10))
         + tuple((6974.+i, 3246., .6) for i in range(1, 3)))
LAST = (tuple((7074.-i*U, 3116.+i*U, .6) for i in range(2, -1, -1))
        + ((7075., 3116., .6), (7076., 3116., .6), (7076.+U, 3116.-U, .6)))
STRIPS = (ONE, TWO, THREE, LAST)
BLOCKERS = ONE+TWO+THREE+LAST


def _case(*starts):
    return dict(hostiles=4, waves_per_fight=3, prolonged=True, damage_per_second=7,
                heal_response=False, emergency=True, attack_at=starts,
                wave_at=tuple(t+d for t in starts for d in (.5, 2.)), blockers=BLOCKERS)


SILVER = _case(5.5, 23.5, 112.5, 158.)
BRIDGE = _case(*SILVER["attack_at"], 230., 274.)


def _shields(report, count):
    """Check the complete sequence from falling HP to a released emergency."""
    require(len(report["defenses"]) == len(report["emergencies"]) == len(report["holds"]) == count,
            "missing emergency")
    rows = {s["time"]: s for s in report["samples"]}
    for hold, heal, shield in zip(report["holds"], report["defenses"], report["emergencies"]):
        t = shield["time"]
        require(heal["time"] == hold["start"]+4 and "confirmedAt" not in heal
                and heal["health"] == 60 and t == heal["time"]+1 and shield["health"] == 53
                and shield["reason"] == "recovery-unconfirmed" and shield["deadline"] == t+2.5,
                "invalid emergency sequence")
        require(rows[t]["released"] and rows[t]["emergency"] and not rows[t]["ability"]
                and rows[t]["xyz"] == heal["xyz"] == shield["xyz"], "unsafe emergency")
        fighting = [r for r in rows.values() if t <= r["time"] < hold["end"] and r["combat"]]
        require(fighting and all(r["time"] <= shield["deadline"] and r["health"] == 53
                                 and not r["movement"] for r in fighting), "unprotected damage")
        casts = [a for a in report["simulatedActions"] if hold["start"] <= a["time"] < hold["end"]]
        require(len(casts) == 6 and casts[-1]["remaining"] == 0
                and all(rows[a["time"]]["released"] and not heal["time"] <= a["time"] <= t for a in casts)
                and all(b["time"]-a["time"] >= .999999 for a, b in pairwise(casts)), "unsafe strike")


def _verify(report, plan, case, surface, bends=(1, 2, 3, 2)):
    _safe(report)
    stops = [i for i, p in enumerate(plan["points"]) if p["kind"] != "guide"]
    count = len(case["attack_at"]) + sum(p["action"] == "fight" for p in plan["points"])
    require(report["status"] == "arrived" and report["settledStops"] == stops
            and report["recoveries"] == report["resumes"] == count
            and not report["unusedWaves"] and not report["unusedAttacks"],
            f"patrol incomplete ({report['reason']})")
    _shields(report, count)
    rows = {s["time"]: s for s in report["samples"]}
    joins = report["rejoins"]
    require(tuple(j["bends"] for j in joins) == bends, "wrong bends")
    for t in case["attack_at"]:
        require("W" in rows[round(t-.05, 2)]["movement"] and rows[t]["combat"], "missed ambush")
    for j, t in zip(joins, case["attack_at"]):
        end = rows[j["settledAt"]]
        require(j["reroute"] and j["time"] < t < j["settledAt"]
                and end["pointIndex"] == j["pointIndex"] == rows[t]["pointIndex"]
                and end["released"] and not end["movement"]
                and math.dist(end["xyz"][::2], j["anchor"][::2]) <= .05, "failed detour")
    margin = math.inf
    for a, b in pairwise(report["samples"]):
        p, q = a["xyz"], b["xyz"]
        d = 6*a["forwardSeconds"]
        angle = math.radians(a["yaw"]+a["turnDegrees"]/2)
        predicted = p[0]-d*math.sin(angle), p[2]+d*math.cos(angle)
        require(math.dist(predicted, q[::2]) < 1e-7 and bool(d) == ("W" in a["movement"]),
                "uncommanded movement")
        if d:
            surface.validate_sweep(p, q)
            margin = min(margin, min(_margin(p, q, c) for c in case["blockers"]))
    require(margin > 0, "clipped obstacle")
    return dict(seconds=report["elapsedSeconds"], shields=count, strikes=len(report["simulatedActions"]),
                bends=bends, advanceXZ=[round(j["advanceXZ"], 2) for j in joins],
                minMarginXZ=round(margin, 5), minHP=report["minimumHealth"])


def check(folder):
    data = _map(folder)
    require(data["alternatingTriangles"] and data["deck"] and data["bridgeMesh"], "missing map evidence")
    surface = RouteSurface(data)
    results = {}
    for label, name, case in (("silver", "Silver Landing patrol", SILVER),
                              ("bridge", "Bridge patrol", BRIDGE)):
        raw = _read_bounded(folder / (name + ".route.json"), route_plan.MAX_BYTES, name)
        plan = route_plan.loads_plan(raw)
        require(plan["mapSha256"] == data["mapSha256"] and plan["mapId"] == data["mapId"],
                "unmatched map layers")

        def run(options):
            return plan_rehearsal.rehearse_bytes(
                raw, scenario="recovered", surface_profile=surface.profile, height_at=surface.height_at,
                validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds, **options)

        results[label] = _verify(run(case), plan, case, surface)
        if label == "silver":
            for fault, reason in (("emergency", "recovery-unconfirmed"),
                                  ("emergency_response", "emergency-health-loss")):
                rejected = run(dict(_case(5.5), **{fault: False}))
                _negative(rejected, "stopped", reason)
                require("settledAt" not in rejected["rejoins"][0], "restarted failed detour")
                results[fault] = reason
            # Also travel guides 39 and 40 directly, without the final six
            # disks. The short-step terrain check must preserve support here.
            control = dict(_case(*case["attack_at"][:3]), blockers=ONE+TWO+THREE)
            results["originalCorner"] = _verify(run(control), plan, control, surface, (1, 2, 3))
    return dict(results, executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(check(Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"),
                     indent=2))
