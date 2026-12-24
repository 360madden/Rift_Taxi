"""Session evidence from accepted frames, independent of action attempts.

Only observations within the admitted quest enter this record. Progress
is shared with the group. The two hit deltas measure direct participation
during this interval, with no inference about who earned the final credit.
"""
from __future__ import annotations

from .link import Frame, Source


class Observations:
    """Retain aggregate values only. Never infer a hit from a command."""

    def __init__(self):
        self._samples = self._hits = self._objective_hits = 0
        self._targets: set[int] = set()
        self._valid = True
        self._first: Frame | None = None
        self._last: Frame | None = None
        self._goal: Frame | None = None

    def record(self, frame: Frame) -> None:
        before = self._last
        if before == frame:
            return
        self._samples += 1
        # Keep the initial admitted reading, even if it lacks a count.
        # A later objective at zero cannot prove we joined at the start.
        if before is None:
            self._first = frame
        if frame.source == Source.OBJECTIVE and frame.target:
            self._targets.add(frame.target)
        # A quest can briefly have no open objectives just before the
        # completion event. Preserve the last actual objective sample.
        if frame.objective:
            self._goal = frame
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
        self._last = frame

    def summary(self) -> dict[str, int | None]:
        valid = self._valid and self._samples >= 2
        return {
            "samples": self._samples,
            "playerHits": self._hits if valid else None,
            "objectiveHits": self._objective_hits if valid else None,
            "distinctObjectiveTargets": len(self._targets),
            "firstDone": self._first.done if self._first and self._first.objective else None,
            "firstTotal": self._first.total if self._first and self._first.objective else None,
            "lastDone": self._goal.done if self._goal else None,
            "lastTotal": self._goal.total if self._goal else None,
        }
