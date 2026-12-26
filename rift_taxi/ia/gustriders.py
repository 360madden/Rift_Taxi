"""Synthetic two-objective village hunt for 'ia practice --scenario gustriders'.

The objective names, a wildcat attack and a distant third patrol come
from field observations. Geometry, timing, combat, spawns and the whole
continuation are hypotheses. Only the fake client can see an obstacle,
yaw or the spawn schedule. The real driver reads quantized frames and
sends controls to the in-memory HuntLab. No disk, network or game I/O.
"""
from __future__ import annotations

import math

from .guard import Stop
from .link import Frame, Kind, Source, fingerprint
from .motion_lab import HuntLab


class Gustriders(HuntLab):
    """Round a finite face while pursuing a selected patrol, then change goals.

    The second kill anchors the next wave for either weapon reach. Along
    the new path v points forward, u sideways. A straight approach to the
    third enemy runs into the face, even for a 35-unit ranged attacker.
    """

    scenario = "gustriders"
    # Allow for lateral drift through the initial quarter turn. A short
    # three-unit face is already behind the normal arc at running speed.
    depth, slope, edge = 16., .82, 7.
    ambush_ticks = 7

    def __init__(self, style: str, *, side=1, rate=math.pi, speed=7.1):
        self.wildcat = self.empowered = self.cleared = False
        self.ambush_at = None
        self.wounds = self.named = 0
        self.anchor = None
        self.patrol_at = 0.
        super().__init__(style, side, rate, speed, heading=.51*side, seconds=360)

    def _local(self, x, z):
        return x-self.anchor[0], self.side*(z-self.anchor[1])

    def _walk(self, dx, dz):
        """Project only inward motion onto the edge, leaving facing alone."""
        x, z = self.x+dx, self.z+dz
        if self.anchor:
            u, v = self._local(x, z)
            old_u, old_v = self._local(self.x, self.z)
            excess = v-self.depth-self.slope*u
            if u < self.edge and excess > 0 and old_v <= self.depth+self.slope*old_u+1e-8:
                shift = excess/(1+self.slope**2)
                u, v = u+self.slope*shift, v-shift
                x, z = self.anchor[0]+u, self.anchor[1]+self.side*v
                if not self.contact:
                    self.contact = True
                    self._note("Reached cover")
            if not self.cleared and u >= self.edge and v >= self.depth-1.:
                self.cleared = True
                self._note("Cleared cover")
        self.x, self.z = x, z

    def _visible(self, target):
        """Independently reject a shot across the finite face or behind us."""
        x, _, z = target
        dx, dz = x-self.x, z-self.z
        if dx*math.cos(self.heading)+dz*math.sin(self.heading) < .45*math.hypot(dx, dz):
            return False
        if self.anchor:
            u, v = self._local(self.x, self.z)
            a, b = self._local(x, z)
            start, end = v-self.depth-self.slope*u, b-self.depth-self.slope*a
            if start <= 1e-8 and end > 1e-8:
                return u+(a-u)*(-start)/(end-start) >= self.edge
        return True

    def _unit(self):
        if self.wildcat:
            return self.x+2., 8., self.z
        if self.kills < 2:
            return 37.+13.*self.kills, 8., 0.
        # An already-selected patrol can move during pursuit. It stops
        # before the face. Later spawns remain beyond the same obstacle.
        patrol = max(0., 1.7-(self.time-self.patrol_at)) if self.kills == 2 else 0.
        return (self.anchor[0]+patrol, 8.,
                self.anchor[1]+self.side*(71.+(self.kills-2)*6.))

    def _render(self, tick):
        """The six-count can disappear as soon as the last unit falls.

        The second journal entry has a different identity. Only a later
        event can close the quest, even after the empowered kill.
        """
        # The observed attacker arrived after an empty selection and a
        # separate 1/6 update. Keep combat active during that short gap.
        if self.ambush_at is not None and tick >= self.ambush_at:
            self.ambush_at = None
            self.wildcat = self.selected = True
            self._note("Wildcat attacked")
        pending = self.ambush_at is not None
        pos = tuple(round(v*64)/64 for v in (self.x, 8., self.z))
        boss = self.kills == 6
        finish = tick >= self.finish
        if self.selected:
            dest = tuple(round(v*64)/64 for v in self._unit())
            source = Source.ATTACKER if self.wildcat else Source.OBJECTIVE
        else:
            dest, source = (75., 35., 65.*self.side), Source.MARKER
        ready = self.selected and tick >= self.ready and math.dist(pos, dest) <= self.reach
        self.frame = Frame(
            flags=129 if pending or self.wildcat or self.wounds else 0, sequence=tick, clock=tick*10,
            character=fingerprint("Practice@Local"), actor=1, zone=2, epoch=3, quest=0 if finish else 4,
            objective=0 if finish else 6 if boss else 5, completed=4 if finish else 0,
            target=91 if self.wildcat else 100+self.kills if self.selected else 0,
            position=pos, destination=None if finish else dest, health=78 if self.wildcat else 100,
            target_health=100-int(100*self.wounds/(12 if boss else 8)) if self.selected else 0,
            kind=Kind.IDLE if finish else Kind.KILL, source=Source.NONE if finish else source,
            action=int(ready), hover=self.hover, reach=self.reach,
            done=int(self.empowered) if boss else self.kills, total=1 if boss else 6,
            # The first six are already credited when the boss opens.
            other_objectives_clear=finish or not boss,
            hits=self.hits, named_hits=self.named, finished=int(finish), radius=175,
            controls=5 if pending or self.selected or self.empowered else 7).validated()

    def _click(self):
        """Charge only actual, in-range, unobstructed hits to the right unit."""
        frame = self.frame
        if self.hover == 7 and frame.can_target:
            self.selected = True
            return
        if not (self.hover == frame.action == 1 and self.selected):
            raise Stop("Unexpected action in village rehearsal")
        target = self._unit()
        if math.dist((self.x, 8., self.z), target) > self.reach or not self._visible(target):
            self._note("Shot rejected")
            return
        self.hits += 1
        self.ready = frame.sequence+11
        self.wounds += 1
        self.named += int(not self.wildcat)
        if self.wounds < (12 if self.kills == 6 else 8):
            return
        self.wounds, self.selected = 0, False
        if self.wildcat:
            self.wildcat = False
            self._note("Cleared the wildcat, still 1/6")
        elif self.kills < 6:
            self.kills += 1
            self._note(f"Defeated Gustrider {self.kills}/6")
            if self.kills == 1:
                self.ambush_at = frame.sequence+self.ambush_ticks
            if self.kills == 2:
                self.anchor, self.patrol_at = (self.x, self.z), self.time
        else:
            self.empowered = True
            self._note("Defeated Empowered Gustrider")
            self.finish = frame.sequence+5
