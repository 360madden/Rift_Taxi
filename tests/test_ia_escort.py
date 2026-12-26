"""Drive a synthetic escort from start through lost visibility and combat.

The guide moves on its own clock. Only catching up after the interruption
and the simulated ally's fight produces a matching quest completion event.
No game, native input or wall clock is accessed.
"""
import unittest

from test_ia_driver import Plant
from test_ia_guard import sample
from test_ia_policy import search
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source


class Escort(Plant):
    def __init__(self, speed):
        super().__init__()
        self.driver.guard.deadline = 125.
        self.speed = speed
        self.x, self.guide = 0., 9.
        self.selected = self.defended = False
        self._render()

    def _render(self):
        hidden = 8.3 <= self.t < 12
        fight = self.t >= 15. and not self.defended
        self.guide = min(56., 9.+1.8*(self.t-1))
        complete = self.defended and self.guide == 56. and abs(self.x-self.guide) <= 5.
        hover = next((i for i in range(1, 11) if self.layout.control(i) == self.point), 0)
        # The end marker stays visible during an occlusion. The group
        # member's hostile NPC temporarily replaces the guide before
        # selection. The same source code does not imply the same action.
        destination = 105. if hidden else self.x+5 if fight else self.guide
        self.frame = sample(
            search(), int(self.t*10), kind=Kind.ESCORT, position=(self.x, 8., 0.),
            source=Source.MARKER if hidden else Source.ASSIST if self.selected else Source.NEARBY,
            destination=(destination, 8., 0.), hover=hover, done=0, total=1,
            controls=5 if hidden or self.selected else 7 if fight else 37,
            target=555 if self.selected else 0, target_health=100 if self.selected else 0,
            action=1 if self.selected else 0, hits=int(self.defended), named_hits=0,
            quest=888 if complete else 222, completed=222 if complete else 0, finished=int(complete),
        )

    def elapse(self, seconds):
        before = int(10*self.t)
        super().elapse(seconds)
        if "W" in self.held:
            self.x += self.speed*seconds
        if int(10*self.t) != before:
            self._render()

    def send(self, key, down):
        f = self.frame
        if down and key != "MOUSE_LEFT":
            assert key == "W" and f.following and f.destination[0]-self.x > 4.
        ok = super().send(key, down)
        if key == "MOUSE_LEFT" and not down:
            if f.hover == 7:
                assert not f.following and f.can_target
                self.selected = True
            else:
                assert f.hover == 1 and f.source == Source.ASSIST and self.selected
                self.selected, self.defended = False, True
        return ok


class EscortTests(unittest.TestCase):
    def test_catch_up_after_lost_sight_and_rejoin_after_assist(self):
        for speed in (5., 6.4, 7.3):
            with self.subTest(speed=speed):
                game = Escort(speed)
                with self.assertRaises(Stop) as stopped:
                    for _ in range(6000):
                        game.driver.tick()
                        game.elapse(.023)
                self.assertTrue(stopped.exception.completed, str(stopped.exception))
                self.assertEqual((game.driver.pilot.selections, game.driver.pilot.casts), (1, 1))
                self.assertFalse(game.held or game.ledger)
                self.assertGreaterEqual(game.x, 51.)
                facts = game.driver.observations.summary()
                self.assertEqual((facts["playerHits"], facts["objectiveHits"]), (1, 0))
