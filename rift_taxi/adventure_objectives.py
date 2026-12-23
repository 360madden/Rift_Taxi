"""Resolve one offline Instant Adventure or regular quest into a task or a hold.

resolve() consumes normalized taxi.adventure/1 frames and local mission rules.
The validation and timing conventions follow planner/adventure.js. Unlike the
map preview, this resolver keeps evaluating progress during combat so a group
update can end an engagement. It has no clock, game, I/O or input dependencies.
Zone IDs must already be bound by the caller. A marker is no proof of a route.
"""

from collections.abc import Mapping
from copy import deepcopy
from math import hypot
from sys import float_info
from unicodedata import category


def _text(value, limit=128):
    """Accept exact IDs or labels without trimming or Unicode substitutions."""
    return (type(value) is str and 0 < len(value) <= limit and value == value.strip()
            and all(not category(c).startswith("C") for c in value))


def _record(row, fields, flags=()):
    return (type(row) is dict and row.keys() == fields
            and all(type(row[k]) is bool for k in flags))


def _position(row):
    xyz = row["xyz"]
    return ((row["zoneId"] is None or _text(row["zoneId"]))
            and type(xyz) is list and len(xyz) == 3
            and all((i == 1 and n is None) or (type(n) in (int, float) and abs(n) <= 1e6)
                    for i, n in enumerate(xyz)))


def _valid(frame):
    """Check even finished tasks before using any part of a frame.

    The caller owns replay-wide size limits. Here only bounded lists of
    objectives and indicators are visited. Never accept booleans as counts.
    """
    if not _record(frame, {"time", "zoneId", "xyz", "alive", "instance", "combat", "quest"},
                   ("alive", "instance", "combat")):
        return False
    t = frame["time"]
    if type(t) not in (int, float) or not 0 <= t <= float_info.max or not _position(frame):
        return False
    q = frame["quest"]
    if q is None:
        return True
    if not _record(q, {"id", "name", "domain", "complete", "failed", "objectives"},
                   ("complete", "failed")):
        return False
    tasks = q["objectives"]
    if (not _text(q["id"]) or not _text(q["name"], 500) or (q["complete"] and q["failed"])
            or (q["domain"] is not None and not _text(q["domain"]))
            or type(tasks) is not list or len(tasks) > 32):
        return False

    seen, locations = set(), {}
    for task in tasks:
        if not _record(task, {"id", "name", "done", "total", "complete", "markers"}, ("complete",)):
            return False
        markers = task["markers"]
        if (not _text(task["id"]) or task["id"] in seen or not _text(task["name"], 500)
                or any(type(n) is not int or not 0 <= n <= 1e6 for n in (task["done"], task["total"]))
                or type(markers) is not list or len(markers) > 128):
            return False
        seen.add(task["id"])
        local = set()
        for marker in markers:
            if not _record(marker, {"id", "zoneId", "xyz"}) or not _position(marker):
                return False
            # Shared indicators must agree across tasks in this frame only.
            key = marker["id"]
            if not _text(key) or key in local or locations.setdefault(key, marker) != marker:
                return False
            local.add(key)
    return True


def _break_reason(frame, previous):
    """Return a hold reason on missing context or a replay discontinuity.

    The planner permits 24 source units or 18 per elapsed second, whichever
    is larger. Unknown elevation makes this an XZ-only comparison.
    """
    if not frame["alive"]:
        return "dead"
    if frame["instance"]:
        return "instance"
    if frame["zoneId"] is None:
        return "unknown-zone"
    if previous is not None:
        dt = frame["time"] - previous["time"]
        if not 0 < dt <= 5:
            return "stale"
        delta = [a - b for a, b in zip(frame["xyz"], previous["xyz"])
                 if a is not None and b is not None]
        if (not previous["alive"] or previous["instance"] or previous["zoneId"] != frame["zoneId"]
                or hypot(*delta) > max(24, 18 * dt)):
            return "transition"
    return None


def resolve(frame: dict, rules: Mapping[tuple[str, str], tuple[str, ...]], *,
            previous: dict | None = None, current: dict | None = None,
            domain: str = "instant") -> dict:
    """Pick an active task by stable identity and current horizontal distance.

    Pass the last chronologically newest frame as previous, and the preceding
    result as current. Rules belong to exactly one caller-selected domain.
    Only identity within that domain carries forward. Resolve marker XYZ,
    progress and allowed species anew. Empty species tuples mean travel.
    Missing rules, ambiguous choices and malformed observations clear intent.
    """
    def idle(reason, state="hold", quest_id=None):
        return dict(state=state, reason=reason, domain=domain, questId=quest_id, objectiveId=None,
                    marker=None, species=(), done=0, total=0)

    if not _valid(frame) or (previous is not None and not _valid(previous)):
        return idle("invalid-frame")
    reason = _break_reason(frame, previous)
    if reason:
        return idle(reason)
    q = frame["quest"]
    if domain not in ("instant", "regular"):
        return idle("unsupported-domain")
    if q is None or q["domain"] != domain:
        return idle("no-adventure" if domain == "instant" else "no-regular-quest")
    if q["failed"]:
        return idle("quest-failed", "failed", q["id"])
    if q["complete"]:
        return idle("quest-complete", "complete", q["id"])

    preferred = None
    if (isinstance(current, dict) and current.get("state") in ("hunt", "travel")
            and current.get("domain") == domain and current.get("questId") == q["id"]):
        preferred = current.get("objectiveId")

    # Never filter by known species first. A missing rule on the selected
    # objective must prevent silently pursuing a different task.
    candidates = []
    x, _, z = frame["xyz"]
    for task in q["objectives"]:
        if task["complete"] or (task["total"] > 0 and task["done"] >= task["total"]):
            continue
        for marker in task["markers"]:
            if marker["zoneId"] == frame["zoneId"]:
                u, _, w = marker["xyz"]
                rank = (task["id"] != preferred, hypot(x - u, z - w))
                candidates.append((rank, task, marker["xyz"]))
    if not candidates:
        return idle("no-active-marker", quest_id=q["id"])
    best, task, xyz = min(candidates, key=lambda candidate: candidate[0])
    if any(rank == best and (other["id"] != task["id"] or pos != xyz)
           for rank, other, pos in candidates):
        return idle("ambiguous-marker", quest_id=q["id"])

    key = (q["id"], task["id"])
    if not isinstance(rules, Mapping) or key not in rules:
        return idle("missing-rule", quest_id=q["id"])
    species = rules[key]
    if (type(species) is not tuple or not all(_text(s) for s in species)
            or len(set(species)) != len(species)):
        return idle("invalid-rule", quest_id=q["id"])
    return dict(state="hunt" if species else "travel", reason="matched-rule", domain=domain,
                questId=q["id"], objectiveId=task["id"], marker=xyz.copy(),
                species=species, done=task["done"], total=task["total"])


class ObjectiveTracker:
    """Preserve observation continuity and enforce a known practice journal.

    Generic replays can have unordered activities and uncounted objectives.
    The built-in adventures instead have a fixed ordered sequence. For
    these, accept any legitimate group advance, even across several tasks,
    but never go back or promote a contradictory completion flag.
    """

    def __init__(self, rules, *, domain="instant", quest_id=None, tasks=(), zone=None):
        self.rules, self.domain = rules, domain
        self.quest_id, self.tasks, self.zone = quest_id, tasks, zone
        self.previous = self.current = None
        self.confirmed = 0

    def observe(self, frame):
        """Store a snapshot only after validation, never a mutable source buffer."""
        goal = resolve(frame, self.rules, previous=self.previous, current=self.current,
                       domain=self.domain)
        if goal["reason"] != "invalid-frame" and (
                self.previous is None or frame["time"] > self.previous["time"]):
            self.previous = deepcopy(frame)
        if self.quest_id is not None and goal["state"] != "hold":
            reason = self._check(frame)
            if reason:
                goal = dict(state="hold", reason=reason, domain=self.domain, questId=None,
                            objectiveId=None, marker=None, species=(), done=0, total=0)
        self.current = goal
        return goal

    def _check(self, frame):
        """Check the entire unlocked prefix before accepting any new count."""
        quest = frame["quest"]
        if quest["id"] != self.quest_id:
            return "unexpected-quest"
        if self.zone is not None and frame["zoneId"] != self.zone:
            return "off-trail-zone"
        if quest["failed"]:
            return None
        rows = quest["objectives"]
        if not 1 <= len(rows) <= len(self.tasks):
            return "incomplete-journal"
        count = 0
        for i, row in enumerate(rows):
            key, _, total = self.tasks[i]
            if (row["id"] != key or row["total"] != total or row["done"] > total
                    or row["complete"] != (row["done"] == total)
                    or (i < len(rows)-1 and not row["complete"])):
                return "unexpected-objective"
            count += row["done"]
        if quest["complete"] != (len(rows)==len(self.tasks) and rows[-1]["complete"]):
            return "incomplete-journal"
        if count < self.confirmed:
            return "regressed-journal"
        self.zone = frame["zoneId"]
        self.confirmed = count
        return None
