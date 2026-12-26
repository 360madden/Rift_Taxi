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
            # Only the simulated client sees the instantaneous yaw.
            self.game.click(getattr(self, "heading", None))
        return ok

    def run(self):
        try:
            for _ in range(3800):
                self.driver.tick()
                self.elapse(.023)
        except Stop as stop:
            self.assert_released()
            return stop
        raise AssertionError("no terminal event in paired encounter")


class Council(Paired):
    """The simulated game alone knows the angle and the next two spawns.

    The marker distance and surprise caster model the Silverwood recording.
    The level field, matching leader names and readiness response are test
    hypotheses. The real controller sees only the rendered add-on grid.
    """

    keys = ("W", "A", "D", "MOUSE_LEFT")

    def __init__(self, game, rate):
        self.heading, self.z, self.rate = 1.1, 0., rate
        super().__init__(game)

    def coordinates(self):
        return self.x, 8., self.z, self.heading

    def advance(self, seconds):
        change = self.rate*seconds*(int("D" in self.held)-int("A" in self.held))
        if "W" in self.held:
            self.x += 6.4*seconds*math.cos(self.heading+change/2)
            self.z += 6.4*seconds*math.sin(self.heading+change/2)
        self.heading += change

    def survey(self, scene):
        """Give only mapped encounters the optional sight and facing sensors."""
        from rift_taxi.ia.cover import SightGuide

        self.driver.pilot.sight = SightGuide(scene, self.frame.zone)
        self.driver.facing = self.stationary
        self.readings = 0

    def stationary(self):
        """Generate a pair of simulated bases independently of the last grid."""
        import struct
        from rift_taxi.ia.facing import Facing

        assert not self.held
        self.readings += 1
        # Forward here is +X at angle zero. The client's forward axis is +Z.
        x, z = math.cos(self.heading), math.sin(self.heading)
        basis = struct.unpack("<9I", struct.pack("<9f", z, 0., x, 0., 1., 0., -x, 0., z))
        return Facing(self.frame.actor, self.coordinates()[:3], basis, basis, self.t, self.t)


class Ravine(Council):
    """Gradual climb on the near side of a high area. No collision map."""

    def coordinates(self):
        return self.x, 8.+.045*self.x, self.z, self.heading


class Assassins(Ravine):
    """Independent 110 ms Lua client with a finite slanted obstacle.

    Project the attempted XZ position onto a line through (35.5, 0)
    until reaching the end at Z=2. The turn angle is unchanged on
    impact. The game alone handles visibility, spells and counters.
    """

    def __init__(self, game, rate):
        self.touched = False
        super().__init__(game, rate)
        self.heading = -.82

    def advance(self, seconds):
        super().advance(seconds)
        if self.z < 2. and 35.5+.55*self.z < self.x < 36.7:
            self.touched = True
            along = (.55*(self.x-35.5)+self.z)/(1.+.55**2)
            self.x, self.z = 35.5+.55*along, along


class Village(Assassins):
    """A level variant with a visible target on the far side of the face.

    The player can select the patrol while still behind cover. The Lua
    client's range and line checks govern whether a shot actually lands.
    """

    def coordinates(self):
        return self.x, 8., self.z, self.heading


class SurveyedCorner(Village):
    """An obstacle with selectable targets on its far side.

    Model the wall as two triangles for Taxi. The mock client independently
    checks each cast against its own plane. No spawn list reaches the pilot.
    """

    def __init__(self, game, rate):
        from rift_taxi.ia.geometry import Surface
        from test_ia_sight import flat

        super().__init__(game, rate)
        a, b = (24.5, 7., -20.), (36.6, 7., 2.)
        c, d = (36.6, 13., 2.), (24.5, 13., -20.)
        scene = flat(Surface("wall", (a, b, c)), Surface("wall", (a, c, d)))
        self.survey(scene)


class Storm(Council):
    """Delay visible spawns and refuse pose reads in the turn release tail.

    The starting yaw and journal counts model a failed physical attempt.
    All enemies, hit rules and the level field belong to this offline plant.
    """

    def __init__(self, game, rate):
        from test_ia_sight import flat

        super().__init__(game, rate)
        self.heading = -1.88
        self.turn_up = -math.inf
        self.survey(flat())

    def send(self, key, down):
        if not down and key in ("A", "D") and "W" not in self.held:
            self.turn_up = self.t
        return super().send(key, down)

    def stationary(self):
        assert self.t-self.turn_up >= .14, "read an unsettled turn"
        return super().stationary()


class Frostpaw(Council):
    """Sparse targets beyond a downhill lane. No NPCs exist at the landing.

    The driver sees terrain, two triangles and its own stationary basis.
    The client independently checks the crossing and withholds enemies
    until past it. The marker's elevation never becomes a terrain height.
    """

    def __init__(self, game, rate):
        from test_ia_sight import Cell, flat, wall

        super().__init__(game, rate)
        self.heading = -.22
        self.crossed = False

        def ground(x, z):
            a, b = self.height(x), self.height(x+2)
            return Cell(a, b, a, b)

        self.survey(flat(*wall(60., low=0., high=6., z0=-.6, z1=.6), floor=ground))

    @staticmethod
    def height(x):
        return 8.-.55*min(12., max(0., x-46.))

    def coordinates(self):
        return self.x, self.height(self.x), self.z, self.heading

    def advance(self, seconds):
        last_x, last_z = self.x, self.z
        super().advance(seconds)
        if last_x < 60. <= self.x:
            z = last_z+(self.z-last_z)*(60.-last_x)/(self.x-last_x)
            assert abs(z) > .6+.32, "collided with the modeled tree"
            self.crossed = True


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


def check_supplies(start):
    """Require all effects and a separate completion from the client.

    The quest ID is constant through the two pickups and their delivery.
    After the kill, selection either persists or must be recovered. Negative
    controls independently withhold each required external observation.
    """
    profiles = (("Birch", "rogue", "Ranger Shot", 35, "energy"),
                ("Gale", "warrior", "Axe Strike", 4, "power"),
                ("Willow", "cleric", "Hammer", 6, "mana"),
                ("Aster", "mage", "Arcane Bolt", 21, "mana"),
                ("Ash", "primalist", "Totem Strike", 12, "energy"))
    for profile in profiles:
        for mode in ("normal", "clear-target", "props", "split", "cargo", "fetch-tool",
                     "auto-credit", "bounty", "hunt-deliver", "hunt-auto", "hunt-tool", "hunt-tool-auto"):
            p = Paired(start(*profile, mode))
            outcome = p.run()
            assert outcome.completed, (profile, mode, str(outcome), p.frame)
            bounty = int(mode == "bounty")
            prefix = "pickup,pickup,deliver,drop,drop,deliver,"+"attack,"*(1+bounty)+"operate,operate,"
            hunt_tool = int(mode in ("hunt-tool", "hunt-tool-auto"))
            fetch = int(mode == "fetch-tool")
            assert p.game.receipt() == prefix+"acquire,"*fetch+"drop,"*hunt_tool+"grant,operate,attack"
            pilot = p.driver.pilot
            auto = 2 if mode in ("auto-credit", "hunt-auto") else int(mode == "hunt-tool-auto")
            assert pilot.interactions == 10+fetch+hunt_tool-auto and not pilot.placements
            assert pilot.casts == 8+2*(bounty+hunt_tool)
            assert pilot.selections == (14 if mode == "clear-target" else 12+fetch+bounty+hunt_tool)
    for mode, effects, cause in (("no-bag", 0, "quest bag"), ("group-only", 5, "required items"),
                                 ("no-rights", 3, "loot rights"), ("old-tool", 9, "quest ability"),
                                 ("no-grant", 10, "quest ability"), ("no-event", 12, "expired"),
                                 ("hunt-no-bag", 3, "quest bag"), ("hunt-no-grant", 10, "quest ability")):
        p = Paired(start(*profiles[0], mode))
        outcome = p.run()
        assert not outcome.completed and cause in str(outcome), (mode, str(outcome), p.frame)
        assert len(p.game.effects) == effects and not p.frame.finished
    print("Supply runs passed for all five callings, twelve journal/target paths and eight negative controls")


def check_fieldwork(start):
    """Use recorded journal wording with simulated grants and units.

    Each expected effect must occur in order. Defense hits must never
    count as named kills. No journal or damage total can replace the event.
    """
    for mode, events, counts, named in (
            ("wassail", ["thaw"]*8, (0, 8, 0), 0),
            ("assemble", ["assemble"]*8, (0, 8, 0), 0),
            ("drill", ["place", "pickup"]*8, (8, 8, 0), 0),
            ("probe", ["probe"]+["loot"]*10, (0, 11, 20), 20),
            ("defense", ["fight"]*4, (0, 0, 8), 0),
            ("defense-edge", ["fight"]*4, (0, 0, 8), 0)):
        p = Paired(start(mode))
        if mode in ("wassail", "assemble"):
            assert p.frame.other_objectives_clear and (p.frame.done, p.frame.total) == (0, 8)
            p.driver.guard = Guard(Scope.from_frame(p.frame), p.frame, start=p.t, seconds=80,
                                   fresh=p.frame)
        outcome = p.run()
        assert outcome.completed, (mode, str(outcome), p.frame)
        pilot = p.driver.pilot
        assert (pilot.placements, pilot.interactions, pilot.casts) == counts
        assert p.game.receipt() == (",".join(events), counts[2], named)
        observed = p.driver.observations.summary()
        assert (observed["playerHits"], observed["objectiveHits"]) == (counts[2], named)
        assert observed["distinctObjectiveTargets"] == (10 if mode == "probe" else 0)
        if mode in ("wassail", "assemble"):
            assert pilot.selections == 8 and 45 <= p.x <= 51
            # All eight subjects require a stop. A stale scan between
            # them must not add a start, brake, select, restart cycle.
            assert p.events.count(("down", "W")) == 8, (mode, p.events.count(("down", "W")))
        if mode == "defense-edge":
            assert 180.47 <= p.x < 210, p.x
    for mode, cause in (("lost-wassail", "quest ability"), ("wrong-wassail", "quest ability"),
                        ("unmarked-box", "interaction target"),
                        ("missing-gem", "interaction target"), ("high-site", "expired"),
                        ("wrong-probe", "quest ability"), ("idle-ally", "expired")):
        p = Paired(start(mode))
        outcome = p.run()
        assert not outcome.completed and cause in str(outcome), (mode, str(outcome), p.frame)
        pilot = p.driver.pilot
        assert not (pilot.casts or pilot.interactions or pilot.selections or p.frame.finished)
        assert pilot.placements == len(p.game.effects) == int(mode == "missing-gem")
        if mode == "missing-gem":
            assert 5 <= p.x < 8
        elif mode == "unmarked-box":
            # A journal marker permits approach only. The broad area
            # cannot authorize an interaction with a healthless prop.
            assert 4 <= p.x < 6
        else:
            assert p.x == 0
    print("Wassail, box assembly, drill and pickup, probe and loot, planar defense and seven stops passed")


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
    for profile in profiles[:5]:
        for rate in (math.pi, -2.4):
            p = Council(start(*profile[:-1], False, "council"), rate)
            assert p.frame.done == 0 and p.frame.total == 2 and not p.frame.can_target
            result = p.run()
            assert result.completed, (profile, rate, result, p.frame)
            assert p.game.receipt() == 6
            facts = p.driver.observations.summary(completed=True)
            assert p.driver.pilot.casts == 6 and p.driver.pilot.selections == 2
            assert facts["objectiveHits"] == 4 and facts["killStepsWithHits"] == 2
            assert facts["firstDone"] == 0 and facts["distinctObjectiveTargets"] == 2
    print("Paired council passed a facing-gated ambush and two objectives for five callings and both turn signs")
    for mode, scene in (("winterguard", Assassins), ("yetis", Ravine)):
        for profile in profiles[:5]:
            for rate in (math.pi, -2.4):
                p = scene(start(*profile[:-1], False, mode), rate)
                assert (p.frame.done, p.frame.total, p.frame.can_target) == (0, 8, True)
                result = p.run()
                assert result.completed, (mode, profile, rate, result, p.frame)
                assert p.game.receipt() == 16 and p.driver.pilot.selections > 8
                if mode == "winterguard":
                    assert p.touched and p.driver.pilot.nav.recoveries == 1
                else:
                    assert not p.driver.pilot.nav.recoveries
                facts = p.driver.observations.summary(completed=True)
                assert (facts["firstDone"], facts["killStepsWithHits"]) == (0, 8)
                assert (facts["objectiveHits"], facts["distinctObjectiveTargets"]) == (16, 8)
        print(f"Paired {mode} passed eight targets for five callings and both turn signs")
    # Start with the main kill counter and the empowered enemy open
    # together. The driver must handle a wildcat, then resume hunting
    # and switch targets when the first counter leaves the journal.
    for profile in profiles[:5]:
        for rate in (math.pi, -2.4):
            p = Village(start(*profile[:-1], False, "gustriders"), rate)
            assert (p.frame.done, p.frame.total) == (0, 6)
            result = p.run()
            assert result.completed, (profile, rate, str(result), p.frame)
            assert p.game.receipt() == 16 and p.game.defenses() == 1
            facts = p.driver.observations.summary(completed=True)
            assert (facts["firstTotal"], facts["distinctObjectiveTargets"]) == (6, 7)
            assert (facts["playerHits"], facts["objectiveHits"]) == (16, 14)
            assert p.driver.observations.kill_stages() == (6, 1)
            assert p.driver.pilot.selections == 7
            assert p.touched and p.driver.pilot.nav.recoveries
    print("Paired village hunt cleared a wildcat, cover, six Gustriders and the empowered target")
    # The second counter needs two different targets. Neither the ambush
    # nor a repeat hit on the first commander can finish that line.
    for profile in profiles[:5]:
        for rate in (math.pi, -2.4):
            p = SurveyedCorner(start(*profile[:-1], False, "legions"), rate)
            assert (p.frame.done, p.frame.total) == (0, 9)
            result = p.run()
            assert result.completed, (profile, rate, str(result), p.frame)
            assert p.game.receipt() == 24 and p.game.defenses() == 1
            assert p.driver.pilot.casts == 24
            facts = p.driver.observations.summary(completed=True)
            assert (facts["objectiveHits"], facts["distinctObjectiveTargets"]) == (22, 11)
            assert p.driver.observations.kill_stages() == (9, 2)
            sight = p.driver.pilot.sight
            assert p.readings and sight.blocks and sight.openings
            assert not p.touched and not p.driver.pilot.nav.recoveries
    print("Paired Winterguard Legions passed nine invaders and two commanders with sight and facing")
    # Blood on the Roots had one 0/8 counter at departure. From the
    # synthetic landing Taxi must skip the nearby lookalike, find a
    # firing lane, and register hits on eight different treants.
    for profile in profiles[:5]:
        for rate in (math.pi, -2.4):
            p = SurveyedCorner(start(*profile[:-1], False, "blackroot"), rate)
            assert (p.frame.done, p.frame.total) == (0, 8)
            p.driver.guard = Guard(Scope.from_frame(p.frame), p.frame, start=p.t, seconds=80,
                                   fresh=p.frame)
            result = p.run()
            assert result.completed, (profile, rate, str(result), p.frame)
            facts = p.driver.observations.summary(completed=True)
            assert p.game.receipt() == facts["objectiveHits"] == 16
            assert facts["distinctObjectiveTargets"] == facts["killStepsWithHits"] == 8
            sight = p.driver.pilot.sight
            assert p.readings and sight.blocks and sight.openings
            assert not p.touched and not p.driver.pilot.nav.recoveries
    print("Paired Blood on the Roots passed eight treants behind cover for five callings and both turn signs")
    # The 6+1 variant starts without a visible enemy. Force at least one
    # failed name search and a real turn before movement or combat.
    for profile in profiles[:5]:
        for rate in (3.04, -2.4):
            p = Storm(start(*profile[:-1], False, "storm"), rate)
            assert (p.frame.done, p.frame.total, p.frame.other_objectives_clear) == (0, 6, True)
            result = p.run()
            assert result.completed, (profile, rate, str(result), p.frame)
            assert p.game.receipt() == 16 and p.game.defenses() == 1
            facts = p.driver.observations.summary(completed=True)
            assert (facts["objectiveHits"], facts["distinctObjectiveTargets"]) == (14, 7)
            assert p.driver.observations.kill_stages() == (6, 1)
            keys = [key for event, key in p.events if event == "down"]
            assert keys[:2] == ["MOUSE_LEFT", "D"] and "W" in keys and p.readings
    print("Paired Storm Legion passed an empty landing, six invaders, one commander and an ambush")
    # A fresh marker at the landing allows one unsuccessful name search.
    # All nine subsequent acquisitions require actual spawns on the far
    # side of the obstacle. A party counter alone can never pass this.
    for profile in profiles[:5]:
        for rate in (math.pi, -2.4):
            p = Frostpaw(start(*profile[:-1], False, "frostpaw"), rate)
            assert (p.frame.done, p.frame.total) == (0, 9)
            result = p.run()
            assert result.completed, (profile, rate, str(result), p.frame)
            assert p.crossed and p.readings and p.driver.pilot.sight.checks
            assert p.game.receipt() == 18 and p.driver.pilot.selections == 10
            facts = p.driver.observations.summary(completed=True)
            assert facts["distinctObjectiveTargets"] == facts["killStepsWithHits"] == 9
            assert facts["objectiveHits"] == facts["playerHits"] == 18
            if profile[3] >= 21:
                assert p.events.count(("down", "W")) == 1
    print("Paired Frostpaw passed nine targets on a surveyed descent for five callings")
    # The game swaps actors in the middle of W. The incoming player
    # must receive neither a follow-up click nor another movement edge.
    p = Paired(start(*profiles[1]), switch=True)
    result = p.run()
    assert not result.completed and "player" in str(result)
    assert [key for event, key in p.events if event == "down"] == ["MOUSE_LEFT", "W"]
    print("Paired encounter passed for five synthetic callings, failed healing and a mid-step switch")


def check_field(lua, start):
    """Exercise the installed controller on a small, wholly invented field.

    The private Watch course is separate. This version makes the collision
    and credit controls reproducible on hosted CI without external files.
    """
    import gc
    import weakref
    from unittest.mock import patch
    from scripts.ia_field import scenarios
    from scripts.ia_field.book import Book
    from scripts.ia_field.scenarios import Case, Course, Profile, PROFILES, exercise, facing_passed
    from test_ia_field import Field, floor, wall

    field = Field(floor(64), wall(7., -4., 4.))
    course = Course("Workshop", ((0, 0), (17, 0), (35, 0), (39, 12), (22, 15), (0, 20)))
    # Retaining each finished plant through a Lua callback can consume
    # gigabytes in a field sweep. Inspect object reachability across
    # several calls on the same interpreter, without relying on RSS.
    plants = []

    class Observed(scenarios.Encounter):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            plants.append(weakref.ref(self))

    with patch.object(scenarios, "Encounter", Observed):
        for mode, rate in (("", math.pi), ("", -2.4), ("switch", math.pi), ("withhold", -2.4)):
            case = Case(course, PROFILES[0], heading=.18, rate=rate, control=mode)
            result = exercise(lua, start, field, case)
            assert result["passed"] and result["released"], result
            assert result["modelCompleted"] == (not mode)
    lua.gccollect()
    gc.collect()
    assert len(plants) == 3 and all(ref() is None for ref in plants), "retained finished IA client"
    # Exercise a data-only ability profile in hosted runs without
    # shipping anyone's actual book. No synthetic attack or recovery
    # spell is supplied alongside it. The Lua client enforces cost,
    # cooldown and cover, and requires five distinct defeated targets.
    spell = dict(id="bow", name="Ranger Shot", description="Deals 50 damage.",
                 rangeMax=30, costEnergy=5, cooldown=1.4)
    book = Book("rogue", "energy", "synthetic", {"bow": spell})
    hunt = Course("Thicket", ((0, 0), (35, 0), (2, 10), (-12, 20), (10, 30), (42, 12)), "hunt")
    case = Case(hunt, Profile.retained(book), heading=.2, rate=-2.4)
    result = exercise(lua, start, field, case, book=book)
    assert result["passed"] and result["participated"], result
    assert result["spells"] == ["Ranger Shot"]*10 and not result["heals"]

    # The previous rogue and the fake API's default rogue must leave
    # no energy on a mage. A mage with only a cross-resource attack
    # cannot spend an inherited energy pool, including on the first hit.
    mage = Book("mage", "mana", "synthetic", {"bow": spell})
    result = exercise(lua, start, field, Case(hunt, Profile.retained(mage)), book=mage)
    assert result["released"] and not result["matchingModelEvent"] and not result["casts"], result
    # Defensive recipients must be excluded even if the primary units
    # share a name and the journal label updates between targets.
    dens = Course("Dens", ((0, 0), (35, 0), (0, 32), (-37, 18), (4, 5), (-2, 14)), "den",
                  ((35, 8, 0, 15), (0, 8, 32, 15), (-37, 8, 18, 15)))
    case = Case(dens, Profile.retained(book), heading=.2)
    result = exercise(lua, start, field, case, book=book, details=True)
    assert result["passed"] and result["observations"]["killStepsWithHits"] == 3, result
    assert result["defenses"] == 2 and result["observations"]["objectiveHits"] == 6
    shots = result["shots"]
    assert len(shots) == 10 and all(s["spell"] == "Ranger Shot" for s in shots)
    assert sum(s["source"] == "ATTACKER" for s in shots) == 4
    assert all(math.dist(s["start"], s["end"]) <= 30.03 for s in shots)

    # The attacking unit is on the near side of the wall, with a
    # sliver of clear space by its end. Stepping forward after every
    # turn can put that same unit behind cover. A rejected direction
    # counts as an attempt only. Require each successful angle to come
    # from the model's private yaw, checked at the client action.
    cone = exercise(lua, start, field, case, book=book, details=True, require_facing=True)
    assert facing_passed(cone) and not cone["passed"], cone["reason"]
    assert len(cone["shots"]) == 10+cone["directionRejections"]
    assert any(s["source"] == "ATTACKER" and s["rejected"] == "facing" for s in cone["shots"])
    assert all((s["angle"] <= 60.) == bool(s["spell"]) for s in cone["shots"])
    # One instance reveals ten distinct units near a broad marker.
    # The other publishes only misleading names throughout the wait.
    douse = Course("Buckets", ((0, 0), (53, 0), (40, -5), (38, 6), (25, 4), (22, 20),
                               (32, 23), (12, 30), (0, 15), (-10, 6), (-20, 0)), "douse")
    for mode in ("", "missing"):
        case = Case(douse, PROFILES[2], control=mode)
        result = exercise(lua, start, field, case)
        assert result["passed"] and result["released"], result
        assert result["distinctInteractions"] == (0 if mode else 10)
    # Exercise the supply fixture with real X/Y/Z samples, line checks
    # and steering. The synthetic world includes an independent wall.
    supply = Course("Caravan", ((0, 0), (14, 7), (22, 8), (31, 7), (44, 3), (47, -9),
                                (34, -15), (21, -19), (13, -13), (2, -18), (-10, -18),
                                (-20, -8), (-25, 6)), "supplies")
    for profile in (PROFILES[0], PROFILES[2]):
        result = exercise(lua, start, field, Case(supply, profile), require_facing=True)
        assert facing_passed(result), result
        assert result["observedSteps"] == 12 and result["distinctInteractions"] == 10
        assert result["modelJournalHits"] == 8 and result["heals"] == 4
    print("Paired field passed for supplies, camp, hunt, dousing, den defense and three negative controls")
