"""Simulated end-to-end adventure run using the same driver as the live CLI.

The deterministic plant advances during input and between observations.
Taxi only sees 10 Hz quantized add-on frames. Targets and objective credit
appear exclusively in response to released, eligible button activations.
"""
import math
import unittest

from test_ia_driver import Plant
from test_ia_guard import sample
from test_ia_policy import combat
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.navigation import horizontal


class Adventure(Plant):
    """Two kills followed by a captive. The first shot misses until facing."""

    def __init__(self, turn_rate):
        super().__init__()
        self.direction, self.turn_rate = 2.2, turn_rate
        self.x = self.z = 0.
        self.stage = self.damage = self.misses = self.targets = 0
        self.health = 100
        self.selected = False
        self.recharging = 0.
        self.waited = 0
        self._refresh()

    def _refresh(self):
        destination = [(69., 0., -15.), (84., 0., 12.), (71., 0., 21.), (0., 0., 0.)][self.stage]
        pos = round(self.x*64)/64, 0., round(self.z*64)/64
        dist = horizontal(pos, destination)
        near = dist < 37
        interact = self.stage == 2
        reach = (24, 5, 3, 0)[self.stage]
        source = (Source.INTERACTION if interact else Source.OBJECTIVE) if self.selected else (
            Source.NEARBY if near else Source.MARKER)
        action = 0
        if self.selected and dist <= reach and self.t >= self.recharging:
            action = 8 if interact else (1 if self.damage % 2 == 0 else 3)
        hover = next((b for b in range(1, 9) if self.point == self.layout.control(b)), 0)
        self.frame = sample(combat(), int(self.t*10), flags=0, position=pos,
                            destination=destination, source=source, reach=reach,
                            quest=222 if self.stage < 3 else 333,
                            completed=222 if self.stage == 3 else 0, finished=int(self.stage == 3),
                            kind=Kind.INTERACT if interact else Kind.KILL, health=int(self.health),
                            objective=334 if interact else 333, done=self.stage if not interact else 0,
                            total=2 if not interact else 1, hits=self.damage, named_hits=self.damage,
                            target=520+self.stage if self.selected else 0,
                            target_health=100 if self.selected else 0,
                            controls=1 if self.selected or not near else 3, hover=hover, action=action)

    def elapse(self, seconds):
        prior = int(10*self.t)
        super().elapse(seconds)
        if "W" in self.held:
            self.x += 6.4*seconds*math.cos(self.direction)
            self.z += 6.4*seconds*math.sin(self.direction)
        if "A" in self.held or "D" in self.held:
            self.direction += self.turn_rate*seconds*(1 if "D" in self.held else -1)
        if self.health < 100:
            self.waited += int(not self.held)
            self.health = min(100., self.health+seconds*8)
        if int(10*self.t) != prior:
            self._refresh()

    def send(self, key, down):
        ok = super().send(key, down)
        if key != "MOUSE_LEFT" or down:
            return ok
        frame = self.frame
        assert self.health >= 80 and frame.hover and self.point == self.layout.control(frame.hover)
        if frame.hover == 7:
            assert frame.can_target and not self.selected
            self.targets += 1
            self.selected = True
        elif frame.hover == 8:
            assert self.stage == 2 and frame.action == 8
            self.stage, self.selected = 3, False
        else:
            assert frame.action == frame.hover and self.stage < 2
            angle = math.atan2(frame.destination[2]-self.z, frame.destination[0]-self.x)
            if not self.misses or math.cos(angle-self.direction) < .7:
                self.misses += 1
                return ok
            self.damage += 1
            self.recharging = self.t+1.1
            if self.damage % 2 == 0:
                self.stage, self.selected = self.stage+1, False
                if self.stage == 1:
                    self.health = 42
        return ok


class EncounterTests(unittest.TestCase):
    def test_entire_quest_stops_without_touching_the_following_adventure(self):
        for turn_rate in (3.14, -2.5):
            with self.subTest(rate=turn_rate):
                sim = Adventure(turn_rate)
                sim.driver.guard.deadline = 180.
                with self.assertRaises(Stop) as result:
                    for _ in range(10000):
                        sim.driver.tick()
                        sim.elapse(.023)
                self.assertTrue(result.exception.completed, str(result.exception))
                self.assertEqual((sim.stage, sim.damage, sim.targets), (3, 4, 3))
                self.assertTrue(sim.misses and sim.waited)
                self.assertEqual(sim.driver.pilot.interactions, 1)
                self.assertFalse(sim.ledger or sim.held)
                self.assertFalse(sim.frame.target)
                self.assertGreater(sim.driver.pilot.nav.travelled, 85)
