"""Synthetic two-level Hammerknell entrance, with an independently checked walk.

The long approach uses the approximate separation and drop from a Great Hall
observation. All nodes, ramps, times, hazard positions and actors are invented.
A dynamic obstruction must be handled by a fresh route, never by driving
through the shape. This scene cannot be loaded by the live driver.
"""
from __future__ import annotations

import math

from .approach import Approach, Edge, SearchArea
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
_AREA = SearchArea(_TARGET, 20.)
# The static graph and body clearance are reused across runs. Each entrance
# gets its own door, warning, chosen path and actual measured feet.
_GRAPH = Approach(_POINTS, (
    Edge(0, 3), Edge(0, 1), Edge(1, 2), Edge(2, 3), Edge(3, 4, gate="hall"),
    Edge(4, 5), Edge(5, 6, stair=True), Edge(6, 7), Edge(7, 8), Edge(7, 9),
    Edge(9, 10), Edge(10, 11), Edge(8, 11), Edge(11, 12),
), (_ROCK,))


class Entrance:
    """Feed one local waypoint to Pilot. Independently sweep the resulting movement.

    Distinct nodes guard the lip and foot of the stairs. Advances require
    a post-move observation. A missing floor or permanently closed gate
    stops this exercise. Room routing is only done on transitions.
    """
    target = _TARGET

    def __init__(self, *, long: bool, reach: float, areas: tuple[SearchArea, ...] | None = None):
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
            stands = _GRAPH.stands(self.target, self.goal_reach, hazards=self.hazards)
            if self.open:
                path = _GRAPH.search(self.current, self.areas, stands=stands,
                                     gates={"hall": True}, hazards=self.hazards)
            elif _GRAPH.inside(self.areas, stands=stands):
                path = _GRAPH.plan(self.current, {3}, hazards=self.hazards)
            else:
                path = None
            if path is None:
                raise Stop("no safe approach to an encounter stand")
            self.route = list(path.path[1:])
            if not self.route:
                self.ready = True
                return None
        return _POINTS[self.route[0]]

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
        blocked = any(s.touches((a, b), (x, z), .55, min(y, self.feet[1]), max(y, self.feet[1])+2.)
                      for s in obstacles)
        if blocked or (30. <= x <= 60. and abs(z) >= 2.):
            self.contacts += 1
            raise Stop("model body met an obstruction")
        self.travel += math.hypot(x-a, z-b)
        self.feet = (x, y, z)
