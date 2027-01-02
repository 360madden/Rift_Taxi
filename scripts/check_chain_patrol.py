"""Rehearse an eight-switchback patrol on the locally mapped Watch terrain.

Run python -B -m scripts.check_chain_patrol. The disk chain and encounters
are synthetic. Only an offline plan is saved, never over an edited copy.
"""

from itertools import pairwise
import json
import math

from rift_taxi import blocked_trial, plan_rehearsal, route_plan
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface
from scripts.check_linked_patrol import FOLDER, _chain
from scripts.check_patrol_reinforcements import _margin
from scripts.check_patrol_waves import _negative, _safe, require


NAME = "Continuous switchbacks"
BENDS = tuple((7195-7*(i+j), 3037+16*(i%2)) for i in range(8) for j in (0, 1))
ROAD = ((7195, 3065), *BENDS, (7139, 3038), (7119, 3054))
BLOCKERS = _chain(((7195, 3043), *BENDS, (7139, 3047)))


def plan(data, surface):
    points = []
    for i, (x, z) in enumerate(ROAD):
        name = {0: "Upper lane", 17: "Western post", 18: "Lower trail"}.get(i, f"Bend {i}")
        kind = "hard_stop" if i == 17 else "destination" if i == 18 else "guide"
        points.append(dict(name=name, xyz=[x, surface.height_at(x, z), z], kind=kind,
                           action="fight" if i == 17 else "travel", radius=4 if i == 17 else None))
    # The last six units run into an exposed tree just short of the
    # destination. Keep the original endpoints, fight and blocked road.
    # Historical flat fixtures have no trees and keep their original counts.
    if data.get("treeMesh"):
        points.insert(-1, dict(name="North of the tree", kind="guide", action="travel", radius=None,
                               xyz=[7117, surface.height_at(7117, 3048), 3048]))
    return route_plan.validate_plan(dict(
        schema="taxi.route-plan/1", name=NAME, zone="Silverwood",
        mapId=data["mapId"], mapSha256=data["mapSha256"], intent="travel_and_defend",
        axisOrder=["x", "y", "z"], upAxis="y", points=points,
        requiresFreshQualification=True, executionEligible=False))


def rounded(document, surface, *, narrow=False):
    """Replace each right angle of this patrol with two 45-degree corners."""
    source = document["points"]
    if narrow:
        # Reduce both initial tips to .50 while the road itself
        # stays passable. The inside shoulder cannot fit through both gaps.
        source = source.copy()
        for i, x in ((2, 7191.5), (3, 7191.5), (4, 7188), (5, 7188)):
            z = source[i]["xyz"][2]
            source[i] = dict(source[i], xyz=[x, surface.height_at(x, z), z])
    points = [source[0]]
    # Only the eight switchbacks before the Western post are rounded.
    post = next(i for i,p in enumerate(source) if p["kind"] == "hard_stop")
    for a, point, b in zip(source, source[1:post], source[2:]):
        x, _, z = point["xyz"]
        for end in (a, b):
            u, _, v = end["xyz"]
            ratio = 1.5/math.hypot(u-x, v-z)
            s, t = x+(u-x)*ratio, z+(v-z)*ratio
            points.append(dict(point, name=f"Corner {len(points)}", xyz=[s, surface.height_at(s, t), t]))
    return route_plan.validate_plan(dict(document, name="Rounded switchbacks", points=points+source[post:]))


def rounded_trial(document, surface, *, mode="mixed", narrow=False):
    """Apply the same selection and synthetic barriers as an exported trial."""
    trial = dict(schema=blocked_trial.SCHEMA, plan=rounded(document, surface, narrow=narrow),
                 firstGuide=2, lastGuide=33, mode=mode)
    return blocked_trial.loads_trial(json.dumps(trial).encode())


def dense(document, surface, width=2.):
    """Sample terrain between the original guides without changing any authored stop."""
    if type(width) not in (int, float) or not 0 < width < math.inf:
        raise ValueError("invalid guide spacing")
    points = []
    for a, b in pairwise(document["points"]):
        points.append(a)
        x, _, z = a["xyz"]
        u, _, v = b["xyz"]
        length = math.hypot(u-x, v-z)
        if length > (route_plan.MAX_POINTS-len(points))*width:
            raise ValueError("dense plan exceeds the route point limit")
        n = 1 if length <= width else math.ceil(length/width)
        for i in range(1, n):
            s, t = x+(u-x)*i/n, z+(v-z)*i/n
            points.append(dict(name=f"Guide {len(points)}", kind="guide", action="travel", radius=None,
                               xyz=[s, surface.height_at(s, t), t]))
    points.append(document["points"][-1])
    return route_plan.validate_plan(dict(document, points=points))


def _case(expired, recovery, four=False):
    # Four separate interruptions on the same detour and one planned stop.
    starts = tuple(round(7.5+10*i+i*recovery, 2) for i in range(4))
    delays = (.25, 1.25, 2.25, 3.25) if four else (.4, 1.4)
    offsets = tuple(.75*i for i in range(1, 7)) if four else (.5, 2., 4.)
    return dict(hostiles=2 if four else 4, waves_per_fight=7 if four else 4, prolonged=True,
                damage_per_second=7 if expired else 5, heal_response=False, emergency=True,
                emergency_response=expired, last_stand=True, reinforce=True, repeated=True,
                late_hostiles=2, late_delays=delays, attack_at=starts,
                wave_at=tuple(t+d for t in starts for d in offsets), blockers=BLOCKERS)


FAILED = _case(False, 14.05)
EXPIRED = _case(True, 14.55)
FOUR = _case(False, 15.05, four=True)


def _fight(report, rows, case, hold, shield, stand):
    groups = [g for g in report["reinforcements"] if hold["start"] <= g["time"] < hold["end"]]
    casts = [a for a in report["simulatedActions"] if hold["start"] <= a["time"] < hold["end"]]
    start, clear = stand["time"], stand["clearedAt"]
    reason = "emergency-expired" if case["emergency_response"] else "emergency-health-loss"
    require(shield["reason"] == "recovery-unconfirmed" and stand["reason"] == reason
            and start < clear <= stand["deadline"] <= start+5.5
            and not rows[clear]["combat"] and rows[clear]["health"] == stand["healthAtClear"]
            and all(s["xyz"] == stand["xyz"] and not s["movement"] and s["released"]
                    for t, s in rows.items() if start <= t <= clear),
            "unverified emergency or moving during last stand")
    require(len(groups) == len(case["late_delays"])
            and len(casts) == math.ceil(case["hostiles"]/2)*case["waves_per_fight"]+len(groups)
            and all(b["time"]-a["time"] >= .999999 for a, b in pairwise(casts))
            and all(rows[a["time"]]["released"] for a in casts), "missing wave or unsafe cast")
    previous = start
    for ordinal, (group, delay) in enumerate(zip(groups, case["late_delays"]), 1):
        t = group["time"]
        size = case["late_counts"][ordinal-1] if "late_counts" in case else case["late_hostiles"]
        require(abs(t-start-delay) < 1e-8 and group["ordinal"] == ordinal
                and group["deadline"] == stand["deadline"] and t < clear
                and group["before"] == rows[t]["health"] > group["reserve"]
                and group["reserve"]*4 > group["maximum"], "invalid reserve or shifted deadline")
        require(rows[t]["lastStand"] and not rows[t]["ability"]
                and group["count"] == rows[t]["reinforced"] == size
                and group["remaining"] == rows[t]["hostilesLeft"] == size+stand["remaining"]
                and (ordinal == 1 or any(previous < a["time"] < t and a["remaining"] == stand["remaining"]
                                         for a in casts)), "unverified progress between waves")
        previous = t
    # A late wave can take priority over an earlier survivor. Reconcile
    # individual targets instead of relying on a particular cast order.
    waves = {w["encounter"]: w for w in report["waves"] if hold["start"] <= w["time"] < hold["end"]}
    remaining = {f"{token}-{i}" for token, wave in waves.items() for i in range(wave["count"])}
    require(len(waves) == case["waves_per_fight"]+len(groups)
            and all(g["encounter"] in waves and waves[g["encounter"]]["time"] == g["time"]
                    and waves[g["encounter"]]["count"] == g["count"] for g in groups), "missing late wave")
    for cast in casts:
        targets = set(cast["targets"])
        token = cast["encounter"]
        require(token in waves and waves[token]["time"] <= cast["time"]
                and 1 <= len(targets) == len(cast["targets"]) <= 2 and targets <= remaining
                and all(name.rsplit("-", 1)[0] == token for name in targets)
                and cast["attackers"]-cast["remaining"] == len(targets), "unverified targets")
        remaining -= targets
    require(not remaining and casts[-1]["remaining"] == 0, "group left behind")


def _path(samples, surface, blockers):
    require(all(radius == .70 for _, _, radius in blockers), "unexpected barrier radius")
    margin = math.inf
    crossings = []
    for a, b in pairwise(samples):
        p, q = a["xyz"], b["xyz"]
        d = 6*a["forwardSeconds"]
        z = math.radians(a["yaw"]+a["turnDegrees"]/2)
        expected = p[0]-d*math.sin(z), p[2]+d*math.cos(z)
        require(math.dist(expected, q[::2]) < 1e-7 and bool(d) == ("W" in a["movement"]),
                "uncommanded motion")
        if d:
            surface.validate_sweep(p, q)
            margin = min(margin, min(_margin(p, q, disk) for disk in blockers))
            for i in range(8):
                x = 7195-7*i-3.5
                if q[0] < x <= p[0]:
                    crossings.append((i, p[2]))
    require([i for i, _ in crossings] == list(range(8))
            and all(abs(z-BENDS[2*i][1]) <= 3.1 for i, z in crossings),
            "skipped or reversed switchback")
    require(margin > 0, "clipped buffer")
    return round(margin+.1, 6)


def _turns(report, rows, join, *, clipped):
    exits, passed = join["turnExits"], join["passedTurns"]
    events = [e for e in report["events"] if e["state"] == "switchback"]
    require(len(exits) == len(passed) == len(events) == 8
            and all(type(i) is int and 0 < i < len(join["guides"])-1 for i in exits)
            and all(a < b for a, b in pairwise(exits)), "invalid turn exit order")
    for i, (index, tick, e) in enumerate(zip(exits, passed, events), 1):
        point = join["guides"][index]
        x, z = BENDS[2*i-1]
        if clipped:
            # A one-unit parallel shoulder at a 45-degree corner meets
            # the next lane tan(22.5 degrees) before the clipped endpoint.
            side = 1 if i%2 else -1
            expected = (x-side, z+1.5*side-(math.sqrt(2)-1))
        else:
            expected = (x-1, z) if i%2 else (x+1, z-1)
        observed = next((t for t, s in rows.items() if math.dist(s["xyz"][::2], expected) <= .01), None)
        require(math.dist(expected, point[::2]) < 1e-6 and tick == observed == e["time"]
                and e["turn"] == i and e["total"] == 8 and e["returnIndex"] == 0
                and e["xyz"] == rows[tick]["xyz"] and abs(e["xyz"][1]-point[1]) <= .10
                and rows[tick]["turnsPassed"] == i, "unmeasured turn exit")
    for state, key in (("detour-paused", "start"), ("detour-resumed", "end")):
        events = [e for e in report["events"] if e["state"] == state]
        require(len(events) == 4, "missing detour interruption")
        for i, (e, hold) in enumerate(zip(events, report["holds"])):
            t = e["time"]
            require(t == hold[key] and e["total"] == 8 and e["returnIndex"] == 0
                    and e["turnsPassed"] == rows[t]["turnsPassed"] == 2*i == sum(p <= t for p in passed)
                    and e["xyz"] == rows[t]["xyz"], "lost turn progress through combat")


def _verify(report, case, surface, *, stops=(17, 18), clipped=False):
    _safe(report)
    if case.get("ambush_on_detour"):
        events = [e for e in report["events"] if e["state"] == "ambush"]
        require(report["detourAmbushes"] == 4 and [e["turnsPassed"] for e in events] == [0, 2, 4, 6],
                "unverified detour ambush")
        attacks = [e["time"] for e in events]
        require(attacks == [h["start"] for h in report["holds"][:-1]], "misplaced detour ambush")
    else:
        attacks = case["attack_at"]
    count = len(attacks)+1
    require(report["status"] == "arrived" and report["settledStops"] == list(stops)
            and not report["unusedAttacks"] and not report["unusedWaves"]
            and report["recoveries"] == report["resumes"] == len(report["holds"]) == count
            and len(report["lastStands"]) == len(report["emergencies"]) == count
            and len(report["reinforcements"]) == count*len(case["late_delays"]),
            "incomplete patrol")
    rows = {s["time"]: s for s in report["samples"]}
    for hold, shield, stand in zip(report["holds"], report["emergencies"], report["lastStands"]):
        _fight(report, rows, case, hold, shield, stand)
    require(len(report["rejoins"]) == 1, "expected a single continuous detour")
    join = report["rejoins"][0]
    end = rows[join["settledAt"]]
    require(join["tight"] and join["reroute"] and join["switchbacks"] == 8
            and join["bends"] == (32 if clipped else 16)
            and end["pointIndex"] == join["pointIndex"] == stops[0] and end["released"]
            and not end["movement"] and math.dist(end["xyz"][::2], join["anchor"][::2]) <= .05,
            "incomplete switchback return")
    for t in attacks:
        require(join["time"] < t < join["settledAt"] and "W" in rows[round(t-.05, 2)]["movement"]
                and rows[t]["combat"] and rows[t]["pointIndex"] == stops[0], "missed mid-detour attack")
    _turns(report, rows, join, clipped=clipped)
    if case.get("ambush_on_detour"):
        starts = [join["time"], *join["passedTurns"][1:6:2]]
        for since, attack in zip(starts, attacks):
            first_step = next((b["time"] for a, b in pairwise(report["samples"])
                               if a["time"] >= since and "W" in a["movement"]
                               and math.dist(a["xyz"][::2], b["xyz"][::2]) > 1e-6), None)
            require(first_step == attack, "ambush did not follow the first measured step")
    margin = _path(report["samples"], surface, case["blockers"])
    return dict(seconds=report["elapsedSeconds"], minHP=report["minimumHealth"],
                strikes=len(report["simulatedActions"]), reinforced=len(report["reinforcements"]),
                advanceXZ=round(join["advanceXZ"], 2), marginOverPointSix=margin,
                minimumReserve=min(g["reserve"] for g in report["reinforcements"]))


def check(folder):
    data = _map(folder)
    require(data["alternatingTriangles"], "verified terrain required")
    surface = RouteSurface(data)
    document = plan(data, surface)
    raw = route_plan.dumps_plan(document).encode()

    def run(case, payload=raw):
        return plan_rehearsal.rehearse_bytes(
            payload, bridge_bounds=surface.bridge_bounds,
            height_at=surface.height_at, surface_profile=surface.profile,
            validate_sweep=surface.validate_sweep, **{"scenario": "recovered", **case})

    require(run({})["status"] == "arrived", "plain patrol failed")
    four = run(FOUR)
    stops = (17, len(document["points"])-1)
    results = dict(failed=_verify(run(FAILED), FAILED, surface, stops=stops),
                   expired=_verify(run(EXPIRED), EXPIRED, surface, stops=stops),
                   four=_verify(four, FOUR, surface, stops=stops))
    # The same mapped road with extra guides must reach every exit at
    # the same time. Keep the dense version in memory for this comparison.
    sampled = dense(document, surface)
    stops = [i for i, p in enumerate(sampled["points"]) if p["kind"] != "guide"]
    replay = run(FOUR, route_plan.dumps_plan(sampled).encode())
    proof = _verify(replay, FOUR, surface, stops=stops)
    require(proof == results["four"]
            and replay["rejoins"][0]["passedTurns"] == four["rejoins"][0]["passedTurns"],
            "extra guides changed the measured detour")
    results["densePoints"] = len(sampled["points"])
    for narrow in (False, True):
        clipped, case = rounded_trial(document, surface, narrow=narrow)
        payload = route_plan.dumps_plan(clipped).encode()
        require(run({}, payload)["status"] == "arrived", "plain rounded patrol failed")
        report = run(case, payload)
        if narrow:
            _safe(report)
            require(report["status"] == "blocked" and report["reason"] == "mapped obstacle rehearsal barrier"
                    and not report["settledStops"] and not report["rejoins"]
                    and not report["detourAmbushes"] and not report["simulatedActions"],
                    "entered a collapsed shoulder")
            results["narrow"] = report["reason"]
        else:
            results["rounded"] = _verify(report, case, surface, stops=(33, len(clipped["points"])-1), clipped=True)
    for key, case, count, reason in (
            ("withoutRepeat", dict(FOUR, repeated=False), 1, "last-stand-reinforced"),
            ("overCapacity", dict(FOUR, late_delays=FOUR["late_delays"]+(4.25,)), 4, "last-stand-reinforced"),
            ("noProgress", dict(FAILED, late_delays=(.4, .45)), 1, "last-stand-no-progress"),
            ("lowReserve", dict(FAILED, late_delays=(.4, 1.4, 2.4)), 2, "last-stand-health")):
        refusal = run(case)
        _negative(refusal, "stopped", reason)
        require(len(refusal["reinforcements"]) == count and not refusal["settledStops"]
                and "settledAt" not in refusal["rejoins"][0], "unsafe restart")
        results[key] = reason
    sealed = run(dict(FAILED, blockers=(*BLOCKERS, (7140, 3044, 3.))))
    _safe(sealed)
    require(sealed["status"] == "blocked" and sealed["reason"] == "mapped obstacle rehearsal barrier"
            and not sealed["rejoins"] and not sealed["settledStops"] and not sealed["resumes"]
            and not sealed["samples"][-1]["movement"], "entered a sealed detour")
    target = folder / (NAME + (" - tree bypass" if data.get("treeMesh") else "") + ".route.json")
    if target.exists():
        require(target.read_bytes() == raw, f"preserving existing edit at {target}")
    else:
        route_plan.save_plan(target, document)
    return dict(results, sealed=sealed["reason"], path=str(target), executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(check(FOLDER), indent=2))
