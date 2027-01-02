"""Offline attrition and travel detours on the two private mapped patrols.

Run python -B -m scripts.check_attrition_patrol. The three barriers and all
combat and health changes are synthetic. Read only the local exported files.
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


# Three static strips in the two patrols' shared land section. Radii include
# the modeled actor allowance. The middle strip follows a southwest diagonal.
WEST = tuple((7185.-i, 3050., .6) for i in range(18))
DIAGONAL = tuple((7130.-i/math.sqrt(2), 3086.+i/math.sqrt(2), .6) for i in range(20))
EAST = tuple((7166.+i, 3042., .6) for i in range(21))
BLOCKERS = (*WEST, *DIAGONAL, *EAST)


def _case(*starts, rate=6, groups=4):
    delays = (.5, 2., 4., 6.)[:groups-1]
    return dict(hostiles=4, waves_per_fight=groups, prolonged=True, damage_per_second=rate,
                attack_at=starts, wave_at=tuple(t+d for t in starts for d in delays), blockers=BLOCKERS)


SILVER = _case(2.5, 28.5, 179.)
BRIDGE = _case(2.5, 28.5, 179., 220., 263.)
EXTENDED_SILVER = _case(2.5, 30.25, 188., rate=7, groups=5)
EXTENDED_BRIDGE = _case(2.5, 30.25, 188., 232.25, 278.75, rate=7, groups=5)


def _health(report, case, count):
    """Account for each combat tick, delayed response and recovery interval."""
    rate = case["damage_per_second"]
    groups = case["waves_per_fight"]
    charges = 2 if rate == 7 else 1
    rows = {s["time"]: s for s in report["samples"]}
    require(len(report["holds"]) == count and len(report["defenses"]) == charges*count
            and len(report["simulatedActions"]) == groups*2*count, "missing fights or actions")
    for h in report["holds"]:
        def during(records):
            return [r for r in records if h["start"] <= r["time"] < h["end"]]

        defenses = during(report["defenses"])
        strikes = during(report["simulatedActions"])
        waves = during(report["waves"])
        require(len(defenses) == charges and len(waves) == groups and len(strikes) == 2*groups
                and (h["seconds"] > 12) == (charges == 2), "unexpected combat schedule")
        for n, d in enumerate(defenses, 1):
            before, after = rows[d["time"]], rows[d["confirmedAt"]]
            require(d["charge"] == n and d["confirmedAt"] == d["time"]+.25
                    and before["defense"] == "requested" and after["defense"] == "confirmed"
                    and before["health"] == d["health"] <= 60
                    and after["health"] == d["healthAfter"] == before["health"]+35
                    and before["released"] and after["released"] and not before["ability"]
                    and before["xyz"] == d["xyz"] == after["xyz"], "unverified heal")
        # The actor starts each encounter on 88 HP. Odd damage rates lose
        # the extra point on the first half of every elapsed second.
        recovered, remaining = 0, set()
        for i, s in enumerate(during(report["samples"])):
            require(not s["movement"], "moved during a hold")
            if s["combat"]:
                recovered += 35*(s.get("defense") == "confirmed")
                expected = 88 - math.ceil((i//10)*rate/2) + recovered
                require(s["health"] == expected, "unexplained combat HP")
        previous, arrived = -math.inf, 0
        for strike in strikes:
            t = strike["time"]
            while arrived < len(waves) and waves[arrived]["time"] <= t:
                remaining.update(f"{waves[arrived]['encounter']}-{i}" for i in range(4))
                arrived += 1
            targets = set(strike["targets"])
            require(rows[t]["released"] and rows[t]["combat"] and t-previous >= .999999
                    and rows[t]["ability"] == strike["ability"] == "sweeping-strike"
                    and len(targets) == 2 and targets <= remaining and len(remaining) == strike["attackers"],
                    "invalid strike")
            remaining -= targets
            require(len(remaining) == strike["remaining"] == rows[t]["hostilesLeft"],
                    "unconfirmed target count")
            previous = t
        require(not remaining, "unresolved group")


def _detours(report, surface, strips, attacks):
    """Confirm blocked chords, measured sweeps and settlement at each return."""
    rows = {s["time"]: s for s in report["samples"]}
    joins = report["rejoins"]
    require(len(joins) == len(strips) <= len(attacks), "wrong number of detours")
    for j, strip, t in zip(joins, strips, attacks):
        a, b = j["xyz"], j["anchor"]
        require(j["reroute"] and j["detour"] and 18 <= j["advanceXZ"] <= 26
                and abs(math.dist(a[::2], b[::2])-j["advanceXZ"]) < .01
                and all(_margin(a, b, disk) < 0 for disk in strip), "missing blocked section")
        require(j["time"] < t < j["settledAt"] and "W" in rows[round(t-.05, 2)]["movement"]
                and rows[t]["combat"], "ambush missed the detour")
        end = rows[j["settledAt"]]
        miss = math.dist(b[::2], end["xyz"][::2])
        require(end["released"] and not end["movement"] and miss <= .05
                and abs(miss-j["missXZ"]) < 1e-8 and end["pointIndex"] == j["pointIndex"],
                "unverified return")
    margin = math.inf
    for a, b in pairwise(report["samples"]):
        p, q = a["xyz"], b["xyz"]
        d = 6*a["forwardSeconds"]
        heading = math.radians(a["yaw"]+a["turnDegrees"]/2)
        predicted = p[0]-d*math.sin(heading), p[2]+d*math.cos(heading)
        require(math.dist(predicted, q[::2]) < 1e-7 and bool(d) == ("W" in a["movement"]),
                "uncommanded movement")
        if d:
            surface.validate_sweep(p, q)
            margin = min(margin, min(_margin(p, q, c) for strip in strips for c in strip))
    require(margin > 0, "movement clipped a barrier")
    return dict(advanceXZ=[j["advanceXZ"] for j in joins], minMarginXZ=round(margin, 4),
                maxMissXZ=round(max(j["missXZ"] for j in joins), 4))


def _verify(report, plan, surface, case, strips=(WEST, DIAGONAL, EAST), deck=None):
    _safe(report)
    stops = [i for i, p in enumerate(plan["points"]) if p["kind"] != "guide"]
    count = len(case["attack_at"]) + sum(p["action"] == "fight" for p in plan["points"])
    require(report["status"] == "arrived" and report["settledStops"] == stops
            and report["resumes"] == report["recoveries"] == count
            and not report["unusedAttacks"] and not report["unusedWaves"]
            and report["blockers"] == [d for strip in strips for d in strip],
            f"incomplete patrol ({report['reason']})")
    arrivals = {w["time"] for w in report["waves"]}
    require(all(t in arrivals for t in (*case["attack_at"], *case["wave_at"])),
            "missing timed attacker")
    _health(report, case, count)
    proof = _detours(report, surface, strips, case["attack_at"])
    if deck:
        a, b = deck[0], deck[-1]
        slope = (b[2]-a[2])/(b[0]-a[0])
        on_deck = [s for s in report["samples"] if a[0] <= s["xyz"][0] <= b[0]]
        offset = max(abs(z-a[2]-slope*(x-a[0])) for x, _, z in (s["xyz"] for s in on_deck))
        waves = sum(a[0] <= w["xyz"][0] <= b[0] for w in report["waves"])
        require(waves == 2*case["waves_per_fight"] and offset <= .12, "missed bridge ambush")
        proof.update(deckGroups=waves, maxRidgeOffset=round(offset, 5))
    return dict(seconds=report["elapsedSeconds"], minHP=report["minimumHealth"],
                heals=len(report["defenses"]), strikes=len(report["simulatedActions"]),
                longestHold=max(h["seconds"] for h in report["holds"]), **proof)


def _reject(run):
    """A declined heal, a lethal hit and a blocked leg must never yield arrival."""
    base = _case(2.5)
    results = {}
    for label, changes, reason in (
            ("missingHeal", dict(heal_response=False), "recovery-unconfirmed"),
            ("cooldown", dict(damage_per_second=40), "recovery-cooldown"),
            ("death", dict(damage_per_second=100), "dead"),
            ("quietTooLate", _case(2.5, rate=4, groups=5), "recovery-timeout")):
        report = run(dict(base, **changes))
        _negative(report, "stopped", reason)
        require(not report["settledStops"] and "settledAt" not in report["rejoins"][0]
                and not any(s["movement"] for s in report["samples"] if s["time"] >= 2.5),
                "unsafe restart")
        if label == "missingHeal":
            first, = report["defenses"]
            require("confirmedAt" not in first and report["simulatedActions"][-1]["time"] < first["time"],
                    "unconfirmed heal allowed another action")
        results[label] = reason
    # The 28-unit strip leaves no exit before the first authored bend.
    blocked = run(dict(base, blockers=tuple((7185.-i, 3050., .6) for i in range(28))))
    _safe(blocked)
    # It was moving on the first obstruction sample. The memory backend
    # released immediately, without a later observation for confirmation.
    require(blocked["status"] == "blocked" and not blocked["rejoins"]
            and blocked["reason"] == "mapped obstacle rehearsal barrier"
            and not blocked["samples"][-1]["movement"], "bypassed a required bend")
    results["longStrip"] = blocked["reason"]
    return results


def check(folder):
    data = _map(folder)
    require(data["alternatingTriangles"] and data["deck"] and data["bridgeMesh"],
            "verified terrain, bridge structure and deck required")
    surface = RouteSurface(data)
    results = {}
    for name, label, case, extended in (
            ("Silver Landing patrol", "silver", SILVER, EXTENDED_SILVER),
            ("Bridge patrol", "bridge", BRIDGE, EXTENDED_BRIDGE)):
        raw = _read_bounded(folder / (name + ".route.json"), route_plan.MAX_BYTES, name)
        plan = route_plan.loads_plan(raw)
        require(plan["mapId"] == data["mapId"] and plan["mapSha256"] == data["mapSha256"],
                "patrol does not match the map")

        def run(options):
            return plan_rehearsal.rehearse_bytes(
                raw, scenario="recovered", surface_profile=surface.profile, height_at=surface.height_at,
                validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds, **options)

        deck = data["deck"]["center"] if label == "bridge" else None
        results[label] = _verify(run(case), plan, surface, case, deck=deck)
        results[label+"Extended"] = _verify(run(extended), plan, surface, extended, deck=deck)
        if label == "silver":
            results["refusals"] = _reject(run)
    return dict(results, executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(check(Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"),
                     indent=2))
