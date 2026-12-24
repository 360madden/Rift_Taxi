"""Offline consistency check for a completed IA, never an input replay.

The current policy sees the recorded public frames, not a desktop. Require
the original result, admission, action log and independent lease ledger to
agree. Local files are editable. This cannot authenticate their origin,
identify the final blow or establish that no one else was playing.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path

from . import runs
from .evidence import Observations
from .guard import Guard, Scope, Stop
from .link import Frame, Kind, Source
from .navigation import Move
from .policy import Click, Pilot, permits, unsupported_objective


class _Mismatch(ValueError):
    """Only fixed diagnostics may leave the private file reader."""


def _require(ok: bool, what: str = "trial records") -> None:
    if not ok:
        raise _Mismatch(f"Could not verify {what}. The saved result is unchanged.")


def _time(value) -> float:
    _require(type(value) in (int, float) and 0 <= value < 1e12, "recorded times")
    return value


def _uint(value, bits=32) -> bool:
    return type(value) is int and 0 <= value < 1 << bits


def _point(value):
    _require(isinstance(value, list) and len(value) == 3 and all(
        type(x) in (int, float) and -131072 <= x < 131072 and (x*64) % 1 == 0 for x in value))
    return tuple(value)


def _frame(data) -> Frame:
    # A JSON number can be a bool, float or unlimited-size int. Require
    # the same wire widths and coordinate resolution as the captured grid.
    _require(isinstance(data, dict))
    values = dict(data)
    values["position"] = _point(values["position"])
    if values["destination"] is not None:
        values["destination"] = _point(values["destination"])
    for key, value in values.items():
        if key in ("position", "destination"):
            continue
        if key in ("done", "total"):
            _require(value is None or (_uint(value, 16) and value != 65535))
        elif key in ("character", "actor", "zone", "quest", "objective", "target", "completed"):
            _require(_uint(value))
        elif key in ("epoch", "clock"):
            _require(_uint(value, 24))
        elif key in ("sequence", "hits", "named_hits"):
            _require(_uint(value, 16))
        else:
            _require(_uint(value, 8))
    values["source"] = Source(values["source"])
    values["kind"] = Kind(values["kind"])
    _require(bool(values["source"]) == bool(values["destination"]))
    return Frame(**values).validated()


def _released(status: dict, *, stopped: bool) -> bool:
    return (status["stopped"] is stopped and status["possibleHeld"] == []
            and status["releaseAttempts"] == [] and status["deadlineMonotonicSeconds"] is None)


def _reservation(ledger, key, proposed, deadline):
    reserve, clear = next(ledger), next(ledger)
    for row, expected in ((reserve, "reserve"), (clear, "clear")):
        _require(row["event"] == "command" and row["action"] == expected and row["key"] == key,
                 "input order")
    begin, end = (_time(row["monotonicSeconds"]) for row in (reserve, clear))
    status = reserve["status"]
    expiry = _time(status["deadlineMonotonicSeconds"])
    _require(proposed <= begin <= end < min(deadline, expiry) and expiry <= begin+.701
             and status["stopped"] is False and status["possibleHeld"] == [key]
             and status["releaseAttempts"] == [] and _released(clear["status"], stopped=False),
             "input release")
    return begin, end


def _shutdown(row, ledger, deadline):
    command, stopped = next(ledger), next(ledger)
    _require(row["released"] is True and _released(row["status"], stopped=True)
             and command["event"] == "command" and command["action"] == "stop"
             and command["status"] == row["status"] and stopped["event"] == "stop"
             and _released(stopped, stopped=True) and next(ledger, None) is None, "final release")
    _require(_time(command["monotonicSeconds"]) <= _time(stopped["monotonicSeconds"])
             <= row["at"] <= deadline+.5, "shutdown time")


def _same_action(choice, action) -> bool:
    if isinstance(choice, Click):
        return isinstance(action, Click) and choice.button == action.button
    # Release durations are recorded to five decimal places. A calibrated
    # turn computed from them can differ by a few microseconds.
    return (isinstance(choice, Move) and isinstance(action, Move) and choice.key == action.key
            and abs(choice.seconds-action.seconds) <= .00001)


def _replay(proof, result, events, ledger) -> dict:
    start, ready = next(events), next(ledger)
    t0, deadline = _time(start["at"]), _time(start["deadline"])
    scope, preview = Scope(**proof["scope"]), _frame(proof["frame"])
    _require(start["event"] == "start" and start["scope"] == proof["scope"]
             and 0 < deadline-t0 <= 600 and 0 <= t0-_time(proof["observed"]) <= 90, "admission")
    _require(ready["event"] == "ready" and ready["dryRun"] is False
             and _uint(ready["pid"]) and ready["pid"] == proof["desktop"]["pid"] > 0
             and proof["desktop"]["foreground"] is True and _time(ready["monotonicSeconds"]) <= t0,
             "release worker identity")
    guard = Guard(scope, preview, start=t0, seconds=max(1., deadline-t0))
    pilot, obs = Pilot(), Observations()
    first = current = choice = pending = finish = None
    count = 0
    logged = observed = t0
    for row in events:
        event, at = row["event"], _time(row["at"])
        _require(logged <= at and (event == "stop" or at < deadline), "event times")
        logged = at
        if event == "stop":
            _require(finish is not None and next(events, None) is None, "completion order")
            _shutdown(row, ledger, deadline)
            break
        _require(finish is None, "completion order")
        if event == "frame":
            deferred = "observed" in row
            now = _time(row.get("observed", at))
            _require(observed <= now <= at and (not deferred or pending is not None), "frame times")
            observed = now
            if not deferred:
                # An advancing scene during reservation cancels the proposal
                # before DOWN. Its lease must still have been cleared.
                if pending:
                    _require(end <= at, "cancelled reservation")
                pending = None
            current = _frame(row["frame"])
            _require(current != guard.last, "distinct updates")
            moving = deferred and isinstance(action, Move) and begin <= now <= end
            try:
                confirmed = guard.accept(current, now, step_in_progress=moving or pilot.nav.settling)
            except Stop as stop:
                _require(stop.completed, "the bound quest event")
                finish = current
                continue
            first = first or current
            obs.record(current)
            choice = None
            if confirmed and not deferred:
                _require(not unsupported_objective(current), "objective")
                choice = pilot.choose(current, now)
        elif event == "point":
            _require(isinstance(choice, Click) and current.sequence == row["sequence"]
                     and row["button"] in (choice.button, 5), "button location")
        elif event == "proposal":
            _require(pending is None and current and current.sequence == row["sequence"]
                     and at-observed < guard.max_age, "proposal order")
            action = (Click if "button" in row["action"] else Move)(**row["action"])
            _require(_same_action(choice, action) and permits(current, action), "the local decision")
            key = action.key if isinstance(action, Move) else "MOUSE_LEFT"
            button = action.button if isinstance(action, Click) else 0
            _require(not button or current.hover == button, "control hover")
            begin, end = _reservation(ledger, key, at, deadline)
            pending = current
        elif event == "released":
            duration = _time(row["duration"])
            _require(pending and row["sequence"] == pending.sequence and row["button"] == button
                     and row["key"] == key and end <= at and 0 < duration <= end-begin+.00001,
                     "released control")
            if button in (1, 2, 3, 4, 6):
                obs.released_cast(pending)
            pilot.sent(pending, action, at, duration)
            count += 1
            pending = choice = None
        else:
            raise _Mismatch("Unrecognized trial event.")
    else:
        raise _Mismatch("Missing shutdown record.")
    _require(0 < count == result["actions"] <= 600 and result["casts"] == pilot.casts
             and result["interactions"] == pilot.interactions and result["placements"] == pilot.placements
             and result["selections"] == pilot.selections and result["heals"] == pilot.heals,
             "control totals")
    # Keep older receipts intact. Permit precisely the old computation
    # that did not examine the terminal frame, never an arbitrary delta.
    prior = obs.summary(completed=True)
    obs.confirm(finish)
    stats = obs.summary(completed=True)
    if "combatAtCompletion" in result:
        _require(result["combatAtCompletion"] is finish.combat, "final combat state")
    _require(result["observations"] in (prior, stats), "saved hit and progress counts")
    steps = stats.get("killStepsWithHits")
    complete = (preview.done == stats["firstDone"] == 0 and preview.total == steps == stats["firstTotal"]
                and preview.objective == first.objective) if steps is not None else None
    return dict(seconds=round(logged-t0, 3), releasedInputs=count, combatAtCompletion=finish.combat,
                allKillStepsMatched=complete, **stats)


def verify(path: Path) -> dict:
    """Cross-check only successful, uninterrupted runs. Never upgrade their exit."""
    try:
        _require(path and runs.read_run(path).success, "a successful in-run completion")
        if (path/"launch.json").exists():
            _require(runs.record(path/"exit.json")["code"] == 0, "launcher exit")
        trial = path/"trial"
        proof, result = runs.record(path/"admission.json"), runs.record(trial/"result.json")
        _require(result["admitted"] is True and result["invalid"] == 0
                 and result["lateQuestEvent"] is False and runs.outcome(result, 0).success,
                 "an uninterrupted run")
        with closing(runs.records(trial/"events.jsonl")) as events, \
             closing(runs.records(trial/"release.jsonl")) as ledger:
            return _replay(proof, result, events, ledger)
    except _Mismatch:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, OSError, StopIteration,
            RuntimeError, ArithmeticError, IndexError) as exc:
        raise ValueError("Could not verify the saved trial. Check the original logs and Taxi version.") from exc
