"""Offline accounting for one continuous IA chain.

Independent observations matter. A matching Event.Quest.Complete
settles a shared quest. A reward specifically attributed to the character
establishes individual credit for that quest. A chain end and a personal
chain receipt are distinct even when they accompany the final quest.
Neither the XP bar nor a boss name substitutes for any of those
observations. This module never reads a client or acts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class XP:
    """Unmentored character level and the displayed experience bar."""
    level: int
    value: int
    maximum: int

    def __post_init__(self):
        if (any(type(n) is not int for n in (self.level, self.value, self.maximum))
                or min(self.level, self.maximum) < 1 or not 0 <= self.value <= self.maximum):
            raise ValueError("invalid XP bar")


def gain(before: XP | None, after: XP | None) -> int | None:
    """Net XP across one continuous window. Unknown is different from zero."""
    if before is None or after is None:
        return None
    if before.level == after.level and before.maximum == after.maximum and after.value >= before.value:
        return after.value-before.value
    if after.level == before.level+1:
        return before.maximum-before.value+after.value
    return None


@dataclass(frozen=True)
class Binding:
    """Use opaque local identities, including the full key and a fresh occurrence.

    A single chain can cover several rooms or start before teleport. The
    observer zone can change between bindings. It must agree for a receipt.
    """
    character: str
    session: str
    run: str
    occurrence: int
    zone: str
    quest: str

    def __post_init__(self):
        if (any(type(s) is not str or not s.strip() or len(s) > 256
                for s in (self.character, self.session, self.run, self.zone, self.quest))
                or type(self.occurrence) is not int or self.occurrence < 1
                or not re.fullmatch("q[0-9A-F]{16}", self.quest)):
            raise ValueError("invalid assignment identity")


class Adventure:
    """Record sparse events, never every frame. Preserve settled quests on exit.

    Only call confirm with a matching quest event. A forward transition
    needs a new binding even when two random assignments reuse the same
    key. A single normalized, attributable reward per occurrence can arrive
    later. Unassigned gains stay in the window total (including kill XP).
    """

    def __init__(self, opening: Binding, start: XP | None = None):
        self.current = opening
        self._start = start
        self._actions: dict[Binding, int | None] = {}
        self._paid: dict[Binding, int | None] = {}
        self._denied: set[Binding] = set()
        self._notices: set[Binding] = set()
        self._end: Binding | None = None
        self._chain_credit = "unknown"
        self._chain_xp: int | None = None
        self._stopped = ""

    def participating(self, binding: Binding):
        """The participation notice can appear before travel and be revoked."""
        if self._stopped or binding != self.current or binding in self._actions:
            raise ValueError("unmatched participation notice")
        self._notices.add(binding)

    def confirm(self, binding: Binding, *, personal_actions: int | None = 0) -> bool:
        """A zero-hit quest event counts exactly once, irrespective of XP."""
        if self._stopped or binding != self.current or binding in self._actions:
            return False
        if personal_actions is not None and (type(personal_actions) is not int or personal_actions < 0):
            raise ValueError("invalid contribution count")
        self._actions[binding] = personal_actions
        return True

    def advance(self, binding: Binding):
        prev = self.current
        if (self._stopped or self._end or prev not in self._actions
                or (binding.character, binding.session, binding.run, binding.occurrence)
                != (prev.character, prev.session, prev.run, prev.occurrence+1)):
            raise ValueError("unconfirmed or discontinuous quest transition")
        self.current = binding

    def deny(self, binding: Binding):
        """An explicit denial may immediately precede the group event.

        A participation reminder is insufficient. Require an actual denial
        for this occurrence, independent of combat damage or the XP bar.
        """
        if binding in self._paid or (binding not in self._actions and (binding != self.current or self._stopped)):
            raise ValueError("unmatched or inconsistent credit denial")
        self._denied.add(binding)

    def award(self, binding: Binding, amount: int | None):
        """Independent personal receipt. A cache can have unknown XP."""
        if (binding not in self._actions or binding in self._denied
                or (amount is not None and (type(amount) is not int or amount < 0))
                or (self._paid.get(binding) is not None and self._paid[binding] != amount)):
            raise ValueError("unmatched or inconsistent reward")
        self._paid[binding] = amount

    def finish(self, binding: Binding) -> bool:
        """Call only for a distinct chain-end signal on the last confirmed quest."""
        if self._stopped or self._end or binding != self.current or binding not in self._actions:
            return False
        self._end = binding
        return True

    def award_chain(self, binding: Binding, amount: int | None):
        """Require explicit personal credit for the whole sequence.

        Count only additional, separately itemized XP. If the final
        payout cannot be split, leave the unknown amount unallocated.
        A repeat receipt can fill a gap but cannot replace a known value.
        """
        if (self._end is None or binding != self._end or self._chain_credit == "denied"
                or (amount is not None and (type(amount) is not int or amount < 0))
                or (self._chain_xp is not None and amount != self._chain_xp)):
            raise ValueError("unmatched or inconsistent chain reward")
        self._chain_credit, self._chain_xp = "confirmed", amount

    def deny_chain(self, binding: Binding):
        """Only an explicit sequence-wide denial can settle this outcome."""
        if self._end is None or binding != self._end or self._chain_credit == "confirmed":
            raise ValueError("unmatched or inconsistent chain denial")
        self._chain_credit = "denied"

    def stop(self, reason: str):
        """Disarm on ambiguity or withdrawal without discarding past receipts."""
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("stop requires a reason")
        if not self._end and not self._stopped:
            self._stopped = reason

    def summary(self, end: XP | None, *, intermediate: tuple[XP, ...] = ()) -> dict:
        """Keep total, attributed and unresolved XP separate and avoid double counting.

        The terminal quest amount includes only its normalized awards. It
        need not represent a separate bonus. Missing input or a contradictory
        pair of readings must never turn into a negative residual.
        """
        events = [dict(quest=b.quest, occurrence=b.occurrence, zone=b.zone,
                       personalActions=count, participationNotice=b in self._notices,
                       credit="confirmed" if b in self._paid else "denied" if b in self._denied else "unknown",
                       xp=self._paid.get(b), final=self._end == b)
                  for b, count in self._actions.items()]
        return _totals((self._start, *intermediate, end), events, self._chain_credit, self._chain_xp, self._stopped)


def unfinished(readings: list[XP]) -> dict:
    """No new quest records in this window. There can still be measurable XP.

    There is no binding to attach a receipt to. Absence of a record also
    gives no information about how many personal actions were taken.
    """
    result = _totals(readings, [], "unknown", None, "")
    result["personalActions"] = None
    return result


def _totals(readings, events, chain_credit, chain_xp, stopped):
    deltas = [gain(a, b) for a, b in zip(readings, readings[1:])]
    total = sum(deltas) if deltas and None not in deltas else None
    actions = [e["personalActions"] for e in events]
    quest_xp = sum(e["xp"] for e in events if e["xp"] is not None)
    paid = quest_xp + (chain_xp or 0)
    remainder = total-paid if total is not None and total >= paid else None
    final = events[-1] if events and events[-1]["final"] else None
    return dict(questsCompleted=len(events), questsCredited=sum(e["credit"] == "confirmed" for e in events),
                questsDenied=sum(e["credit"] == "denied" for e in events),
                chainCompleted=final is not None, chainCredited=chain_credit == "confirmed",
                chainCredit=chain_credit, chainXP=chain_xp, questXPAttributed=quest_xp,
                terminalQuestXP=final["xp"] if final else None,
                xpGained=total, xpAttributed=paid, xpUnassigned=remainder,
                xpReconciled=None if total is None else paid <= total,
                personalActions=None if None in actions else sum(actions), stopped=stopped,
                events=events)
