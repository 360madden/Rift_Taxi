"""Extend the private Silver Landing patrol across the bridge and back.

Run python -B -m scripts.plan_bridge_patrol after packing terrain, deck and
structural layers. All movement and combat stay inside the rehearsal.
"""
from itertools import pairwise
import json
import math
from pathlib import Path

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_editor import _map, bridge_plan
from rift_taxi.route_surface import RouteSurface
from scripts import plan_watch_patrol as watch


ATTACKS = (*watch.ATTACKS, 167, 180, 197, 209)


def build(folder):
    base = watch.build(folder)
    plan = route_plan.loads_plan(Path(base["path"]).read_bytes())
    data = _map(folder)
    if not data["bridgeMesh"] or not data["deck"]:
        raise ValueError("pack the bridge mesh and deck before rehearsing")
    surface = RouteSurface(data)
    west, crest, east = bridge_plan(data, surface)["points"]
    plan["name"] = "Silver Landing and Guardian Bridge"
    points = plan["points"]
    points[-1:] = [
        dict(west, kind="hard_stop", action="fight", radius=5),
        crest,
        dict(east, kind="hard_stop", action="fight", radius=5),
        dict(crest, name="Return over arch"),
        dict(west, name="Western landing", kind="destination"),
    ]
    raw = route_plan.dumps_plan(plan).encode()
    run = plan_rehearsal.rehearse_bytes(
        raw, scenario="recovered", attack_at=ATTACKS, surface_profile=surface.profile,
        height_at=surface.height_at, validate_sweep=surface.validate_sweep)
    strikes = run["simulatedActions"]
    count = len(ATTACKS)+sum(p["action"] == "fight" for p in points)
    a, b = data["deck"]["center"][0], data["deck"]["center"][-1]
    slope = (b[2]-a[2])/(b[0]-a[0])
    deviation = max((abs(z-a[2]-slope*(x-a[0])) for x,y,z in
                    (s["xyz"] for s in run["samples"]) if a[0] <= x <= b[0]), default=math.inf)
    on_deck = [s for s in strikes if a[0] <= s["xyz"][0] <= b[0]]
    if (run["status"] != "arrived" or run["unusedAttacks"] or not run["releasedAtEnd"]
            or run["settledStops"] != run["requiredStops"] or deviation > .12
            or not len(strikes) == run["recoveries"] == run["resumes"] == count
            or len(on_deck) != 4 or any(s["movement"] and (s["combat"] or s["health"] < 100)
                                       for s in run["samples"])):
        raise ValueError(f"bridge patrol failed ({run['reason']})")
    target = folder / "Bridge patrol.route.json"
    if not target.exists():
        route_plan.save_plan(target, plan)
    elif target.read_bytes() != raw:
        raise ValueError(f"preserving an existing edit at {target}")
    length = sum(math.dist(p["xyz"][::2],q["xyz"][::2]) for p,q in pairwise(points))
    return dict(path=str(target), distanceXZ=length, maximumRidgeOffset=deviation,
                recoveries=count, onDeck=len(on_deck), seconds=run["elapsedSeconds"],
                attackAt=ATTACKS, executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(build(watch.ROOT / "artifacts" / "route-planner"), indent=2))
