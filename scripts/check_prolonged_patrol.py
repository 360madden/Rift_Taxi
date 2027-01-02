"""Rehearse extended group fights on the saved, private terrain patrols.

Run python -B -m scripts.check_prolonged_patrol. All encounters, exclusion
disks and knocks are synthetic. Neither the map nor the routes are edited.
"""

from itertools import pairwise
import json
import math
from pathlib import Path

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.contracts import _read_bounded
from rift_taxi.corridor_rejoin import _alternatives
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface
from scripts.check_patrol_reinforcements import _margin
from scripts.check_patrol_waves import _negative, _safe, require


# Along this westbound road, the wall blocks all short returns to the
# interruption point but leaves a supported route to the same straight span.
WALL = tuple((7166+i*.48, 3050.35, .27) for i in range(-3, 4))
DELAYS = (.5, 2., 4., 6., 8., 10., 12., 14.)


def _schedule(*starts):
    waves = tuple(t+delay for t in starts for delay in DELAYS)
    return dict(prolonged=True, hostiles=4, waves_per_fight=9, attack_at=starts,
                wave_at=waves, blockers=WALL, displacements=((4.25, 0., 2.),))


SILVER = _schedule(4., 24.75)
BRIDGE = _schedule(4., 24.75, 258., 325.)


def _clearance(points, disks):
    return min(_margin(a, b, c) for a, b in pairwise(points) for c in disks)


def _forward(report, plan):
    """Rule out the original return, then verify progress on the same road."""
    knock, = report["displacements"]
    join, = report["rejoins"]
    source, landing = knock["fromXYZ"], knock["xyz"]
    goal, advance = join["anchor"], join["advanceXZ"]
    require(0 < advance <= 6 and landing == join["xyz"], "not a forward return")
    # The first interruption is on the plan's first authored segment.
    a, b = (p["xyz"][::2] for p in plan["points"][:2])
    length = math.dist(a, b)
    arc = math.dist(a, source[::2])
    for p, along in ((source, arc), (goal, arc+advance)):
        expected = tuple(x+(y-x)*along/length for x, y in zip(a, b))
        require(along < length and math.dist(p[::2], expected) < 1e-6, "changed road or skipped bend")
    disks = report["blockers"]
    for bends in ([], *_alternatives(landing, source)):
        route = [landing, *((x, 0, z) for x, z in bends), source]
        require(_clearance(route, disks) <= 0, "available local return")
    require(join["guides"][0] == landing and join["guides"][-1] == goal
            and _clearance(join["guides"], disks) > 0, "forward path blocked")
    rows = {s["time"]: s for s in report["samples"]}
    end = rows[join["settledAt"]]
    miss = math.dist(end["xyz"][::2], goal[::2])
    require(end["pointIndex"] == join["pointIndex"] == rows[knock["time"]]["pointIndex"]
            and end["released"] and not end["movement"] and miss <= .05
            and abs(miss-join["missXZ"]) < 1e-8, "unverified forward settlement")
    # A fresh group interrupts the correction. Keep the same goal through
    # the second hold and allow no extra route progress on that evidence.
    second = report["holds"][1]
    require(join["time"] < second["start"] < second["end"] < join["settledAt"]
            and all(s.get("returnTo", goal) == goal and s["pointIndex"] == join["pointIndex"]
                    for t, s in rows.items() if join["time"] <= t <= join["settledAt"])
            and "W" in rows[round(second["start"]-.05, 2)]["movement"],
            "second fight did not interrupt a forward step")
    return dict(advanceXZ=advance, missXZ=round(miss, 5))


def _holds(report, count):
    """Check each prolonged hold, including attackers still alive after 12 s."""
    holds = report["holds"]
    require(len(holds) == count and report["extensions"] >= count
            and len(report["simulatedActions"]) == count*18 and len(report["waves"]) == count*9,
            "missing extended hold")
    for h in holds:
        def during(records):
            return [r for r in records if h["start"] <= r["time"] < h["end"]]

        samples = during(report["samples"])
        actions = during(report["simulatedActions"])
        waves = during(report["waves"])
        require(len(waves) == 9 and len(actions) == 18 and len(samples) > 240
                and all(w["count"] == 4 for w in waves) and 12 < h["seconds"] < 30
                and abs(h["seconds"]-(h["end"]-h["start"])) < 1e-8,
                "truncated encounter")
        require(all(not s["movement"] and s["state"] == "holding" for s in samples)
                and all(s["released"] for s in samples[1:])
                and samples[240]["hostilesLeft"] > 0, "unsafe hold")
        previous, spawned, remaining = -math.inf, 0, set()
        rows = {s["time"]: s for s in samples}
        for action in actions:
            t = action["time"]
            while spawned < len(waves) and waves[spawned]["time"] <= t:
                remaining.update(f"{waves[spawned]['encounter']}-{i}" for i in range(4))
                spawned += 1
            targets = set(action["targets"])
            require(t-previous >= .999999 and rows[t]["released"] and rows[t]["combat"]
                    and len(targets) == len(action["targets"]) == 2 and targets <= remaining
                    and len(remaining) == action["attackers"], "invalid strike or lost roster")
            remaining -= targets
            require(action["remaining"] == rows[t]["hostilesLeft"] == len(remaining),
                    "unconfirmed progress")
            previous = t
        require(not remaining and actions[-1]["remaining"] == 0 and h["end"]-previous >= 3.199999,
                "unfinished recovery")


def _verify(report, plan, surface, case):
    _safe(report)
    stops = [i for i, p in enumerate(plan["points"]) if p["kind"] != "guide"]
    fights = len(case["attack_at"]) + sum(p["action"] == "fight" for p in plan["points"])
    require(report["status"] == "arrived" and report["prolonged"]
            and not report["unusedAttacks"] and not report["unusedWaves"]
            and not report["unusedDisplacements"] and report["blockers"] == list(case["blockers"])
            and report["settledStops"] == stops and report["recoveries"] == report["resumes"] == fights,
            f"incomplete route ({report['reason']})")
    arrivals = {w["time"] for w in report["waves"]}
    require(all(t in arrivals for t in (*case["attack_at"], *case["wave_at"])),
            "missing timed arrival")
    _holds(report, fights)
    proof = _forward(report, plan)
    margin = math.inf
    knock, = report["displacements"]
    for a, b in pairwise(report["samples"]):
        start, end = a["xyz"], b["xyz"]
        height = surface.height_at(end[0], end[2])
        require(height is not None and abs(height-end[1]) < .001, "unsupported observation")
        if b["time"] == knock["time"]:
            require(start == knock["fromXYZ"] and end == knock["xyz"]
                    and b["combat"] and not a["movement"], "unexplained knock")
            continue
        distance = 6*a["forwardSeconds"]
        angle = math.radians(a["yaw"] + a["turnDegrees"]/2)
        expected = (start[0]-distance*math.sin(angle), start[2]+distance*math.cos(angle))
        require(math.dist(expected, end[::2]) < 1e-7 and bool(distance) == ("W" in a["movement"]),
                "uncommanded movement")
        if distance:
            surface.validate_sweep(start, end)
            margin = min(margin, _clearance([start, end], case["blockers"]))
    require(margin > 0, "clipped synthetic barrier")
    return dict(seconds=report["elapsedSeconds"], holds=fights, groups=len(report["waves"]),
                strikes=len(report["simulatedActions"]), extensions=report["extensions"],
                longestHold=max(h["seconds"] for h in report["holds"]),
                marginXZ=round(margin, 4), **proof)


def _refusals(run):
    """Compare the same interruption with and without confirmed progress."""
    base = dict(_schedule(4.), waves_per_fight=1)
    sealed = tuple((7166+i*.60, 3050.5, .33) for i in range(-12, 4))
    results = {}
    for name, options, end, casts, reason in (
            ("ordinary", dict(base, prolonged=False), 16., 12, "recovery-timeout"),
            ("unconfirmed", base, 16., 1, "recovery-timeout"),
            ("ceiling", dict(base, wave_at=tuple(range(5, 21))), 34., 30, "recovery-timeout"),
            ("sealed", dict(base, blockers=sealed), 24.25, 18, "mapped obstacle rehearsal barrier"),
            ("secondKnock", dict(base, displacements=(*base["displacements"], (17.25, 0, 1.1))),
             17.25, 14, "rejoin-too-far")):
        report = run(options, "persistent" if name == "unconfirmed" else "recovered")
        _negative(report, "stopped" if reason == "recovery-timeout" else "blocked", reason)
        require(report["elapsedSeconds"] == end and len(report["simulatedActions"]) == casts
                and not report["rejoins"] and not report["settledStops"]
                and not any(s["movement"] for s in report["samples"] if s["time"] >= 4),
                f"unexpected movement or deadline in {name}")
        require(bool(report["extensions"]) == (name not in ("ordinary", "unconfirmed")),
                "extension without confirmed progress")
        results[name] = dict(reason=reason, heldSeconds=end-4)
    return results


def check(folder):
    data = _map(folder)
    require(data["alternatingTriangles"] and data["deck"] and data["bridgeMesh"],
            "verified terrain, deck and structure required")
    surface = RouteSurface(data)
    summary = {}
    for name, label, case in (("Silver Landing patrol", "silver", SILVER),
                              ("Bridge patrol", "bridge", BRIDGE)):
        raw = _read_bounded(folder / (name + ".route.json"), route_plan.MAX_BYTES, name)
        plan = route_plan.loads_plan(raw)
        require(plan["mapId"] == data["mapId"] and plan["mapSha256"] == data["mapSha256"],
                "patrol does not match the local terrain")

        def run(options, scenario="recovered"):
            return plan_rehearsal.rehearse_bytes(
                raw, scenario=scenario, surface_profile=surface.profile, height_at=surface.height_at,
                validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds, **options)

        report = run(case)
        summary[label] = _verify(report, plan, surface, case)
        if label == "silver":
            summary["refusals"] = _refusals(run)
        else:
            a, b = data["deck"]["center"][0], data["deck"]["center"][-1]
            on_deck = sum(a[0] <= w["xyz"][0] <= b[0] for w in report["waves"])
            require(on_deck == 18, "missing deck fights")
            summary[label]["groupsOnDeck"] = on_deck
    return dict(summary, executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(check(Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"),
                     indent=2))
