"""Private offline obstacle scenarios on the Watch course, plus local planning.

Actors are deliberately injected test fixtures. Only the simulation owns
their schedule. A driver may consume a delayed snapshot and known static
ground, never these actors or future geometry. Source XYZ, Y is vertical.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import random

from .contracts import Point
from .watch_sim import DT, _lookahead_point, _project, _segments, _xz_distance
from .watch_surface import Blocked, HEIGHT, RADIUS, STEP

SCENARIOS = ("clear", "cargo", "crossing", "combined", "temporary",
             "sealed", "surprise", "blackout", "double", "blind", "shift", "convoy")
SIGHT = 13.5
MAX_BYPASSES = 3
MAX_WAIT = 200        # Four seconds per encounter.
MAX_EVENTS = 6        # No unlimited stop/restart cycling.


@dataclass(frozen=True, slots=True)
class Box:
    """An immutable observation of one obstacle, without velocity or expiry."""
    name: str
    lo: tuple
    hi: tuple

    @property
    def center(self):
        return tuple((a+b)*.5 for a, b in zip(self.lo, self.hi))

    def clearance(self, xyz):
        """Signed footprint clearance at this height, ignoring overhead objects."""
        x, y, z = xyz
        lo, hi = self.lo, self.hi
        if hi[1] <= y+STEP or lo[1] >= y+HEIGHT:
            return math.inf
        return math.hypot(max(lo[0]-x, 0, x-hi[0]), max(lo[2]-z, 0, z-hi[2])) - RADIUS


@dataclass(frozen=True, slots=True)
class Actor:
    """Absolute tick timetable, independent of what the driver chooses to do."""
    initial: Box
    begin: int
    end: int
    lateral_speed: float = 0.
    sight: float = SIGHT
    moves_at: int = 0

    def at(self, tick):
        if not self.begin <= tick < self.end:
            return None
        if not self.lateral_speed:
            return self.initial
        offset = max(0, tick-max(self.begin, self.moves_at))*DT*self.lateral_speed
        def move(corner):
            return (corner[0], corner[1], corner[2]+offset)
        return Box(self.initial.name, move(self.initial.lo), move(self.initial.hi))


def encounters(points, scene, seed, speed):
    """Build authored challenges along the two straight bridge sections.

    The estimated crossing time sets the fixture before tick zero. Jittered
    starts and steering may change when the character actually reaches it.
    All actor positions are independent of the driver's future decisions.
    """
    if scene not in SCENARIOS:
        raise ValueError("unknown Watch scenario")
    rng = random.Random(seed ^ 0xB012F)
    arc, _ = _segments(points)
    actors = []

    def place(name, anchor, width, mode):
        # Anchors are on the east-going part of the deck only. Interpolate
        # between the imported points so the same tests work on fictional CI
        # decks. Bounds deliberately reach through the walking surface.
        x = anchor + rng.uniform(-3, 3)
        i = next(i for i, (a, b) in enumerate(zip(points, points[1:]))
                 if a.xyz[0] <= x < b.xyz[0])
        a, b = points[i].xyz, points[i+1].xyz
        along = arc[i] + (x-a[0])/(b[0]-a[0])*(arc[i+1]-arc[i])
        _, y, z = _lookahead_point(points, arc, along)
        eta = round((along/speed+.15)/DT)
        begin, end, velocity, sight, moves_at = eta-230, 5000, 0., SIGHT, 0
        if mode == "moving":
            sign = rng.choice((-1, 1))
            z -= 3.4*sign
            velocity = sign*rng.uniform(1.65, 2.15)
            begin = eta-99
            end = begin+round(6.8/abs(velocity)/DT)
        elif mode == "shift":
            # An apparently stationary load moves after a bypass is already
            # feasible. A driver must revoke the obsolete plan on measured
            # movement rather than rely on its initial successful scan.
            moves_at = eta-64
            velocity = rng.choice((-1, 1))*1.8
            end = moves_at+100
        elif mode == "temporary":
            end = eta+40
        elif mode == "surprise":
            # A late reveal inside the usual planning distance.
            sight = 4.0
            end = eta+35
        elif mode == "blind":
            # A negative control: a completely unreported full-width
            # obstruction must cause loss-of-progress STOP, never a pass.
            sight = -1.  # Less than the minimum signed clearance (-RADIUS).
        else:
            z += rng.uniform(-.38, .38)
        half = rng.uniform(.54, .87)
        box = Box(name, (x-half, y-.85, z-width), (x+half, y+1.85, z+width))
        actors.append(Actor(box, max(1, begin), end, velocity, sight, moves_at))

    if scene in ("cargo", "combined", "double"):
        place("A", 7263, rng.uniform(.48, .87), "fixed")
    if scene == "shift":
        place("E", 7263, .65, "shift")
    if scene in ("crossing", "combined", "convoy"):
        place("B", 7313, .50, "moving")
    if scene == "convoy":
        # A second cart crosses in the opposite direction 1.5 s later,
        # in a parallel lane on the near side. It is still approaching
        # as the first cart clears, while both are within sight.
        first = actors[-1]
        shift = math.copysign(6.8, first.lateral_speed)

        def opposite(p):
            return p[0]-2.2, p[1], p[2]+shift

        other = Box("F", opposite(first.initial.lo), opposite(first.initial.hi))
        actors.append(Actor(other, first.begin+75, first.end+75, -first.lateral_speed))
    if scene == "double":
        place("C", 7311, rng.uniform(.48, .87), "fixed")
    if scene in ("sealed", "temporary", "surprise", "blind"):
        place("D", 7274, 9., scene)
    return tuple(actors)


def visible(actors, tick, xyz):
    """Proximity sensor model. No field-of-view or occlusion inference."""
    return tuple(box for a in actors if (box := a.at(tick)) is not None
                 and box.clearance(xyz) <= a.sight)


def safe_chord(surface, boxes, a, b, y, margin):
    """Sample a connector with the same body, elevation and support tests.

    The separation margin belongs to the planning heuristic. Final collision
    decisions still use the runtime's own footprint and time-varying scene.
    """
    count = max(1, math.ceil(_xz_distance(a, b)/.12))
    closest = math.inf
    for i in range(1, count+1):
        f = i/count
        x, z = (a[k]+f*(b[k]-a[k]) for k in (0, 2))
        y, _ = surface.stand(x, y, z)
        for box in boxes:
            closest = min(closest, box.clearance((x, y, z)))
            if closest < margin:
                raise Blocked(box.name)
    return y, closest


def smooth_static(surface, points, changes):
    """Start a known bypass before the last ordinary guide when supported.

    Short zigzags at the old banner site amplify actuation delay. Drop only
    a guide immediately before a known bypass, and only after checking the
    longer approach plus exit against ground and all available core boxes.
    Original traces and the fixed-response simulator remain unchanged.
    """
    boxes = [Box(k, *v) for k, v in surface.boxes.items()]
    result = list(points)
    updated = []
    for change in changes:
        i = next(i for i, p in enumerate(result) if p.xyz == change["viaXYZ"])
        p = result[i]
        if i >= 2 and result[i-1].kind == "guide":
            a, b = result[i-2], result[i+1]
            cx, _, cz = next(box.center for box in boxes if box.name == change["body"])
            dx, dz = p.xyz[0]-cx, p.xyz[2]-cz
            distance = math.hypot(dx, dz)
            if distance > .01 and _xz_distance(a.xyz, p.xyz) < 20:
                # A small heading error can consume a full unit of room
                # under a late key-up. Prefer extra margin when both chords
                # still have matching floors, then try tighter alternatives.
                for padding in (1.05, .55, .25, 0.):
                    x = p.xyz[0]+padding*dx/distance
                    z = p.xyz[2]+padding*dz/distance
                    try:
                        h, first = safe_chord(surface, boxes, a.xyz, (x, 0, z), a.xyz[1], .5)
                        end, last = safe_chord(surface, boxes, (x, h, z), b.xyz, h, .5)
                    except Blocked:
                        continue
                    if abs(end-b.xyz[1]) <= .30:
                        change = dict(change, viaXYZ=(x,h,z), skipped=result[i-1].name,
                                      sampledClearance=min(first,last))
                        result[i-1:i+1] = [Point(p.name, "guide", (x,h,z))]
                        break
        updated.append(change)
    return tuple(result), updated


@dataclass(frozen=True, slots=True)
class Bypass:
    """A short validated replacement of the currently threatened route arc."""
    points: tuple
    begin: float
    end: float
    name: str
    clearance: float


def bypass(surface, points, arc, along, pos, box, visible_boxes, extra):
    """Search both sides of the blocked chord, accounting for finite width.

    Require space to turn, an obstacle-free exit, a floor-continuous rejoin
    and a matching height on that exit. We only plan around one stationary
    obstacle at a time. Refusing to invent a shortcut is a valid result.
    """
    stop = min(arc[-1], along+22.)
    mid, _ = _project(points, arc, box.center, along, stop)
    if mid-along < 5.5 or stop-mid < 5.5:
        return None
    u, v = _lookahead_point(points, arc, mid-2), _lookahead_point(points, arc, mid+2)
    span = _xz_distance(u, v)
    if span < .1:
        return None
    tx, tz = (v[0]-u[0])/span, (v[2]-u[2])/span
    dx, dz = (box.hi[0]-box.lo[0])*.5, (box.hi[2]-box.lo[2])*.5
    front = abs(tx)*dx + abs(tz)*dz + 1.35
    side = abs(tz)*dx + abs(tx)*dz + RADIUS + extra
    if side > 4 or front > 3:
        return None
    end = min(stop, mid+front+5.)
    goal = _lookahead_point(points, arc, end)
    candidates = []
    for sign in (-1, 1):
        cx, _, cz = box.center
        x, z = cx-sign*tz*side, cz+sign*tx*side
        y = pos[1]
        via, length, least = [Point("Detected", "guide", pos)], 0., math.inf
        try:
            for label, point in (("Entry", (x-front*tx, y, z-front*tz)),
                                 ("Exit", (x+front*tx, y, z+front*tz)), ("Rejoin", goal)):
                y, clearance = safe_chord(surface, visible_boxes, via[-1].xyz, point, y, .24)
                length += _xz_distance(via[-1].xyz, point)
                least = min(least, clearance)
                via.append(Point(label, "guide", (point[0], y, point[2])))
            if abs(y-goal[1]) <= .30:
                candidates.append((length, Bypass(tuple(via), along, end, box.name, least)))
        except Blocked:
            continue
    return min(candidates, key=lambda pair: pair[0])[1] if candidates else None
