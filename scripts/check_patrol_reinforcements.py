"""Exercise overlapping groups and blocked returns on the two private patrols.

Run python -B -m scripts.check_patrol_reinforcements. Only the saved plans
and retained map are read. The circles and combat observations are synthetic.
"""

from itertools import pairwise
import json
import math
from pathlib import Path

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.contracts import _read_bounded
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface
from scripts.check_patrol_waves import _motion, _negative, _safe, require


# The first two knocks interrupt ordinary travel and a required fight stop.
# The two additional bridge knocks follow the ridge tangent, one each way.
SILVER = dict(hostiles=4, waves_per_fight=3, attack_at=(4.,), wave_at=(4.5, 4.9),
              displacements=((4.25, 0, 2), (35.25, 2.3, 0)),
              blockers=((7166., 3051., .35), (7081.25, 3135.9, .35)))
BRIDGE = dict(SILVER, wave_at=(4.5, 4.9, 181., 181.5, 182., 220., 220.5, 221.),
              displacements=(*SILVER["displacements"], (181.25, -1.8, .024795792326684822),
                             (220.25, 1.8, -.024795792326684822)))


def _margin(a, b, disk):
    """Signed XZ distance of a closed segment from an exclusion circle."""
    cx, cz, radius = disk
    x, z = a[0]-cx, a[2]-cz
    u, v = b[0]-cx, b[2]-cz
    dx, dz = u-x, v-z
    if x*dx + z*dz >= 0:
        return math.hypot(x, z)-radius
    if u*dx + v*dz <= 0:
        return math.hypot(u, v)-radius
    return abs(x*v-z*u)/math.hypot(dx, dz)-radius


def _detours(report, disks):
    """Verify that obstacles force a bend and the measured return clears them."""
    detours = [r for r in report["rejoins"] if r["detour"]]
    require(len(disks) == len(detours), "missing detour")
    for disk, leg in zip(disks, detours):
        points = leg["guides"]
        require(len(points) >= 3 and points[0] == leg["xyz"]
                and points[-1] == leg["anchor"] and _margin(points[0], points[-1], disk) < 0,
                "direct return was not obstructed")
        require(all(_margin(a, b, c) > 0 for a, b in pairwise(points) for c in disks),
                "guide crosses a blocker")
    # A knock changes the observation without a forward command. Its airborne
    # path is unknown. Verify all driven segments including steering at bends.
    margin = min(_margin(a["xyz"], b["xyz"], c)
                 for a, b in pairwise(report["samples"]) if "W" in a["movement"] for c in disks)
    require(margin > 0, "observed movement clipped a blocker")
    return round(margin, 5)


def _rosters(report, fights):
    """Rebuild each surviving roster and compare every change with the trace."""
    waves = report["waves"]
    require(len(waves) == fights*3 and all(w["count"] == 4 for w in waves),
            "expected three groups of four per fight")
    casts = {a["time"]: a for a in report["simulatedActions"]}
    require(len(casts) == len(report["simulatedActions"]) == fights*6, "incorrect strike count")
    living, spawned = {}, 0
    previous = -math.inf
    peak = 0
    batches = []
    for row in report["samples"]:
        t = row["time"]
        while spawned < len(waves) and waves[spawned]["time"] == t:
            if not any(living.values()):
                batches.append(0)
            batches[-1] += 1
            wave = waves[spawned]
            key = wave["encounter"]
            require(key not in living and wave["xyz"] == row["xyz"], "invalid spawn")
            living[key] = {f"{key}-{i}" for i in range(4)}
            spawned += 1
        total = sum(map(len, living.values()))
        peak = max(peak, total)
        if total:
            require(row["combat"] and not row["movement"], "movement with live attackers")
        require(bool(row["ability"]) == (t in casts), "unmatched strike")
        if t in casts:
            cast = casts[t]
            group = living[cast["encounter"]]
            selected = set(cast["targets"])
            require(row["released"] and row["combat"] and not row["movement"]
                    and row["ability"] == cast["ability"] == "sweeping-strike" and cast["binding"] == "4"
                    and t-previous >= 1-1e-8, "strike before release or cooldown")
            require(cast["attackers"] == total and len(selected) == len(cast["targets"]) == 2
                    and selected <= group, "lost or reused attacker")
            group.difference_update(selected)
            total -= 2
            require(cast["remaining"] == total and cast["waveRemaining"] == len(group),
                    "survivor count mismatch")
            previous = t
        require(row.get("hostilesLeft", 0) == total, "inconsistent observed count")
    require(spawned == len(waves) and not any(living.values()) and peak == 10,
            "missing simultaneous groups or surviving attackers")
    require(batches == [3]*fights, "reinforcements missed their fight")
    return peak


def _verify(report, plan, surface, case, fights, deck=None):
    _safe(report)
    stops = [i for i, p in enumerate(plan["points"]) if p["kind"] != "guide"]
    require(report["status"] == "arrived" and report["settledStops"] == stops
            and report["resumes"] == report["recoveries"] == fights
            and not report["unusedDisplacements"] and not report["unusedWaves"]
            and not report["unusedAttacks"], f"incomplete patrol ({report['reason']})")
    arrivals = {w["time"] for w in report["waves"]}
    require(all(t in arrivals for t in (*case["attack_at"], *case["wave_at"])),
            "missing timed reinforcement")
    peak = _rosters(report, fights)
    margin = _detours(report, case["blockers"])
    proof = _motion(report, surface, case["displacements"])
    if deck:
        a, b = deck[0], deck[-1]
        slope = (b[2]-a[2])/(b[0]-a[0])
        offset = max(abs(z-a[2]-slope*(x-a[0])) for x, _, z in
                     (s["xyz"] for s in report["samples"]) if a[0] <= x <= b[0])
        groups = sum(a[0] <= w["xyz"][0] <= b[0] for w in report["waves"])
        returns = [r for r in report["rejoins"] if a[0] <= r["anchor"][0] <= b[0]]
        require(groups == 6 and offset <= .12 and len(returns) == 2 and not any(
            r["detour"] for r in returns), "unexpected ridge crossing")
        proof.update(groupsOnDeck=groups, maxRidgeOffset=round(offset, 5))
    return dict(seconds=report["elapsedSeconds"], fights=fights, groups=len(report["waves"]),
                peakHostiles=peak, strikes=len(report["simulatedActions"]),
                detours=len(case["blockers"]), rejoins=len(report["rejoins"]),
                minBlockerMargin=margin, **proof)


def _refusal(report, start, resumes, *, landing=None):
    """A blocked landing is immediate. A sealed path still permits defense."""
    reason = "mapped obstacle " + (landing or "rehearsal barrier")
    _negative(report, "blocked", reason, resumes)
    rows = [s for s in report["samples"] if s["time"] >= start]
    require(rows and not any(s["movement"] for s in rows) and all(s["released"] for s in rows[1:]),
            "movement during a blocked return")
    last = report["displacements"][-1]
    require(all(s["xyz"] == last["xyz"] for s in rows if s["time"] >= last["time"]),
            "unsupported motion while blocked")
    if landing:
        require(not report["blockers"] and rows[-1]["time"] == last["time"]
                and rows[-1]["hostilesLeft"] == 10,
                "unsafe landing should block immediately")
    else:
        a, b = last["fromXYZ"], last["xyz"]
        disks = report["blockers"]
        require(all(_margin(p, p, c) > 0 for p in (a, b) for c in disks)
                and any(_margin(a, b, c) < 0 for c in disks), "expected clear ends and blocked path")
        casts = [a for a in report["simulatedActions"] if a["time"] >= start]
        require(sum(bool(s["ability"]) for s in rows) == len(casts) == 6
                and casts[-1]["remaining"] == 0
                and rows[-1]["time"] >= casts[-1]["time"]+3.2-1e-8
                and rows[-1]["health"] == 100 and not rows[-1]["combat"],
                "did not finish the overlapping fight before refusing the return")
    return dict(reason=reason, seconds=rows[-1]["time"])


def check(folder):
    data = _map(folder)
    require(data["alternatingTriangles"] and data["deck"] and data["bridgeMesh"],
            "verified terrain, deck and structure required")
    surface = RouteSurface(data)

    def run(raw, **kwargs):
        return plan_rehearsal.rehearse_bytes(
            raw, scenario="recovered", surface_profile=surface.profile, height_at=surface.height_at,
            validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds, **kwargs)

    def patrol(name, case, fights, deck=None):
        raw = _read_bounded(folder / (name + ".route.json"), route_plan.MAX_BYTES, name)
        plan = route_plan.loads_plan(raw)
        require(plan["mapId"] == data["mapId"] and plan["mapSha256"] == data["mapSha256"],
                "patrol does not match these map layers")
        report = run(raw, **case)
        return raw, _verify(report, plan, surface, case, fights, deck)

    silver, land = patrol("Silver Landing patrol", SILVER, 4)
    bridge, crossing = patrol("Bridge patrol", BRIDGE, 8, data["deck"]["center"])
    # A wall spanning the whole three-unit return radius leaves both
    # endpoints clear. Tangential displacement on the narrow deck does too.
    wall = tuple((7166+i*.65, 3051., .35) for i in range(-5, 6))
    sealed = run(silver, hostiles=4, attack_at=(4.,), wave_at=(4.5, 4.9),
                 displacements=((4.95, 0, 2),), blockers=wall)
    deck = run(bridge, hostiles=4, waves_per_fight=3, attack_at=(4.,),
               wave_at=(4.5, 4.9, 181., 181.5, 181.9),
               displacements=(*SILVER["displacements"], (181.95, 1.8, -.024795792326684822)),
               blockers=(*SILVER["blockers"], (7275.8, 3051.865, .35)))
    # No synthetic disk here. The landing overlaps retained source geometry.
    boulder = run(silver, hostiles=4, attack_at=(86.55,), wave_at=(87.05, 87.25),
                  displacements=((87.3, -2.9, 0),))
    return dict(silver=land, bridge=crossing, sealed=_refusal(sealed, 4., 0),
                deckBarrier=_refusal(deck, 181., 5),
                mappedBoulder=_refusal(boulder, 86.55, 2, landing="Silverwood Boulder 02"), executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(check(Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"),
                     indent=2))
