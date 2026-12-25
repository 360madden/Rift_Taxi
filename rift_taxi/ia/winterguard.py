"""An offline eight-target hunt for `ia practice --scenario winterguard`.

The initial marker range, elevation, count and glancing contact resemble
one field observation. All geometry, spawns, damage and timing are invented.
Only the simulated client knows when the wall ends. The real Driver receives
quantized positions and controls a local body via an in-memory lease. No
game, desktop, network, recorded character data or live inputs are involved.
"""
from __future__ import annotations

import math

from .guard import Stop
from .link import Frame, Kind, Source, fingerprint
from .motion_lab import MotionLab
from .screen import Layout


class Winterguard(MotionLab):
    """A finite diagonal wall blocks a straight approach inside an area.

    The fake client projects colliding motion along the face without
    changing the actor's heading. Only turning changes facing. Selection
    before the corner can fail and each later enemy needs its own click.
    """

    inputs = MotionLab.inputs + ("MOUSE_LEFT",)
    layout = Layout(0, 0, 1920, 1080)

    def __init__(self, style: str, *, side=1, rate=math.pi, speed=6.4):
        self.style, self.side = style, side
        self.reach = {"melee": 4, "ranged": 35}[style]
        self.point, self.hover = (0, 0), 0
        self.contact = self.visible = self.selected = False
        self.kills = self.hits = self.ready = 0
        self.finish = math.inf
        self.timeline = []
        super().__init__(speed, rate, heading=-.82*side, seconds=90)

    def _note(self, event):
        self.timeline.append(dict(seconds=round(self.time, 1), event=event))

    def _walk(self, dx, dz):
        # Reflect the whole scene for the opposite approach. In the wall
        # frame s = Z, the free side satisfies sqrt(3)*(x-35.5) <= s.
        # Remove just the inward normal component. A turn toward the
        # open side can detach the body immediately.
        x, s = self.x+dx, self.side*(self.z+dz)
        normal = math.sqrt(3.)/2
        depth = normal*(x-35.5)-.5*s
        if s < 2. and depth > 0. and self.x < 36.7:
            x -= normal*depth
            s += .5*depth
            if not self.contact:
                self.contact = True
                self._note("Sliding along the wall")
        self.x, self.z = x, self.side*s
        if not self.visible and s >= 2. and x >= 31.:
            self.visible = True
            self._note("Cleared the corner")

    def location(self):
        """The local path climbs much more gently than the area center."""
        x = self.x
        return x, 8.+.045*x, self.z

    def _render(self, tick):
        # The hunt marker remains high and behind cover until the
        # synthetic unit list can supply a fresh candidate. A name
        # search is available from the start, including when it fails.
        pos = tuple(round(v*64)/64 for v in self.location())
        done = self.kills == 8
        known = self.visible and not done
        source, dest = Source.MARKER, (64., 22., 0.)
        if known:
            source = Source.OBJECTIVE if self.selected else Source.NEARBY
            x = 45.+5.*self.kills
            dest = x, round((8.+.045*x)*64)/64, self.side*(6.+self.kills%2*3.)
        ready = self.selected and tick >= self.ready and math.dist(pos, dest) <= self.reach
        finish = tick >= self.finish
        self.frame = Frame(
            flags=129 if self.selected and self.hits%2 else 0, sequence=tick, clock=tick*10,
            character=fingerprint("Practice@Local"), actor=1, zone=2, epoch=3,
            quest=0 if finish else 4, objective=0 if finish else 5,
            target=100+self.kills if self.selected else 0, completed=4 if finish else 0,
            position=pos, destination=None if finish else dest,
            health=100, target_health=(50 if self.hits%2 else 100) if self.selected else 0,
            kind=Kind.IDLE if finish else Kind.KILL, source=Source.NONE if finish else source,
            action=int(ready), hover=self.hover, reach=self.reach, done=self.kills, total=8,
            hits=self.hits, named_hits=self.hits, finished=int(finish), radius=75,
            controls=5 if self.selected or done else 7).validated()

    def cursor(self):
        return self.point

    def position(self, x, y):
        self.point = x, y
        self.hover = next(i for i in range(1, 11) if self.layout.control(i) == self.point)
        return True

    def verify(self, control=0):
        if control and control not in (1, 5, 7):
            raise Stop("Unexpected practice button")

    def send(self, key, down):
        super().send(key, down)
        if key == "MOUSE_LEFT" and not down:
            self._click()
        return True

    def _click(self):
        """Resolve only a released control against the latest synthetic frame."""
        f = self.frame
        if self.hover == 7 and f.can_target:
            self.selected = self.visible
            if not self.selected:
                self._note("No target in view")
        elif self.hover == 1 and f.action == 1 and self.selected:
            self.hits += 1
            self.ready = f.sequence+11
            if self.hits%2 == 0:
                self.kills += 1
                self.selected = False
                self._note(f"Defeated {self.kills}/8 assassins")
                if self.kills == 8:
                    self.finish = f.sequence+5
        else:
            raise Stop("Unexpected action in Winterguard rehearsal")

    def run(self):
        """Wait for a separate event, then reconcile every simulated release."""
        try:
            while True:
                self.driver.tick()
                self.advance(.023)
        except Stop as end:
            completed, reason = end.completed, str(end)
        finally:
            status = self.lease.stop("end of hunt rehearsal")
        released = not (self.held or status["possibleHeld"] or status["releaseAttempts"])
        pilot = self.driver.pilot
        counts = self.driver.observations.summary(completed=completed)
        starts = [t for t, k, down, _ in self.keys if k == "W" and down]
        stops = [t for t, k, down, _ in self.keys if k == "W" and not down]
        longest = max((up-down for down, up in zip(starts, stops)), default=0.)
        return dict(classification="SYNTHETIC_MODEL_ONLY", gameInputSent=False,
                    style=self.style, scenario="winterguard", modelCompleted=completed and released,
                    reason=reason, released=released, seconds=round(self.time, 2),
                    travel=round(pilot.nav.travelled, 2), recoveries=pilot.nav.recoveries,
                    turns=sum(down and k in ("A", "D") for _, k, down, _ in self.keys),
                    forwardPresses=len(starts), longestForward=round(longest, 3),
                    casts=pilot.casts, heals=pilot.heals, selections=pilot.selections,
                    placements=pilot.placements, interactions=pilot.interactions,
                    itemsHeld={}, timeline=self.timeline, **counts)
