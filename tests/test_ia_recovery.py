"""A changing IA, driven by the normal controller against a synthetic game.

Movement, health, cooldowns and journal credit have independent timelines.
There are no shortcuts into the Pilot and no desktop input dependencies.
"""
import unittest

from test_ia_driver import Plant
from test_ia_guard import sample
from test_ia_policy import combat
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source


class Mission(Plant):
    """Travel to a camp, survive an attack and use a tool at two sites."""

    def __init__(self, credit=True, speed=6.4):
        super().__init__()
        self.driver.guard.deadline = 160.
        self.speed, self.credit = speed, credit
        self.x = 0.
        self.site = 0
        self.arrived = False
        self.heal_at = self.kill_at = self.grant_at = None
        self.clicks = []
        self._render()

    def _render(self):
        self.arrived = self.arrived or abs(12.-self.x) <= 1.8
        incoming = self.arrived and self.kill_at is None
        health = 100
        if self.arrived:
            if self.heal_at is None or self.t-self.heal_at < .3:
                health = 30
            elif self.kill_at is None or self.t-self.kill_at < 1.7:
                health = 67
        if self.grant_at is not None and self.credit and self.t >= self.grant_at:
            self.site += 1
            self.grant_at = None
        # Tiny marker noise after activation must never trigger another use.
        goal = 12. if not self.arrived else 24.+11*self.site
        if self.grant_at and int(10*self.t) % 2:
            goal += .125
        action = 0
        if incoming:
            goal = self.x+5
            action = 9 if health < 55 else 1
        elif self.arrived and abs(goal-self.x) <= 3:
            action = 10
        hover = next((b for b in range(1, 11) if self.layout.control(b) == self.point), 0)
        complete = self.site == 2
        self.frame = sample(
            combat(), int(self.t*10), position=(self.x, 8., 0.), destination=(goal, 8., 0.),
            kind=Kind.TOOL if self.arrived else Kind.TRAVEL, objective=45 if self.arrived else 44,
            source=Source.ATTACKER if incoming else Source.MARKER,
            action=action, hover=hover, health=health, flags=129 if incoming else 0,
            controls=13 + (16 if self.arrived else 0), radius=0, target=26 if incoming else 0,
            target_health=100 if incoming else 0, hits=int(self.kill_at is not None), named_hits=0,
            done=self.site, total=2 if self.arrived else 1,
            quest=999 if complete else 222, finished=int(complete), completed=222 if complete else 0,
        )

    def elapse(self, seconds):
        before = int(10*self.t)
        super().elapse(seconds)
        if "W" in self.held:
            self.x += self.speed*seconds
        if int(10*self.t) != before:
            self._render()

    def send(self, key, down):
        if down and key != "MOUSE_LEFT":
            assert key == "W" and self.frame.health >= 80 and not self.frame.combat
        ok = super().send(key, down)
        if down or key != "MOUSE_LEFT":
            return ok
        button = self.frame.hover
        assert button == self.frame.action
        self.clicks.append(button)
        if button == 9:
            assert self.heal_at is None and self.frame.health == 30
            self.heal_at = self.t
        elif button == 1:
            assert self.frame.health == 67 and self.frame.source == Source.ATTACKER
            self.kill_at = self.t
        else:
            assert button == 10 and self.grant_at is None and self.frame.placement_ready
            assert abs(self.x-(24+11*self.site)) <= 3
            self.grant_at = self.t+1.9
        return ok


class MissionTests(unittest.TestCase):
    def run_mission(self, game):
        with self.assertRaises(Stop) as stopped:
            for _ in range(7200):
                game.driver.tick()
                game.elapse(.023)
        self.assertFalse(game.held or game.ledger)
        self.assertEqual((game.driver.pilot.heals, game.driver.pilot.casts), (1, 1))
        self.assertEqual([v for e, v in game.events if e == "down"],
                         [v for e, v in game.events if e == "up"])
        return stopped.exception

    def test_survive_rest_then_use_tool_at_distinct_sites_until_event(self):
        for speed in (5.8, 6.4, 7.3):
            with self.subTest(speed=speed):
                game = Mission(speed=speed)
                stop = self.run_mission(game)
                self.assertTrue(stop.completed, str(stop))
                self.assertEqual(game.clicks, [9, 1, 10, 10])
                self.assertEqual((game.site, game.driver.pilot.placements), (2, 2))

    def test_no_credit_stops_without_retrying_the_tool(self):
        game = Mission(credit=False)
        stop = self.run_mission(game)
        self.assertFalse(stop.completed)
        self.assertIn("no journal progress", str(stop))
        self.assertEqual(game.clicks, [9, 1, 10])
        self.assertEqual((game.site, game.driver.pilot.placements), (0, 1))
