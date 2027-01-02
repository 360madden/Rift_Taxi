"""Join checked adjacent survey trails into offline three-hub examples.

links(data, surface, trails) consumes the planner's current in-memory map
and checked pairs from adventure_trails and adventure_hubs. Each tuple holds an
editable travel plan and the same XYZ with one optional simulated fight.
Both directions must pass both rehearsals. No file writes, game access,
portal travel, live movement or binding to real quests is involved.
"""
from __future__ import annotations

import hashlib
from itertools import combinations, pairwise
import math

from rift_taxi import route_plan
from rift_taxi.contracts import TraceError
from scripts import adventure_hubs, adventure_trails, prototype_run


def _matches(data, surface, rows, choices, first):
    """Recognize generated trails and their exact independently checked reverses.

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
        if forward == doc and choices.count(doc) == choices.count(reverse) == 1:
            matches.append((forward, reverse))
    return matches


def _same_stop(ab, bc):
    """Both position and source label must match even for coincident markers."""
    middle, continuation = ab[0]["points"][-1], bc[0]["points"][0]
    return middle["xyz"] == continuation["xyz"] and middle["name"] == continuation["name"]


def _ordered(data, surface, rows, choices):
    """Keep only a unique exact continuation across two selected hub pairs.

    A closer option can remain available on its own when a different
    approach is the only one shared by a continuous three-stop trip.
    A second possible combination is ambiguous and selects neither.
    """
    first = _matches(data, surface, rows, choices, 0)
    last = _matches(data, surface, rows, choices, 1)
    chains = [(ab, bc) for ab in first for bc in last if _same_stop(ab, bc)]
    return chains[0] if len(chains) == 1 else (None, None)


def _variants(before, after, *, zone=None):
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
    travel = route_plan.validate_plan(dict(before, name=title, points=points, zone=zone or before["zone"]))
    points[middle] = dict(points[middle], kind="hard_stop", action="fight", radius=4)
    fight = route_plan.validate_plan(dict(
        travel, name=title+" (fight)", points=points, intent="travel_and_defend"))
    return travel, fight


def _passed(data, surface, doc, *, footprints=False):
    """Rehearse the whole trip, including the turn or restart at the join."""
    raw = route_plan.dumps_plan(doc).encode()
    model = prototype_run.run(raw, data, surface=surface)["model"]
    stops = [i for i, p in enumerate(doc["points"]) if p["kind"] == "hard_stop"]
    fights = [i for i in stops if doc["points"][i]["action"] == "fight"]
    destination = len(doc["points"])-1
    return (model["status"] == "arrived" and model["classification"] == "OFFLINE_MODEL_ONLY"
            and model["planSha256"] == hashlib.sha256(raw).hexdigest()
            and model["surfaceModel"] and model["releasedAtEnd"] and model["lastObservedRelease"]
            and adventure_trails._survey_matches(data, model)
            and model["requiredStops"] == model["settledStops"] == [*stops, destination]
            and model["resumes"] == len(fights)
            and [a["pointIndex"] for a in model["simulatedActions"]] == fights
            and not model["gameInputSent"] and not model["executionEligible"] and not model["rejoins"]
            and model["samples"] and math.dist(model["samples"][-1]["xyz"][::2],
                                               doc["points"][-1]["xyz"][::2]) <= .300001
            and (not footprints or adventure_trails._footprint_failure(surface, doc, model) is None))


def bridge_links(data, surface, regional, crossing):
    """Add the checked bridge pair to the original Ember Isle itinerary.

    Only the builder supplies crossing, directly from obsidian_approach.
    Preserve mandatory landings in both directions. Settle at the shared
    approach even on travel-only runs so the second leg starts from the
    observed arrival pose. The worker checks the deck and the dry banks.
    """
    if len(crossing) != 2:
        return []
    rows = adventure_trails._targets(data)["Ember Isle"]
    choices = [doc for doc in regional if doc["zone"] == rows[0]["zone"]]
    candidates = [ab for ab in _matches(data, surface, rows, choices, 0)
                  if _same_stop(ab, crossing)]
    if len(candidates) != 1:
        return []
    first, back = candidates[0]
    out, reverse = crossing
    if ([p["xyz"] for p in out["points"]] != [p["xyz"] for p in reversed(reverse["points"])]
            or not _same_stop([reverse], [back])):
        return []
    pairs = []
    for before, after in ((first, out), (reverse, back)):
        travel, fight = _variants(before, after)
        travel["points"][len(before["points"])-1]["kind"] = "hard_stop"
        if not all(_passed(data, surface, doc) for doc in (travel, fight)):
            return []
        pairs.append((travel, fight))
    return pairs


def _zone(a, b):
    """Use ordered zone names for a continuous ground journey across a boundary."""
    return a["zone"] if a["zone"] == b["zone"] else f"{a['zone']} → {b['zone']}"


def _chain_key(rows):
    """Recognize one middle and two end markers, independent of direction."""
    a, b, c = ((p["zoneId"], p["name"]) for p in rows)
    return b, frozenset((a, c))


def _chain(data, surface, rows, ab, bc, footprints):
    """Check the exact same approach and four whole-route outcomes at a join."""
    a, b, c = rows
    if not ab or not bc or a == c or b["zone"] not in (a["zone"], c["zone"]):
        return []
    # Two approaches to the same hub can be on opposite sides of a
    # river. Never insert an unexamined chord or imply a transfer.
    if not _same_stop(ab, bc):
        return []
    both = [_variants(ab[0], bc[0], zone=_zone(a, c)), _variants(bc[1], ab[1], zone=_zone(c, a))]
    if all(_passed(data, surface, doc, footprints=footprints) for pair in both for doc in pair):
        return both
    return []


def _island_groups(data, zones):
    """Keep the original exercise and offer only its surveyed continuation.

    The final hub can change only where the original first leg and a
    selected island pair meet. The two checked documents must still share
    the actual stop, including any approach offset.
    """
    if not data.get("islandSha256"):
        return []
    from scripts import island_targets

    try:
        pairs = adventure_hubs._passage_pairs(data, island=True)
        return [[a, b, c] for a, b, c in island_targets.groups(data["places"])
                if [a, b] == list(zones[a["zone"]][:2]) and [b, c] in pairs]
    except (TraceError, ValueError, KeyError, TypeError):
        return []


def _network(data, surface, candidates, groups):
    """Join ordered survey pairs, requiring a hub or passage leg in each new chain.

    Reconstruct the allowed edges from the installed, source-bound lists.
    An editable document with a plausible label alone cannot add an edge.
    A remote trailhead or a portal has no corresponding two-hub pair.
    """
    if not data.get("hubSha256"):
        return
    hubs = adventure_hubs._groups(data)
    pairs = [(a, b, True) for a, b in adventure_hubs._passage_pairs(data)]
    for _, rows, linked in groups:
        try:
            adventure_trails._binding(data, rows, linked=linked)
        except TraceError:
            continue
        pairs.extend((a, b, False) for a, b in pairwise(rows))
    for rows, pending in hubs.values():
        pairs.extend((rows[i], rows[j], True) for i, j in adventure_hubs._partners(rows, pending))

    # Older and newer selections may share an edge. Keep its two exact
    # orientations together and count each undirected edge only once.
    seen, edges = set(), []
    for a, b, fresh in pairs:
        if a["kind"] != "questhub" or b["kind"] != "questhub":
            continue
        key = frozenset((row["zoneId"], row["name"]) for row in (a, b))
        if key in seen:
            continue
        seen.add(key)
        zones = {_zone(a, b), _zone(b, a)}
        choices = [doc for doc in candidates if doc["zone"] in zones]
        matches = _matches(data, surface, [a, b], choices, 0)
        if len(matches) == 1:
            edges.append((a, b, matches[0], fresh))

    # Turn one edge around when needed to put the common source row in
    # the middle. The separately checked reverse is the only reverse used.
    for (a, b, ab, first), (c, d, cd, second) in combinations(edges, 2):
        if not (first or second):
            continue
        if a in (c, d):
            a, b, ab = b, a, ab[::-1]
        if b == d:
            c, d, cd = d, c, cd[::-1]
        if b == c:
            yield [a, b, d], ab, cd


def links(data, surface, trails, *, footprints=False):
    """Return (travel, fight) tuples, forward then reverse for each accepted chain."""
    if not trails or not data.get("adventureSha256") or not surface.matches(data):
        return []
    try:
        zones = adventure_trails._targets(data)
        candidates = [route_plan.validate_plan(doc) for doc in trails]
    except (KeyError, TypeError, ValueError):
        return []
    result, offered = [], set()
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
    islands = _island_groups(data, zones)
    for zone, rows, linked in groups + [(rows[0]["zone"], rows, False) for rows in islands]:
        if len(rows) != 3 or any(p["kind"] != "questhub" for p in rows):
            continue  # Includes map-only city portals.
        try:
            adventure_trails._binding(data, rows, linked=linked)
            choices = [doc for doc in candidates if doc["zone"] == zone]
            ab, bc = _ordered(data, surface, rows, choices)
            if _chain_key(rows) not in offered:
                result.extend(_chain(data, surface, rows, ab, bc, footprints or rows in islands))
                offered.add(_chain_key(rows))
        except TraceError:
            continue
    try:
        for rows, ab, bc in _network(data, surface, candidates, groups):
            try:
                if _chain_key(rows) not in offered:
                    result.extend(_chain(data, surface, rows, ab, bc, footprints))
                    offered.add(_chain_key(rows))
            except TraceError:
                # Two individually valid legs can exceed the combined
                # point, text or rehearsal limit. Do not trim either.
                continue
    except (KeyError, TypeError, ValueError):
        # An unavailable supplementary survey cannot invalidate the
        # independently checked original sequences above.
        pass
    return result
