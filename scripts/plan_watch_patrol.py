"""Build a private, offline Watch patrol with python scripts/plan_watch_patrol.py.

Uses the editor's local extended terrain and map. Rehearses before saving,
leaves an existing edit intact and never qualifies a route for execution.
"""

from heapq import heappop, heappush
from itertools import groupby, pairwise
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from rift_taxi import plan_rehearsal, route_plan
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface


START, TURN, END = (7190, 3050), (6954, 3260), (7218, 3050)
FIGHTS = {(7080, 3136): "Southwest clearing", TURN: "Silver Landing approach",
          (7142, 3064): "Watch trail"}
ATTACKS = (4., 18., 42., 63., 85., 100., 120.)
MOVES = ((2, 0), (2, 2), (0, 2), (-2, 2), (-2, 0), (-2, -2), (0, -2), (2, -2))


def _boxes(features):
    """Conservatively avoid every mapped outline, including the bridge."""
    for feature in features:
        x, z = zip(*feature["polygon"])
        yield min(x)-1.5, min(z)-1.5, max(x)+1.5, max(z)+1.5


def _walkable(grid, boxes):
    """Cost at a vertex is the steepest gradient over all adjoining cells."""
    if grid["step"] != 2:
        raise ValueError("expected two-unit Watch terrain")
    heights, w = grid["heights"], grid["cols"]
    holes = set(grid.get("invalidCells", ()))
    grades = {}
    for j in range(grid["rows"]-1):
        z = grid["zMin"] + 2*j
        for i in range(w-1):
            x = grid["xMin"] + 2*i
            if x > END[0]:
                break
            a, b, c, d = (heights[j*w+i+k] for k in (0, 1, w, w+1))
            if j*(w-1)+i in holes or None in (a, b, c, d):
                grade = math.inf
            elif (i+j) % 2:
                grade = max(math.hypot(b-a, c-a), math.hypot(c-d, b-d)) / 2
            else:
                grade = max(math.hypot(b-a, d-b), math.hypot(c-a, d-c)) / 2
            for p in ((x, z), (x+2, z), (x, z+2), (x+2, z+2)):
                grades[p] = max(grades.get(p, 0.), grade)
    for left, low, right, high in boxes:
        for x in range(math.ceil(left/2)*2, math.floor(right)+1, 2):
            for z in range(math.ceil(low/2)*2, math.floor(high)+1, 2):
                grades.pop((x, z), None)
    # Reserve 10 percentage points for cornering in the actual rehearsal.
    return {p: g for p, g in grades.items() if g <= .4 and p[0] <= END[0]}


def _path(grades, start, end, avoid=()):
    """A* on vertex and arrival direction, favoring open, gentle turns."""
    if start not in grades or end not in grades:
        raise ValueError("blocked patrol anchor")
    costs = {}
    for (x, z), grade in grades.items():
        missing = sum((x+i, z+j) not in grades for i, j in MOVES)
        costs[x, z] = 1 + .16*missing + 1.1*grade + (2 if (x, z) in avoid else 0)
    queue = [(math.dist(start, end), 0., start, -1)]
    prev, best = {(start, -1): None}, {(start, -1): 0.}
    while queue:
        _, cost, p, direction = heappop(queue)
        state = p, direction
        if best[state] < cost:
            continue
        if p == end:
            path = []
            while state is not None:
                path.append(state[0])
                state = prev[state]
            return path[::-1]
        x, z = p
        for k, (dx, dz) in enumerate(MOVES):
            q = x+dx, z+dz
            # Both orthogonal neighbors must also be open on a diagonal.
            if q not in grades or (x+dx, z) not in grades or (x, z+dz) not in grades:
                continue
            turn = min((direction-k) % 8, (k-direction) % 8) if direction >= 0 else 0
            new = cost + math.hypot(dx, dz)*costs[q] + 2.5*turn**2
            if new < best.get((q, k), math.inf):
                best[q, k], prev[q, k] = new, state
                heappush(queue, (new+math.dist(q, end), new, q, k))
    raise ValueError("no connected patrol path")


def _plan(data, surface, boxes):
    grades = _walkable(data["terrain"][0], boxes)
    out = _path(grades, START, TURN)
    # Prefer a distinct return, allowing overlap where the approach narrows.
    offsets = range(-6, 7, 2)
    near = {(x+i, z+j) for x, z in out for i in offsets for j in offsets}
    path = out + _path(grades, TURN, END, near)[1:]
    names = {START: "Sanctum Watch road", **FIGHTS, END: "Bridge approach"}
    points = []
    for i, (x, z) in enumerate(path):
        fight = (x, z) in FIGHTS
        if (x, z) not in names:
            a, b = path[i-1], path[i+1]
            if a[0]+b[0] == 2*x and a[1]+b[1] == 2*z:
                continue
        points.append(dict(name=names.get((x, z), f"Guide {len(points)}"),
                           kind="destination" if (x, z) == END else "hard_stop" if fight else "guide",
                           action="fight" if fight else "travel", radius=4 if fight else None,
                           xyz=[x, surface.terrain(x, z), z]))
    if [p["name"] for p in points if p["action"] == "fight"] != list(FIGHTS.values()):
        raise ValueError("patrol missed a planned fight")
    return route_plan.validate_plan(dict(
        schema="taxi.route-plan/1", name="Silver Landing patrol", zone="Silverwood",
        mapId=data["mapId"], mapSha256=data["mapSha256"], intent="travel_and_defend",
        axisOrder=["x", "y", "z"], upAxis="y", points=points,
        requiresFreshQualification=True, executionEligible=False))


def _audit(surface, boxes, positions):
    """Check the full sweep of every terrain chord, including corner cuts."""
    profile = surface.profile([p for p, _ in groupby(positions)])
    if len(profile) < 2 or any(p[0] > END[0] for p in profile):
        raise ValueError("expected a patrol west of the bridge")
    distance = peak = 0.
    for (x, y, z), (u, v, w) in pairwise(profile):
        left, right = sorted((x, u))
        low, high = sorted((z, w))
        if any(a <= right and c >= left and b <= high and d >= low for a, b, c, d in boxes):
            raise ValueError("patrol near a projected feature")
        run = math.hypot(u-x, w-z)
        if run <= 0 or abs(v-y) > .5*run:
            raise ValueError("patrol grade outside limits")
        distance += run
        peak = max(peak, abs(v-y)/run)
    return dict(distance=round(distance, 3), maxGrade=round(peak, 5))


def build(folder):
    data = _map(folder)
    if not data["alternatingTriangles"] or not (folder / "geometry-extended.json").is_file():
        raise ValueError("verified extended Watch geometry is required")
    surface, boxes = RouteSurface(data), list(_boxes(data["features"]))
    plan = _plan(data, surface, boxes)
    planned = _audit(surface, boxes, (p["xyz"] for p in plan["points"]))
    raw = route_plan.dumps_plan(plan).encode("utf-8")
    report = plan_rehearsal.rehearse_bytes(
        raw, scenario="recovered", attack_at=ATTACKS, surface_profile=surface.profile,
        height_at=surface.height_at, validate_sweep=surface.validate_sweep)
    count = len(ATTACKS) + len(FIGHTS)
    actions = report["simulatedActions"]
    fights = [i for i, p in enumerate(plan["points"]) if p["action"] == "fight"]
    if (report["status"] != "arrived" or report["unusedAttacks"] or not report["releasedAtEnd"]
            or report["settledStops"] != [*fights, len(plan["points"])-1]
            or len(actions) != count or [a["pointIndex"] for a in actions if a["planned"]] != fights
            or report["recoveries"] != count or report["resumes"] != count):
        raise ValueError(f"patrol rehearsal incomplete ({report['reason']})")
    driven = _audit(surface, boxes, (s["xyz"] for s in report["samples"]))
    target = folder / (plan["name"] + ".route.json")
    if target.exists():
        if target.read_bytes() != raw:
            raise ValueError(f"preserving an existing edit at {target}")
    else:
        route_plan.save_plan(target, plan)
    return dict(path=str(target), planned=planned, simulated=driven,
                recoveries=count, seconds=report["elapsedSeconds"], executionEligible=False)


if __name__ == "__main__":
    print(json.dumps(build(ROOT / "artifacts" / "route-planner"), indent=2))
