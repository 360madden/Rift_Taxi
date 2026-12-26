"""Offline running-turn demonstration using public 10 Hz positions.

Specific rehearsals can also opt into a synthetic stationary reader.

All inputs terminate in the in-memory body below. No live adapter, add-on,
desktop, run directory or process is required.
"""
from __future__ import annotations

import math
import struct

from ..release_supervisor import ReleaseState
from .driver import Driver
from .facing import Facing
from .guard import Guard, Scope, Stop
from .link import Frame, Kind, Point, Source, fingerprint
from .navigation import horizontal
from .screen import Layout


def _ground(x, z):
    return round((8+.6*math.sin(x*.16)+.35*math.sin(z*.28))*64)/64


def _guide(distance):
    x = z = 0.
    for length, angle in ((17., 0.), (22., .58), (23., -.45), (21., .48)):
        step = min(distance, length)
        x += step*math.cos(angle)
        z += step*math.sin(angle)
        distance -= step
    return round(x*64)/64, _ground(x, z), round(z*64)/64


class MotionLab:
    """Exercise navigation, guards, input overlap and lease expiry on a private clock."""

    dry_run = False
    inputs = ("W", "A", "D")

    def __init__(self, speed=6.4, rate=math.pi, *, start=(0., 0.), heading=0., seconds=45):
        # Use a single clock for movement integration, screen publication
        # and the independent release state. Never mix in wall time. A
        # test field can specify an XZ spawn and private angle in radians.
        # Driver still has to learn course from its first displacement.
        self.speed, self.rate = speed, rate
        self.x, self.z = start
        self.heading, self.time = heading, 0.
        self.held = set()
        self.keys = []
        self.trace = []
        self.renewals = 0
        self.lease = ReleaseState(ttl_s=.70, clock=lambda: self.time, release=self._emergency)
        self._render(0)
        guard = Guard(Scope.from_frame(self.frame), self.frame, start=0., seconds=seconds)
        self.driver = Driver(guard, self, self, self, lambda *a, **k: None,
                             clock=lambda: self.time, sleep=self.advance)

    @property
    def alive(self):
        return not self.lease.stopped

    def simulated_facing(self, position: Point) -> Facing:
        """Produce two orientation bases from the model, only with all inputs up.

        Supply the model's own feet, independently of the last emitted
        grid. The real driver still checks the sample against that grid.
        """
        if self.held:
            raise Stop("Facing cannot be sampled during an input")
        angle = self.heading-math.pi/2
        c, s = math.cos(angle), math.sin(angle)
        words = struct.unpack("<9I", struct.pack("<9f", c, 0., -s, 0., 1., 0., s, 0., c))
        return Facing(self.frame.actor, position, words, words, self.time, self.time)

    def _render(self, tick):
        """Publish quantized location and guide data, withholding the actual yaw."""
        pos = round(self.x*64)/64, _ground(self.x, self.z), round(self.z*64)/64
        dest = _guide(10.+tick*.1*self.speed)
        self.trace.append((tick*.1, pos, self.heading, dest))
        self.frame = Frame(
            flags=0, sequence=tick, clock=tick*10, character=fingerprint("Practice@Local"),
            actor=1, zone=2, epoch=3, quest=4, objective=5, target=0, completed=0,
            position=pos, destination=dest, health=100, target_health=0,
            kind=Kind.ESCORT, source=Source.NEARBY, action=0, hover=0, reach=0,
            other_objectives_clear=True,  # This exercise has only an escort.
            done=0, total=1, hits=0, named_hits=0, finished=0, radius=0, controls=37).validated()

    def _walk(self, dx, dz):
        """Default to open ground. Other offline scenes can constrain the step."""
        self.x += dx
        self.z += dz

    def advance(self, seconds):
        """Integrate small arcs about their midpoint between screen samples."""
        turn = self.rate*seconds*(int("D" in self.held)-int("A" in self.held))
        if "W" in self.held:
            self._walk(self.speed*seconds*math.cos(self.heading+turn/2),
                       self.speed*seconds*math.sin(self.heading+turn/2))
        self.heading += turn
        self.time += seconds
        self.lease.expire()
        tick = int(self.time*10)
        if tick > self.frame.sequence:
            self._render(tick)

    def _emergency(self, key):
        self.held.discard(key)
        return True

    def reserve(self, key):
        return self.lease.command("reserve", key)

    def clear(self, key):
        return self.lease.command("clear", key)

    def renew(self):
        self.renewals += 1
        return self.lease.command("renew")

    def send(self, key, down):
        if key not in self.inputs or key not in self.lease.held or down == (key in self.held):
            raise Stop("Unexpected control in movement rehearsal")
        self.keys.append((self.time, key, down, "W" in self.held))
        if down:
            self.held.add(key)
        else:
            self.held.remove(key)
        return True

    def read(self):
        return self.frame

    def cursor(self):
        return (0, 0)

    def pressed(self):
        return self.held.copy()

    def stopping(self):
        return not self.alive

    def verify(self, control=0):
        if control:
            raise Stop("No buttons in movement rehearsal")

    def run(self):
        """Drive to the stationary guide and reconcile simulated DOWN/UP pairs."""
        driver = self.driver
        reached = False
        try:
            while True:
                driver.tick()
                if (self.frame.destination == _guide(83.) and not driver.pilot.nav.settling
                        and horizontal(self.frame.position, self.frame.destination) <= 4.5):
                    reached = True
                    reason = "Stopped within escort range after three bends"
                    break
                self.advance(.023)
        except Stop as exc:
            reason = str(exc)
        finally:
            status = self.lease.stop("end of movement rehearsal")
        settled = not (self.held or status["possibleHeld"] or status["releaseAttempts"])
        starts = [t for t, k, down, _ in self.keys if k == "W" and down]
        stops = [t for t, k, down, _ in self.keys if k == "W" and not down]
        turning = sum(down and overlap and key in ("A", "D") for _, key, down, overlap in self.keys)
        span = stops[-1]-starts[0] if starts and stops else 0.
        forward = sum(up-down for down, up in zip(starts, stops))
        return dict(classification="SYNTHETIC_MODEL_ONLY", gameInputSent=False, scenario="movement",
                    modelCompleted=reached and settled, reason=reason, released=settled,
                    travel=round(driver.pilot.nav.travelled, 3), seconds=round(self.time, 3),
                    forwardPresses=len(starts), runningTurns=turning, renewals=self.renewals,
                    forwardSeconds=round(forward, 3), forwardDuty=round(forward/span, 4) if span else 0.,
                    finalGap=round(horizontal(self.frame.position, _guide(83.)), 3))


class HuntLab(MotionLab):
    """Reusable in-memory battle controls and terminal receipt for local hunts.

    Each subclass provides its own synthetic journal, terrain, accepted
    button effects and separate quest completion event. Neither the
    controller nor the observations get access to that private state.
    """

    scenario: str
    inputs = MotionLab.inputs + ("MOUSE_LEFT",)
    layout = Layout(0, 0, 1920, 1080)

    def __init__(self, style, side, rate, speed, heading, seconds):
        self.style, self.side = style, side
        self.reach = {"melee": 4, "ranged": 35}[style]
        self.point, self.hover = (0, 0), 0
        self.contact = self.selected = False
        self.kills = self.hits = self.ready = 0
        self.finish = math.inf
        self.timeline = []
        super().__init__(speed, rate, heading=heading, seconds=seconds)

    def _note(self, event):
        self.timeline.append(dict(seconds=round(self.time, 1), event=event))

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
        raise NotImplementedError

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
        if stages := self.driver.observations.kill_stages():
            counts["killStageCounts"] = list(stages)
        starts = [t for t, k, down, _ in self.keys if k == "W" and down]
        stops = [t for t, k, down, _ in self.keys if k == "W" and not down]
        longest = max((up-down for down, up in zip(starts, stops)), default=0.)
        return dict(classification="SYNTHETIC_MODEL_ONLY", gameInputSent=False,
                    style=self.style, scenario=self.scenario, modelCompleted=completed and released,
                    reason=reason, released=released, seconds=round(self.time, 2),
                    travel=round(pilot.nav.travelled, 2), recoveries=pilot.nav.recoveries,
                    turns=sum(down and k in ("A", "D") for _, k, down, _ in self.keys),
                    forwardPresses=len(starts), longestForward=round(longest, 3),
                    casts=pilot.casts, heals=pilot.heals, selections=pilot.selections,
                    placements=pilot.placements, interactions=pilot.interactions,
                    itemsHeld={}, timeline=self.timeline, **counts)
