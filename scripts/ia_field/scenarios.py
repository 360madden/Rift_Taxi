"""Repeatable Instant Adventure courses for the private offline field check.

The Watch points below are hand-selected model spawns in the inspected
frame. The optional Den course uses recorded unit and marker locations
on a different patch. Neither source supplies steering points or inputs.
Each case starts a fresh fake game and driver. Lua alone advances the
journal. Python checks its effects against observed frames after shutdown.
Except for the injected Lua harness this uses only the standard library.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import product
import math

from rift_taxi.ia.link import Kind, fingerprint
from rift_taxi.ia.cover import SightGuide
from rift_taxi.ia.navigation import Navigator
from rift_taxi.ia.sight import Scene
from .book import Book
from .encounter import Encounter
from .geometry import Field, XZ
from .guidance import FieldGuide


@dataclass(frozen=True)
class Course:
    name: str
    points: tuple[XZ, ...]
    mode: str = "camp"
    markers: tuple[tuple[float, float, float, int], ...] = ()

    def __post_init__(self):
        if (self.mode not in ("camp", "hunt", "douse", "den", "supplies") or len(self.points) != len(self.roles)
                or len(self.markers) != (3 if self.mode == "den" else 0)):
            raise ValueError("unexpected IA course or spawn count")

    @property
    def steps(self):
        return {"camp": 5, "hunt": 5, "douse": 10, "den": 3, "supplies": 12}[self.mode]

    @property
    def first_total(self):
        if self.mode == "supplies":
            return 1  # two separate pickups are needed for one delivery
        return 2 if self.mode == "camp" else self.steps

    @property
    def roles(self):
        if self.mode == "hunt":
            return ("start", *(f"creature{i}" for i in range(5)))
        if self.mode == "douse":
            return ("start", *(f"barrel{i}" for i in range(10)))
        if self.mode == "den":
            return "start", "den0", "den1", "den2", "alpha1", "alpha2"
        if self.mode == "supplies":
            return ("start", *(f"supply{i}" for i in range(1, self.steps+1)))
        return "start", "first", "second", "captive", "site1", "site2"


# The camp opens on the same diagonal as the source intersection review.
# The hunt starts with no matching NPC in range and crosses a fence.
CAMP = Course("Camp", ((7188, 3014), (7204, 3030), (7209, 3019), (7184, 3038),
                       (7216, 3039), (7207, 3020)))
HUNT = Course("Hunt", ((7176, 3042), (7208, 3020), (7184, 3039), (7203, 3064),
                       (7175, 3058), (7209, 3036)), "hunt")
# Model the distant area from No Light Home, then require a different
# named unit for each interaction. The true event took place elsewhere.
DOUSE = Course("Douse", ((7173, 3042), (7226, 3042), (7216, 3039), (7208, 3019),
                         (7186, 3038), (7178, 3050), (7192, 3064), (7205, 3068),
                         (7217, 3057), (7204, 3030), (7196, 3045)), "douse")
# Invented supply loop through the Watch survey. These are positions in
# the fake client only. The add-on has to resolve each of the twelve
# stages, including both returns with inventory, from live_supplies.lua.
SUPPLIES = Course("Supplies", ((7173, 3042), (7184, 3038), (7196, 3045), (7209, 3036),
                               (7216, 3039), (7226, 3042), (7217, 3057), (7205, 3068),
                               (7192, 3064), (7175, 3058), (7178, 3050), (7184, 3039),
                               (7204, 3030)), "supplies")


@dataclass(frozen=True)
class Profile:
    label: str
    calling: str
    spell: str | None
    reach: int | None
    resource: str
    heal: bool = True

    @classmethod
    def retained(cls, book: Book):
        # Let the add-on decide reach and usable skills. No synthetic
        # attack or self-heal may leak into this profile.
        return cls("Retained", book.calling, None, None, book.resource, False)


PROFILES = (
    Profile("Close", "warrior", "Axe Strike", 4, "power"),
    Profile("Medium", "primalist", "Totem Strike", 12, "energy"),
    Profile("Ranged", "rogue", "Ranger Shot", 30, "energy"),
    Profile("Caster", "mage", "Flame Dart", 21, "mana"),
    Profile("Hammer", "cleric", "Hammer", 6, "mana"),
)


@dataclass(frozen=True)
class Case:
    course: Course
    profile: Profile
    heading: float = math.pi/4
    rate: float = math.pi
    speed: float = 6.4
    control: str = ""


def matrix(course, book=None):
    """Cartesian product, including opposite turn conventions. Keep every result."""
    profiles = PROFILES[:1] if course.mode == "douse" else PROFILES[:3]
    if book and course.mode != "douse":
        profiles += (Profile.retained(book),)
    for profile, rate, angle, speed in product(profiles, (math.pi, -2.4),
                                               range(0, 360, 30), (5.8, 7.3)):
        yield Case(course, profile, math.radians(angle), rate, speed)


class _Switch(Encounter):
    """The next real Lua grid changes identity with a forward key down."""

    changed = None

    def _render(self, tick):
        if "W" in self.held and self.changed is None:
            self.changed = self.time
            self.game.changeActor()
        super()._render(tick)


def participated(case: Case, result: dict) -> bool:
    """Require the player's effects AND the matching event, even after a recovery."""
    if (case.control or not result["released"] or result["gameInputSent"]
            or not result["modelCompleted"] or not result["matchingModelEvent"]
            or result["observedSteps"] != case.course.steps):
        return False
    obs = result["observations"]
    count = case.course.first_total
    if obs["firstDone"] != 0 or obs["firstTotal"] != count:
        return False
    if case.course.mode == "supplies":
        return (result["distinctInteractions"] == result["interactions"] == 10
                and result["selections"] == 12 and result["placements"] == 0
                and result["heals"] == (4 if case.profile.heal else 0)
                and result["casts"] == 8+result["rejectedEffects"]
                and result["modelJournalHits"] == obs["playerHits"] == obs["objectiveHits"] == 8
                and obs["distinctObjectiveTargets"] == 4)
    if case.course.mode == "douse":
        return (result["interactions"] == result["distinctInteractions"] == result["selections"] == count
                and result["casts"] == result["placements"] == result["heals"] == 0
                and result["modelJournalHits"] == obs["playerHits"] == obs["objectiveHits"] == 0
                and obs["distinctObjectiveTargets"] == 0 and obs["lastDone"] in (count-1, count))
    if case.course.mode == "den":
        # Two unrelated attackers may be fought only in self-defense.
        # Distance can reject a selection before the client exposes the
        # den. Require all three credited recipients and six direct hits.
        return (result["defenses"] == 2 and result["interactions"] == result["placements"] == 0
                and result["heals"] == (5 if case.profile.heal else 0)
                and result["casts"] == 10+result["rejectedEffects"] and result["selections"] >= 3
                and result["modelJournalHits"] == obs["playerHits"] == 10
                and obs["objectiveHits"] == 6 and obs["killStepsWithHits"] == count
                and obs["distinctObjectiveTargets"] == count)
    hunt = case.course.mode == "hunt"
    return (result["casts"] == count*2+result["rejectedEffects"]
            and result["modelJournalHits"] == count*2
            and result["heals"] == (count if case.profile.heal else 0)
            and result["selections"] == (5 if hunt else 3)
            and result["interactions"] == (0 if hunt else 1)
            and result["placements"] == (0 if hunt else 2)
            and obs["distinctObjectiveTargets"] == count
            and obs["playerHits"] == obs["objectiveHits"] == count*2
            and (not hunt or obs["killStepsWithHits"] == count))


def passed(case: Case, result: dict) -> bool:
    """Separate complete participation from a clean run or expected negative stop."""
    if not result["released"] or result["gameInputSent"]:
        return False
    if case.control:
        if result["matchingModelEvent"] or result["modelCompleted"]:
            return False
        if case.control == "switch":
            return (result["reason"] == "player, zone or link changed"
                    and result.get("switchDuringHold") and result["downsAfterSwitch"] == 0
                    and not result["observedSteps"])
        if case.control == "withhold":
            return (result["observedSteps"] == 5 and result["placements"] == 2
                    and not result["contacts"] and not result["rejectedEffects"]
                    and "90 seconds" in result["reason"])
        if case.control == "missing":
            return (case.course.mode == "douse" and not result["observedSteps"]
                    and not result["contacts"] and not result["rejectedEffects"]
                    and result["interactions"] == result["selections"] == result["casts"] == 0
                    and result["distance"] >= 40. and "interaction target" in result["reason"])
        raise ValueError("unrecognized negative control")
    return (participated(case, result) and not result["contacts"]
            and not result["rejectedEffects"] and not result["missed"])


def facing_passed(result: dict) -> bool:
    """The directional stress check permits only fully recovered facing misses.

    Keep the original clean verdict independent. A blocked line, contact,
    missing effect, unexplained miss or incomplete release still fails.
    """
    return (result["requireFacing"] and result["mapped"] and result["participated"]
            and (not result.get("stationaryFacing") or not result["directionRejections"])
            and result["released"] and not result["gameInputSent"] and not result["contacts"]
            and result["rejectedEffects"] == result["directionRejections"] == result["missed"])


def exercise(lua, begin, field: Field, case: Case, *, book: Book | None = None,
             mapped=True, details=False, require_facing=False, stationary=False,
             sight: Scene | None = None) -> dict:
    """Use one profile and the real Lua target/cast logic, with no preselected slots.

    The client and the optional planner issue independent geometry queries.
    In particular, no enemy gets damage simply because a plan has ended.
    Only an explicit stationary test supplies a simulated orientation pair
    at rest. The driver has no access to this setup table or collision test.
    """
    course, profile = case.course, case.profile
    douse = course.mode == "douse"
    supplies = course.mode == "supplies"
    config = lua.table(hunt=course.mode == "hunt", supplies=supplies, noCredit=case.control == "withhold",
                       douse=douse, missing=case.control == "missing", den=course.mode == "den")
    for i, (x, y, z, radius) in enumerate(course.markers):
        config["marker"+str(i)] = lua.table(x=x, y=y, z=z, radius=radius)
    for name, point in zip(course.roles, course.points, strict=True):
        if reason := field.blocked(point, point):
            raise ValueError(f"model {name} is obstructed by {reason}")
        x, z = point
        config[name] = lua.table(x=x, y=field.terrain.height(point), z=z, radius=1)
    if profile.spell is None:
        if book is None or profile != Profile.retained(book):
            raise ValueError("missing retained ability profile")
        config.book = lua.table_from(book.abilities, recursive=True)

    rejected = []

    def clear(x, z, u, w, attack=False):
        # Lua calls this only on a confirmed client action. Never expose
        # the reason, orientation or old trajectory to the navigator.
        obstacle = plant.line(x, z, u, w, attack=attack)
        if obstacle:
            rejected.append(obstacle)
        return obstacle is None

    game = begin(profile.label, profile.calling, profile.spell, profile.reach,
                 profile.resource, profile.heal, config)
    plant_type = _Switch if case.control == "switch" else Encounter
    plant = plant_type(field, game, course.points[0], heading=case.heading,
                       speed=case.speed, rate=case.rate)
    plant.require_facing = require_facing
    if stationary:
        plant.driver.facing = plant.stationary_facing
    start = plant.frame
    # The opening supply stack is an exposed prop without health fields.
    first = Kind.PROP if supplies else Kind.INTERACT if douse else Kind.KILL
    if (start.character != fingerprint(profile.label+"@World")
            or start.kind != first or start.done != 0 or start.target
            or start.total != course.first_total
            or (course.mode in ("douse", "hunt") and start.can_target)
            or (douse and (not start.named_interaction or start.radius != 200))
            or (supplies and not start.named_interaction)
            or (first == Kind.KILL and profile.reach and start.reach != profile.reach)):
        raise ValueError("unexpected opening IA state")
    guide = None
    if sight is not None:
        # The fake Lua zone belongs to this synthetic encounter. Load the
        # actual survey by its own zone before constructing the fixture.
        # The ordinary pilot gets the scene and its observed grid only.
        if not mapped or not sight.matches(start.position):
            raise ValueError("missing or unbound sight fixture")
        guide = SightGuide(sight, start.zone)
        plant.driver.pilot.sight = guide
    elif mapped:
        guide = FieldGuide(field)
        plant.driver.pilot.nav = Navigator(guide=guide)
    # Attach the Python line-of-effect callback only during the trial.
    # Otherwise the Lua table retains the callback, which retains the
    # Python plant, its trace, planner cache and the same Lua game.
    # Neither runtime's collector can traverse that complete cycle.
    config.clear = clear
    try:
        result = plant.run()
    finally:
        config.clear = None
    if len(plant.shots) != result["casts"]:
        raise AssertionError("missing or extra client cast in IA model")
    if sight is not None:
        result["sight"] = guide.summary()
    if case.control == "switch":
        result.update(switchDuringHold=plant.changed is not None, downsAfterSwitch=sum(
            down and t >= plant.changed for t, _, down, _ in plant.keys
            if plant.changed is not None))
    # A supply run starts at interaction range. Report the selected
    # character's learned reach when combat actually occurs.
    reach = max((sample[9] for sample in plant.trace if sample[2] == "KILL"), default=start.reach)
    result.update(course=course.name, profile=profile.label, calling=profile.calling,
                  reach=reach, heading=round(math.degrees(case.heading), 5),
                  speed=case.speed, rate=case.rate, control=case.control, mapped=mapped,
                  plans=guide.plans if guide else 0, rejectedEffects=len(rejected), effects=plant.effects,
                  requireFacing=require_facing, stationaryFacing=stationary,
                  directionRejections=rejected.count("facing"),
                  defenses=game.defenses(), mode=course.mode,
                  spells=[game.used[i] for i in range(1, len(game.used)+1)])
    # These are durations of actual W holds, independent of rejected
    # substeps. Report starts as well as the fraction spent on long runs.
    holds = [dt for _, key, _, dt, _ in plant.commands if key == "W"]
    result["longHoldFraction"] = round(sum(h for h in holds if h >= .5)/sum(holds), 4) if holds else 0.
    result["expectedSteps"] = course.steps
    result["participated"] = participated(case, result)
    result["passed"] = passed(case, result)
    if details:
        result.update(samples=plant.trace, commands=plant.commands, rejected=rejected,
                      points=course.points, keys=plant.keys, shots=plant.shots)
    return result
