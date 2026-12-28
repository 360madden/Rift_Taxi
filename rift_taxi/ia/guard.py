"""Admission and freshness rules for one opt-in adventure, with no OS calls.

The operator verifies the live scene and captures Scope on the destination
side of any teleport. A subsequent run needs both a fresh Windows identity
and the same link, actor, zone, quest and session count. A new control, UI
reload or world transfer requires new admission. All local times are
monotonic seconds. The add-on clock is used only for elapsed comparisons.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .link import Frame, Point, fingerprint


class Stop(RuntimeError):
    """Terminal for this trial, including an explicitly confirmed completion."""

    def __init__(self, reason: str, *, completed: bool = False):
        self.completed = completed
        super().__init__(reason)


@dataclass(frozen=True)
class Scope:
    character: int
    actor: int
    zone: int
    epoch: int
    quest: int
    finished: int

    @classmethod
    def from_frame(cls, frame: Frame) -> Scope:
        return cls(frame.character, frame.actor, frame.zone, frame.epoch, frame.quest, frame.finished)

    def require(self, character: str | Frame) -> None:
        """Require either the exact name or a matching live frame for this scope.

        In current-character mode a new observation must match the preview
        on all six fields, including the client actor and link session. An
        omitted name, a character tag alone or an idle frame never qualifies.
        """
        if isinstance(character, Frame):
            if Scope.from_frame(character) != self or character.blocked or not character.health:
                raise ValueError("current player or adventure no longer matches the preview")
        elif (not isinstance(character, str) or character.count("@") != 1
                or any(not p or p.strip() != p for p in character.split("@"))
                or not character.isprintable() or fingerprint(character) != self.character):
            raise ValueError("require the observed Character@Shard")
        for tag in (self.character, self.actor, self.zone, self.epoch, self.quest):
            if type(tag) is not int or not 0 < tag < 2**32:
                raise ValueError("require a single active adventure and live identity")
        if type(self.finished) is not int or not 0 <= self.finished <= 255:
            raise ValueError("invalid adventure count")


def health_stop(frame: Frame) -> str | None:
    """Distinguish unavailable vitals from zero HP on the actual player.

    The optical link rounds positive player health up to at least 1%.
    Bit 64 also encodes a zero for missing data. Never infer a death
    from that sentinel, another unit's HP or a historical result.
    """
    if frame.flags & 64:
        return "Player health unavailable"
    if not frame.health:
        return ("Player health is zero. Check live status. If down, use Respawn or "
                "Return to Graveyard and the angel. See /rifttaxi recovery.")
    return None


def require_zero(frame: Frame, opening: Frame) -> None:
    """Require a counted zero and no other progress, including across travel."""
    for sample in (opening, frame):
        if sample.other_objectives_clear is None:
            raise Stop("fresh IA requires the 0.7.8 add-on or newer, update and reload the RIFT UI")
        if sample.other_objectives_clear is not True:
            raise Stop("cannot confirm zero on another objective in this IA")
    if (not opening.quest or not opening.objective or opening.done != 0
            or not opening.total or opening.total < 1
            or (frame.quest, frame.objective, frame.done, frame.total) !=
               (opening.quest, opening.objective, 0, opening.total)):
        raise Stop("require the same fresh IA objective at zero")


class Guard:
    """Two advancing frames to act. An invalid sample immediately cancels input.

    A 100 ms UI publisher allows occasional dropped frames. Duplicates never
    grant new authority or extend the deadline. A valid frame after a short
    gap must be confirmed again. Above the cutoff even recovery is disarmed.
    """

    max_age = .35
    # Same tolerance as translation under a turn. Bind this to a fixed
    # point rather than the preceding sample, so a slow walk cannot hide
    # behind many individually small changes or a short capture gap.
    max_idle_displacement = .45

    def __init__(self, scope: Scope, character: str | Frame, *, start: float, seconds: float,
                 fresh: Frame | None = None):
        scope.require(character)
        if type(seconds) not in (int, float) or not 1 <= seconds <= 600:
            raise ValueError("duration must be 1..600 seconds")
        if type(start) not in (int, float) or not 0 <= start < 1e12:
            raise ValueError("invalid monotonic start")
        self.scope = scope
        self._opening = fresh
        self.deadline = start + seconds
        self.last: Frame | None = None
        self._stationary: Point | None = None
        self.last_change = self._now = start
        self._confirm = True
        self._terminal: Stop | None = None

    def input_started(self) -> None:
        """A physical DOWN, not a cursor move or reservation, ends the zero gate."""
        self._opening = None

    def stop(self, reason: str, *, completed: bool = False) -> None:
        if self._terminal is None:
            self._terminal = Stop(reason, completed=completed)
        raise self._terminal

    def check(self, now: float) -> None:
        if self._terminal is not None:
            raise self._terminal
        if not self._now <= now < self.deadline:
            self.stop("trial expired or monotonic clock invalid")
        if now - self.last_change >= self.max_age:
            self.stop("stale or missing add-on status")
        self._now = now

    def gap(self, now: float) -> None:
        self.check(now)
        self._confirm = True

    def accept(self, frame: Frame, now: float, *, step_in_progress: bool = False) -> bool:
        """Return True once per new, confirmed status. Raise Stop on loss."""
        self.check(now)
        s = self.scope
        if ((frame.character, frame.actor, frame.zone, frame.epoch)
                != (s.character, s.actor, s.zone, s.epoch)):
            self.stop("player, zone or link changed")
        previous = self.last
        if previous is not None:
            steps = (frame.sequence - previous.sequence) % 65536
            elapsed = (frame.clock - previous.clock) % 2**24
            if frame == previous:
                return False
            # A few ticks can be skipped by scheduling or rendering. Bound
            # the allowable deltas on *both* clocks across their wrap points.
            if not 1 <= steps <= 4 or not 1 <= elapsed <= 40:
                self.stop("add-on clock or sequence discontinuity")
            if math.dist(frame.position, previous.position) > 2 + elapsed*.24:
                self.stop("unexpected displacement")
        # Only an actual movement hold and its validated settling samples
        # move the reference. A reservation, hover, spell or progress event
        # cannot excuse movement. The large-jump check still applies above.
        if self._stationary is None or step_in_progress:
            self._stationary = frame.position
        elif math.dist(frame.position, self._stationary) > self.max_idle_displacement:
            self.stop("uncommanded movement while controls were idle")
        # Group credit may arrive on a death, even after the IA clears.
        # Check the live actor and motion first. Stop before credit or any
        # further action, including when the initial zero is still armed.
        if reason := health_stop(frame):
            self.stop(reason)
        if self._opening is not None:
            try:
                require_zero(frame, self._opening)
            except Stop as exc:
                self.stop(str(exc))
        if frame.finished != s.finished:
            if (previous is not None and frame.completed == s.quest
                    and frame.finished == (s.finished+1) % 256):
                self.stop("matching quest completion event", completed=True)
            self.stop("adventure count changed without a matching event")
        if frame.quest != s.quest:
            self.stop("adventure changed or disappeared")
        if frame.blocked:
            self.stop("player unavailable or interaction active")
        self.last, self.last_change = frame, now
        confirmed = not self._confirm
        self._confirm = False
        return confirmed
