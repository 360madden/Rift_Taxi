"""Offline Hammerknell encounter environment and chain rehearsal.

The environment advances independently from the pilot. Neither a button,
a hit, a full counter nor a boss disappearing creates a successful result.
Only the simulated quest event accepted by Guard can do so. Each assignment
gets a fresh Pilot and Guard. No live driver, clock, sender, or game API.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .approach import SearchArea
from .credit import Adventure, Binding, XP
from .guard import Guard, Scope, Stop
from .hammer_room import Entrance
from .hammerknell import CASES, Case
from .intrepid import Board, Candidate, Cast, decide, verify_prop
from .link import Frame, Kind, Point, Source, fingerprint
from .navigation import Move
from .policy import Click, Pilot, can_continue, permits
from .teleport import stable_pair


@dataclass(frozen=True)
class Conditions:
    """Independent fixtures. Nothing here is a live command option."""
    passive: bool = False
    shared: bool = False
    quest_event: bool = True
    receipt: bool = True
    denial: bool = False
    gate: bool = True
    support: bool = True
    target: bool = True
    grant: bool = True
    delivery: bool = True
    loot: bool = True
    tooltip: bool = True
    warning: bool = False
    removed: bool = False
    death: bool = False
    replace: bool = False
    stale: bool = False
    reverse_pair: bool = False
    cast_cancelled: bool = False
    interrupt: bool = True
    shared_tick: int = 26
    resupply: bool = False
    wrong_zone: bool = False
    disconnected: bool = False
    arrival_changed: bool = False
    stair_gap: bool = False
    clearance: bool = True
    landing: bool = True

    def __post_init__(self):
        if type(self.shared_tick) is not int or not 1 <= self.shared_tick < 1500:
            raise ValueError("shared event must follow admission and precede timeout")


_REACH = {"melee": 4, "ranged": 25}
_FIGHT = (Kind.KILL, Kind.DEFEND)
_MODEL = "SYNTHETIC_MODEL_ONLY"
Progress = tuple[tuple[int, int] | None, ...]


def _admission(case: Case, progress: Progress) -> Progress:
    """Bind observed counters by original slot, never by first unfinished task.

    Missing counts use the small model fixture for that line. Do not
    infer which boss died from a number, or convert a wave banner into
    a quest count. The optical frame reserves 65535 for unknown.
    """
    if progress == ():
        return (None,)*len(case.lines)
    if type(progress) is not tuple or len(progress) != len(case.lines):
        raise ValueError("need one counter or None per tracker slot")
    for counter, line in zip(progress, case.lines):
        if counter is None:
            continue
        if (line.boss or line.kind == Kind.DEFEND or type(counter) is not tuple
                or len(counter) != 2 or any(type(n) is not int for n in counter)
                or not 0 <= counter[0] <= counter[1] <= 65534 or not counter[1]):
            raise ValueError("unsupported or inconsistent counter")
    return progress


def _binding(q: Case, ordinal: int) -> Binding:
    # Stable synthetic keys, never copied from an account.
    key = "q"+format(CASES.index(q)+1, "016X")
    return Binding("Practice@Local", "local", "example", ordinal, "Hammerknell Fortress", key)


class _Encounter:
    """A small set of candidate units and non-unit props, with a server clock.

    Counts in this test world are deliberately small and independent of
    party size. A loot drop, successful use, receiver confirmation, and
    completed prop cast all have different effects on the model journal.
    """
    def __init__(self, case: Case, style: str, conditions: Conditions, binding: Binding,
                 progress: Progress, carried: str, areas: tuple[SearchArea, ...] | None):
        self.case, self.cfg, self.binding = case, conditions, binding
        self.progress = _admission(case, progress)
        self.already_done = [i for i, p in enumerate(self.progress, 1) if p and p[0] == p[1]]
        self.reach = _REACH[style]
        self.quest = fingerprint(binding.quest)
        self.scope = Scope(fingerprint(binding.character), 11, fingerprint(binding.zone),
                           fingerprint(binding.session), self.quest, (binding.occurrence-1) % 256)
        reach = self.reach if all(l.kind in _FIGHT and not l.item for l in case.lines) else 3
        self.room = Entrance(long=case.title == "Murdantix", reach=reach, areas=areas,
                             stair_gap=conditions.stair_gap)
        self.tick = self.index = self.done = self.cooldown = 0
        self.hits = self.named_hits = self.interactions = self.prop_effects = 0
        self.token, self.hp, self.enemy = 400, 100, 100
        self.item = carried
        # Collection credit may be shared. Carrying a personal supply
        # needs a matching unfinished use phase in the same assignment.
        if carried != "" and not (
                carried == "Explosive Barrel" and len(case.lines) == 2
                and case.lines[0].kind == Kind.COLLECT and case.lines[1].kind == Kind.USE
                and case.lines[0].item == case.lines[1].item == carried and self.already_done == [1]):
            raise ValueError("carried item does not match the active use phase")
        self.selected = False
        self.confirm_at: int | None = None
        self.cast_at: int | None = None
        self.prop_at: int | None = None
        self.flight: tuple[int, Point, Point] | None = None
        self.landings = 0
        self.banner_at: float | None = None
        self.last_hit = None
        self.defeated: list[str] = []
        self.slots: list[int] = []
        self.distances: list[float] = []
        self.interrupts: list[str] = []
        self.timeline: list[dict] = []
        self.note(case.title+(" in the "+case.room if case.room else ""))
        self._begin(arrival=True)

    def note(self, event):
        self.timeline.append(dict(seconds=self.tick/10, event=event))

    @property
    def line(self):
        return self.case.lines[self.index]

    @property
    def supplying(self) -> bool:
        """Require an explicit new supply opportunity after a consumed item.

        This fixture has a separate temporary collection task. Never
        reset the group's counter or infer reusable tools from it.
        """
        return (self.cfg.resupply and not self.item and self.kind == Kind.USE
                and self.line.item == "Explosive Barrel" and self.done < self.total)

    def _begin(self, *, arrival=False):
        while self.index+1 in self.already_done:
            self.note(f"Slot {self.index+1} already complete at entry")
            if self.index+1 == len(self.case.lines):
                # Only the fixture's independent shared event can
                # confirm an assignment already full on first sight.
                self.confirm_at = None if arrival else self.tick+5
                break
            self.index += 1
        self.done = 0
        self.names = self.line.names
        if self.cfg.reverse_pair:
            self.names = tuple(reversed(self.names))
        self.total = len(self.names) if self.line.boss else 1 if self.line.item else 2
        if counter := self.progress[self.index]:
            self.done, self.total = counter
            self.note(f"Slot {self.index+1} starts at {self.done}/{self.total}")
        self.kind = self.line.kind
        # Only the Ingenuity encounter supplied names for these roles.
        if self.kind == Kind.DEFEND and self.case.title == "Abyssal Assault: The Halls of Ingenuity":
            self.names = ("Crocodilian Assailant", "Abyssal Spellblade", "Abyssal Spellweaver")
            self.total = len(self.names)
        if self.kind == Kind.COLLECT and self.line.item == "Explosive Barrel":
            self.kind = Kind.PROP
            self.names = ("Explosive Barrels",)

    def context(self) -> tuple[Board, Candidate | None]:
        """Expose observations, without advancing any game state on a read."""
        ln = self.line
        board = Board(self.binding, self.case.title, self.index+1, ln.instruction,
                      None if ln.boss else self.done, None if ln.boss else self.total,
                      tuple(self.defeated) if ln.boss else (), self.item, self.cfg.grant,
                      self.token if self.kind == Kind.LOOT else None, passive=self.cfg.passive,
                      wave=(self.token,) if self.kind == Kind.DEFEND else ())
        if self.cfg.passive or self.confirm_at is not None or not self.room.ready or ln.landing:
            return board, None
        if self.supplying:
            supply = Board(self.binding, self.case.title, 1, self.case.lines[0].instruction)
            prop = Candidate(self.binding, 1, self.token, "Explosive Barrels", Kind.PROP,
                             self.room.target, hover=self.cfg.tooltip, eligible=self.cfg.target)
            return supply, decide(supply, (prop,))
        name = self.names[self.done % len(self.names)]
        if self.kind == Kind.DELIVER:
            name = "Runeguard staging area"
        # A nearer unrelated enemy cannot stand in for the assigned subject.
        distractor = Candidate(self.binding, board.slot, 2, "Unrelated guard", Kind.KILL,
                               self.room.feet, hostile=True)
        target = Candidate(self.binding, board.slot, self.token, name, self.kind, self.room.target,
                           hostile=self.kind in _FIGHT, alive=self.kind != Kind.LOOT,
                           eligible=self.cfg.target and (self.kind != Kind.DELIVER or self.cfg.delivery),
                           hover=self.kind == Kind.PROP and self.cfg.tooltip,
                           lootable=self.cfg.loot and self.kind == Kind.LOOT)
        return board, decide(board, (distractor, target))

    def _advance(self):
        """Produce an observed effect, then wait for the separate quest event."""
        self.selected, self.enemy = False, 100
        self.token += 1
        self.done += 1
        if self.done < self.total:
            self.kind = self.line.kind
            if self.line.item == "Explosive Barrel" and self.kind == Kind.COLLECT:
                self.kind = Kind.PROP
            return
        self.slots.append(self.index+1)
        if self.index+1 < len(self.case.lines):
            self.index += 1
            self._begin()
            if self.confirm_at is None:
                self.note(f"Tracker switched to slot {self.index+1}")
        else:
            self.confirm_at = self.tick + 5

    def try_nest(self):
        """Start a synthetic jump only after admission and a settled approach.

        The fixture supplies an identified nest. There is no selectable
        candidate, optical action or shared credit for merely taking off.
        """
        if self.cfg.target is not True:
            raise Stop("no identified nest")
        goal = self.room.nest(self.done, clearance=self.cfg.clearance)
        self.flight = self.tick, self.room.feet, goal
        self.note("Began a jump to a verified nest")

    def update(self, *, settled: bool):
        """Independent events can preempt a held movement or an outstanding cast."""
        if self.tick == 12:
            if self.cfg.warning:
                raise Stop("participation warning")
            if self.cfg.removed:
                raise Stop("removed from group")
            if self.cfg.death:
                self.hp = 0
        if self.cfg.shared and self.tick >= self.cfg.shared_tick:
            # Stop before applying any pending personal action at or
            # after the group event. A prop cast may be in flight.
            self.confirm_at = self.cfg.shared_tick
            self.prop_at = self.cast_at = self.flight = None
        if self.flight:
            first, start, nest = self.flight
            self.room.jump_sample(start, nest, self.tick-first)
            if self.tick-first == 8:
                self.flight = None
                # Feedback is separate from the predicted end of flight.
                if self.cfg.landing is not True or math.dist(self.room.feet, nest) > .05:
                    raise Stop("landing effect unknown")
                self.landings += 1
                self.note("Confirmed nest on landing")
                self._advance()
        if self.prop_at is not None and self.tick >= self.prop_at:
            self.prop_at = None
            if self.cfg.cast_cancelled:
                raise Stop("prop cast cancelled, no effect")
            self.prop_effects += 1
            self.note("Confirmed the world prop cast")
            if self.supplying:
                self.item = self.line.item
                self.token += 1
                self.note("Replenished "+self.item)
            elif self.line.kind == Kind.COLLECT:
                self.item = self.line.item
                self.note("Received "+self.item)
                self._advance()
            else:
                self._advance()
        if self.cast_at is not None and self.tick >= self.cast_at:
            raise Stop("Devour was not interrupted")
        if self.confirm_at is not None:
            if self.tick >= self.confirm_at+30:
                raise Stop("no matching quest event")
            return None
        if len(self.already_done) == len(self.case.lines):
            if self.tick >= 30:
                raise Stop("full tracker without a quest event")
            return None
        if self.cfg.passive:
            if self.tick >= 120:
                raise Stop("passive observation ended without a quest event")
            return None
        prior = self.room.current
        open_before = self.room.open
        waypoint = self.room.update(self.tick, gate=self.cfg.gate, support=self.cfg.support, settled=settled)
        if self.room.open and not open_before:
            self.note(f"Verified open door after {self.room.waited/10:.1f} s")
        if prior != self.room.current:
            if self.room.current == 1:
                self.note("Passed to the side of the boulder")
            elif self.room.current == 5:
                self.note("Aligned with the stairs")
            elif self.room.current == 7:
                self.note("Changed approach to avoid a new hazard")
        return waypoint

    def observe(self, waypoint, board: Board, c: Candidate | None) -> Frame:
        terminal = self.confirm_at is not None and self.tick >= self.confirm_at and self.cfg.quest_event
        kind, source = Kind.CONFIRM, Source.NONE
        target = hp = flags = action = 0
        destination = None
        controls, reach = 5, self.reach
        if terminal:
            kind = Kind.IDLE
        elif waypoint is not None:
            kind, source, destination = Kind.TRAVEL, Source.MARKER, waypoint
        elif c and not c.hover:
            direct = c.kind not in _FIGHT
            kind, source, destination = c.kind, Source.NEARBY, c.point
            controls, reach = (133, 3) if direct else (5, self.reach)
            if not self.selected:
                controls |= 2
            else:
                target, hp = c.token, self.enemy
                source = Source.INTERACTION if direct else Source.ASSIST if kind == Kind.DEFEND else Source.OBJECTIVE
                flags = 129 if not direct and self.enemy < 100 else 0
                gap = math.dist(self.room.feet, c.point)
                if gap <= reach and self.tick >= self.cooldown:
                    action = (10 if kind == Kind.USE else 8) if direct else 1
                if self.cast_at is not None:
                    cast = Cast(self.binding, self.token, "Devour", True, (self.cast_at-self.tick)/10)
                    if self.cfg.interrupt and cast.urgent(c, distance=gap, reach=35.):
                        action = 6
                    else:
                        # No suitable interrupt. Do not portray an ordinary
                        # damage button as an answer to this urgent cast.
                        action = 0
                if 0 < self.hp < 55:
                    action, controls = 9, controls | 8
        quest = self.quest+int((self.cfg.replace and self.tick >= 12)
                              or (self.cfg.arrival_changed and self.tick >= 1))
        scope = self.scope
        return Frame(flags=flags, sequence=self.tick, clock=10*self.tick,
                     character=scope.character, actor=scope.actor,
                     zone=fingerprint("Sanctum") if self.cfg.wrong_zone else scope.zone, epoch=scope.epoch,
                     quest=0 if terminal else quest, objective=0 if terminal else board.slot,
                     completed=self.quest if terminal else 0, finished=(scope.finished+int(terminal)) % 256,
                     kind=kind, source=source, action=action, controls=controls, hover=0, reach=reach,
                     target=target, target_health=hp, position=self.room.feet, destination=destination,
                     health=self.hp, hits=self.hits, named_hits=self.named_hits,
                     done=None if terminal else board.done, total=None if terminal else board.total,
                     radius=1).validated()

    def activate(self, action: Click, c: Candidate, frame: Frame):
        """Independently check the target, range, facing and phase in the world."""
        if c.token != self.token or c.kind != self.kind or self.confirm_at is not None:
            raise Stop("stale candidate")
        if action.button == 7:
            self.selected = True
            self.note(f"Selected {c.name} at {math.dist(self.room.feet, c.point):.1f} m")
            return
        if not self.selected or frame.target != self.token:
            raise Stop("selection changed")
        if action.button == 9:
            self.hp = 100
            self.note("Recovered health")
            return
        gap = math.dist(self.room.feet, c.point)
        if action.button in (1, 6):
            dx, dz = c.point[0]-self.room.feet[0], c.point[2]-self.room.feet[2]
            if self.kind not in _FIGHT or math.cos(math.atan2(dz, dx)-self.room.heading) < .65:
                return
            if action.button == 6:
                if self.cast_at is None or gap > 35:
                    raise Stop("wrong interrupt")
                self.cast_at = None
                self.interrupts.append("Devour")
                self.note("Interrupted Devour")
                return
            if self.tick < self.cooldown or gap > self.reach:
                raise Stop("attack unavailable")
            self.distances.append(round(gap, 2))
            self.hits += 1
            self.named_hits += int(self.kind == Kind.KILL)
            self.last_hit = self.tick/10
            self.enemy -= 25 if self.line.boss else 50
            self.cooldown = self.tick+11
            if self.hits == 1:
                self.hp = 42
            if c.name == "Akylios" and self.enemy == 50:
                self.cast_at = self.tick+50
            if self.enemy <= 0:
                self.note("Defeated "+c.name)
                self.defeated.append(c.name)
                if self.kind == Kind.DEFEND and self.done == 0:
                    self.banner_at = self.tick/10
                    self.note("Invaders Defeated banner seen, defense still active")
                if self.line.item:
                    self.kind = Kind.LOOT
                else:
                    self._advance()
            return
        if gap > 3 or action.button != (10 if self.kind == Kind.USE else 8):
            raise Stop("invalid interaction")
        self.interactions += 1
        if self.kind == Kind.COLLECT:
            self.item = self.line.item
            self.note("Received "+self.item)
            if self.item == "Lost Weapon":
                self.kind, self.selected = Kind.DELIVER, False
                self.token += 1
                return
        elif self.kind == Kind.LOOT:
            if not self.cfg.loot or self.enemy > 0:
                raise Stop("no loot rights")
            self.note("Received "+self.line.item)
        elif self.kind == Kind.DELIVER or self.kind == Kind.USE and self.line.item:
            if not self.item or self.item != self.line.item:
                raise Stop("no matching supply")
            self.note("Delivered or used "+self.item)
            self.item = ""
        elif self.kind in (Kind.OPERATE, Kind.USE):
            self.note("Confirmed effect on "+c.name)
        else:
            raise Stop("unknown interaction")
        self._advance()


def exercise(case: Case, style="ranged", *, conditions=Conditions(), ordinal=1,
            progress: Progress = (), carried="", areas: tuple[SearchArea, ...] | None = None) -> dict:
    """Rehearse one occurrence at 10 Hz with feedback and a bounded lifetime.

    World-only props use a separate model intent after two observations.
    No new input or action type is added to the driver. The model's virtual
    server can interrupt travel or withhold a completion independently.
    """
    if style not in _REACH or case not in CASES:
        raise ValueError("unknown Hammerknell fixture")
    world = _Encounter(case, style, conditions, _binding(case, ordinal), progress, carried, areas)
    room, pilot = world.room, Pilot()
    guard = None
    pending = last = hover = None
    release = 0.
    missing = None
    arrived = False
    try:
        while True:
            now = world.tick/10.
            if conditions.disconnected and world.tick >= 1:
                raise Stop("disconnected before arrival")
            airborne = world.flight is not None
            waypoint = world.update(settled=not pending and not pilot.nav.settling)
            board, candidate = world.context()
            frame = world.observe(waypoint, board, candidate)
            if guard is None:
                # A fresh per-quest destination is required, even within
                # the same instance. Never learn an unexpected landing
                # from the very first frame and turn it into authority.
                if Scope.from_frame(frame) != world.scope:
                    raise Stop("unexpected player, session, zone or quest on arrival")
                guard = Guard(world.scope, frame, start=0., seconds=150)
            if conditions.stale and world.tick >= 12:
                frame = last
            ready = guard.accept(frame, now, step_in_progress=airborne or bool(pending) or pilot.nav.settling)
            if ready and not arrived:
                if not last or not stable_pair(last, frame) or frame.objective != last.objective:
                    raise Stop("unsettled destination")
                arrived = True
                world.note("Confirmed the destination on two advancing samples")
            last = frame
            if pending:
                origin, move = pending
                if not ready:
                    raise Stop("stale observation during movement")
                if not can_continue(origin, move, frame):
                    raise Stop("movement lost its binding")
                if now >= release:
                    room.move(move, move.seconds)
                    pilot.sent(origin, move, release, move.seconds)
                    pending = None
            elif airborne:
                if not ready:
                    raise Stop("stale observation during a jump")
            elif ready and not conditions.passive and world.confirm_at is None:
                if room.ready and world.line.landing and not pilot.nav.settling and world.done < world.total:
                    world.try_nest()
                    world.tick += 1
                    continue
                if room.ready and candidate is None:
                    if missing is None:
                        missing = now
                    if now-missing >= 2:
                        raise Stop("no supported candidate or required item")
                else:
                    missing = None
                proposal = pilot.choose(frame, now, heading=room.heading)
                if candidate and candidate.hover:
                    if (not pilot.nav.settling and world.prop_at is None
                            and verify_prop(board, hover, candidate, room.feet, .1)):
                        world.note("Verified two matching tooltips for "+candidate.name)
                        world.prop_at = world.tick+6
                    hover = candidate
                else:
                    hover = None
                if proposal:
                    if not permits(frame, proposal):
                        raise Stop("practice proposal rejected")
                    if isinstance(proposal, Move):
                        pending = frame, proposal
                        release = now+proposal.seconds
                    elif candidate:
                        world.activate(proposal, candidate, frame)
                        pilot.sent(frame, proposal, now+.045, .045)
                    else:
                        raise Stop("no candidate for selection")
            world.tick += 1
    except Stop as end:
        world.note(str(end))
        return dict(classification=_MODEL, gameInputSent=False, distanceUnit="m",
                    arrivalVerified=arrived, completedBefore=world.scope.finished,
                    scenario="murdantix" if case.title == "Murdantix"
                    else "hammerknell", title=case.title, room=case.room, style=style, modelCompleted=end.completed,
                    reason=str(end), gameEvent=end.completed, seconds=now, travel=round(room.travel, 2),
                    turns=room.turns, recoveries=pilot.nav.recoveries, selections=pilot.selections,
                    casts=pilot.casts, heals=pilot.heals, placements=0, contacts=room.contacts,
                    itemsHeld={world.item: 1} if world.item else {}, playerHits=world.hits,
                    objectiveHits=world.named_hits, interactions=world.interactions+world.prop_effects,
                    personalActions=world.hits+world.interactions+world.prop_effects+len(world.interrupts)+world.landings,
                    landings=world.landings,
                    propEffects=world.prop_effects, alreadyDone=world.already_done,
                    slotsFinished=world.slots, defeated=world.defeated,
                    hitDistances=world.distances, interrupts=world.interrupts, lastHit=world.last_hit,
                    waveBannerAt=world.banner_at,
                    replans=room.replans, gateWait=room.waited/10, heightChange=room.feet[1]-room.start_y,
                    timeline=world.timeline)


def _summary(scenario: str, results: list[dict], ok: bool, reason: str) -> dict:
    """Summarize independent outcomes without inventing a continuous journey."""
    counters = ("turns", "recoveries", "selections", "casts", "heals", "placements", "playerHits",
                "objectiveHits", "interactions", "personalActions", "landings", "replans", "contacts")
    elapsed = 0.
    timeline = []
    for r in results:
        timeline.append(dict(seconds=round(elapsed, 1), event=r["title"]+" / "+r["reason"]))
        elapsed += r["seconds"]
    return dict(classification=_MODEL, gameInputSent=False, distanceUnit="m", scenario=scenario,
                style=results[0]["style"],
                modelCompleted=ok, reason=reason, seconds=round(elapsed, 1), timeline=timeline,
                travel=round(sum(r["travel"] for r in results), 2), itemsHeld=results[-1]["itemsHeld"],
                casesCompleted=sum(r["modelCompleted"] for r in results), outcomes=results,
                **{key: sum(r[key] for r in results) for key in counters})


def play_chain(cases: tuple[Case, ...], style="ranged", *, conditions=Conditions(),
               terminal=True, chain_receipt="confirmed") -> dict:
    """Model a sequence of new admissions with separate party events and payouts.

    The fixture injects explicit reward receipts and an optional final event.
    No ordering, amount, XP multiplier or chain-end event is predicted for
    RIFT. A fresh quest may supersede an unfinished personal contribution.
    """
    if not cases or len(cases) > 128:
        raise ValueError("need a bounded quest sequence")
    if chain_receipt not in ("confirmed", "unknown", "denied"):
        raise ValueError("expected a separate chain credit outcome")
    config = (conditions,)*len(cases) if isinstance(conditions, Conditions) else conditions
    if (not isinstance(config, tuple) or len(config) != len(cases)
            or any(not isinstance(stage, Conditions) for stage in config)):
        raise ValueError("need conditions for every quest")
    history = Adventure(_binding(cases[0], 1), XP(1, 0, 10000))
    results, earned = [], 0
    for i, (case, stage) in enumerate(zip(cases, config), 1):
        key = _binding(case, i)
        if i > 1:
            history.advance(key)
        history.participating(key)
        result = exercise(case, style, conditions=stage, ordinal=i)
        results.append(result)
        if not result["gameEvent"]:
            history.stop(result["reason"])
            break
        if stage.denial:
            history.deny(key)
        history.confirm(key, personal_actions=result["personalActions"])
        if stage.receipt and not stage.denial:
            earned += 10
            history.award(key, 10)
    else:
        if terminal:
            history.finish(key)
            if chain_receipt == "denied":
                history.deny_chain(key)
            elif chain_receipt == "confirmed":
                # Independent synthetic receipt. Different values make
                # allocation mistakes visible even in the text report.
                history.award_chain(key, 7)
                earned += 7
    credit = history.summary(XP(1, earned, 10000))
    ok = credit["chainCredited"]
    reason = (credit["stopped"] or ("Modeled finale and individual reward confirmed" if ok
              else "Missing end of chain or individual credit"))
    return dict(**_summary("hammerknell-group" if all(s.passive for s in config) else "hammerknell-chain",
                           results, ok, reason), credit=credit, rewards="synthetic examples only")


def rehearse(style: str, scenario: str) -> dict:
    """Run one boss, a group sequence, or an exhaustive set of independent cases."""
    if scenario == "murdantix":
        return exercise(next(q for q in CASES if q.title == "Murdantix"), style)
    if scenario in ("hammerknell-group", "hammerknell-chain"):
        sequence = tuple(next(c for c in CASES if c.title == title) for title in (
            "Lost Treasures of Hammerknell", "Murdantix", "Dark Idolatry", "Inquisitor Garau", "Akylios"))
        group = scenario == "hammerknell-group"
        return play_chain(sequence, style, conditions=Conditions(passive=group, shared=group))
    if scenario != "hammerknell":
        raise ValueError("unknown Hammerknell simulation")
    results = [exercise(q, style) for q in CASES]
    count = sum(r["modelCompleted"] for r in results)
    return _summary(scenario, results, count == len(CASES), f"{count}/{len(CASES)} independent cases completed")
