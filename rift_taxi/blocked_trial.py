"""Decode an inert obstacle rehearsal attached to a complete Taxi route.

Only the guide ranges, named mode and optional pressure flag come from the
envelope. No path, raw obstacle list, timing or controller options are accepted.
"""

from itertools import pairwise
import math

from .contracts import TraceError, _strict_json
from .route_plan import validate_plan


SCHEMA = "taxi.blocked-trial/1"
MAX_BYTES = 2 << 20
_RANGE = {"firstGuide", "lastGuide"}
_FIELDS = {"schema", "plan", "mode"} | _RANGE
_ALLOWED = _FIELDS | {"extraDamage", "additionalSections"}
# Radius .70 + 1.20 clear travel + 1.00 settlement, rounded up.
_CLEAR = 3.


def _room(a, b, stops):
    """Distance along a chord before first entering any protected circle."""
    dx, dz = b[0]-a[0], b[1]-a[1]
    length = math.hypot(dx, dz)
    ux, uz = dx/length, dz/length
    room = length
    for x, z in stops:
        x, z = x-a[0], z-a[1]
        along, side = x*ux+z*uz, abs(x*uz-z*ux)
        if along > 0 and side < _CLEAR:
            room = min(room, along-math.sqrt(_CLEAR**2-side**2))
    return max(0., room)


def _extend(path, stops):
    """Continue up to six units, including across short intermediate guides."""
    remaining = 6.
    for a, b in pairwise(path):
        length = math.dist(a, b)
        step = min(remaining, _room(a, b, stops))
        if step <= 1e-9:
            break
        if step < length:
            yield tuple(x+(y-x)*step/length for x, y in zip(a, b))
            break
        yield b
        remaining -= step


def _append_barrier(disks, path, stops, first, last):
    selected = path[first:last+1]
    if (any(math.dist(a, s) < _CLEAR for a in selected for s in stops)
            or any(_room(a, b, stops)+1e-9 < math.dist(a, b) for a, b in pairwise(selected))):
        raise TraceError("blocked range too close to the start or a required stop")
    before = list(_extend(path[first::-1], stops))
    line = [*reversed(before), *selected, *_extend(path[last:], stops)]
    if len(disks) >= 512:
        raise TraceError("blocked trial exceeds 512 disks")
    disks.append((*line[0], .70))
    for a, b in pairwise(line):
        steps = math.ceil(math.dist(a, b))
        if len(disks)+steps > 512:
            raise TraceError("blocked trial exceeds 512 disks")
        for i in range(1, steps):
            disks.append((a[0]+(b[0]-a[0])*i/steps, a[1]+(b[1]-a[1])*i/steps, .70))
        disks.append((*b, .70))


def _barriers(doc, points):
    extra = doc.get("additionalSections", [])
    if type(extra) is not list or len(extra) > 7 or any(
            type(section) is not dict or set(section) != _RANGE for section in extra):
        raise TraceError("expected up to seven additional guide ranges")
    path = [p["xyz"][::2] for p in points]
    stops = [path[i] for i, p in enumerate(points) if not i or p["kind"] != "guide"]
    disks = []
    previous = 1
    for section in (doc, *extra):
        first, last = section["firstGuide"], section["lastGuide"]
        if (type(first) is not int or type(last) is not int or not 2 <= first <= last < len(points)
                or any(p["kind"] != "guide" for p in points[first-1:last])):
            raise TraceError("choose consecutive interior guides without a required stop")
        if first <= previous:
            raise TraceError("blocked sections must be ordered without overlapping guides")
        _append_barrier(disks, path, stops, first-1, last-1)
        previous = last
    return tuple(disks)


def loads_trial(raw: bytes) -> tuple[dict, dict]:
    """Return a validated plan and fixed offline rehearsal options."""
    if type(raw) is not bytes or len(raw) > MAX_BYTES:
        raise TraceError("expected a blocked trial of at most 2 MiB")
    try:
        doc = _strict_json(raw.decode("utf-8"), "blocked trial")
    except UnicodeDecodeError as exc:
        raise TraceError("blocked trial must be UTF-8") from exc
    if (type(doc) is not dict or not _FIELDS <= set(doc) <= _ALLOWED
            or doc["schema"] != SCHEMA):
        raise TraceError("unsupported blocked trial schema or fields")
    plan = validate_plan(doc["plan"])
    points = plan["points"]
    if any(p["xyz"][1] is None for p in points):
        raise TraceError("blocked trial requires an elevation at every route point")
    mode = doc["mode"]
    if mode not in ("travel", "failed", "expired", "three", "four", "mixed"):
        raise TraceError("unknown blocked trial mode")
    pressure = doc.get("extraDamage", False)
    if type(pressure) is not bool or pressure and mode == "travel":
        raise TraceError("extra damage requires a defensive trial and a boolean flag")
    if mode != "travel" and plan["intent"] != "travel_and_defend":
        raise TraceError("ambush trials require travel_and_defend")
    options = dict(scenario="recovered", blockers=_barriers(doc, points))
    if mode != "travel":
        extended, expired = mode in ("three", "four", "mixed"), mode == "expired"
        delays = (.25, 1.25, 2.25, 3.25) if extended else (.4, 1.4)
        options.update(ambush_on_detour=True, hostiles=2 if extended else 4,
                       waves_per_fight=7 if extended else 4, prolonged=True,
                       damage_per_second=7 if expired else 5, heal_response=False,
                       emergency=True, emergency_response=expired, last_stand=True,
                       reinforce=True, repeated=True, late_hostiles=2,
                       late_delays=delays[:3] if mode == "three" else delays)
        if pressure:
            options["late_dps"] = 1
        if mode == "mixed":
            options.update(late_counts=(1, 2, 1, 2), late_hostiles=0)
    return plan, options
