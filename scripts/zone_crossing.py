"""Build one editable, offline Silverwood to Sanctum example.

plan(data, surface) consumes the planner's verified map layers in memory.
The three quest hubs come from pack_planner_places. The intermediate XZ
guides are authored here and elevations come from RouteSurface, including
the Guardian Bridge ridge. A simulated encounter can exercise resumption.
No user route, game input, live zone transition or file access is involved.
"""

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_editor import bridge_plan


# These are EnKai world1 marker identities. Sanctum also names a portal
# and an approximate browsing center, neither of which is this endpoint.
_HUBS = (
    ("Silver Landing", "Silverwood", "z0000000CB7B53FD7"),
    ("Sanctum Watch", "Silverwood", "z0000000CB7B53FD7"),
    ("Sanctum", "Sanctum", "z487C9102D2EA79BE"),
)

# The direct line to the Watch climbs a cliff. Follow the lower shore
# east, keep to the south of the fallen tree, climb north, then pass
# west of a mapped boulder. Check both directions. Steering back from
# a last-second detour at the log can otherwise leave supported ground.
_APPROACH = (
    ("Landing bend", 6976, 3274.25),
    ("Beside the house", 6989, 3274.5),
    ("Fallen tree", 6991, 3276),
    ("East turn", 6995, 3276),
    ("Lower shore", 7030, 3254),
    ("Shore bend", 7062, 3218),
    ("Foot of the climb", 7080, 3207),
    ("Upper trail", 7078, 3140),
    ("Watch approach", 7140, 3072),
)


def plan(data, surface):
    """Return a detached route-plan/1 or None when the trip is unavailable.

    Use the same source XYZ, surface profile, swept collision checks and
    recovered encounter as the desktop prototype. Check the whole trip
    before offering it, since supported endpoints can straddle a hole.
    """
    if (data.get("mapId") != "telara-world" or not data.get("mapSha256")
            or data.get("alternatingTriangles") is not True or not data.get("terrain")
            or not data.get("deck") or not data.get("bridgeMesh") or not surface.bridge_bounds):
        return None

    hubs = []
    for identity in _HUBS:
        matches = [p for p in data.get("places", ())
                   if p["kind"] == "questhub" and not p.get("approximate")
                   and (p["name"], p["zone"], p.get("zoneId")) == identity]
        if len(matches) != 1:
            return None
        pin = matches[0]
        hubs.append((pin["name"], pin["x"], pin["z"]))

    # Reuse the ridge calculated from the retained deck, including its
    # exact bank bearings. Only the final hub is the trip destination.
    doc = bridge_plan(data, surface)
    doc["points"][-1]["kind"] = "guide"
    approach = [hubs[0], *_APPROACH, hubs[1]]
    points = [dict(name=name, xyz=[x, surface.height_at(x, z), z],
                   kind="guide", action="travel", radius=None)
              for name, x, z in (*approach, hubs[2])]
    points[1].update(kind="hard_stop", action="fight", radius=4)
    points[-1]["kind"] = "destination"
    points[-1:-1] = doc["points"]
    if any(point["xyz"][1] is None for point in points):
        return None
    doc.update(name="Silver Landing to Sanctum", zone="Silverwood / Sanctum",
               intent="travel_and_defend", points=points)
    result = plan_rehearsal.rehearse_bytes(
        route_plan.dumps_plan(doc).encode(), scenario="recovered",
        surface_profile=surface.profile, height_at=surface.height_at,
        validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds)
    if (result["status"] != "arrived" or result["settledStops"] != [1, len(points) - 1]
            or result["resumes"] != 1 or not result["releasedAtEnd"]):
        return None
    return route_plan.validate_plan(doc)
