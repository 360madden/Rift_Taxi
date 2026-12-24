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

from .evidence import Observations
from .guard import Guard, Scope, Stop
from .link import Frame, Kind, Source, fingerprint
from .navigation import Move
from .policy import Click, Pilot, permits


_REACH = {"ranged": 25, "melee": 4}
_QUEST = 101
# RIFT positions are X, Y (height), Z. Two enemies share a kill count.
# A different objective then needs a close-range interaction.
_SITES = ((34., 8., 14.), (53., 8., -4.), (55., 8., 9.))


class _Scene:
    """Small independent environment. It knows no route or action sequence."""

    def __init__(self, style: str, credit: bool):
        self.reach = _REACH[style]
        self.credit = credit
        self.tick = self.kills = self.hits = self.turns = 0
        self.x = self.z = self.heading = 0.
        self.selected = self.rescued = False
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
        rescue = self.kills == 2
        site = _SITES[self.kills]
        position = round(self.x*64)/64, 8., round(self.z*64)/64
        distance = math.dist(site, position)
        reach = 3 if rescue else self.reach
        nearby = distance < 33
        source = Source.NEARBY if nearby else Source.MARKER
        action, controls = 0, 5
        if self.selected:
            source = Source.INTERACTION if rescue else Source.OBJECTIVE
            if distance <= reach and self.tick >= self.cooldown:
                action = 8 if rescue else 1
        elif nearby and not self.rescued:
            controls |= 2
        if self.health < 55:
            action, controls = 9, controls | 8
        complete = self.rescued and self.credit
        return Frame(
            flags=129 if self.enemy_health < 100 else 0, sequence=self.tick, clock=10*self.tick,
            character=fingerprint("Practice@Local"), actor=11, zone=22, epoch=33,
            quest=0 if complete else _QUEST, objective=0 if complete else 2 if rescue else 1,
            target=400+self.kills if self.selected else 0, completed=_QUEST if complete else 0,
            position=position, destination=None if complete else site, health=self.health,
            target_health=self.enemy_health if self.selected else 0,
            kind=Kind.IDLE if complete else Kind.INTERACT if rescue else Kind.KILL,
            source=Source.NONE if complete else source, action=action, hover=0, reach=reach,
            done=int(self.rescued) if rescue else self.kills, total=1 if rescue else 2,
            hits=self.hits, named_hits=self.hits, finished=int(complete), radius=10, controls=controls)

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

    def activate(self, click: Click, frame: Frame):
        """Damage needs a valid target, range, cooldown and facing. No RNG."""
        if click.button == 7:
            self.selected = True
            name = "captive" if self.kills == 2 else f"enemy {self.kills+1}"
            self.note(f"Selected {name} at {math.dist(frame.position, frame.destination):.1f} units")
        elif click.button == 9:
            self.health = 100
            self.note(f"Used a self-heal at {frame.health}% health")
        elif click.button == 8:
            self.rescued, self.selected = True, False
            self.note("Finished the rescue at close range")
        elif click.button == 1:
            dx, _, dz = frame.destination
            bearing = math.atan2(dz-self.z, dx-self.x)
            if math.cos(bearing-self.heading) < .65:
                self.note("No hit while facing away")
                return
            self.enemy_health -= 50
            self.hits += 1
            self.cooldown = self.tick+11
            if self.hits == 1:
                self.health = 42
            self.note(f"Hit enemy {self.kills+1} at {math.dist(frame.position, frame.destination):.1f} units")
            if not self.enemy_health:
                self.kills += 1
                self.selected, self.enemy_health = False, 100
                self.note(f"Defeated {self.kills}/2 enemies")
        else:
            raise Stop("unexpected practice control")


def rehearse(style: str = "ranged", scenario: str = "standard") -> dict:
    """Return a bounded, deterministic summary. No injection or live mode.

    Each proposal occupies its simulated duration. Continue accepting
    observations in the meantime, then wait for the pilot to confirm rest
    before the next step. Simulated movement changes position atomically
    at release. The largest possible step is well inside the jump guard.
    """
    if style not in _REACH or scenario not in ("standard", "missing-credit"):
        raise ValueError("Unknown practice style or scenario.")
    scene = _Scene(style, scenario == "standard")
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
        reason = ("No quest credit before the time limit" if now >= guard.deadline and scene.rescued
                  else str(end))
        return dict(classification="SYNTHETIC_MODEL_ONLY", gameInputSent=False,
                    style=style, scenario=scenario, modelCompleted=end.completed, reason=reason,
                    seconds=now, travel=round(pilot.nav.travelled, 2), turns=scene.turns,
                    recoveries=pilot.nav.recoveries, selections=pilot.selections,
                    casts=pilot.casts, heals=pilot.heals, interactions=pilot.interactions,
                    objectiveHits=readings.summary()["objectiveHits"], timeline=scene.timeline)
