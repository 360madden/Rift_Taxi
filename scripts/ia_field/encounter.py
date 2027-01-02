"""In-memory IA driver plant for a numerical terrain field and a fake Lua client.

The client supplies actual add-on colors, cursor events and simulated command
outcomes. The player moves only on W, A and D transitions emitted by Driver.
No thread, real clock, native sender, account or game process is involved.
Use Encounter.run from the paired field check. The returned evidence is
synthetic, including any matching completion event observed by Guard.
"""
from __future__ import annotations

from collections import Counter
import math

from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import read_grid
from rift_taxi.ia.motion_lab import MotionLab
from rift_taxi.ia.screen import Layout
from .geometry import Field, XZ


class Encounter(MotionLab):
    """Share the rehearsal's real release ledger and injected simulation clock."""

    inputs = (*MotionLab.inputs, "MOUSE_LEFT")
    layout = Layout(0, 0, 1920, 1080)

    def __init__(self, field: Field, game, start: XZ, *, heading: float,
                 speed=6.4, rate=math.pi, seconds=150):
        if reason := field.blocked(start, start):
            raise ValueError("invalid model spawn: "+reason)
        self.field, self.game = field, game
        self.pointer = (500, 520)
        self.tick = 0
        self.contacts = Counter()
        self.track, self.commands = [], []
        self.effects = []
        self.interaction_targets = set()
        self.shots = []
        self._attack = None
        self._line = None
        self.require_facing = False
        self.distance = 0.
        super().__init__(speed, rate, start=start, heading=heading, seconds=seconds)
        self.driver.log = self._log

    def coordinates(self):
        """Withhold body yaw. Sample authoritative model feet, never a waypoint."""
        return self.x, self.field.terrain.height((self.x, self.z)), self.z

    def stationary_facing(self):
        """Only opt-in field checks expose a separate at-rest orientation."""
        return self.simulated_facing(self.coordinates())

    def _render(self, tick):
        grid = self.game.render(*self.coordinates())
        self.frame = read_grid(tuple(grid[i].to_bytes(3, "big")) for i in range(1, 209))
        f = self.frame
        self.trace.append((round(self.time, 4), f.position, f.kind.name, f.done, f.total,
                           f.destination, f.target, f.health, f.named_hits, f.reach, self.heading))

    def line(self, x, z, u, w, *, attack=False) -> str | None:
        """Client-only ray and optional 120-degree horizontal firing cone.

        The true simulated yaw is available here and in the diagnostic
        trace, never in a driver frame. A directional rejection cannot
        disguise a collision or an occluded line to the same unit.
        """
        obstacle = self.field.sight((x, z), (u, w))
        if attack:
            delta = self.heading-math.atan2(w-z, u-x)
            offset = abs(math.degrees(math.atan2(math.sin(delta), math.cos(delta))))
            if not obstacle and self.require_facing and offset > 60.+1e-9:
                obstacle = "facing"
            self._line = offset, obstacle
        return obstacle

    def _log(self, event, **fields):
        if event == "released":
            self.commands.append((round(self.time, 4), fields["key"], fields["button"],
                                  fields["duration"], fields["reason"]))

    def cursor(self):
        return self.pointer

    def position(self, x, y):
        button = next(i for i in range(1, 11) if self.layout.control(i) == (x, y))
        self.game.point(button)
        self.pointer = x, y
        return True

    def verify(self, control=0):
        if control and control not in range(1, 11):
            raise Stop("unknown model control")

    def send(self, key, down):
        """Only a released, leased input can dispatch the actual hovered macro."""
        super().send(key, down)
        if key != "MOUSE_LEFT":
            return True
        if down:
            if self.frame.action == self.frame.hover and (self.frame.action == 8
                    or self.frame.action == 10 and self.frame.interaction_ready):
                self.interaction_targets.add(self.frame.target)
            if self.frame.hover in (1, 2, 3, 4) and self.frame.action == self.frame.hover:
                # Retain only the public position pair at the confirmed
                # DOWN. The recipient may disappear immediately on UP.
                self._attack, self._line = self.frame, None
        else:
            used = len(self.game.used)
            self.game.click()
            shot, self._attack = self._attack, None
            if shot:
                # Only the client can report an effect. A rejected
                # attempt gets a line in the review but no spell credit.
                spell = self.game.used[used+1] if len(self.game.used) > used else None
                if self._line is None or bool(self._line[1]) == bool(spell):
                    raise AssertionError("client cast disagrees with the recorded line of effect")
                angle, reason = self._line
                self.shots.append(dict(at=round(self.time, 4), source=shot.source.name, spell=spell,
                                       start=shot.position, end=shot.destination,
                                       angle=round(angle, 3), rejected=reason))
            if len(self.game.effects) > len(self.effects):
                self.effects.append((round(self.time, 4), self.game.effects[len(self.effects)+1]))
        return True

    def advance(self, seconds):
        """Integrate exact circular arcs in small chords, blocked before contact.

        Clock time and turning continue on a blocked translation. No wall
        slide, teleport, artificial push, position correction or special
        knowledge of the next objective is passed back to the navigator.
        """
        turn = self.rate*seconds*(int("D" in self.held)-int("A" in self.held))
        if "W" in self.held:
            # Ten milliseconds at practice speeds bows outward by less
            # than .001 units. Include that arc error in the swept width.
            steps = max(1, math.ceil(seconds/.01))
            delta = turn/steps
            length = self.speed*seconds/steps
            chord = length if not delta else length*math.sin(delta/2)/(delta/2)
            for step in range(steps):
                angle = self.heading+delta*(step+.5)
                p = self.x, self.z
                q = self.x+chord*math.cos(angle), self.z+chord*math.sin(angle)
                reason = self.field.blocked(p, q, self.field.radius+length*abs(delta)/8)
                if reason:
                    self.contacts[reason] += 1
                else:
                    self.x, self.z = q
                    self.distance += length
                self.track.append((self.time+(step+1)*seconds/steps, *self.coordinates(), reason))
        self.heading += turn
        self.time += seconds
        self.lease.expire()
        tick = int(self.time/.11)
        if tick > self.tick:
            self.tick = tick
            self._render(tick)

    def run(self):
        """Separate UI confirmation from actions, observed hits and clean release."""
        try:
            while True:
                self.driver.tick()
                self.advance(.023)
        except Stop as stop:
            matched, reason = stop.completed, str(stop)
        finally:
            status = self.lease.stop("end of field rehearsal")
        released = not (self.held or status["possibleHeld"] or status["releaseAttempts"])
        pilot = self.driver.pilot
        hits = self.game.receipt() if matched else None
        metrics = self.driver.observations.summary(completed=matched)
        forward = [(t, down) for t, k, down, _ in self.keys if k == "W"]
        return dict(classification="OFFLINE_IA_MODEL_ONLY", gameInputSent=False,
                    modelCompleted=matched and released and self.driver.actions > 0,
                    matchingModelEvent=matched, reason=reason, released=released,
                    seconds=round(self.time, 3), distance=round(self.distance, 3),
                    contacts=dict(self.contacts), forwardPresses=sum(down for _, down in forward),
                    forwardSeconds=round(sum(-t if down else t for t, down in forward), 3),
                    runningTurns=sum(down and overlap and k in ("A", "D")
                                     for _, k, down, overlap in self.keys),
                    actions=self.driver.actions, selections=pilot.selections, casts=pilot.casts,
                    interactions=pilot.interactions, placements=pilot.placements, heals=pilot.heals,
                    missed=pilot.missed, recoveries=pilot.nav.recoveries,
                    observedSteps=len(self.effects), distinctInteractions=len(self.interaction_targets),
                    observations=metrics, modelJournalHits=hits)
