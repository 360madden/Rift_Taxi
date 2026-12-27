"""Session evidence from accepted frames, independent of action attempts.

Only observations within the admitted quest enter this record. Progress
is shared with the group. The two hit deltas measure direct participation
during this interval, with no inference about who earned the final credit.
"""
from __future__ import annotations

from .link import Frame, Kind, Source


class InteractionSteps:
    """Correlate verified releases with one counted interaction objective.

    Used only in replay, after the independent ledger and action checks.
    The journal is shared. Even a perfect correlation cannot prove that
    the game accepted a click or that another player did not help.
    """

    def __init__(self, first: Frame):
        self._last = self._first = first
        self._done = first.done
        self._pending: Frame | None = None
        self._tried: set[int] = set()
        self._targets: set[int] = set()
        # Private replay data only. Preserve the exact pre-release target
        # location, never a later marker, character position or current ID.
        self.locations: list[Frame] = []
        self.valid = True

    @property
    def matched(self) -> int:
        return len(self.locations)

    def released(self, frame: Frame) -> None:
        # A count received during the hold precedes the proven release.
        # Do not pair it retroactively, or choose between two attempts.
        if (not self.valid or frame != self._last or not frame.interaction_ready
                or frame.hover != frame.action):
            return
        self._pending = None if self._done in self._tried or frame.target in self._targets else frame
        self._tried.add(self._done)
        self._targets.add(frame.target)

    def _advance(self, frame: Frame, done: int) -> None:
        use = self._pending
        if use and (frame.target not in (0, use.target) or (frame.clock-use.clock) % 2**24 > 400):
            self._pending = None
        if done != self._done:
            if self._pending and done == self._done+1 and not frame.target and not frame.target_health:
                self.locations.append(self._pending)
            self._pending, self._done = None, done

    def record(self, frame: Frame) -> None:
        # The add-on can switch between OPERATE and PROP as a named
        # object enters range. Require one continuous journal identity.
        # A missing row can precede the terminal event. It cannot bridge
        # a disappearance and a later repaint of the counter.
        had_row = bool(self._last.objective)
        self._last = frame
        if not frame.objective:
            self._advance(frame, self._done)
        elif (not had_row or not frame.interaction_goal or frame.other_objectives_clear is False
              or frame.objective != self._first.objective
              or frame.total != self._first.total or frame.done is None or frame.done < self._done):
            self.valid = False
            self._pending = None
        elif self.valid:
            self._advance(frame, frame.done)

    def confirm(self, event: Frame) -> None:
        """Guard has already verified the matching in-run completion event."""
        if (self.valid and self._done+1 == self._first.total and not event.quest
                and not event.objective and event.kind == Kind.IDLE and not event.blocked and event.health):
            self._advance(event, self._first.total)


class _KillSteps:
    """Correlate one counted objective with distinct, observed cast recipients.

    A single cast, damage tick or disappearing unit cannot cover a step.
    Even the full sequence is correlation with a shared counter. The
    public data cannot tell us who dealt the final blow.
    """

    def __init__(self, first: Frame):
        self.objective = first.objective
        self.total = first.total
        self.done = first.done
        self.cast: Frame | None = None
        self.hit: tuple[int, int] | None = None
        self.cleared = False
        self.counted: set[int] = set()

    def observe_target(self, before: Frame, frame: Frame) -> None:
        """One final damage update can coincide with a change of journal line."""
        cast = self.cast
        if cast:
            if (before.target != cast.target or before.source != Source.OBJECTIVE
                    or frame.target not in (0, cast.target)
                    or (frame.clock-cast.clock) % 2**24 > 400):
                self.cast = None
            elif frame.named_hits > before.named_hits and cast.target not in self.counted:
                self.hit, self.cleared = (cast.target, frame.clock), False
        if self.hit:
            target, at = self.hit
            if frame.target not in (0, target) or (frame.clock-at) % 2**24 > 400:
                self.hit = None
            else:
                self.cleared = not frame.target or not frame.target_health

    def accept(self, before: Frame, frame: Frame) -> bool:
        """Reject changes of stage and resets instead of combining counters."""
        if frame.objective and (frame.kind != Kind.KILL or frame.objective != self.objective
                or frame.total != self.total or frame.done is None or frame.done < self.done):
            return False
        self.observe_target(before, frame)
        if frame.objective and frame.done > self.done:
            if frame.done == self.done+1 and self.hit and self.cleared:
                self.counted.add(self.hit[0])
            self.cast = self.hit = None
            self.done = frame.done
        return True

    def confirm(self, event: Frame) -> None:
        """Check the final time bound and a possible same-tick target clear."""
        if not self.hit:
            return
        target, at = self.hit
        if event.blocked or not event.health or (event.clock-at) % 2**24 > 400:
            self.hit = None
        elif not event.quest and not event.objective and event.kind == Kind.IDLE:
            # RIFT can drop the quest and clear the selected NPC together.
            # The selected unit is still sampled independently of the quest.
            # A different NPC or the same live one cannot confirm a clear.
            self.cleared = event.target in (0, target) and event.target_health == 0

    def matched(self, completed: bool) -> int:
        # RIFT frequently removes the objective at N-1 before publishing
        # Event.Quest.Complete. For a single counted hunt, only the
        # bound in-run event can supply that final boundary.
        return len(self.recipients() if completed else self.counted)

    def recipients(self) -> set[int]:
        """Unique recipients at a verified boundary, including one pending clear."""
        if self.done+1 == self.total and self.hit and self.cleared:
            return self.counted | {self.hit[0]}
        return self.counted


class Observations:
    """Retain aggregate values only. Never infer a hit from a command."""

    def __init__(self):
        self._samples = self._hits = self._objective_hits = 0
        self._targets: set[int] = set()
        self._valid = True
        self._first: Frame | None = None
        self._last: Frame | None = None
        self._goal: Frame | None = None
        self._steps: _KillSteps | None = None
        self._counted_kill = False
        # Keep the ordinary per-counter result unchanged for older logs.
        # A different objective can never add to that single counter.
        self._closed: dict[int, int] = {}
        self._recipients: set[int] = set()
        self.combat_at_completion: bool | None = None

    def released_cast(self, frame: Frame) -> None:
        """Called only after a released spell button and cleared lease."""
        if (self._steps and frame == self._last and frame.source == Source.OBJECTIVE
                and frame.target and frame.action in (1, 2, 3, 4, 6) and frame.hover == frame.action):
            self._steps.cast = frame

    def confirm(self, event: Frame) -> None:
        """Only after Guard accepts the matching event during the trial.

        Quest counters can be reset or already belong to another adventure.
        Never record this as an active sample or use it to supply a hit.
        """
        self.combat_at_completion = event.combat
        if self._steps:
            self._steps.confirm(event)

    def _next_counter(self, before: Frame, frame: Frame) -> _KillSteps | None:
        """Close an old hunt line only on a clean switch to a new one.

        The add-on shows the next open objective in place of a full
        counter. Allow its first frame to carry the previous target's
        clear. A selected new unit, repeated line, missing cast or hit,
        skipped count or nonzero start disqualifies the entire sequence.
        The group quest event is still independently required.
        """
        old = self._steps
        if (not old or not self._first or self._first.done != 0
                or frame.kind != Kind.KILL or frame.done != 0 or not frame.total
                or frame.objective in self._closed or frame.target or frame.target_health):
            return None
        old.observe_target(before, frame)
        recipients = old.recipients()
        if len(recipients) != old.total or not self._recipients.isdisjoint(recipients):
            return None
        self._closed[old.objective] = old.total
        self._recipients.update(recipients)
        return _KillSteps(frame)

    def kill_stages(self) -> tuple[int, ...]:
        """Return separate counts for a fully matched multi-line hunt only.

        Guard must have accepted the actual quest event. There is no
        inference of personal final blows or absence of group help.
        """
        if not self._closed or not self._steps or not self._valid or self.combat_at_completion is None:
            return ()
        recipients = self._steps.recipients()
        if len(recipients) != self._steps.total or not self._recipients.isdisjoint(recipients):
            return ()
        return (*self._closed.values(), self._steps.total)

    def record(self, frame: Frame) -> None:
        before = self._last
        if before == frame:
            return
        self._samples += 1
        # Keep the initial admitted reading, even if it lacks a count.
        # A later objective at zero cannot prove we joined at the start.
        if before is None:
            self._first = frame
            if (frame.kind == Kind.KILL and frame.objective and frame.done is not None
                    and frame.total and frame.done < frame.total):
                self._steps = _KillSteps(frame)
                self._counted_kill = True
        if frame.source == Source.OBJECTIVE and frame.target:
            self._targets.add(frame.target)
        # A quest can briefly have no open objectives just before the
        # completion event. Preserve the last actual objective sample.
        if frame.objective:
            self._goal = frame
            if self._first and (frame.kind != Kind.KILL or frame.objective != self._first.objective):
                self._counted_kill = False
        # Counters saturate on the wire. A reset, a saturated count, or
        # more objective hits than total new hits makes deltas unknown.
        if frame.hits == 65535:
            self._valid = False
        if before is not None:
            hits = frame.hits-before.hits
            objective = frame.named_hits-before.named_hits
            if not 0 <= objective <= hits:
                self._valid = False
            self._hits += hits
            self._objective_hits += objective
            if self._steps:
                if not self._valid:
                    self._steps = None
                elif frame.objective and frame.objective != self._steps.objective:
                    self._steps = self._next_counter(before, frame)
                elif not self._steps.accept(before, frame):
                    self._steps = None
        self._last = frame

    def summary(self, *, completed: bool = False) -> dict[str, int | None]:
        valid = self._valid and self._samples >= 2
        result = {
            "samples": self._samples,
            "playerHits": self._hits if valid else None,
            "objectiveHits": self._objective_hits if valid else None,
            "distinctObjectiveTargets": len(self._targets),
            "firstDone": self._first.done if self._first and self._first.objective else None,
            "firstTotal": self._first.total if self._first and self._first.objective else None,
            "lastDone": self._goal.done if self._goal else None,
            "lastTotal": self._goal.total if self._goal else None,
        }
        # Omitted for other tasks, explicitly unknown for an unreliable
        # single counter. A reset cannot downgrade a current receipt to
        # the format used before this measurement was available.
        if self._counted_kill:
            result["killStepsWithHits"] = self._steps.matched(completed) if self._steps and valid else None
        return result
