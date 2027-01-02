"""Reduce one private IA receipt into a development case, entirely offline.

extract() accepts a settled run folder. Read only the named Taxi receipts,
never a process, desktop, network or executable. Keep bounded action and
location timelines in client XYZ (Y is up), with local elapsed seconds.
The original files remain authoritative. Neither these summaries nor the
existing consistency replay authenticate the game or authorize input.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import math
from pathlib import Path
import re

from ..ability_facing import IA_FACING_BUILD
from . import audit, runs
from .evidence import Observations
from .guard import Scope, health_stop
from .journal import identity
from .link import Frame, Source

# A missing ledger must change the receipt digest. Include all sources
# consumed by audit.verify, even if a field or transfer failed.
_FILES = ("launch.json", "exit.json", "departure.json", "admission.json",
          "travel/result.json", "travel/release.jsonl", "trial/result.json",
          "trial/events.jsonl", "trial/release.jsonl")
_CLOCK = 1 << 24


def _require(ok):
    if not ok:
        raise ValueError("Inconsistent IA receipts.")


def fingerprint_files(path: Path):
    """Hash only ordinary, bounded files. Reject linked travel/trial subtrees.

    A copy of an attempt retains its opening key. Adding a ledger or
    changing an outcome must cause a conflict, never two training cases.
    """
    _require(runs._plain(path, folder=True))
    for sub in ("travel", "trial"):
        try:
            _require(runs._plain(path/sub, folder=True))
        except FileNotFoundError:
            pass
    hashes = {}
    for name in _FILES:
        file = path/name
        try:
            _require(runs._plain(file))
        except FileNotFoundError:
            continue
        limit = 16*1024*1024 if name.endswith(".jsonl") else runs.LIMIT
        digest = hashlib.sha256()
        with file.open("rb") as stream:
            while chunk := stream.read(65536):
                _require(stream.tell() <= limit)
                digest.update(chunk)
        hashes[name] = digest.hexdigest()
    key = hashes.get("departure.json") or hashes.get("admission.json")
    _require(key and ("trial/result.json" in hashes or "travel/result.json" in hashes))
    return key, identity(hashes)


def _reason(text, *, lost=False):
    """Make repeated failures comparable without copying private diagnostics."""
    if lost:
        return "lost_zero"
    for needle, reason in (
        # "zero" by itself means shared objective progress at launch.
        # Preserve an actual zero-HP stop separately, including the site.
        ("player health is zero", "player_down"),
        ("no usable interaction", "no_interaction"), ("course feedback", "course_feedback"),
        ("stationary facing", "stationary_facing"), ("grade or fall", "grade"),
        ("speed", "speed"), ("hover", "hover"), ("settle", "settling"),
        ("zero", "lost_zero"), ("release", "release_unconfirmed"),
        ("no recognized ia travel", "travel_prompt"), ("question changed", "travel_changed"),
        ("highlighted ia teleport", "travel_button"), ("deadline", "deadline"),
        ("time limit", "deadline"), ("foreground", "foreground"), ("stop", "stop"),
        ("no progress", "no_progress"), ("stuck", "stuck"), ("control", "control"),
        ("target", "target"), ("health", "health"), ("stale", "stale"),
    ):
        if needle in runs.clean(text).lower():
            return reason
    return "other"


def _proof(proof):
    frame = audit._frame(proof["frame"])
    Scope(**proof["scope"]).require(frame)
    return frame


def _place(role, frame, *, xyz=None, stage=None, t=None, radius=None):
    """One observed position. Identical coordinates can have different roles."""
    return dict(role=role, zoneTag=frame.zone, xyz=list(frame.position if xyz is None else xyz),
                stage=stage, t=t, last=t, samples=1, radius=radius)


def _destination(frame):
    """The marker wire format substitutes zero for a missing elevation."""
    if not frame.destination:
        return None
    x, y, z = frame.destination
    return [x, None if frame.source == Source.MARKER and y == 0 else y, z]


def _action(row, frame, at, stage):
    """Attach only the proposal's own observed frame to a released control.

    A release describes an attempt. It does not prove that an interaction
    succeeded or even that an enemy was present after a selection request.
    """
    button = row["button"]
    _require(audit._uint(button, 8) and button <= 10)
    if button == 0:
        action = {"W": "advance", "A": "left", "D": "right"}[row["key"]]
    else:
        _require(row["key"] == "MOUSE_LEFT")
        action = {5: "stop", 7: "select", 8: "use", 9: "heal", 10: "tool"}.get(button, "cast")
    return dict(action=action, t=at, stage=stage, role=frame.source.name.lower(),
                feet=list(frame.position), point=_destination(frame),
                done=frame.done, total=frame.total, duration=audit._time(row["duration"]))


class _Timeline:
    """Read trial observations once. No raw controls or target IDs persist.

    Keep stage changes separate from temporary switches to self-defense.
    Coalesce consecutive identical points independently for feet and
    selected destinations. Preserve exact sample counts, bends, counter
    changes and changes of source, including returns to the same place.
    """

    def __init__(self, case, opening):
        self.case, self.opening = case, opening
        self.scope = Scope.from_frame(opening)
        self.previous = self.last = None
        self.tail = {}
        self.stage = None
        self.start = self.at = None
        self.sample_at = None
        self.held = {}
        self.pending = None
        self.observed = Observations()
        self.subjects = {}
        self.counts = Counter()
        self.terminal = False

    def point(self, channel, place):
        prior = self.tail.get(channel)
        if prior and all(prior.get(k) == place.get(k) for k in ("role", "stage", "xyz", "radius", "subject")):
            prior["last"] = place["t"]
            prior["samples"] += 1
        else:
            self.tail[channel] = place
            self.case["locations"].append(place)

    def sample(self, frame: Frame, elapsed):
        """Validate actor and zone continuity even for stopped attempts.

        Only a terminal publication advancing the completion counter for
        the opening quest counts. A normal quest disappearance never does.
        """
        _require(not self.terminal)
        first = self.opening
        _require((frame.character, frame.actor, frame.epoch, frame.zone) ==
                 (first.character, first.actor, first.epoch, first.zone))
        self.previous, self.last = self.last, frame
        case = self.case
        case["frames"] += 1
        name = frame.source.name.lower()
        self.counts[name] += 1
        if health_stop(frame):
            # Retain the final position even if the new quest has already
            # replaced this one. Do not count its hits or give a missing
            # health value the weight of a measured minimum.
            if not frame.flags & 64:
                case["minimumHealth"] = 0
            self.terminal = True
            return
        if frame.finished == (first.finished+1) % 256 and frame.completed == first.quest:
            self.terminal = True
            return
        _require(Scope.from_frame(frame) == self.scope)
        # Recompute directly from recorded counters. Do not assert a
        # recipient, a cast causing a hit, or personal kill credit here.
        self.observed.record(frame)
        case["minimumHealth"] = min(case.get("minimumHealth", 100), frame.health)
        if self.previous and frame.hits != self.previous.hits:
            hits = frame.hits-self.previous.hits
            direct = frame.named_hits-self.previous.named_hits
            if 0 <= direct <= hits and frame.hits < 65535:
                case["hitChanges"].append(dict(t=elapsed, role=name, feet=list(frame.position),
                                               hits=hits, objectiveHits=direct))
        stages = case["stages"]
        if not stages or (stages[-1]["tag"], stages[-1]["total"]) != (frame.objective, frame.total):
            self.stage = len(stages)+1
            stages.append(dict(index=self.stage, tag=frame.objective, total=frame.total,
                               done=frame.done, last=frame.done, start=elapsed, kinds=[]))
        current = stages[-1]
        kind = frame.kind.name.lower()
        if kind not in current["kinds"]:
            current["kinds"].append(kind)
        if current["last"] != frame.done:
            case["progress"].append(dict(stage=self.stage, t=elapsed, before=current["last"],
                                         done=frame.done, total=frame.total, feet=list(frame.position),
                                         role=name))
        current.update(last=frame.done, end=elapsed)
        self.point("feet", _place("route", frame, t=elapsed, stage=self.stage))
        if frame.destination is None:
            self.tail.pop("destination", None)
            return
        if name not in case["firstSeen"]:
            case["firstSeen"][name] = elapsed
        radius = frame.radius if frame.source == Source.MARKER else None
        site = _place(name, frame, xyz=_destination(frame), stage=self.stage, t=elapsed, radius=radius)
        if frame.source >= Source.OBJECTIVE and frame.target:
            # Visit-local ordinal only. Never reuse a unit tag across
            # zones, characters or separate spawns at the same position.
            site["subject"] = self.subjects.setdefault(frame.target, len(self.subjects)+1)
        if frame.source == Source.MARKER and "firstMarker" not in current:
            dx, dy, dz = (b-a for a, b in zip(frame.position, frame.destination))
            current["firstMarker"] = dict(xyz=site["xyz"], radius=radius, feet=list(frame.position),
                                          horizontal=round(math.hypot(dx, dz), 3),
                                          vertical=round(dy, 3) if site["xyz"][1] is not None else None, t=elapsed)
        self.point("destination", site)

    def read(self, path):
        """Use monotonic log time for elapsed seconds, never for a UTC date."""
        for row in runs.records(path):
            event, at = row["event"], audit._time(row["at"])
            if self.start is None:
                _require(event == "start" and Scope(**row["scope"]) == self.scope)
                self.start = at
            else:
                _require(event != "start" and at >= self.at)
            self.at = at
            elapsed = round(at-self.start, 4)
            if event == "frame":
                # Holds defer disk writes until release. Use the observed
                # time, or a long forward run looks like one instant.
                seen = audit._time(row.get("observed", at))
                _require(self.start <= seen <= at and (self.sample_at is None or seen >= self.sample_at))
                self.sample_at = seen
                self.sample(audit._frame(row["frame"]), round(seen-self.start, 4))
                if self.pending and not self.terminal:
                    self.held[self.last.sequence] = (self.last, self.stage)
            elif event == "proposal":
                _require(self.last and not self.terminal and self.last.sequence == row["sequence"])
                self.pending = (self.last, self.stage, row["action"])
                self.held.clear()
            elif event == "released":
                _require(self.pending is not None)
                frame, stage, proposal = self.pending
                _require(frame.sequence == row["sequence"] and proposal.get("button", 0) == row["button"]
                         and proposal.get("key", "MOUSE_LEFT") == row["key"])
                interval = row.get("run") or row.get("turn")
                end = audit._time(interval["up"]) if interval else at
                _require(self.start <= end <= at)
                actions = self.case["actions"]
                actions.append(_action(row, frame, round(end-self.start, 4), stage))
                if frame.source >= Source.OBJECTIVE and frame.target:
                    actions[-1]["subject"] = self.subjects[frame.target]
                # Running turns are nested under W. A cancelled lease
                # never sent DOWN, so it cannot count as an action.
                for turn in row.get("run", {}).get("turns", []):
                    if turn.get("cancelled") is True:
                        continue
                    steer, which = self.held[turn["sequence"]]
                    down, up = audit._time(turn["down"]), audit._time(turn["up"])
                    _require(turn["key"] in ("A", "D") and interval["down"] <= down < up <= end)
                    nested = dict(button=0, key=turn["key"], duration=round(up-down, 5))
                    correction = _action(nested, steer, round(up-self.start, 4), which)
                    actions.append(dict(correction, running=True))
                self.pending = None
                self.held.clear()
        self.case["sourceCounts"] = dict(self.counts)
        self.case["observed"] = self.observed.summary()
        # Kill attribution needs matching releases. Only the independent
        # replay can make that stronger statement about recorded steps.
        self.case["observed"].pop("killStepsWithHits", None)
        self.case["actions"].sort(key=lambda x: x["t"])
        if self.at is not None:
            self.case["seconds"] = round(self.at-self.start, 4)

    def finish(self, path, result):
        """Record group, audited, and full fresh evidence at separate levels."""
        case = self.case
        event = result.get("completed") is True and not result.get("lateQuestEvent")
        reason = result.get("reason")
        if event and self.last and (unavailable := health_stop(self.last)):
            # Prior companions could publish shared credit on death. The
            # original receipt is unchanged, but cannot qualify a trip.
            event, reason = False, unavailable
        _require(not event or (self.terminal and self.previous))
        case.update(event=event, review="event_only" if event else "stopped",
                    reason="completion" if event else _reason(reason))
        tick, span = None, None
        if event:
            # The 24-bit centisecond clock wraps. Only a short interval
            # between an active sample and this exact completion can link.
            if self.previous:
                gap = (self.last.clock-self.previous.clock) % _CLOCK
                if gap <= 35:
                    tick, span = self.last.clock, gap
            try:
                replay = audit.verify(path)
            except ValueError:
                # An old group finish may lack a usable release ledger.
                # Keep the event, with no sites or personal-step claims.
                replay = {}
            if replay:
                case.update(review="replayed", replay=replay)
                if replay.get("allKillStepsMatched") or replay.get("allInteractionStepsMatched"):
                    case["review"] = "matched_trip" if "teleportSeconds" in replay else "matched_steps"
                if replay.get("allInteractionStepsMatched"):
                    for use in audit.verified_uses(path):
                        _require(use.destination is not None)
                        case["locations"].append(_place("verified_use", use, xyz=use.destination,
                                                         stage=1))
        if self.last:
            case["locations"].append(_place("finish" if event else "stop", self.last, stage=self.stage,
                                             t=round(self.sample_at-self.start, 4)))
        return tick, span


def _metrics(result):
    """Copy validated counts and distances only. Missing means unknown."""
    stats = runs._metrics(result)
    for flag in ("admitted", "completed", "foreground", "released", "lateQuestEvent"):
        if flag in result:
            _require(type(result[flag]) is bool)
            stats[flag] = result[flag]
    if "observedTravel" in result:
        stats["observedTravel"] = audit._time(result["observedTravel"])
    for key in ("checks", "blockedChecks", "unknown", "plans", "openings"):
        if key in result.get("sight", {}):
            value = result["sight"][key]
            _require(audit._uint(value))
            stats.setdefault("sight", {})[key] = value
    return stats


def _development(launch, exit_record):
    """Return only known non-personal fields from the optional launch receipt."""
    context = {}
    source = exit_record.get("development", {})
    for name in ("freshRequested", "teleportRequested", "facingRequested", "sightRequested"):
        if name in source:
            _require(type(source[name]) is bool)
            context[name] = source[name]
    if "seconds" in launch:
        _require(type(launch["seconds"]) is int and 1 <= launch["seconds"] <= 600)
        context["limitSeconds"] = launch["seconds"]
    for name, pattern in (("policySHA256", r"[0-9a-f]{64}"), ("addonOnDisk", r"[0-9]+\.[0-9]+\.[0-9]+")):
        if name in source:
            _require(re.fullmatch(pattern, source[name]))
            context[name] = source[name]
    return context


def extract(path: Path):
    """Return a copy-stable attempt key, digest, join window and private case.

    A transfer attempt can end before a field trial exists. Keep its actual
    departure and observed arrival, never fabricate a search or an endpoint.
    A landing on a different map must carry the destination's own zone tag.
    """
    key, digest = fingerprint_files(path)

    def optional(name):
        file = path/name
        return runs.record(file) if file.exists() else {}

    departure = optional("departure.json")
    admission = optional("admission.json")
    travel = optional("travel/result.json")
    result = optional("trial/result.json")
    launch = optional("launch.json")
    exit_record = optional("exit.json")
    if launch:
        _require(type(exit_record.get("code")) is int)
    first = _proof(departure) if departure else None
    opening = _proof(admission) if admission else None
    _require((opening and result) or (first and travel))
    places = []
    landing = None
    if first:
        places.append(_place("departure", first))
        if travel.get("origin"):
            Scope.from_frame(first).require(audit._frame(travel["origin"]))
        if travel.get("arrived") is True:
            # Older Taxi versions kept the final stable landing frame only
            # as the independently bound admission, after the transfer.
            landing = audit._frame(travel["landing"]) if travel.get("landing") else opening
            if landing:
                _require((first.character, first.actor, first.epoch, first.quest, first.finished) ==
                         (landing.character, landing.actor, landing.epoch, landing.quest, landing.finished))
                places.append(_place("landing", landing))
    if opening:
        if first:
            _require(landing and Scope.from_frame(landing) == Scope.from_frame(opening))
        places.append(_place("admission", opening))
    active = opening or landing or first
    desktop = (admission or departure).get("desktop", {})
    case = dict(questTag=active.quest, zoneTag=active.zone, frames=0, event=False,
                build="1185" if desktop.get("executable_sha256") == IA_FACING_BUILD else None,
                utc=audit._time(launch["utc"]) if "utc" in launch else None,
                review="transfer_only", reason=_reason(travel.get("reason"), lost=travel.get("lostZero")),
                stats=_metrics(result), stages=[], locations=places, actions=[], progress=[], hitChanges=[],
                development=_development(launch, exit_record), observed={},
                sourceCounts={}, firstSeen={}, seconds=None, replay={})
    if first:
        case["travel"] = {}
        for flag in ("attempted", "clicked", "released", "arrived", "hoverVerified"):
            if flag in travel:
                _require(type(travel[flag]) is bool)
                case["travel"][flag] = travel[flag]
        case["travel"].update(departureDone=first.done, departureTotal=first.total,
                              landingDone=landing.done if landing else None,
                              landingTotal=landing.total if landing else None)
        if "lostZero" in travel:
            lost = audit._frame(travel["lostZero"])
            _require((lost.actor, lost.character, lost.epoch, lost.quest) ==
                     (first.actor, first.character, first.epoch, first.quest))
            case["travel"]["lostZero"] = dict(xyz=list(lost.position), zoneTag=lost.zone,
                                              done=lost.done, total=lost.total)
    tick = span = None
    if result:
        _require(opening)
        timeline = _Timeline(case, opening)
        timeline.read(path/"trial/events.jsonl")
        tick, span = timeline.finish(path, result)
    _require((key, digest) == fingerprint_files(path))
    scope = identity(active.character, active.actor, active.zone, active.quest)
    return key, digest, scope, identity(active.epoch), tick, span, case
