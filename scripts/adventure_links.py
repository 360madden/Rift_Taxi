"""Join checked adjacent survey trails into offline three-hub examples.

links(data, surface, trails) consumes the planner's current in-memory map
and the results of adventure_trails.plans. Each returned tuple holds an
editable travel plan and the same XYZ with one optional simulated fight.
Both directions must pass both rehearsals. No file writes, game access,
portal travel, live movement or binding to real quests is involved.
"""
from __future__ import annotations

import hashlib
import math

from rift_taxi import route_plan
from rift_taxi.contracts import TraceError
from scripts import adventure_trails, prototype_run


def _pair(data, surface, rows, choices, first):
    """Recognize one generated trail and its exact independently checked reverse.

    Do not infer a link from zone text or two nearby landmarks. Rebuilding
    the expected pair verifies original hub order, offsets, labels, heights,
    map identity, no preexisting actions and the entire reverse geometry.
    """
    matches = []
    for doc in choices:
        path = [p["xyz"][::2] for p in doc["points"]]
        try:
            forward, reverse = adventure_trails._documents(
                data, surface, rows, first, first+1, path, wide=True)
        except TraceError:
            continue
        if forward == doc and reverse in choices:
            matches.append((forward, reverse))
    return matches[0] if len(matches) == 1 else None


def _variants(before, after):
    """Keep the shared stop exactly once, preserving every source XYZ.

    The ordinary trip treats the middle point as a pass-through guide.
    Only the explicit fight variant can require settling there. Avoid
    abbreviating a long approach name into an apparent exact endpoint.
    """
    middle = len(before["points"])-1
    points = before["points"][:-1] + after["points"]
    via = points[middle]["name"]
    title = f"{points[0]['name']} to {points[-1]['name']} via {via}"
    if len(title+" (fight)") > route_plan.MAX_TEXT:
        # Keep both directions distinguishable even when all three pins
        # require offsets. The individual point labels remain unchanged.
        title = title.replace(" nearby trail (", " (").replace(" approach (", " (")
    travel = route_plan.validate_plan(dict(before, name=title, points=points))
    points[middle] = dict(points[middle], kind="hard_stop", action="fight", radius=4)
    fight = route_plan.validate_plan(dict(
        travel, name=title+" (fight)", points=points, intent="travel_and_defend"))
    return travel, fight


def _passed(data, surface, doc, *, footprints=False):
    """Rehearse the whole trip, including the turn or restart at the join."""
    raw = route_plan.dumps_plan(doc).encode()
    model = prototype_run.run(raw, data, surface=surface)["model"]
    stops = [i for i, p in enumerate(doc["points"]) if p["kind"] == "hard_stop"]
    destination = len(doc["points"])-1
    return (model["status"] == "arrived" and model["classification"] == "OFFLINE_MODEL_ONLY"
            and model["planSha256"] == hashlib.sha256(raw).hexdigest()
            and model["surfaceModel"] and model["releasedAtEnd"] and model["lastObservedRelease"]
            and model.get("adventureSha256") == data["adventureSha256"]
            and model.get("regionSha256") == data.get("regionSha256")
            and model.get("linkSha256") == data.get("linkSha256")
            and model.get("linkOutlineSha256") == data.get("linkOutlineSha256")
            and model.get("outlineSha256") == data.get("outlineSha256")
            and model.get("hubSha256") == data.get("hubSha256")
            and model.get("hubOutlineSha256") == data.get("hubOutlineSha256")
            and model.get("passageSha256") == data.get("passageSha256")
            and model.get("passageOutlineSha256") == data.get("passageOutlineSha256")
            and model["requiredStops"] == model["settledStops"] == [*stops, destination]
            and model["resumes"] == len(stops)
            and [a["pointIndex"] for a in model["simulatedActions"]] == stops
            and not model["gameInputSent"] and not model["executionEligible"] and not model["rejoins"]
            and model["samples"] and math.dist(model["samples"][-1]["xyz"][::2],
                                               doc["points"][-1]["xyz"][::2]) <= .300001
            and (not footprints or adventure_trails._footprint_failure(surface, doc, model) is None))


def links(data, surface, trails, *, footprints=False):
    """Return (travel, fight) tuples, forward then reverse for each accepted chain."""
    if not trails or not data.get("adventureSha256") or not surface.matches(data):
        return []
    try:
        zones = adventure_trails._targets(data)
        candidates = [route_plan.validate_plan(doc) for doc in trails]
    except (KeyError, TypeError, ValueError):
        return []
    result = []
    # A survey can offer a second chain in a zone. Do not merge its
    # similarly named endpoints into the original chain, or suppress
    # independent examples if the optional source is unavailable.
    groups = [(zone, rows, False) for zone, rows in zones.items()]
    if data.get("linkSha256"):
        try:
            extra = adventure_trails._additional(data)
            for zone, rows in extra.items():
                groups.append((zone, rows, True))
                # A new pair can also start at the last pin of the
                # original chain. Test the last original leg followed by
                # that continuation, with no inferred link between pins.
                earlier = zones[zone]
                if len(rows) == 2 and rows[0] == earlier[-1]:
                    groups.append((zone, [earlier[-2], *rows], True))
        except (KeyError, TypeError, ValueError):
            pass
    for zone, rows, linked in groups:
        if len(rows) != 3 or any(p["kind"] != "questhub" for p in rows):
            continue  # Includes map-only city portals.
        try:
            adventure_trails._binding(data, rows, linked=linked)
            choices = [doc for doc in candidates if doc["zone"] == zone]
            ab = _pair(data, surface, rows, choices, 0)
            bc = _pair(data, surface, rows, choices, 1)
            if not ab or not bc:
                continue
            # Two approaches to the same hub can be on opposite sides
            # of a river. Never insert an unexamined chord between them.
            middle, continuation = ab[0]["points"][-1], bc[0]["points"][0]
            if middle["xyz"] != continuation["xyz"] or middle["name"] != continuation["name"]:
                continue
            both = [_variants(ab[0], bc[0]), _variants(bc[1], ab[1])]
            if all(_passed(data, surface, doc, footprints=footprints) for pair in both for doc in pair):
                result.extend(both)
        except TraceError:
            continue
    return result
