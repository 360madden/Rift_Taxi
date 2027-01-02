"""Rehearse one miniature IA on the local CPU, without a client or input.

The scene supplies synthetic 10 Hz Frame observations to the same Guard,
Pilot, Navigator and Observations used in a run. It interprets proposals
only as changes to in-memory state. There is deliberately no Windows
driver, cursor, sender, file I/O, network, model or real-time wait here.
This demonstrates the decision loop, not the physical driver's timing,
Lua ability discovery, real terrain or credit from a game server.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .evidence import Observations
from .guard import Guard, Scope, Stop
from .link import Frame, Kind, Point, Source, fingerprint
from .navigation import Move
from .policy import Click, Pilot, permits


_REACH = {"ranged": 25, "melee": 4}
_QUEST = 101


@dataclass(frozen=True)
class _Site:
    """Facts held by the synthetic world. Coordinates are X, Y (height), Z.

    A KILL with an item leaves an owned corpse. Only a successful LOOT
    transfers that item. Two items must be present at either delivery.
    The pilot sees one observation, never this sequence of sites.
    """
    goal: int
    kind: Kind
    point: Point
    name: str
    effect: str
    item: str = ""
    done: int = 0
    total: int = 1


_STANDARD = (
    _Site(1, Kind.KILL, (34., 8., 14.), "enemy 1", "Defeated 1/2 enemies", total=2),
    _Site(1, Kind.KILL, (53., 8., -4.), "enemy 2", "Defeated 2/2 enemies", done=1, total=2),
    _Site(2, Kind.INTERACT, (55., 8., 9.), "captive", "Finished the rescue at close range"),
)
# The two crates and hand-in share one goal and no intermediate journal
# increment. The two pelts share a separate counter that advances on loot.
_SUPPLIES = (
    _Site(1, Kind.COLLECT, (16., 8., 4.), "crate", "Collected crate 1/2", "crate"),
    _Site(1, Kind.COLLECT, (25., 8., 8.), "crate", "Collected crate 2/2", "crate"),
    _Site(1, Kind.DELIVER, (34., 8., 5.), "quartermaster", "Delivered both crates", "crate"),
    _Site(2, Kind.KILL, (48., 8., 1.), "wolf", "Looted pelt 1/2", "pelt", total=2),
    _Site(2, Kind.KILL, (61., 8., -4.), "wolf", "Looted pelt 2/2", "pelt", 1, 2),
    _Site(3, Kind.DELIVER, (72., 8., -3.), "tanner", "Delivered both pelts", "pelt"),
    _Site(4, Kind.KILL, (86., 8., -1.), "wolf den", "Destroyed the den"),
    _Site(5, Kind.OPERATE, (93., 8., 5.), "signal beacon", "Disabled the beacon"),
    _Site(6, Kind.OPERATE, (103., 8., 8.), "console", "Repaired the console"),
    _Site(7, Kind.USE, (116., 8., 3.), "iron gate", "Used the powder keg on the gate"),
    _Site(8, Kind.INTERACT, (126., 8., -3.), "trapped scout", "Finished the rescue"),
    _Site(9, Kind.KILL, (142., 8., -9.), "commander", "Defeated the commander"),
)

# These short exercises use journal objectives observed in earlier IAs.
# Spawn positions, button readiness and the supply of items are simulated.
# A placement leaves the counter unchanged until the gem is picked up.
_DRILL = tuple(site for n in range(1, 9) for site in (
    _Site(1, Kind.TOOL, (8.*n, 8., 0.), "drill", f"Placed drill {n}/8", done=n-1, total=8),
    _Site(1, Kind.PROP, (8.*n+.5, 8., 0.), "gem", f"Collected gem {n}/8", "gem", n-1, 8),
))
_PROBE = (
    _Site(1, Kind.USE, (12., 8., 0.), "monarch", "Uprooted the first monarch"),
    *(_Site(2, Kind.KILL, (6.*n+7., 8., 0.), "monarch", f"Looted bellygem {n}/10",
            "bellygem", n-1, 10) for n in range(1, 11)),
)
_DEFENSE = tuple(_Site(1, Kind.DEFEND, (11.*n, 8., 2.*n), "warden" if n==4 else "guard",
                       f"Defended wave {n}/4", done=n-1, total=4) for n in range(1, 5))
_COUNCIL = (
    _Site(1, Kind.KILL, (131., 8., 0.), "leader 1", "Defeated leader 1/2", total=2),
    _Site(1, Kind.KILL, (142., 8., 5.), "leader 2", "Defeated leader 2/2", done=1, total=2),
)
_SCENES = {"standard": _STANDARD, "supplies": _SUPPLIES, "drill": _DRILL, "probe": _PROBE,
           "defense": _DEFENSE, "council": _COUNCIL, "missing-credit": _STANDARD}


class _Scene:
    """Small independent environment. It knows no route or action sequence."""

    def __init__(self, style: str, scenario: str):
        self.reach = _REACH[style]
        self.credit = scenario != "missing-credit"
        self.sites = _SCENES[scenario]
        self.bag: dict[str, int] = {}
        self.tick = self.index = self.hits = self.named_hits = self.turns = 0
        self.x = self.z = self.heading = 0.
        self.selected = self.finished = False
        self.confirm_at: int | None = None
        self.health = self.enemy_health = 100
        self.cooldown = 0
        self.obstruction = True
        self.timeline: list[dict] = []

    def note(self, event: str):
        self.timeline.append({"seconds": self.tick/10, "event": event})

    def frame(self) -> Frame:
        """Publish facts about this scene, including temporary unavailability.

        A simulated rescue fills its counter even in the missing-credit
        scenario. Only a separate event can advance the completion number.
        """
        site = self.sites[self.index]
        kind = Kind.LOOT if not self.enemy_health else site.kind
        direct = kind not in (Kind.KILL, Kind.DEFEND, Kind.TOOL)
        position = round(self.x*64)/64, 8., round(self.z*64)/64
        distance = math.dist(site.point, position)
        reach = 3 if direct or kind == Kind.TOOL else self.reach
        nearby = distance < 33
        source = Source.NEARBY if nearby else Source.MARKER
        # A finished counter can precede the separate quest event. Retain
        # the task type in that interval, with no further target action.
        action, controls = 0, 133 if direct else 5
        if kind == Kind.TOOL:
            source, controls = Source.MARKER, 21
            if distance <= 3:
                action = 10
        elif self.selected:
            source = Source.INTERACTION if direct else Source.ASSIST if kind == Kind.DEFEND else Source.OBJECTIVE
            if distance <= reach and self.tick >= self.cooldown:
                action = 10 if kind == Kind.USE else 8 if direct else 1
        elif nearby and not self.finished:
            controls |= 2
        if self.health < 55:
            action, controls = 9, controls | 8
        # Publish the last hit and the full counter before the separate
        # quest event. Guard must never lift hits from a terminal frame,
        # whose counters could already belong to the next adventure.
        complete = self.confirm_at is not None and self.tick >= self.confirm_at
        if complete:
            controls = 5
        return Frame(
            flags=129 if 0 < self.enemy_health < 100 else 0, sequence=self.tick, clock=10*self.tick,
            character=fingerprint("Practice@Local"), actor=11, zone=22, epoch=33,
            quest=0 if complete else _QUEST, objective=0 if complete else site.goal,
            target=400+self.index if self.selected else 0, completed=_QUEST if complete else 0,
            position=position, destination=None if complete else site.point, health=self.health,
            target_health=self.enemy_health if self.selected and kind != Kind.PROP else 0,
            kind=Kind.IDLE if complete else kind,
            source=Source.NONE if complete else source, action=action, hover=0, reach=reach,
            done=site.total if self.finished else site.done, total=site.total,
            other_objectives_clear=complete or all(row.goal == site.goal for row in self.sites[:self.index]),
            hits=self.hits, named_hits=self.named_hits, finished=int(complete),
            radius=1 if kind in (Kind.TOOL, Kind.PROP) else 10, controls=controls).validated()

    def move(self, step: Move):
        """Advance a flat synthetic scene at 6 units/s or 180 degrees/s."""
        if step.key != "W":
            self.heading += math.pi*step.seconds*(1 if step.key == "D" else -1)
            self.turns += 1
            if step.reason in ("clear obstruction", "try opposite side"):
                self.note("Turned to clear the obstruction")
        elif self.obstruction:
            # One failed translation tests post-step feedback and detours.
            self.obstruction = False
            self.note("Path blocked on the first step")
        else:
            self.x += 6*step.seconds*math.cos(self.heading)
            self.z += 6*step.seconds*math.sin(self.heading)

    def _advance(self, site: _Site):
        """Apply the effect of the verified action before publishing a new goal."""
        if site.kind == Kind.DELIVER:
            if self.bag.pop(site.item, 0) != 2:
                raise Stop("missing practice items")
        elif site.item:
            self.bag[site.item] = self.bag.get(site.item, 0) + 1
        self.note(site.effect)
        self.selected, self.enemy_health = False, 100
        if self.index + 1 == len(self.sites):
            self.finished = True
            if self.credit:
                self.confirm_at = self.tick + 5
        else:
            self.index += 1

    def activate(self, click: Click, frame: Frame):
        """Damage needs a valid target, range, cooldown and facing. No RNG."""
        site = self.sites[self.index]
        if click.button == 7:
            self.selected = True
            self.note(f"Selected {site.name} at {math.dist(frame.position, site.point):.1f} units")
        elif click.button == 9:
            self.health = 100
            self.note(f"Used a self-heal at {frame.health}% health")
        elif click.button == 10 and site.kind == Kind.TOOL:
            if not frame.placement_ready:
                raise Stop("practice placement requires a close, unselected site")
            self._advance(site)
        elif click.button in (8, 10):
            if (not self.selected or (click.button == 10) != (site.kind == Kind.USE)
                    or (site.kind == Kind.KILL and (self.enemy_health or not site.item))):
                raise Stop("wrong practice interaction")
            self._advance(site)
        elif click.button == 1:
            dx, _, dz = frame.destination
            bearing = math.atan2(dz-self.z, dx-self.x)
            if math.cos(bearing-self.heading) < .65:
                self.note("No hit while facing away")
                return
            self.enemy_health -= 50
            self.hits += 1
            if site.kind == Kind.KILL:
                self.named_hits += 1
            self.cooldown = self.tick+11
            if self.hits == 1:
                self.health = 42
            self.note(f"Hit {site.name} at {math.dist(frame.position, site.point):.1f} units")
            if not self.enemy_health:
                if site.item:
                    self.note(f"Defeated {site.name}, awaiting loot")
                else:
                    self._advance(site)
        else:
            raise Stop("unexpected practice control")


class _Council(_Scene):
    """A modeled hostile interrupts travel without advancing the kill counter.

    The distance to the initial marker and angle of the attack approximate
    a field observation. Only this synthetic client knows its true facing.
    Both leaders, their locations and the response to turning are invented.
    """

    def __init__(self, style: str):
        super().__init__(style, "council")
        self.heading, self.obstruction = 1.1, False
        self.attacker: Point | None = None
        self.started: int | None = None
        self.caster_health = 100

    def frame(self) -> Frame:
        if self.started is None and self.x >= 28.:
            angle = self.heading+math.radians(108)
            self.attacker = self.x+3*math.cos(angle), 8., self.z+3*math.sin(angle)
            self.started = self.tick
            self.note("Ambushed from behind")
        if self.attacker is None or self.started is None:
            return super().frame()
        elapsed = self.tick-self.started
        if elapsed >= 3:
            # Damage is a function of elapsed game ticks. Extra reads of
            # the same tick must not hurt the actor a second time.
            self.health = max(1, 98-2*((elapsed-3)//20))
        f = super().frame()
        x, _, z = self.attacker
        angle = math.atan2(z-self.z, x-self.x)-self.heading
        facing = math.cos(angle) >= .65
        ready = facing and math.dist(self.attacker, f.position) <= self.reach and self.tick >= self.cooldown
        return replace(f, flags=129, source=Source.ATTACKER, target=399, target_health=self.caster_health,
                       action=int(ready), controls=5, destination=self.attacker).validated()

    def activate(self, click: Click, frame: Frame):
        if self.attacker is None:
            return super().activate(click, frame)
        if click.button != 1 or frame.action != 1 or frame.source != Source.ATTACKER:
            raise Stop("unexpected practice action during ambush")
        if self.caster_health == 100:
            self.note("Faced the attacker")
        self.caster_health -= 50
        self.hits += 1
        self.cooldown = self.tick+11
        if self.caster_health == 0:
            self.attacker = None
            self.note("Cleared the attacker, still 0/2")


def rehearse(style: str = "ranged", scenario: str = "standard") -> dict:
    """Return a bounded, deterministic summary. No injection or live mode.

    Each proposal occupies its simulated duration. Continue accepting
    observations in the meantime, then wait for the pilot to confirm rest
    before the next step. Simulated movement changes position atomically
    at release. The largest possible step is well inside the jump guard.
    """
    if style not in _REACH or scenario not in _SCENES:
        raise ValueError("Unknown practice style or scenario.")
    scene = _Council(style) if scenario == "council" else _Scene(style, scenario)
    pilot, readings = Pilot(), Observations()
    initial = scene.frame()
    guard = Guard(Scope.from_frame(initial), initial, start=0., seconds=90)
    pending: tuple[Frame, Move] | None = None
    released = 0.
    try:
        while True:
            now = scene.tick/10
            if pending and now >= released:
                origin, step = pending
                scene.move(step)
                pilot.sent(origin, step, released, step.seconds)
                pending = None
            frame = scene.frame()
            ready = guard.accept(frame, now, step_in_progress=bool(pending) or pilot.nav.settling)
            readings.record(frame)
            if ready and not pending:
                proposal = pilot.choose(frame, now)
                if proposal is not None:
                    if not permits(frame, proposal):
                        raise Stop("invalid practice proposal")
                    if isinstance(proposal, Move):
                        pending = frame, proposal
                        released = now+proposal.seconds
                    else:
                        scene.activate(proposal, frame)
                        pilot.sent(frame, proposal, now+.045, .045)
            scene.tick += 1
    except Stop as end:
        reason = ("No quest credit before the time limit" if now >= guard.deadline and scene.finished
                  else str(end))
        observed = readings.summary()
        return dict(classification="SYNTHETIC_MODEL_ONLY", gameInputSent=False,
                    style=style, scenario=scenario, modelCompleted=end.completed, reason=reason,
                    seconds=now, travel=round(pilot.nav.travelled, 2), turns=scene.turns,
                    recoveries=pilot.nav.recoveries, selections=pilot.selections,
                    casts=pilot.casts, heals=pilot.heals, interactions=pilot.interactions,
                    placements=pilot.placements, itemsHeld=dict(scene.bag), playerHits=observed["playerHits"],
                    objectiveHits=observed["objectiveHits"], timeline=scene.timeline)
