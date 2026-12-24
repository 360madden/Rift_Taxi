"""Closed-loop installed Lua/Python check with deterministic desktop doubles.

Called only by check_live_addon.py. The Lua side owns the clocked journal,
UI events and spell book. Only RGB samples cross to the real driver. This
test never calls a Windows sender or RIFT. The terrain and heading are
private to the plant. Taxi has only its status grid and elapsed time.
"""
import math

from test_ia_driver import Plant
from rift_taxi.ia.guard import Guard, Scope, Stop
from rift_taxi.ia.link import fingerprint, read_grid


class Paired(Plant):
    keys = ("W", "MOUSE_LEFT")

    def __init__(self, game, switch=False):
        super().__init__()
        self.game, self.switch = game, switch
        self.x = 0.
        self._render()
        self.driver.guard = Guard(Scope.from_frame(self.frame), self.frame, start=self.t, seconds=80)

    def _render(self):
        values = self.game.render(*self.coordinates())
        self.frame = read_grid(tuple(values[i].to_bytes(3, "big")) for i in range(1, 209))

    def coordinates(self):
        return self.x, 8., 0.

    def advance(self, seconds):
        if "W" in self.held:
            self.x += 6*seconds

    def elapse(self, seconds):
        before = int(self.t/.11)
        super().elapse(seconds)
        self.advance(seconds)
        if "W" in self.held:
            if self.switch:
                self.game.changeActor()
                self.switch = False
        if int(self.t/.11) != before:
            self._render()

    def position(self, x, y):
        button = next(i for i in range(1, 11) if self.layout.control(i) == (x, y))
        self.game.point(button)
        return super().position(x, y)

    def send(self, key, down):
        assert key in self.keys
        ok = super().send(key, down)
        if key == "MOUSE_LEFT" and not down:
            self.game.click()
        return ok

    def run(self):
        try:
            for _ in range(3800):
                self.driver.tick()
                self.elapse(.023)
        except Stop as stop:
            assert not self.held and not self.ledger
            assert [k for e, k in self.events if e == "down"] == [k for e, k in self.events if e == "up"]
            return stop
        raise AssertionError("no terminal event in paired encounter")


class Ridge(Paired):
    keys = ("W", "A", "D", "MOUSE_LEFT")

    def __init__(self, game, rate):
        self.heading, self.z, self.rate = -2.1, 0., rate
        self.furthest = 0.
        super().__init__(game)

    def coordinates(self):
        x, z = self.x, self.z
        ramp = max(0., min(x-10., 26.-x, 5., (13.-abs(z))*.5))
        return x, 8.+.13*x+.5*ramp, z

    def advance(self, seconds):
        if "W" in self.held:
            self.x += math.cos(self.heading)*6.4*seconds
            self.z += math.sin(self.heading)*6.4*seconds
            assert not (17.6 <= self.x < 22 and abs(self.z) < 5.), "ran into the rock face"
            self.furthest = max(self.furthest, abs(self.z))
        if "A" in self.held or "D" in self.held:
            self.heading += self.rate*seconds*(1 if "D" in self.held else -1)


def check_encounters(start):
    # Each actor gets a different name, calling, spell name, resource,
    # reach and sometimes a heal. No saved character profile is reused.
    profiles = (
        ("Birch", "rogue", "Ranger Shot", 35, "energy", False),
        ("Gale", "warrior", "Axe Strike", 4, "power", True),
        ("Aster", "mage", "Flame Dart", 21, "mana", True),
        ("Willow", "cleric", "Hammer", 6, "mana", False),
        ("Ash", "primalist", "Totem Strike", 12, "energy", False),
        ("Briar", "mage", "Briar Bolt", 15, "mana", "blocked"),
    )
    for profile in profiles:
        p = Paired(start(*profile))
        assert p.frame.character == fingerprint(profile[0]+"@World")
        outcome = p.run()
        assert outcome.completed, (profile, str(outcome), p.x, p.frame)
        assert p.game.receipt() == 4
        pilot = p.driver.pilot
        assert (pilot.casts, pilot.selections, pilot.interactions, pilot.placements) == (4, 3, 1, 2)
        assert pilot.heals == (2 if profile[-1] else 0)
        facts = p.driver.observations.summary()
        assert (facts["objectiveHits"], facts["distinctObjectiveTargets"]) == (4, 2)
    # No Light Home showed an area 245 units away with radius 200.
    # Exercise both possible API outcomes without assuming which world
    # objects RIFT will actually report to its public unit interface.
    for form in ("units", "objects"):
        p = Paired(start(*profiles[0], form))
        assert p.frame.named_interaction and p.frame.done == 0 and p.frame.total == 10
        result = p.run()
        pilot = p.driver.pilot
        assert pilot.casts == 0
        if form == "units":
            assert result.completed, (str(result), p.x, p.frame)
            assert p.game.receipt() == 0
            assert (pilot.interactions, pilot.selections) == (10, 10)
        else:
            assert not result.completed and "interaction target" in str(result)
            assert 45 <= p.x < 55 and not pilot.interactions and not pilot.selections
    print("Paired dousing task passed for ten named units and an unavailable-object stop")
    for rate in (3.14, -2.4):
        p = Ridge(start(*profiles[0][:-1], True, "ridge"), rate)
        assert p.frame.done == 0 and p.frame.total == 5 and not p.frame.can_target
        result = p.run()
        assert result.completed, (result, p.frame)
        assert p.game.receipt() == 10 and p.furthest > 5
        pilot = p.driver.pilot
        assert (pilot.casts, pilot.selections, pilot.heals, pilot.nav.recoveries) == (10, 5, 5, 1)
        summary = p.driver.observations.summary()
        assert summary["firstDone"] == 0 and summary["firstTotal"] == 5
        assert summary["distinctObjectiveTargets"] == 5 and summary["objectiveHits"] == 10
        assert p.driver.observations.summary(completed=result.completed)["killStepsWithHits"] == 5
    print("Paired ridge passed from zero to five targets with healing and both turn conventions")
    # The game swaps actors in the middle of W. The incoming player
    # must receive neither a follow-up click nor another movement edge.
    p = Paired(start(*profiles[1]), switch=True)
    result = p.run()
    assert not result.completed and "player" in str(result)
    assert [key for event, key in p.events if event == "down"] == ["MOUSE_LEFT", "W"]
    print("Paired encounter passed for five synthetic callings, failed healing and a mid-step switch")
