"""Closed-loop installed Lua/Python check with deterministic desktop doubles.

Called only by check_live_addon.py. The Lua side owns the clocked journal,
UI events and spell book. Only RGB samples cross to the real driver. This
test never calls a Windows sender or RIFT. The course is a straight path.
"""
from test_ia_driver import Plant
from rift_taxi.ia.guard import Guard, Scope, Stop
from rift_taxi.ia.link import fingerprint, read_grid


class Paired(Plant):
    def __init__(self, game, switch=False):
        super().__init__()
        self.game, self.switch = game, switch
        self.x = 0.
        self._render()
        self.driver.guard = Guard(Scope.from_frame(self.frame), self.frame, start=self.t, seconds=80)

    def _render(self):
        values = self.game.render(self.x)
        self.frame = read_grid(tuple(values[i].to_bytes(3, "big")) for i in range(1, 209))

    def elapse(self, seconds):
        before = int(self.t/.11)
        super().elapse(seconds)
        if "W" in self.held:
            self.x += 6*seconds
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
        assert key in ("W", "MOUSE_LEFT")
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
        assert (pilot.casts, pilot.selections, pilot.interactions, pilot.placements) == (4, 3, 1, 1)
        assert pilot.heals == (2 if profile[-1] else 0)
        facts = p.driver.observations.summary()
        assert (facts["objectiveHits"], facts["distinctObjectiveTargets"]) == (4, 2)
    # The game swaps actors in the middle of W. The incoming player
    # must receive neither a follow-up click nor another movement edge.
    p = Paired(start(*profiles[1]), switch=True)
    result = p.run()
    assert not result.completed and "player" in str(result)
    assert [key for event, key in p.events if event == "down"] == ["MOUSE_LEFT", "W"]
    print("Paired encounter passed for five synthetic callings, failed healing and a mid-step switch")
