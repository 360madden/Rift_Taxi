"""Simulated kill quest using the Windows driver's public interfaces.

Exercise the timing pattern from the supervised dune encounter without
shipping player, party, build or location data. Terrain, enemies and
responses are an independent model. In particular, nothing in this test
can establish live kills or agreement with an actual game's collision.
"""
import math
import unittest

from test_ia_driver import Plant
from test_ia_guard import sample
from test_ia_policy import combat
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Source


class Dune(Plant):
    """Three targets behind a ridge, drawn at ten UI updates per second.

    Each shot takes a half second to show a cooldown. A later hit arrives
    before the in-combat bit. After each kill the target button has been
    redrawn and will only report entry after an intervening hover elsewhere.
    Selection, casts and trial termination all use the actual Driver.
    """

    def __init__(self, base_speed=6., latency=.56):
        super().__init__()
        self.driver.guard.deadline = 120.
        self.speed, self.latency = base_speed, latency
        self.x = self.z = self.heading = 0.
        self.kills = self.hits = self.blocked = self.reentries = 0
        self.selected = self.lost_hover = False
        self.shot = None
        self.next_ready = 0.
        self.hp = 100
        self.casts = []
        self._render()

    @property
    def point3(self):
        # A gentle first 20 units then a slope with a lip at 25.
        height = min(self.x, 20)*.08 + min(max(0., self.x-20), 3)*.43
        height += min(2., max(0., self.x-23))*.78
        return tuple(round(v*64)/64 for v in (self.x, height, self.z))

    def _render(self):
        complete = self.kills == 3
        selected = self.selected and not complete
        position = self.point3
        # Ranged NPCs in different positions. Use an actual 3D range test.
        goal = ((46., 0., 0.), (55., 2., 5.), (64., 1., -3.))[min(self.kills, 2)]
        button = next((i for i in range(1, 9) if self.point == self.layout.control(i)), 0)
        if self.lost_hover and button == 5:
            self.reentries += 1
            self.lost_hover = False
        if button == 7 and self.lost_hover:
            button = 0
        ready = self.t >= self.next_ready and math.dist(position, goal) <= 35
        if self.shot is not None and self.t-self.shot >= self.latency:
            ready = False
        self.frame = sample(
            combat(), int(self.t*10), position=position, destination=goal, hover=button,
            flags=129 if self.hp < 100 and self.t >= self.next_ready-.1 else 0,
            source=Source.OBJECTIVE if selected else Source.MARKER, controls=5 if selected else 7,
            target=400+self.kills if selected else 0, target_health=self.hp if selected else 0,
            action=(2, 3, 1)[min(self.kills, 2)] if selected and ready else 0,
            hits=self.hits, named_hits=self.hits, done=self.kills, total=3,
            quest=777 if complete else 222, finished=int(complete), completed=222 if complete else 0,
        )

    def elapse(self, seconds):
        before = int(10*self.t)
        super().elapse(seconds)
        if "W" in self.held:
            self.x += self.speed*seconds*math.cos(self.heading)
            self.z += self.speed*seconds*math.sin(self.heading)
        if "A" in self.held or "D" in self.held:
            self.heading += 3.14*seconds*(1 if "D" in self.held else -1)
        if self.shot is not None and self.t-self.shot >= 1.12:
            self.hp -= 50
            self.hits += 3
            self.shot = None
            if not self.hp:
                self.kills += 1
                self.hp = 100
                self.selected, self.lost_hover = False, True
        if int(10*self.t) != before:
            self._render()

    def send(self, key, down):
        ok = super().send(key, down)
        if down or key != "MOUSE_LEFT":
            return ok
        f = self.frame
        if f.hover == 7:
            assert f.can_target and not self.selected
            self.selected = True
        else:
            assert self.selected and f.hover == f.action and f.action in (1, 2, 3)
            self.casts.append((self.kills, self.x, f.action))
            if self.x < 24.5:
                self.blocked += 1
            else:
                assert self.shot is None, "duplicate shot before acknowledgement"
                self.shot, self.next_ready = self.t, self.t+1.48
        return ok


class DuneTests(unittest.TestCase):
    def test_credit_without_rearming_after_cover_redraw_or_in_range_cooldown(self):
        for speed in (5.8, 6.4, 7.3):
            with self.subTest(speed=speed):
                game = Dune(speed)
                with self.assertRaises(Stop) as stopped:
                    for _ in range(6500):
                        game.driver.tick()
                        game.elapse(.023)
                self.assertTrue(stopped.exception.completed, (str(stopped.exception), game.casts))
                self.assertEqual((game.kills, game.hits, game.reentries), (3, 18, 2))
                self.assertEqual(game.driver.pilot.selections, 3)
                self.assertGreaterEqual(game.blocked, 2)
                self.assertLessEqual(game.blocked, 3)
                self.assertEqual([s for _, _, s in game.casts[-6:]], [2, 2, 3, 3, 1, 1])
                self.assertFalse(game.held or game.ledger)
                # Once the projectile lands do not lunge during cooldown.
                for i in range(0, 6, 2):
                    pair = game.casts[-6:][i:i+2]
                    self.assertEqual(pair[0][1], pair[1][1])
