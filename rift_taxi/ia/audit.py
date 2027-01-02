"""Offline consistency check for a completed IA, never an input replay.

The current policy sees the recorded public frames, not a desktop. Require
the original result, admission, action log and independent lease ledger to
agree. Local files are editable. This cannot authenticate their origin,
identify the final blow or establish that no one else was playing.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import math
from pathlib import Path

from ..ability_facing import IA_FACING_BUILD
from . import runs, sight_map
from .cover import SightGuide
from .evidence import InteractionSteps, Observations
from .facing import Facing
from .guard import Guard, Scope, Stop, require_zero
from .link import Frame, Kind, Source
from .navigation import Move
from .policy import COMBAT_TIMING, Click, Pilot, can_continue, permits, unsupported_objective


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
        if key == "other_objectives_clear":
            _require(value is None or type(value) is bool)
        elif key in ("done", "total"):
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


@dataclass
class _Lease:
    begin: float
    end: float
    turns: list[tuple[str, float, float]]
    renewals: list[float]


def _reservation(ledger, key, proposed, deadline) -> _Lease:
    """Check every child acknowledgement, including nested steering and renewal."""
    stack, turns, renewals = [], [], []
    last, expiry = proposed, deadline
    for row in ledger:
        now = _time(row["monotonicSeconds"])
        action, control, status = row["action"], row["key"], row["status"]
        _require(row["event"] == "command" and last <= now < min(deadline, expiry)
                 and status["stopped"] is False and status["releaseAttempts"] == [], "lease timeline")
        if action == "reserve":
            if stack:
                _require(stack == ["W"] and control in ("A", "D"), "overlapping controls")
                turn_start = now
            else:
                _require(control == key, "input order")
                begin = now
            stack.append(control)
        elif action == "renew":
            _require(stack == ["W"] and control is None, "forward renewal")
            renewals.append(now)
        elif action == "clear":
            _require(stack and stack.pop() == control, "input release order")
            if not stack:
                _require(_released(status, stopped=False), "input release")
                return _Lease(begin, now, turns, renewals)
            turns.append((control, turn_start, now))
        else:
            raise _Mismatch("Unexpected release command.")
        expiry = _time(status["deadlineMonotonicSeconds"])
        _require(now < expiry <= now+.701 and status["possibleHeld"] == sorted(stack), "active lease")
        last = now
    raise _Mismatch("Missing input release.")


def _running(pilot, origin, action, lease, samples, row):
    """Recompute the arc using observations made before each actual key release."""
    record = row["run"]
    down, up = _time(record["down"]), _time(record["up"])
    turns = record["turns"]
    _require(row["key"] == "W" and lease.begin <= down < up <= lease.end
             and abs(row["duration"]-(up-down)) <= .00001
             and len(turns) == len(lease.turns), "forward interval")
    run = pilot.nav.begin_run(origin, action, down)
    _require(run is not None, "forward decision")
    turn = None
    steps = heartbeats = applied = 0
    skipped = None
    for frame, at in samples:
        _require(down <= at <= up and at <= run.until+.15, "moving sample")
        if skipped:
            # A cancelled turn can preserve W only if another distinct
            # publication arrived while the turn reservation was open.
            _require(skipped[0] <= at <= skipped[1], "cancelled steering sample")
            skipped = None
        if turn and at >= released:
            run.turned(turn, released, released-started)
            turn = None
        if not can_continue(origin, action, frame) or at >= run.until:
            _require(up-at <= .15, "prompt stop")
            break
        decision = run.advance(frame, at, turning=turn is not None)
        if steps < len(turns) and turns[steps]["sequence"] == frame.sequence:
            item = turns[steps]
            key, t0, t1 = lease.turns[steps]
            _require(not turn and decision and decision.key == key == item["key"]
                     and abs(decision.seconds-_time(item["seconds"])) < .0001
                     and at <= t0 <= t1 <= up and permits(frame, decision), "running turn")
            steps += 1
            if item.get("cancelled") is True:
                _require("down" not in item and "up" not in item, "cancelled turn")
                skipped = (t0, t1)
            else:
                started, released = _time(item["down"]), _time(item["up"])
                _require("cancelled" not in item and t0 <= started < released <= t1
                         and started < run.until, "steering interval")
                turn = decision
                applied += 1
        elif heartbeats < len(lease.renewals):
            when = lease.renewals[heartbeats]
            if at <= when <= at+.08 and not turn and run.last_motion == at and run.until > when:
                heartbeats += 1
    if turn:
        run.turned(turn, released, released-started)
    _require(steps == len(turns) and heartbeats == len(lease.renewals) and up <= run.until+.15,
             "fresh forward feedback")
    return applied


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


def _travel(path: Path, proof: dict, deadline: float) -> float:
    """Reconcile an outbound trip before accepting a successful field run.

    This proves consistency of the recorded transfer, not what the dialog
    looked like. Only text locations in memory are used for the live click.
    """
    from .teleport import relocated, stable_pair
    old = runs.record(path/"departure.json")
    travel = path/"travel"
    meta = runs.record(travel/"result.json")
    _require(all(meta[k] is True for k in ("attempted", "clicked", "released", "arrived"))
             and old["desktop"] == proof["desktop"] and old.get("layout") == proof.get("layout"),
             "teleport status and desktop")
    first, origin = _frame(old["frame"]), _frame(meta["origin"])
    prior, arrived = _frame(meta["prior"]), _frame(proof["frame"])
    # Older receipts stored the second arrival sample only in admission.
    # New ones may also record an arrival that never qualified for motion.
    _require("lostZero" not in meta and ("landing" not in meta or _frame(meta["landing"]) == arrived),
             "fresh teleport landing")
    for observed in (first, origin):
        Scope(**old["scope"]).require(observed)
    _require(math.dist(first.position, origin.position) <= Guard.max_idle_displacement
             and not (origin.combat or origin.secure or origin.casting), "teleport origin")
    for observed in (prior, arrived):
        Scope(**proof["scope"]).require(observed)
        _require((observed.actor, observed.character, observed.epoch, observed.finished) ==
                 (origin.actor, origin.character, origin.epoch, origin.finished)
                 and relocated(origin, observed), "teleport identity and displacement")
    for observed in (origin, prior, arrived):
        require_zero(observed, first)
    _require(stable_pair(prior, arrived)
             and meta["distance"] == round(math.dist(first.position, arrived.position), 3),
             "consecutive arrival frames")
    start, click, stop = (_time(meta[k]) for k in ("started", "clickedAt", "arrivedAt"))
    observed = _time(proof["observed"])
    _require(0 <= start-_time(old["observed"]) <= 90 and start < click < stop <= observed < deadline
             and abs(_time(meta["deadline"])-deadline) <= .00001 and deadline-start <= 600.00001,
             "shared teleport deadline")
    with closing(runs.records(travel/"release.jsonl")) as ledger:
        ready = next(ledger)
        at = _time(ready["monotonicSeconds"])
        _require(ready["event"] == "ready" and ready["pid"] == old["desktop"]["pid"]
                 and ready["dryRun"] is False and start <= at < click, "teleport worker")
        lease = _reservation(ledger, "MOUSE_LEFT", at, deadline)
        command, stopped = next(ledger), next(ledger)
        _require(lease.end <= click <= _time(command["monotonicSeconds"])
                 <= _time(stopped["monotonicSeconds"]) <= stop and command["event"] == "command"
                 and command["action"] == "stop" and _released(command["status"], stopped=True)
                 and stopped["event"] == "stop" and _released(stopped, stopped=True)
                 and next(ledger, None) is None, "teleport release")
    return round(observed-start, 3)


def _replay(proof, result, events, ledger, *, path: Path | None = None,
            uses_out: list[Frame] | None = None) -> dict:
    """Legacy field-only streams need no folder. A trip requires both ledgers."""
    start, ready = next(events), next(ledger)
    t0, deadline = _time(start["at"]), _time(start["deadline"])
    scope, preview = Scope(**proof["scope"]), _frame(proof["frame"])
    _require(start["event"] == "start" and start["scope"] == proof["scope"]
             and 0 < deadline-t0 <= 600 and 0 <= t0-_time(proof["observed"]) <= 90, "admission")
    _require(ready["event"] == "ready" and ready["dryRun"] is False
             and _uint(ready["pid"]) and ready["pid"] == proof["desktop"]["pid"] > 0
             and proof["desktop"]["foreground"] is True and _time(ready["monotonicSeconds"]) <= t0,
             "release worker identity")
    # New trials retain the final startup sample. The first logged tick
    # can see it again, or already be one update ahead. Only the latter
    # counts toward the two advancing publications needed for a decision.
    # Earlier records began with an empty replay guard.
    baseline = _time(start["startup"]["observed"]) if "startup" in start else t0
    _require(proof["observed"] <= baseline <= t0 and t0-baseline < Guard.max_age, "startup age")
    guard = Guard(scope, preview, start=baseline, seconds=max(1., deadline-baseline))
    # An ordinary partial run can be valid. A full-hunt claim additionally
    # needs the same evidence as --fresh until the first physical input.
    # A legacy record cannot establish what the other counters showed.
    def zero_at_start(frame: Frame) -> bool:
        try:
            require_zero(frame, preview)
        except Stop:
            return False
        return True

    clean_start = zero_at_start(preview)
    uses = (InteractionSteps(preview) if preview.interaction_goal and preview.objective
            and preview.total and preview.done is not None and preview.done < preview.total else None)
    if "startup" in start:
        startup = _frame(start["startup"]["frame"])
        guard.accept(startup, baseline)
        if uses:
            uses.record(startup)
        clean_start = clean_start and zero_at_start(startup)
        guard.gap(t0)
    if proof.get("teleport") or (path is not None and (path/"travel").exists()):
        _require(path is not None, "teleport records")
        teleport = _travel(path, proof, deadline)
    else:
        teleport = None
    sight = None
    if start.get("sight") is not None:
        _require(start["sight"] == sight_map.PIN
                 and proof["desktop"]["executable_sha256"] == IA_FACING_BUILD, "local sight layer")
        sight = SightGuide(sight_map.load(scope.zone, preview.position), scope.zone)
    timing = start.get("combatTiming", 0)
    _require(("combatTiming" not in start and "combatTiming" not in result)
             or (type(timing) is int and type(result.get("combatTiming")) is int
                 and timing == result["combatTiming"] and 1 <= timing <= COMBAT_TIMING),
             "combat timing")
    pilot, obs = Pilot(sight=sight, combat_timing=timing), Observations()
    with_facing = start.get("facing", False)
    _require(type(with_facing) is bool, "facing mode")
    first = current = choice = pending = finish = None
    count = presses = turns = 0
    forward = 0.
    samples = []
    logged = observed = t0
    for row in events:
        event, at = row["event"], _time(row["at"])
        _require(logged <= at and (event == "stop" or at < deadline), "event times")
        logged = at
        if event == "stop":
            _require(finish is not None and next(events, None) is None, "completion order")
            _shutdown(row, ledger, deadline)
            break
        _require(finish is None or event == "released" and pending is not None, "completion order")
        if event == "frame":
            deferred = "observed" in row
            now = _time(row.get("observed", at))
            _require(observed <= now <= at and (not deferred or pending is not None), "frame times")
            observed = now
            if not deferred:
                # An advancing scene during reservation cancels the proposal
                # before DOWN. Its lease must still have been cleared.
                if pending:
                    _require(lease.end <= at and not lease.turns and not lease.renewals,
                             "cancelled reservation")
                pending = None
            current = _frame(row["frame"])
            _require(first is None or current != guard.last, "distinct updates")
            moving = deferred and isinstance(action, Move) and lease.begin <= now <= lease.end
            try:
                confirmed = guard.accept(current, now, step_in_progress=moving or pilot.nav.settling)
            except Stop as stop:
                _require(stop.completed, "the bound quest event")
                finish = current
                continue
            first = first or current
            if not count and not deferred:
                clean_start = clean_start and zero_at_start(current)
            obs.record(current)
            if uses:
                uses.record(current)
            if moving:
                samples.append((current, now))
            choice = None
            if confirmed and not deferred:
                _require(not unsupported_objective(current), "objective")
                if with_facing and not pilot.nav.settling_forward:
                    # Reconstruct every observation, including stationary
                    # ticks which led to no action. Never consult a live client.
                    note = next(events)
                    when, logged = _time(note["observed"]), _time(note["at"])
                    _require(note["sequence"] == current.sequence and at <= when <= logged < deadline
                             and logged-at < guard.max_age,
                             "stationary facing order")
                    if timing >= 3 and note["event"] == "turnSettle":
                        # Only the pending turn can justify a skipped pose.
                        # Still replay the position and every stop condition.
                        _require("sample" not in note and pilot.nav.wait_for_turn(current, when),
                                 "stationary turn settlement")
                        choice = pilot.choose(current, when, settle_only=True)
                    else:
                        _require(note["event"] == "facing", "stationary facing order")
                        sample = Facing(**note["sample"])
                        heading = sample.course(current, proof["desktop"]["executable_sha256"], when)
                        _require(sample.started >= at and
                                 (timing < 3 or not pilot.nav.wait_for_turn(current, sample.started)),
                                 "stationary facing age")
                        choice = pilot.choose(current, when, heading=heading)
                else:
                    choice = pilot.choose(current, now, settle_only=with_facing)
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
            lease = _reservation(ledger, key, at, deadline)
            pending = current
            samples = []
        elif event == "released":
            duration = _time(row["duration"])
            _require(pending and row["sequence"] == pending.sequence and row["button"] == button
                     and row["key"] == key and lease.end <= at
                     and 0 < duration <= lease.end-lease.begin+.00001,
                     "released control")
            if "run" in row:
                nested = _running(pilot, pending, action, lease, samples, row)
                turns += nested
                count += nested
            else:
                _require(not lease.turns and not lease.renewals, "short input")
            if key == "W":
                presses += 1
                forward += duration
            if button in (1, 2, 3, 4, 6):
                obs.released_cast(pending)
            elif uses and button in (8, 10) and finish is None:
                uses.released(pending)
            released = row["run"]["up"] if "run" in row else at
            if timing >= 3 and with_facing and key in ("A", "D"):
                # The ledger brackets the actual edges. Using the later
                # log-write time here can lose the first rest observation.
                down, released = _time(row["turn"]["down"]), _time(row["turn"]["up"])
                _require("run" not in row and lease.begin <= down < released <= lease.end
                         and observed <= released and round(released-down, 5) == duration,
                         "stationary turn edges")
                duration = released-down
            else:
                _require("turn" not in row, "unexpected stationary turn")
            pilot.sent(pending, action, released, duration)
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
    # Some early logs omit these fields. When recorded, verify each
    # against the reconstructed controller, including curved travel
    # within W holds and the tail that settles after W-up.
    travel = round(pilot.nav.travelled, 3)
    for key, expected in (("missed", pilot.missed), ("recoveries", pilot.nav.recoveries),
                          ("observedTravel", travel)):
        if key in result:
            allowed = (float, int) if key == "observedTravel" else (int,)
            _require(type(result[key]) in allowed and result[key] == expected, "motion and combat totals")
    # Keep older receipts intact. Permit precisely the old computation
    # that did not examine the terminal frame, never an arbitrary delta.
    prior = obs.summary(completed=True)
    obs.confirm(finish)
    stats = obs.summary(completed=True)
    if "combatAtCompletion" in result:
        _require(result["combatAtCompletion"] is finish.combat, "final combat state")
    _require(result["observations"] in (prior, stats), "saved hit and progress counts")
    if uses:
        # Enrich only the offline report. Do not rewrite the saved
        # result or treat a group event as an interaction receipt.
        uses.confirm(finish)
        stats["interactionStepsMatched"] = uses.matched
        stats["interactionStepTotal"] = preview.total
        stats["allInteractionStepsMatched"] = uses.valid and clean_start and uses.matched == preview.total
    steps = stats.get("killStepsWithHits")
    # Compare the independent admission with the first real counter.
    # A second line needs its own zero and disjoint recipients. Never
    # attribute a boss to the original counter, even if totals match.
    fresh = (clean_start and preview.kind == first.kind == Kind.KILL and preview.objective == first.objective
             and preview.done == stats["firstDone"] == 0 and preview.total == stats["firstTotal"])
    complete = fresh and steps == stats["firstTotal"] if steps is not None else None
    stages = obs.kill_stages()
    if stages:
        stats["killStageCounts"] = list(stages)
        complete = fresh and stages[0] == preview.total
    if teleport is not None:
        stats["teleportSeconds"] = teleport
    if sight:
        stats["sight"] = sight.summary()
        logged_sight = result.get("sight")
        _require(logged_sight == stats["sight"] and all(_uint(v) for v in logged_sight.values()),
                 "local sight decisions")
    else:
        _require("sight" not in result, "local sight mode")
    # Keep local observation export after every replay check. A single
    # released use or group counter is insufficient. Never add private
    # frames or positions to the user-facing verification report.
    if uses_out is not None and uses and stats["allInteractionStepsMatched"]:
        uses_out.extend(uses.locations)
    return dict(seconds=round(logged-t0, 3), releasedInputs=count, combatAtCompletion=finish.combat,
                forwardPresses=presses, forwardSeconds=round(forward, 3), runningTurns=turns,
                recoveries=pilot.nav.recoveries, observedTravel=travel, missed=pilot.missed,
                allKillStepsMatched=complete, **stats)


def review_sight(path: Path) -> dict:
    """Estimate lines for released damage buttons, even in a stopped run.

    Use only the original frame for each release. Count a subsequent
    increase in the player's hit counter separately, on the same target
    within two seconds. Report whether another cast intervened. Damage
    may also have come from a previous ability or ongoing effect.
    No effect, timing or geometry here verifies a hit or quest credit.
    """
    from .cover import prediction

    try:
        proof = runs.record(path/"admission.json")
        preview = _frame(proof["frame"])
        scope = Scope.from_frame(preview)
        _require(scope == Scope(**proof["scope"]), "sight review admission")
        scene = sight_map.load(scope.zone, preview.position)
        counts = dict(attacks=0, blocked=0, open=0, uncertain=0, unknown=0,
                      blockedWithCounterRise=0, risesAfterAnotherCast=0,
                      blockedWithoutFollowup=0, obstacles={})
        current = pending = None
        waiting = []
        last = observed = 0.
        casts = 0
        with closing(runs.records(path/"trial"/"events.jsonl")) as events:
            for row in events:
                at = _time(row["at"])
                _require(at >= last, "sight review order")
                last = at
                if row["event"] == "frame":
                    # During a move, observation precedes the disk write.
                    # Preserve the actual sampling time and flag a gap
                    # instead of treating silence as two seconds of evidence.
                    sampled = _time(row.get("observed", at))
                    _require(observed <= sampled <= at, "sight review samples")
                    current, pending = _frame(row["frame"]), None
                    keep = []
                    for start, frame, number in waiting:
                        if sampled-observed > Guard.max_age:
                            counts["blockedWithoutFollowup"] += 1
                        elif sampled > start+2.:
                            continue
                        elif Scope.from_frame(current) != scope or current.target != frame.target:
                            counts["blockedWithoutFollowup"] += 1
                        elif current.hits > frame.hits:
                            counts["blockedWithCounterRise"] += 1
                            counts["risesAfterAnotherCast"] += casts > number
                        else:
                            keep.append((start, frame, number))
                    waiting, observed = keep, sampled
                elif row["event"] == "proposal":
                    pending = row
                elif row["event"] == "released" and row["button"] in (1, 2, 3, 4, 6):
                    _require(current and pending and Scope.from_frame(current) == scope
                             and _uint(row["button"], 8) and _uint(row["sequence"], 16)
                             and pending["sequence"] == current.sequence == row["sequence"]
                             and pending["action"]["button"] == current.action == row["button"] == current.hover
                             and row["key"] == "MOUSE_LEFT" and counts["attacks"] < 600,
                             "sight review attack")
                    pending = None
                    casts += 1
                    if row["button"] == 6:
                        continue  # a later interrupt can contribute a hit
                    view = prediction(scene, scope.zone, current)
                    counts["attacks"] += 1
                    counts[view.state] += 1
                    if view.state == "blocked":
                        kinds = counts["obstacles"]
                        kinds[view.reason] = kinds.get(view.reason, 0)+1
                        waiting.append((at, current, casts))
        counts["blockedWithoutFollowup"] += sum(observed < at+2. for at, _, _ in waiting)
        return counts
    except _Mismatch:
        raise
    except (KeyError, TypeError, AttributeError, OSError, ArithmeticError, IndexError) as exc:
        raise ValueError("Could not review saved attack lines. Check the original IA folder.") from exc


def verify(path: Path) -> dict:
    """Cross-check only successful, uninterrupted runs. Never upgrade their exit."""
    return _verify(path, None)


def verified_uses(path: Path) -> tuple[Frame, ...]:
    """Expose historical frames only for fully correlated, zero-start uses.

    An incomplete correlation returns no locations. Invalid ledgers raise.
    Travel, when present, must pass the normal separate departure check.
    Evidence of a field interaction alone can never certify a transfer.
    """
    frames: list[Frame] = []
    _verify(path, frames)
    return tuple(frames)


def _verify(path: Path, uses_out: list[Frame] | None) -> dict:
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
            return _replay(proof, result, events, ledger, path=path, uses_out=uses_out)
    except _Mismatch:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, OSError, StopIteration,
            RuntimeError, ArithmeticError, IndexError) as exc:
        raise ValueError("Could not verify the saved trial. Check the original logs and Taxi version.") from exc
