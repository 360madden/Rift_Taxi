"""Find one defensible starting station on an offline Taxi corridor.

entry_station takes a measured pose and explicit tolerances. It returns only
distance along the route, leaving the original pose for the feedback loop.
No files, live reads, input, route clearance or automatic restart authority.
"""
from __future__ import annotations

from bisect import bisect_right
import math

from .contracts import TraceError
from .corridor_follow import Corridor, _xyz
from .simulation import _bounded_number
from .steering import _xz_distance


def _local_stations(path, xyz):
    """Yield XZ distance minima, excluding extensions beyond the end planes.

    For each straight piece, the unclipped perpendicular projection tells us
    whether distance decreases all the way to the next knot. Emit an interior
    vertex exactly once when both incident pieces project toward it. Simply
    clamping every piece would create spurious candidates at dense terrain
    knots and could admit a pose past the last safe point.
    """
    previous = None
    for i, (start, end) in enumerate(zip(path.points, path.points[1:])):
        a, b = start.xyz, end.xyz
        dx, dz = b[0] - a[0], b[2] - a[2]
        fraction = ((xyz[0] - a[0]) * dx + (xyz[2] - a[2]) * dz) / (dx * dx + dz * dz)
        if 0. < fraction < 1.:
            yield path.arc[i] + fraction * (path.arc[i + 1] - path.arc[i])
        elif fraction == 0. and i == 0:
            yield 0.
        elif previous is not None and previous >= 1. and fraction <= 0.:
            yield path.arc[i]
        previous = fraction
    if previous == 1.:
        yield path.length


def entry_station(path: Corridor, xyz, yaw: float, *,
                  max_lateral: float, max_elevation: float) -> float:
    """Return XZ arc distance in source units or raise TraceError on ambiguity.

    Taxi yaw is in degrees from +Z toward -X. Validate it for the follower,
    but never use it to choose a branch. A stationary actor can face either
    way. Test height at each projected station on the actual terrain profile
    so an overpass can be distinguished from a same-level crossing.
    """
    if not isinstance(path, Corridor):
        raise TraceError("invalid entry corridor")
    xyz = _xyz(xyz)
    _bounded_number(yaw, "entry yaw", -360., 360.)
    lateral = _bounded_number(max_lateral, "entry lateral tolerance", 0., path.width)
    elevation = _bounded_number(max_elevation, "entry elevation tolerance", 0., .10)

    # A short first or last leg may leave a second segment within reach
    # even just past the end plane. Never fall back to that nearby leg.
    for tip, inner in ((path.guides[0], path.guides[1]), (path.guides[-1], path.guides[-2])):
        if _xz_distance(xyz, tip) <= lateral and abs(xyz[1] - tip[1]) <= elevation:
            if sum((xyz[k] - tip[k]) * (inner[k] - tip[k]) for k in (0, 2)) < 0.:
                raise TraceError("pose beyond corridor endpoint")

    matches = []
    for candidate in _local_stations(path, xyz):
        center = path.at(candidate)
        distance = _xz_distance(xyz, center)
        if distance <= lateral and abs(xyz[1] - center[1]) <= elevation:
            matches.append((distance, candidate))
    if not matches:
        raise TraceError("pose outside corridor entry limits")
    if len(matches) == 1:
        return matches[0][1]

    # Inside a bend both legs can have a perpendicular foot. Require a
    # single shared guide corner within the same tolerances. Profile knots
    # refine elevation but do not split a guide into unrelated branches.
    if len(matches) == 2:
        (da, a), (db, b) = matches
        i = bisect_right(path.stations, a)
        if (i < len(path.guides) - 1 and path.stations[i] < b < path.stations[i + 1]
                and not math.isclose(da, db, abs_tol=1e-9)):
            corner = path.guides[i]
            if _xz_distance(xyz, corner) <= lateral and abs(xyz[1] - corner[1]) <= elevation:
                return min(matches)[1]
    # With no prior progress, even a slightly nearer crossing or return
    # leg cannot establish which part of the journey the actor has reached.
    raise TraceError("ambiguous corridor entry")
