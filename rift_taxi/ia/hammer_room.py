"""Synthetic two-level Hammerknell entrance, with an independently checked walk.

The long approach uses the approximate separation and drop from a Great Hall
observation. All nodes, ramps, times, hazard positions and actors are invented.
A dynamic obstruction must be handled by a fresh route, never by driving
through the shape. This scene cannot be loaded by the live driver.
"""
from __future__ import annotations

import math
from functools import lru_cache

from .approach import Approach, Edge, LevelFloor, SearchArea
from .geometry import Surface
from .guard import Stop
from .link import Point
from .navigation import Move
from .steering import horizontal


def _floor(x: float) -> float:
    return 20.-11.75*min(1., max(0., (x-30.)/30.))


_TARGET = (97.3, 8.25, 0.)
_POINTS = tuple((float(x), _floor(x), float(z)) for x, z in (
    (0, 0), (6, -6), (14, -6), (20, 0), (25, 0), (30, 0), (60, 0),
    (66, 0), (78, 0), (68, -7), (80, -7), (87, 0), (96.7, 0),
))
_ROCK = Surface.box("boulder", (8, 19, -2), (12, 23, 3))
_DOOR = Surface.box("gate", (22.4, 19, -12), (23., 23, 12))
_BEAM = Surface.box("telegraph", (72., 8, -2.), (76., 12, 3.))
# In the movement model a drop occupies the unsupported space, from
# the lower room to above the ramp. These bounds are independent of
# the floor triangles given to the planner. Both rooms extend to z=±12.
_DROPS = (Surface.box("left", (30., 8., -12.), (60., 23., -2.)),
          Surface.box("right", (30., 8., 2.), (60., 23., 12.)))
_GAP = Surface.box("opening", (44., 8., -2.), (46., 23., 2.))
_AREA = SearchArea(_TARGET, 20.)
_EDGES = (
    Edge(0, 3), Edge(0, 1), Edge(1, 2), Edge(2, 3), Edge(3, 4, gate="hall"),
    Edge(4, 5), Edge(5, 6, stair=True), Edge(6, 7), Edge(7, 8), Edge(7, 9),
    Edge(9, 10), Edge(10, 11), Edge(8, 11), Edge(11, 12),
)


@lru_cache(maxsize=2)
def _deck(stair_gap: bool) -> LevelFloor:
    """Build each synthetic floor once. Door, party and beam state stay local.

    The flat rooms are connected by a four metre wide sloping surface.
    Removing its central two metres leaves the same start and end heights.
    The level below that opening cannot substitute for the missing deck.
    """
    ramp = ((30., 44., 2.), (46., 60., 2.)) if stair_gap else ((30., 60., 2.),)
    faces = []
    for x, u, width in ((-3., 30., 12.), *ramp, (60., 102., 12.)):
        a, b = (x, _floor(x), -width), (x, _floor(x), width)
        c, d = (u, _floor(u), width), (u, _floor(u), -width)
        faces.extend((Surface("deck", (a, b, c)), Surface("deck", (a, c, d))))
    if stair_gap:
        # Another level is visible through the opening. Its triangles
        # overlap the missing span in XZ, about six metres below the feet.
        a, b = (43., 8.25, -3.), (43., 8.25, 3.)
        c, d = (47., 8.25, 3.), (47., 8.25, -3.)
        faces.extend((Surface("below", (a, b, c)), Surface("below", (a, c, d))))
    return LevelFloor(tuple(faces))


@lru_cache(maxsize=2)
def _graph(stair_gap: bool) -> Approach:
    """Share only precomputed static graph evidence across the simulations."""
    return Approach(_POINTS, _EDGES, (_ROCK,), floor=_deck(stair_gap))


class Entrance:
    """Feed one local waypoint to Pilot. Independently sweep the resulting movement.

    Distinct nodes guard the lip and foot of the stairs. Advances require
    a post-move observation. A missing floor or permanently closed gate
    stops this exercise. Room routing is only done on transitions.
    """
    target = _TARGET

    def __init__(self, *, long: bool, reach: float, areas: tuple[SearchArea, ...] | None = None,
                 stair_gap: bool = False):
        self.graph = _graph(stair_gap)
        self.stair_gap = stair_gap
        self.current = 0 if long else 11
        self.feet = _POINTS[self.current]
        self.start_y = self.feet[1]
        self.heading = .4
        self.goal_reach = reach
        self.areas = (_AREA,) if areas is None else areas
        self.ready = False
        self.route = []
        self.door_at: int | None = None
        self.open = not long
        self.hazards: tuple[Surface, ...] = ()
        self.waited = self.replans = self.contacts = self.turns = 0
        self.travel = 0.

    def update(self, tick: int, *, gate: bool, support: bool, settled: bool) -> Point | None:
        if self.ready:
            return None
        if not support:
            raise Stop("no supported approach")
        if self.route and settled and horizontal(self.feet, _POINTS[self.route[0]]) <= 1.85:
            self.current = self.route.pop(0)
            if self.current == 7:
                # A newly observed hazard cuts off the earlier short route.
                self.replans += 1
                self.hazards = (_BEAM,)
                self.route.clear()
        if self.current == 3 and not self.open:
            if self.door_at is None:
                self.door_at = tick
            self.waited = tick-self.door_at
            if self.waited > 50:
                raise Stop("door did not open")
            if self.waited < 31 or not gate:
                return None
            self.open = True
        if not self.route:
            # Reject the wrong level before setting out for the gate.
            # Plan only to its near side until a fresh opening is known.
            stands = self.graph.stands(self.target, self.goal_reach, hazards=self.hazards)
            if self.open:
                path = self.graph.search(self.current, self.areas, stands=stands,
                                         gates={"hall": True}, hazards=self.hazards)
            elif self.graph.inside(self.areas, stands=stands):
                path = self.graph.plan(self.current, {3}, hazards=self.hazards)
            else:
                path = None
            if path is None:
                raise Stop("no safe approach to an encounter stand")
            self.route = list(path.path[1:])
            if not self.route:
                self.ready = True
                return None
        return _POINTS[self.route[0]]

    def nest(self, ordinal: int, *, clearance: bool) -> Point:
        """Fixture locations for newly identified nests on the lower floor.

        Alternate rows near the marker to exercise a fresh takeoff for
        every nest. Neither a marker position nor reaching a previous
        nest would identify another one in a real room.
        """
        x, y, z = self.target
        destination = (x, y, z+(.75 if ordinal % 2 else -.75))
        a, floor, b = self.feet
        # Require a continuous same-level approach even for a jump.
        # The conservative high band includes one metre above the body.
        if (not self.ready or not self.open or clearance is not True
                or abs(floor-y) > .05 or horizontal(self.feet, destination) > 3.
                or not _deck(self.stair_gap).covers(self.feet, destination)
                or any(s.touches((a, b), (x, destination[2]), .55, y, y+3.)
                       for s in (_ROCK, *self.hazards))):
            raise Stop("no clear approach and landing at this nest")
        return destination

    def jump_sample(self, start: Point, nest: Point, tick: int) -> None:
        """Advance one tenth of a second of a synthetic 0.8 second arc.

        The vertical velocity changes under constant gravity. Both ends
        are on the same deck. This model provides no jump input mechanism
        or live calibration. Travel continues to measure horizontal metres.
        """
        t = tick/10
        x, y, z = start
        landing = (x+(nest[0]-x)*t/.8, y+4.905*t*(.8-t), z+(nest[2]-z)*t/.8)
        self.travel += horizontal(self.feet, landing)
        self.feet = landing

    def move(self, step: Move, duration: float):
        """This model does not know which waypoint the pilot was aiming at."""
        if step.key != "W":
            self.heading += math.pi*duration*(1 if step.key == "D" else -1)
            self.turns += 1
            return
        a, _, b = self.feet
        x = a+6.*duration*math.cos(self.heading)
        z = b+6.*duration*math.sin(self.heading)
        y = _floor(x)
        obstacles = (_ROCK, *self.hazards) if self.open else (_ROCK, _DOOR)
        # Sweep the full 0.55 m body independently of the planner's
        # 0.75 m clearance. A long step can cross a drop and still
        # end on a supported landing.
        drops = (*_DROPS, _GAP) if self.stair_gap else _DROPS
        if any(s.touches((a, b), (x, z), .55, min(y, self.feet[1]), max(y, self.feet[1])+2.)
               for s in (*obstacles, *drops)):
            self.contacts += 1
            raise Stop("model body met an obstruction")
        self.travel += math.hypot(x-a, z-b)
        self.feet = (x, y, z)
