"""Precompute reversible trip-picker connections for the private offline map.

plans(data, surface, crossing, starter=...) reuses the generated hub crossing
and optional Silverwood patrol. Each direction earns its own controller check
at page build time. Return only editable travel documents, never traces,
live clearance or authorization. No file access, game input or runtime search.
"""
from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.contracts import TraceError
from scripts.zone_crossing import _HUBS


def _matching(doc, data, name):
    """Accept only the named built-in route bound to this terrain snapshot."""
    if (not isinstance(doc, dict) or doc.get("name") != name or doc.get("mapId") != data["mapId"]
            or doc.get("mapSha256") != data["mapSha256"]):
        return []
    try:
        return route_plan.validate_plan(doc)["points"]
    except TraceError:
        return []


def _paths(data, surface, crossing, starter):
    """Yield a few useful links, keeping the ridge's exact source XYZ.

    A portal and approximate zone center share the name Sanctum. Neither
    is a substitute for the quest hub on the supported city approach.
    """
    points = _matching(crossing, data, "Silver Landing to Sanctum")
    hubs = []
    for identity in _HUBS:
        matches = [p for p in data.get("places", ())
                   if p["kind"] == "questhub" and not p.get("approximate")
                   and (p["name"], p["zone"], p.get("zoneId")) == identity]
        if len(matches) != 1:
            return
        pin = matches[0]
        hubs.append((pin["name"], [pin["x"], pin["z"]]))
    if (len(points) < 6 or [p["name"] for p in points[-4:-1]] !=
            ["West bank", "Guardian arch", "East bank"]
            or [(p["name"], p["xyz"][::2]) for p in (points[0], points[-5], points[-1])] != hubs):
        return

    approach, watch, bridge = points[:-5], points[-5], points[-4:]
    patrol = _matching(starter, data, "Silverwood patrol")
    practice = [p["name"] for p in patrol] == [
        "West trail", "Approach", "North bend", "Guard post", "Low road", "East bend", "Lookout"]
    # Starting the descent at the Watch gives a different steering line
    # than arriving there from the bridge. Pass through the western bend
    # to stay on the supported face, even without the optional patrol.
    west = patrol[0] if practice else dict(name="West trail", xyz=[7151, surface.height_at(7151, 3056), 3056])
    yield [*approach, west, watch], "Silverwood", ""
    yield [watch, *bridge], crossing["zone"], ""
    yield points, crossing["zone"], " (travel)"
    if practice:
        yield [*approach, west], "Silverwood", ""
        yield [patrol[3], *bridge], crossing["zone"], ""
        yield [patrol[-1], *bridge], crossing["zone"], ""


def _checked(crossing, path, zone, suffix, surface):
    """A connector must work without a fight, unshown detour or guide stop."""
    # Copy every XYZ list so the picker can edit one trip without mutating
    # its reverse, the practice fight, or the longer combat example.
    points = [dict(name=p["name"], xyz=list(p["xyz"]), kind="guide", action="travel", radius=None)
              for p in path]
    points[-1]["kind"] = "destination"
    name = f"{points[0]['name']} to {points[-1]['name']}{suffix}"
    doc = dict(crossing, name=name, zone=zone, intent="travel", points=points)
    try:
        result = plan_rehearsal.rehearse_bytes(
            route_plan.dumps_plan(doc).encode(), scenario="recovered",
            surface_profile=surface.profile, height_at=surface.height_at,
            validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds)
    except TraceError:
        return None
    if (result["status"] == "arrived" and result["releasedAtEnd"]
            and result["requiredStops"] == result["settledStops"] == [len(points) - 1]
            and not result["simulatedActions"] and not result["rejoins"]
            and not result["gameInputSent"] and not result["executionEligible"]):
        return doc
    return None


def plans(data, surface, crossing, *, starter=None):
    """Return forward then reverse for each pair, omitting failed directions."""
    if (data.get("mapId") != "telara-world" or not data.get("mapSha256")
            or data.get("alternatingTriangles") is not True or not data.get("deck")
            or not data.get("bridgeMesh") or not surface.bridge_bounds):
        return []
    if starter is None:
        starter = data.get("initial")
    routes = []
    for path, zone, suffix in _paths(data, surface, crossing, starter):
        for direction in (path, path[::-1]):
            doc = _checked(crossing, direction, zone, suffix, surface)
            if doc:
                routes.append(doc)
    return routes
