"""One offline Instant Adventure or regular quest intent per synthetic observation.

Feed Combat.step the current taxi.adventure/1 frame, its resolved objective,
the route-checked search choice and the observed mob rows. The caller owns
movement, selection, damage and group credit. This module never changes the
observations, reads a clock, sends input or assumes an action succeeded.
"""
from sys import float_info

from .adventure_objectives import resolve
from .adventure_search import select


def _intent(state, action, reason, target=None):
    return dict(state=state, action=action, targetId=target, reason=reason)


def _current(frame, objective, domain):
    """Recheck the resolved task against the raw frame, including group credit.

    The caller owns the rule catalog. Reuse just the chosen rule and prefer
    this task so a nearer marker cannot silently substitute a different one.
    """
    # The raw observation and a previously resolved task can each have
    # matching IDs but originate from different quest feeds.
    if objective.get("domain") != domain:
        return False
    key = objective["questId"], objective["objectiveId"]
    current = resolve(frame, {key: objective["species"]}, current=objective, domain=domain)
    return all(current[k] == objective[k] for k in (
        "state", "questId", "objectiveId", "species", "marker", "done", "total"))


def _target(frame, objective, choice, mobs, *, pursuit):
    """Keep only the current route-checked ID *and* location.

    Replay the same eligibility, sight, leash and full XYZ range checks as
    perception. A stale choice cannot admit a moved target or its neighbor.
    This hypothetical lock measures reach only. The caller must separately
    report a real simulated selection after a request.
    """
    token = choice.get("targetId")
    if (choice.get("state") not in ("select", "approach", "attack")
            or not token or choice.get("xyz") is None):
        return None
    check = select(objective, frame["xyz"], mobs, zone_id=frame["zoneId"], locked=token,
                   reachable=lambda row: row["id"] == token and list(row["xyz"]) == choice["xyz"])
    if pursuit and choice.get("reason") == "blocked-swing":
        # Only the caller has geometry. It may downgrade a reachable
        # in-range attack to a checked detour, never the reverse. The
        # recheck must still find this exact living mob at this XYZ.
        return token if choice["state"] == "approach" and check["state"] == "attack" else None
    if check["state"] in ("approach", "attack") and choice["state"] in ("select", check["state"]):
        return token
    return None


class Combat:
    """One synthetic run with no inferred kill and bounded target acquisition."""

    def __init__(self, *, pursuit=False, domain="instant"):
        """Bind one quest feed. Pursuit requires a checked approach each frame."""
        self._pursuit = pursuit is True
        self._domain = domain
        self._position = None
        self._time = None
        self._goal = None
        self._requested = None
        self._engaged = None
        self._attempts = 0

    def step(self, frame, objective, choice, mobs, *, selected=None, released=True, ready=True):
        """Return a state, one action, optional targetId and reason.

        Time is elapsed seconds. Only strictly newer observations within five
        seconds of the baseline may advance a fight, as in adventure.js. A
        move permits the caller to continue its own checked path. An attack
        requests one simulated strike and consumes this frame. Pursuit
        also requires unchanged player XYZ across consecutive observations.
        """
        def stop(state, reason, target=None):
            # A pending movement release takes precedence over even a clear.
            if released is not True:
                return _intent("releasing", "release", reason, target)
            return _intent(state, "wait", reason, target)

        def clear(reason):
            self._requested = None
            if released is not True:
                return stop("disengaging", reason)
            return _intent("disengaging", "clear", reason)

        now = frame.get("time") if type(frame) is dict else None
        if type(now) not in (int, float) or not 0 <= now <= float_info.max:
            self._requested = None
            return stop("hold", "invalid-time")
        previous = self._time
        if previous is None or now > previous:
            self._time = now
        if previous is not None and not 0 < now - previous <= 5:
            # Never confirm a request across an observation gap. Preserve
            # pending credit and the retry budget even across a rewind.
            self._requested = None
            return stop("hold", "stale-frame")

        state = objective["state"]
        if state not in ("hunt", "travel") or not _current(frame, objective, self._domain):
            if self._requested is not None or selected is not None:
                return clear("inactive-objective")
            # A prior feed may have ended a quest with exactly these IDs.
            # Verify terminal status against this frame before reporting it.
            if state == "hold" or (state in ("complete", "failed")
                                   and _current(frame, objective, self._domain)):
                return stop(state, objective["reason"])
            return stop("hold", "objective-mismatch")

        # Keep our own snapshot because synthetic worlds can move the
        # actor by mutating a list in place between observations.
        moved = False
        if self._pursuit:
            position = tuple(frame["xyz"])
            moved = self._position != position
            self._position = position

        # Credit may come from another party member while the mob is still
        # alive. Discard the prior request before considering this frame's
        # target, even if its token is also valid for the next task.
        goal = (frame["zoneId"], objective["questId"], objective["objectiveId"],
                objective["species"], objective["done"], objective["total"])
        if goal != self._goal:
            changed = self._goal is not None
            if self._pursuit and changed and released is not True:
                # Defer accepting the new task until movement has stopped.
                # Otherwise the next frame could miss the old lock clear
                # while combat is active or the same mob is eligible again.
                return clear("objective-changed")
            self._goal = goal
            self._engaged = None
            self._attempts = 0
            if changed and (self._requested is not None or selected is not None):
                return clear("objective-changed")

        # Selection feedback and target eligibility are independent. A
        # fresh matching ID acknowledges the request even if the mob has
        # just left sight. The separate checks below still revoke that
        # lock before any move or strike. Missing or wrong IDs never reset
        # this budget, and the world bounds overall elapsed time.
        if self._requested is not None and selected == self._requested:
            self._attempts = 0
        target = (_target(frame, objective, choice, mobs, pursuit=self._pursuit)
                  if state == "hunt" else None)
        # A vanished mob, a corpse, or a new candidate does not prove group
        # credit. Keep the original engagement until the task changes.
        if self._engaged is not None and self._engaged != target:
            self._requested = None
            return stop("awaiting-progress", "unconfirmed-credit", self._engaged)
        if self._requested is not None and self._requested != target:
            return clear("target-changed")
        if frame["combat"] and self._engaged is None:
            return stop("combat", "waiting-for-combat-clear")
        if target is None:
            if selected is not None:
                return clear("no-target")
            if state == "travel":
                return _intent("travel", "move", "follow-marker")
            if choice["state"] == "search":
                return _intent("search", "move", "continue-search")
            return stop("hold", "no-confirmed-choice")

        if self._requested != target or selected != target or choice["state"] == "select":
            if self._pursuit and released is not True:
                self._requested = None
                return stop("selecting", "stop-before-selection", target)
            # Three consecutive requests bound a missing readback,
            # including oscillation between different candidate IDs.
            if self._attempts >= 3:
                self._requested = None
                return stop("hold", "selection-limit", target)
            self._requested = target
            self._attempts += 1
            return _intent("selecting", "select", "confirm-selection", target)
        if choice["state"] == "approach":
            # Unrelated combat and mismatched engagements already stopped
            # above. Only the same confirmed lock can resume a chase.
            if not self._pursuit and (frame["combat"] or self._engaged is not None):
                return stop("combat", "target-out-of-reach", target)
            if self._pursuit and choice.get("reason") == "blocked-swing":
                return _intent("approach", "move", "blocked-swing", target)
            return _intent("approach", "move", "close-distance", target)
        if released is not True or moved:
            return stop("releasing", "stop-before-strike", target)
        if ready is not True:
            return stop("cooldown", "ability-unavailable", target)
        self._engaged = target
        return _intent("fighting", "attack", "confirmed-in-range", target)
