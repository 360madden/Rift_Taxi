"""Private synthetic client for the local Snow Furies hunt rehearsal.

Start from zero with a learned reach, a shorter effective range on a
patrol and a finite obstacle. Only this client knows the collision plane,
heading and actual hit checks. The local driver gets quantized status and
a separate terminal event. Geometry, spawns, hits and timings are invented.
No live frames, game, network, desktop or OS input calls.
"""
from __future__ import annotations

import math

from .cover import SightGuide
from .geometry import Surface

from .guard import Stop
from .link import Frame, Kind, Source, fingerprint
from .motion_lab import HuntLab
from .sight import Cell, Scene


def _survey(side: int) -> Scene:
    """An invented two-triangle barrier for the optional visibility reader.

    The simulated client still uses its independent analytical plane,
    unrounded movement, facing and real click callbacks. Never provide a
    spawn list or call the client's collision oracle from the controller.
    """
    def point(u, y):
        return (13.+u*.5, y, side*u*math.sqrt(.75))

    a, b = point(-12., 7.), point(3., 7.)
    c, d = point(3., 13.), point(-12., 13.)
    faces = (Surface("wall", (a, b, c)), Surface("wall", (a, c, d)))

    def floor(x, z):
        low, high = (8.+max(0., 2.-.28*abs(u-12.)) for u in (x, x+2))
        return Cell(low, high, low, high)

    return Scene(floor, lambda x, z: faces)


class SnowFuries(HuntLab):
    """Exercise both an explicit refusal and an unanswered ready shot."""

    scenario = "snow-furies"
    _roster = ((8., 4.), (17., 9.), (29., 9.), (34., 0.),
               (38., 4.), (42., 7.), (51., 4.), (59., 5.))

    def __init__(self, style: str, *, side=1, rate=math.pi, speed=6.2, facing=False, sight=False):
        self.refused = False
        self._selected_at = 0.
        super().__init__(style, side, rate, speed, heading=.15*side, seconds=360)
        if facing:
            self.driver.facing = self._basis
        if sight:
            self.driver.pilot.sight = SightGuide(_survey(side), self.frame.zone)

    def run(self):
        result = super().run()
        if self.driver.pilot.sight:
            result["sight"] = self.driver.pilot.sight.summary()
        return result

    def _basis(self):
        """Model a read of the two bases at rest, never during a press."""
        return self.simulated_facing(self._point(self.x, self.z))

    def _plane(self, x, z):
        """Axes along and into the slanted face. Reflect Z for opposite runs."""
        dx, dz = x-13., self.side*z
        return .5*dx+math.sqrt(.75)*dz, math.sqrt(.75)*dx-.5*dz

    def _blocked(self, x, z):
        # Intersect the segment with the face, for both body and projectiles.
        u, v = self._plane(self.x, self.z)
        end, depth = self._plane(x, z)
        return v <= 1e-7 < depth and -12. < u-v*(end-u)/(depth-v) < 3.

    def _walk(self, dx, dz):
        x, z = self.x+dx, self.z+dz
        if self._blocked(x, z):
            _, depth = self._plane(x, z)
            x -= math.sqrt(.75)*depth
            z += self.side*.5*depth
            if not self.contact:
                self.contact = True
                self._note("Sliding along the face")
        self.x, self.z = x, z

    @staticmethod
    def _point(x, z):
        # A gentle rise and descent, with the same 1/64-unit rounding
        # as the link. No terrain or facing data is passed to the pilot.
        y = 8.+max(0., 2.-.28*abs(x-12.))
        return tuple(round(v*64)/64 for v in (x, y, z))

    def _unit(self):
        x, z = self._roster[self.kills]
        if self.kills == 3 and self.selected:
            x += min(4., max(0., self.time-self._selected_at-1.)*2.)
        return self._point(x, self.side*z)

    def _range(self):
        # This smaller range is hidden from Taxi. A zero-action cooldown
        # is deliberately indistinguishable from other ordinary waits.
        return 25. if self.kills == 2 and self.style == "ranged" else self.reach

    def _render(self, tick):
        done = self.kills == len(self._roster)
        closed = tick >= self.finish
        source = Source.NONE if done else Source.OBJECTIVE if self.selected else Source.NEARBY
        pos = self._point(self.x, self.z)
        goal = None if done else self._unit()
        wounds = self.hits % 10
        distance = math.dist(pos, goal) if goal else math.inf
        available = self.selected and tick >= self.ready
        refused = available and not wounds and self._range() < distance <= self.reach
        if refused and not self.refused:
            self.refused = True
            self._note("Range refused inside learned reach")
        self.frame = Frame(
            flags=129 if wounds else 0, sequence=tick, clock=tick*10,
            character=fingerprint("Practice@Local"), actor=1, zone=2, epoch=3,
            quest=0 if closed else 4, objective=0 if closed else 5, completed=4 if closed else 0,
            target=100+self.kills if self.selected else 0, position=pos, destination=goal,
            health=100, target_health=100-wounds*10 if self.selected else 0,
            kind=Kind.IDLE if closed else Kind.KILL, source=source, hover=self.hover,
            action=int(available and distance <= self._range()), range_edge=192 if refused else 0,
            reach=self.reach, done=self.kills, total=8, hits=self.hits, named_hits=self.hits,
            other_objectives_clear=True,  # Single counter in this model.
            finished=int(closed), radius=125, controls=5 if self.selected or done else 7).validated()

    def _click(self):
        f = self.frame
        if self.hover == 7 and f.can_target:
            self.selected, self._selected_at = True, self.time
            return
        if not (self.hover == f.action == 1 and self.selected):
            raise Stop("Unexpected control during the Snow Furies rehearsal")
        target = self._unit()
        x, _, z = target
        dx, dz = x-self.x, z-self.z
        if self._blocked(x, z):
            self._note("Shot blocked by cover")
            return
        if (math.dist(self._point(self.x, self.z), target) > self._range()
                or dx*math.cos(self.heading)+dz*math.sin(self.heading) < .45*math.hypot(dx, dz)):
            self._note("Shot rejected")
            return
        self.hits += 1
        self.ready = f.sequence+11
        if self.hits % 10 == 0:
            self.selected = False
            self.kills += 1
            self._note(f"Defeated {self.kills}/8 Snow Furies")
            if self.kills == len(self._roster):
                self.finish = f.sequence+5
