"""Read one offline plan or blocked trial on stdin and emit rehearsal JSON.

The desktop editor calls this local process with the private map installed.
Each run is independent. A terrain refusal on a plain plan can lead to
a fresh tighter turn or tree detour, retaining the original blocked report.
Route files and map data are read-only. No live client is involved.
"""
from itertools import pairwise
import json
import math
from pathlib import Path
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from rift_taxi.adventure_layers import SURVEY_KEYS
from rift_taxi.blocked_trial import MAX_BYTES, loads_trial
from rift_taxi.contracts import TraceError, _strict_json
from rift_taxi.plan_rehearsal import rehearse_bytes
from rift_taxi.route_editor import _map
from rift_taxi.route_plan import dumps_plan, loads_plan
from rift_taxi.route_surface import RouteSurface
from rift_taxi.tree_bypass import tree_paths


def _route_issue(model, plan, surface):
    """Locate a refused profile in the span ending at the next mandatory stop.

    The event index is that stop, often many guides past the problem. Only
    inspect a first-frame block. Later movement sweeps, combat and correction
    paths can use the same refusal strings for an entirely different position.
    """
    reason = model["reason"]
    steep = "disconnected or excessively steep elevation profile"
    budget = ("surface profile too long", "invalid-surface-profile")
    if model["status"] != "blocked" or reason not in (
            "unknown-height", "missing-ground", "outside-ground-support",
            "unsupported-surface", "possible-water", "surface leg too long", steep, *budget):
        return None

    event, samples = model["events"][-1], model["samples"]
    start = model["settledStops"][-1] if model["settledStops"] else 0
    end = event["pointIndex"]
    if start >= end or (len(samples) > 1 and samples[-2]["pointIndex"] == end):
        return None

    def issue(kind, index, **details):
        # A bad start has no preceding leg. Focus the first outgoing one.
        to = max(start + 1, index)
        return {"kind": kind, "from": to - 1, "to": to, "pointIndex": index, **details}

    if reason == "unknown-height":
        for index in model["missingHeightIndices"]:
            if start <= index <= end:
                return issue("unknown", index, atWaypoint=True)
        return None

    # SavedRoute builds a new span from the actual settled pose. Preserve
    # that offset and snap only within its same 0.10-unit support tolerance.
    guides = []
    for index in range(start, end + 1):
        x, saved, z = event["xyz"] if index == start else plan["points"][index]["xyz"]
        y = surface.height_at(x, z)
        if y is None:
            if reason in ("missing-ground", "possible-water") and surface.possible_water(x, z):
                return issue("water", index, atWaypoint=True)
            return issue("unknown", index, atWaypoint=True) if reason == "missing-ground" else None
        if saved is None:
            return None
        if abs(y - saved) > .10:
            if reason == "outside-ground-support":
                return issue("height", index, savedY=saved, surfaceY=y)
            return None
        guides.append((x, y, z))

    if reason in ("missing-ground", "outside-ground-support"):
        return None  # No authored point explains this motion refusal.

    # Recheck just the rejected span, one original edge at a time. Retain
    # the shared endpoint once, as in RouteSurface.profile. Never continue
    # beyond the controller's knot budget or run a second simulation.
    count, arc = 1, 0.
    for index, edge in enumerate(pairwise(guides), start + 1):
        try:
            knots = surface.profile(edge)
        except TraceError as error:
            if str(error) == reason:
                if reason == "possible-water":
                    return issue("water", index, atWaypoint=False)
                if reason == "unsupported-surface":
                    return issue("unknown", index, atWaypoint=False)
                if reason in ("surface leg too long", "surface profile too long"):
                    return issue("length", index)
            return None
        count += len(knots) - 1
        if count > 4096:
            return issue("length", index) if reason in budget else None
        if reason == steep:
            # Match Corridor's cumulative XZ station arithmetic, including
            # rounding at the exact 50% boundary. A gap is not a slope.
            for a, b in pairwise(knots):
                previous = arc
                arc += math.hypot(b[0] - a[0], b[2] - a[2])
                span, rise = arc - previous, abs(b[1] - a[1])
                if span < 1e-7:
                    return None
                if rise > .5 * span:
                    return issue("steep", index, grade=rise / span)
    return None


def _try_turns(first, raw, settings):
    """Try a tighter turn after a lateral terrain or mapped obstacle failure.

    Keep the blocked result intact. Never retry wrong authoring heights,
    encounters or an obstacle correction, and never merge observations
    from different attempts. Both passes use the same checked map and
    controller limits. A failed second simulation earns no progress.
    """
    cause = first["reason"]
    if (first["status"] != "blocked" or first.get("routeIssue") or first["rejoins"]
            or not first["releasedAtEnd"] or not first["samples"]
            or (cause not in {"outside-ground-support", "excessive-sweep-grade",
                              "unsupported terrain edge", "possible-water", "bridge-near-ground-trail"}
                and not cause.startswith("mapped obstacle "))):
        return None
    # The previous position is a steering hint only. Restart from the
    # authored start and check each step against the same obstacle mesh.
    last = first["samples"][-1]
    try:
        second = rehearse_bytes(raw, tight_bends=True, turn_hint=(last["pointIndex"], last["xyz"]),
                                **settings)
    except TraceError:
        return None
    if (second["status"] != "arrived" or not second.get("tightBends")
            or second["planSha256"] != first["planSha256"]
            or second["requiredStops"] != first["requiredStops"]
            or second["settledStops"] != first["requiredStops"]
            or not second["releasedAtEnd"] or second["gameInputSent"] or second["executionEligible"]):
        return None
    second["surfaceModel"] = True
    return second


def _try_tree(first, raw, plan, surface, settings):
    """Give a blocked direct trip a fresh departure on the same terrain."""
    # A completed local correction can rejoin before the next trunk or
    # low limb. Keep that whole trace in standardModel. Never restart a
    # correction that failed before settling back on the original leg.
    if (first["status"] != "blocked" or not first["reason"].startswith("mapped obstacle tree ")
            or any("settledAt" not in leg for leg in first["rejoins"])
            or not first["releasedAtEnd"] or first["settledStops"]
            or first.get("routeIssue")):
        return None
    start, end = (point["xyz"] for point in plan["points"])
    for guides in tree_paths(surface, start, end):
        try:
            retry = rehearse_bytes(raw, tree_guides=guides, **settings)
            if retry["status"] == "blocked" and retry["samples"]:
                last = retry["samples"][-1]
                retry = rehearse_bytes(raw, tree_guides=guides, tight_bends=True,
                                       turn_hint=(last["pointIndex"], last["xyz"]), **settings)
            if (retry["status"] != "arrived" or retry["planSha256"] != first["planSha256"]
                    or retry["settledStops"] != first["requiredStops"]
                    or retry["requiredStops"] != first["requiredStops"]
                    or len(retry["rejoins"]) != 1 or "settledAt" not in retry["rejoins"][0]
                    or not retry["releasedAtEnd"] or not retry["lastObservedRelease"]
                    or retry["gameInputSent"] or retry["executionEligible"]):
                continue
            for a, b in pairwise(retry["samples"]):
                surface.validate_footprint(a["xyz"], b["xyz"])
        except TraceError:
            continue
        retry["surfaceModel"] = True
        return retry
    return None


def _profile(player):
    """Validate an offline character label and a half-second strike cadence.

    A shard suffix distinguishes identical names. No account, session ID,
    permissions, positions or quest data can be supplied through a profile.
    """
    if type(player) is not dict or set(player) != {"character","strikeSeconds"}:
        raise TraceError("invalid practice player")
    label, seconds = player["character"], player["strikeSeconds"]
    if (type(label) is not str or not 1 <= len(label) <= 80 or label.count("@") > 1
            or any(not part or part != part.strip() or not part[0].isalnum()
                   for part in label.split("@"))
            or any(c not in " @-'’" and unicodedata.category(c)[0] not in "LMN" for c in label)
            or type(seconds) not in (float,int) or seconds not in (1,1.5,2)):
        raise TraceError("invalid practice character or strike interval")
    return int(seconds * 2)


def _practice(request, data):
    """Build a practice world only after the travel-only rehearsal arrives.

    Regular quests may start partially credited. Inputs cannot supply
    motion samples, mobs, outcomes or subsequent quest updates.
    Rebuild the walking surface from the same pinned local map as run().
    """
    from rift_taxi.adventure_practice import practice
    from rift_taxi.route_plan import validate_plan

    cooldown = _profile(request["player"]) if "player" in request else 2
    fields = set(request) - {"player"}
    regular = request["schema"] == "taxi.quest-practice/1"
    if regular:
        from rift_taxi.regular_quests import mission

        if fields != {"schema","mode","plan","credited"}:
            raise TraceError("invalid quest practice request")
        mission(request["mode"],request["credited"])
    elif (fields != {"schema","mode","plan"}
            or request["mode"] not in ("solo","group","pursuit","pursuit-group","chain","chain-group")):
        raise TraceError("invalid adventure practice request")
    plan = validate_plan(request["plan"])
    if plan["intent"] != "travel" or any(p["action"] != "travel" for p in plan["points"]):
        raise TraceError("practice requires a travel-only plan")
    if data is None:
        data = _route_map(plan)
    zones = {p["zoneId"] for p in data["places"] if p["zone"] == plan["zone"] and p.get("zoneId")}
    if len(zones) != 1 or not data.get("adventureSha256"):
        raise TraceError("expected one surveyed zone")
    surface = RouteSurface(data)
    raw = dumps_plan(plan).encode()
    report = run(raw, data, surface=surface)["model"]
    if (report["status"] != "arrived" or not report["releasedAtEnd"] or not report["lastObservedRelease"]
            or report["gameInputSent"] or report["executionEligible"] or report["simulatedActions"]
            or report["requiredStops"] != report["settledStops"]):
        raise TraceError("incomplete practice trail")

    def clear(a, b):
        # At melee range, reject a swing across a wall, rail or cliff.
        # This is a conservative swept-body test, not a visibility oracle.
        try:
            if a == b:
                surface.validate_motion(a,b)
            else:
                for left,right in pairwise(surface.profile([a,b])):
                    n = max(1, math.ceil(math.dist(left,right)/.25))
                    last = left
                    for i in range(1,n+1):
                        point = tuple(x+(y-x)*i/n for x,y in zip(left,right))
                        surface.validate_motion(last,point)
                        last = point
        except TraceError:
            return False
        return True

    path = [list(sample["xyz"]) for sample in report["samples"]]
    if regular:
        from rift_taxi.adventure_pursuit import pursue_quest

        session = pursue_quest(path, zones.pop(), request["mode"], surface, request["credited"],
                               cooldown=cooldown)
    elif request["mode"] in ("pursuit","pursuit-group","chain","chain-group"):
        from rift_taxi.adventure_pursuit import pursue

        session = pursue(path, zones.pop(), request["mode"], surface, cooldown=cooldown)
    else:
        session = practice(path, zones.pop(), request["mode"], clear, cooldown=cooldown)
    if "player" in request:
        session["player"] = request["player"]
    # Avoid copying the full trajectory twice. Keep map identities for
    # checkedTrace even if a survey changed after the window was opened.
    keys = ("treeSha256", "boundsSha256", "waterReviewY", *SURVEY_KEYS)
    return {"model": dict(session, schema="taxi.practice-result/1", gameInputSent=False,
                          executionEligible=False, worldCollisionVerified=False,
                          **{k:report[k] for k in keys if k in report})}


def _route_map(plan):
    xs = [p["xyz"][0] for p in plan["points"]]
    zs = [p["xyz"][2] for p in plan["points"]]
    return _map(ROOT / "artifacts" / "route-planner", region=(min(xs), min(zs), max(xs), max(zs)))


def run(raw, data=None, *, allow_tight=True, surface=None):
    """Use only validated settings and the editor's pinned local terrain."""
    if type(raw) is not bytes or len(raw) > MAX_BYTES:
        raise TraceError("expected at most 2 MiB of UTF-8 JSON")
    try:
        plan = loads_plan(raw)
    except TraceError:
        if surface is None:
            request = _strict_json(raw, "rehearsal")
            if type(request) is dict and request.get("schema") in (
                    "taxi.adventure-practice/1","taxi.quest-practice/1"):
                return _practice(request, data)
        plan, settings = loads_trial(raw)
        raw = dumps_plan(plan).encode("utf-8")
        # Timed trials compare the same obstacle and combat schedule.
        # A different steering timeline would change that experiment.
        allow_tight = False
    else:
        settings = dict(scenario="recovered")

    if data is None:
        # Select terrain from validated, finite source XZ coordinates.
        # The loader clips away unsupported areas and keeps all objects
        # touching loaded ground, even from an adjoining source file.
        data = _route_map(plan)
    if (data.get("alternatingTriangles") is not True or not data.get("terrain")
            or plan["mapId"] != data.get("mapId") or not plan["mapSha256"]
            or plan["mapSha256"] != data.get("mapSha256")):
        raise TraceError("route does not match the pinned terrain")

    # A development batch can rehearse many plans on the same immutable
    # source snapshot. A route file can never select or replace a surface.
    if surface is None:
        surface = RouteSurface(data)
    elif type(surface) is not RouteSurface or not surface.matches(data):
        raise TraceError("rehearsal surface does not match this map")
    settings.update(surface_profile=surface.profile, height_at=surface.height_at,
                    validate_sweep=surface.validate_motion, bridge_bounds=surface.bridge_bounds)
    repeated = settings.pop("repeated", False)
    counts = settings.pop("late_counts", ())
    result = {"model": rehearse_bytes(raw, repeated=repeated, late_counts=counts, **settings)}
    if repeated and len(settings["late_delays"]) > 1 and settings["late_hostiles"] == 2:
        result["singlePairModel"] = rehearse_bytes(raw, repeated=False, **settings)
    for model in result.values():
        model["surfaceModel"] = True
        issue = _route_issue(model, plan, surface)
        if issue:
            model["routeIssue"] = issue
    if allow_tight:
        retry = None
        if len(plan["points"]) >= 3:
            retry = _try_turns(result["model"], raw, settings)
        elif plan["intent"] == "travel" and data.get("adventureSha256"):
            retry = _try_tree(result["model"], raw, plan, surface, settings)
        if retry:
            result["standardModel"] = result["model"]
            result["model"] = retry
    for layer in ("treeSha256", "boundsSha256", "waterReviewY", *SURVEY_KEYS):
        if data.get(layer) is not None:
            for model in result.values():
                model[layer] = data[layer]
    return result


def main():
    try:
        if len(sys.argv) != 1:
            raise TraceError("expected stdin only")
        result = run(sys.stdin.buffer.read(MAX_BYTES + 1))
        output = json.dumps(result, separators=(",", ":"), allow_nan=False)
    except (OSError, ValueError, TypeError, LookupError, ArithmeticError, RecursionError):
        # Parser errors can contain arbitrary input keys or private paths.
        print("Cannot rehearse this plan or trial on the pinned local map.", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(output.encode("ascii") + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
