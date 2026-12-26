"""One-decision-at-a-time adventure policy using a confirmed add-on frame.

Pilot consumes confirmed Frames. The caller reports only actions actually
taken via sent(). A click is an attempt, never proof of a hit, objective
progress or completion. Movement and combat can be simulated independently
of the Windows driver. This module has no access to screen or input APIs.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .cover import SightGuide
from .guard import Scope, Stop
from .link import Frame, Kind, Point, Source
from .navigation import Move, Navigator
from .steering import close_attacker, fixed_approach, horizontal, same_range_refusal


@dataclass(frozen=True)
class Click:
    """Index in actions.lua. No arbitrary key, coordinates, macro or text."""

    button: int
    reason: str

    def __post_init__(self) -> None:
        if type(self.button) is not int or not 1 <= self.button <= 10:
            raise ValueError("unrecognized control")


Action = Move | Click
_FIGHT = (Kind.KILL, Kind.DEFEND, Kind.ESCORT)
# Version the decision timing in new local receipts. Replay of existing
# trials must reproduce the actual historical actions from their frames.
# 1 introduced cooldown feedback. 2 ties missed marker selections to
# the actual search and allows mapped entry to a high, distant hunt.
# 3 defers pose reads through a turn and surveys the remaining search.
# 4 checks the swept exit from a sloped pad to a selected quest unit.
# 5 checks grade on both sides of a measured hunt approach.
COMBAT_TIMING = 5
_RESPONSE_SECONDS = .84


def unsupported_objective(frame: Frame) -> str | None:
    """Combat bindings alone do not qualify a non-combat task."""
    if frame.quest and frame.kind == Kind.UNKNOWN and not frame.combat:
        return "Unrecognized objective. Taxi cannot perform this task."
    return None


def permits(frame: Frame, action: Action) -> bool:
    """Final independent check on the most recent frame, before any down."""
    if (frame.blocked or not frame.health or not frame.quest or not frame.objective
            or frame.kind in (Kind.IDLE, Kind.CONFIRM)
            or (frame.total and frame.done is not None and frame.done >= frame.total)):
        return False
    if isinstance(action, Click) and action.button == 5:
        return frame.can_stop and frame.combat and not frame.casting and not frame.target
    if isinstance(action, Click) and action.button == 9:
        return frame.recovery_ready
    if isinstance(action, Click) and action.button == 10:
        return frame.placement_ready or (frame.kind == Kind.USE and frame.interaction_ready)
    if frame.casting or frame.health < 35:
        return False
    if frame.following:
        return (isinstance(action, Move) and frame.kind == Kind.ESCORT
                and frame.source == Source.NEARBY and frame.destination is not None
                and not (frame.combat or frame.secure or frame.can_target or frame.action))
    if frame.source == Source.ATTACKER and not frame.combat:
        return False
    if frame.source in (Source.OBJECTIVE, Source.ASSIST) and frame.kind not in _FIGHT:
        return False
    if isinstance(action, Move):
        if frame.action in (9, 10):
            return False
        if frame.source == Source.ATTACKER and not frame.action and not frame.outside_reach:
            return close_attacker(frame) and action.key in ("A", "D") and action.seconds <= .28
        if frame.kind == Kind.TOOL and frame.source != Source.ATTACKER:
            return frame.placement_site
        if frame.kind == Kind.TRAVEL and frame.source != Source.ATTACKER:
            return (frame.source == Source.MARKER and frame.destination is not None
                    and not frame.combat and not frame.secure)
        return (frame.source != Source.NONE and frame.destination is not None
                and (frame.kind in _FIGHT or frame.interaction_goal or frame.source == Source.ATTACKER)
                and (frame.kind != Kind.KILL or (frame.bound and frame.reach > 0))
                and (not frame.combat or frame.source >= Source.OBJECTIVE))
    if not isinstance(action, Click) or not frame.bound:
        return False
    if action.button == 7:
        return (frame.can_target and frame.reach > 0 and frame.source < Source.OBJECTIVE
                and (frame.kind in _FIGHT or (frame.interaction_goal
                     and frame.source == Source.NEARBY and not frame.combat)))
    if action.button == 8:
        return frame.action == 8 and frame.interaction_ready
    if action.button == 6 and not frame.combat:
        return False
    return (frame.action == action.button and frame.target_health > 0
            and Source.OBJECTIVE <= frame.source <= Source.ASSIST and bool(frame.target)
            and (frame.kind in _FIGHT or frame.source == Source.ATTACKER))


def can_continue(frame: Frame, action: Move, newer: Frame) -> bool:
    """Recheck the bound task, action eligibility and stationary marker.

    A live unit may change position. A marker, placement site or fixed
    travel destination must still be exactly the one originally selected.
    Identity and observation freshness are separately checked by Guard.
    """
    if frame.range_refused or newer.range_refused:
        # A patrol can keep walking. Even one ordinary wait still
        # ends the correction and requires another confirmed pair.
        return same_range_refusal(frame, newer) and permits(newer, action)
    if (action.key != "W" and frame.source == Source.ATTACKER
            and not frame.action and not frame.outside_reach):
        # Never finish turning toward an old point after an ambush.
        # Net damage, a new slot or a new target all need a fresh decision.
        if (newer.position != frame.position or newer.destination != frame.destination
                or newer.target_health != frame.target_health or newer.hits != frame.hits
                or newer.flags != frame.flags or newer.range_edge):
            return False
    return (permits(newer, action) and newer.objective == frame.objective
            and newer.kind == frame.kind and newer.total == frame.total
            and newer.following == frame.following
            and newer.bound == frame.bound and newer.can_target == frame.can_target
            and ((frame.source != Source.MARKER and frame.kind not in (Kind.TRAVEL, Kind.TOOL))
                 or (newer.destination == frame.destination and newer.radius == frame.radius
                     and newer.named_interaction == frame.named_interaction))
            and newer.target == frame.target and newer.source == frame.source
            and newer.combat == frame.combat and newer.done == frame.done
            and newer.action == frame.action and newer.health >= frame.health
            and (not newer.range_edge or newer.outside_reach)
            and newer.reach == frame.reach)


@dataclass
class _Ambush:
    """One continuous wait for a usable attack on a selected hostile NPC."""

    first: Frame
    since: float
    last: Frame
    still_since: float
    losses: int = 0

    def update(self, frame: Frame, now: float) -> None:
        if frame.health < self.last.health:
            self.losses += 1
        if frame.position != self.last.position or frame.destination != self.last.destination:
            self.still_since = now
        self.last = frame


class Pilot:
    """Local movement, selection and spell feedback, reset per adventure.

    Separate counters track selection attempts, combat response and journal
    advancement. Never equate an ally's kill or an issued click with damage.
    """

    def __init__(self, *, sight: SightGuide | None = None, combat_timing: int = COMBAT_TIMING):
        if type(combat_timing) is not int or not 0 <= combat_timing <= COMBAT_TIMING:
            raise ValueError("unknown combat timing")
        self._combat_timing = combat_timing
        self.sight = sight
        self.nav = Navigator(mapped_hunts=combat_timing >= 2, survey_search=combat_timing >= 3)
        self.selections = self.casts = self.missed = 0
        self.interactions = 0
        self._used: set[tuple[int, int]] = set()
        self._waiting_for_unit: float | None = None
        self.heals = self.placements = 0
        self._sites: list[tuple[int, Point, int | None]] = []
        self._last_heal = -math.inf
        self._heal_attempts = 0
        self._recovering = False
        self._guide_goal: int | None = None
        self._guide_start: Frame | None = None
        self._guide_distance = 0.
        self._next = 0.
        self._shot_wait = 0.
        self._last_target = 0
        self._goal: tuple | None = None
        self._progress_at = 0.
        self._last_hits = 0
        self._last_select: Frame | None = None
        self._selected_at = self._cast_at = -math.inf
        self._retries = 0
        self._expect: Frame | None = None
        # A change in health or the hit counter can be an autoattack or
        # another player. Separate that feedback from the readiness edge
        # of the secure button we just released.
        self._spent: tuple[int, int] | None = None
        self._interrupted: int | None = None
        self._attempt: tuple[Frame, float] | None = None
        self._failures = 0
        self._face = False
        self._miss_start = 0.
        self._last_miss: Frame | None = None
        self._last_stop = -math.inf
        self._ambush: _Ambush | None = None
        self._range_sample: Frame | None = None
        self._range_limits: dict[int, tuple[float, float]] = {}

    def sent(self, frame: Frame, action: Action, released: float, duration: float) -> None:
        """Advance only once after a successfully released and observed input."""
        self._waiting_for_unit = None
        if self.sight and isinstance(action, Click) and action.button in (1, 2, 3, 4, 6, 8, 10):
            self.sight.released()
            self.nav.sight = None
        # Only an actual released objective action can start a progress
        # check. A selection, heal, assist or defensive hit cannot.
        if isinstance(action, Click) and action.button == frame.action and (
                frame.interaction_ready or frame.placement_ready
                or (frame.kind == Kind.KILL and frame.source == Source.OBJECTIVE
                    and action.button in (1, 2, 3, 4))):
            self._attempt = frame, released
        if isinstance(action, Move):
            self.nav.sent(frame, action, released, duration)
        elif action.button == 7:
            self.selections += 1
            self._retries += 1
            self._last_select = frame
            self._selected_at = released
            self._next = released + .32
        elif action.button == 5:
            self._last_stop = released
            self._next = released + .35
        elif action.button == 8 or (action.button == 10 and frame.kind == Kind.USE):
            self._used.add((frame.objective, frame.target))
            self.interactions += 1
            self._next = released + 1.
        elif action.button == 9:
            self.heals += 1
            self._heal_attempts += 1
            self._last_heal = released
            self._next = released + .35
        elif action.button == 10:
            if frame.destination is None:
                raise Stop("missing placement position")
            self.placements += 1
            self._sites.append((frame.objective, frame.destination, frame.done))
            self._next = released + 1.
        else:
            self.casts += 1
            if self._combat_timing and action.button == 6:
                # An interrupt need not deal damage. Preserve a separate
                # shot in flight and never mark this control as a miss.
                self._interrupted = frame.target
            else:
                self._expect, self._cast_at = frame, released
                if self._combat_timing:
                    self._spent = frame.target, action.button
            if self._combat_timing and action.button != 6:
                self._shot_wait = released + .25
            else:
                self._next = released + .25

    def _escort_progress(self, frame: Frame, now: float) -> None:
        """Allow slow escorts without refreshing the timeout on jitter.

        A guide can travel a long distance between journal updates. Require
        new ground for both actors and close proximity. This never advances
        any objective count or affects the absolute deadline.
        """
        if not frame.following or not frame.destination or frame.blocked or frame.secure:
            return
        start = self._guide_start
        if start is None or start.objective != frame.objective:
            self._guide_start = frame
            self._guide_distance = 0.
            return
        if math.dist(frame.position, frame.destination) > 8.:
            return
        progress = min(horizontal(frame.position, start.position),
                       horizontal(frame.destination, start.destination))
        if progress >= self._guide_distance + 5.:
            self._guide_distance = progress
            self._progress_at = now

    def _stage_progress(self, frame: Frame, now: float) -> None:
        """Renew obstacle search only after local effort AND a new step.

        Allow a few seconds for server updates to arrive in either order.
        A higher shared counter with the same interaction still available
        is insufficient. Damage must also appear for an attempted kill.
        This is movement feedback only, never evidence of personal credit.
        """
        if self._attempt is None:
            return
        prior, released = self._attempt
        if (not 0 <= now - released <= 6. or Scope.from_frame(frame) != Scope.from_frame(prior)
                or frame.blocked or not frame.quest):
            self._attempt = None
            return
        changed = bool(frame.objective and frame.objective != prior.objective)
        counted = (frame.objective == prior.objective and frame.total == prior.total
                   and prior.done is not None and frame.done is not None and frame.done > prior.done)
        if not (changed or counted):
            return
        if prior.kind == Kind.KILL and frame.named_hits <= prior.named_hits:
            return
        if (not changed and prior.target and prior.target == frame.target
                and (frame.target_health or frame.source == Source.INTERACTION)):
            return
        self._attempt = None
        self.nav.next_stage()

    def _watch_attacker(self, frame: Frame, now: float) -> None:
        """Distinguish getting hurt without an action from a normal cooldown.

        Movement and casting are separate decisions. Keep watching even
        while a previous W release settles, but never carry evidence across
        a recipient change, hit, available action or recent cast.
        """
        if (frame.source != Source.ATTACKER or not frame.combat or not frame.bound
                or not frame.target or not frame.target_health or not frame.destination
                or not frame.reach or frame.outside_reach or frame.range_edge or frame.action
                or frame.blocked or frame.casting or now-self._cast_at < 2.):
            self._ambush = None
            return
        watch = self._ambush
        if (watch is None or watch.first.target != frame.target or watch.first.hits != frame.hits
                or watch.first.objective != frame.objective or watch.first.kind != frame.kind
                or watch.first.reach != frame.reach or watch.first.target_health != frame.target_health):
            self._ambush = _Ambush(frame, now, frame, now)
            return
        watch.update(frame, now)
        # The 90 second journal timeout is too long under sustained fire.
        # Never manufacture a ready ability or click the world to get out.
        if watch.losses >= 2 and frame.health < watch.first.health and now-watch.since >= 8.:
            raise Stop("Still under attack with no usable ability. Take control now.")

    def _feedback(self, frame: Frame, now: float) -> None:
        if self._spent and (self._spent != (frame.target, frame.action)
                            or frame.casting or now-self._cast_at >= _RESPONSE_SECONDS):
            self._spent = None
        if frame.action != 6 or self._interrupted != frame.target:
            self._interrupted = None
        self._watch_attacker(frame, now)
        self._stage_progress(frame, now)
        goal = frame.objective, frame.done, frame.total
        if goal != self._goal or frame.hits > self._last_hits:
            # A late hit can arrive after a missed-shot timeout. Cancel
            # any queued realignment even if the attempt has been retired.
            self._failures, self._face, self._expect = 0, False, None
            self._progress_at, self._goal = now, goal
            self._range_limits.clear()
            self._range_sample = None
            # A group can finish a kill while the player is still far
            # outside the circle. Keep the failed name-search budget in
            # that case, independently of the journal progress clock.
            last = self._last_select
            if (self._combat_timing < 2 or last is None or frame.hits > self._last_hits
                    or frame.kind not in (Kind.KILL, Kind.DEFEND)
                    or frame.source != Source.MARKER or last.objective != frame.objective):
                self._last_select, self._retries = None, 0
            self._last_hits = frame.hits
        self._escort_progress(frame, now)
        if now - self._progress_at >= 90:
            raise Stop("no journal progress, escort progress or combat response for 90 seconds")
        if frame.target != self._last_target:
            self._last_target, self._failures, self._face = frame.target, 0, False
            self._expect = None
            if frame.source >= Source.OBJECTIVE:
                self._last_select, self._retries = None, 0
        previous = self._expect
        if previous is None:
            return
        if (frame.hits > previous.hits or frame.casting or frame.target_health < previous.target_health
                or frame.done != previous.done or frame.objective != previous.objective):
            self._expect, self._failures, self._face = None, 0, False
        elif self._combat_timing and frame.action == 6:
            # No damage judgement while the client is showing an
            # interrupt instead of the attack that we are evaluating.
            return
        elif now - self._cast_at >= _RESPONSE_SECONDS and frame.action in (1, 2, 3, 4, 6):
            self._expect = None
            self.missed += 1
            self._failures += 1
            self._face = True
            self._miss_start = self.nav.travelled
            if self._failures >= 4:
                raise Stop("no response to four confirmed spell attempts")
            if self._failures == 1:
                self._last_miss = previous
            elif self._last_miss is not None:
                # Aim first, then evaluate the last two shots again on
                # each retry. Neither the new bearing nor an unanswered
                # click resets the fourth-shot stop or the travel bounds.
                self.nav.seek_opening(self._last_miss, previous, frame, now, final=self._failures == 3)
                self._last_miss = previous
        elif now - self._cast_at >= 1.6 and not frame.action:
            # A mobile target can move out of range during the cooldown.
            # Allow a measured approach even without a previous hit.
            self._expect = None

    def _select(self, frame: Frame, now: float) -> Click | None:
        if not frame.can_target or not frame.bound:
            return None
        last = self._last_select
        # A new candidate or movement through the area permits another
        # try. An unchanged, exhausted hunt marker cannot keep a trial
        # alive indefinitely on group credit. Leave time for the rotating
        # unit scan and for a real completion event on a full counter.
        if last and (last.source != frame.source or horizontal(last.position, frame.position) >= 5
                     or (last.destination and frame.destination and
                         horizontal(last.destination, frame.destination) >= 4)):
            self._retries = 0
        if (self._combat_timing >= 2 and self._retries >= 3 and now-self._selected_at >= 30.
                and frame.source == Source.MARKER and frame.kind in (Kind.KILL, Kind.DEFEND)
                and not (frame.combat or frame.casting or frame.action or frame.target)
                and frame.total and frame.done is not None and frame.done < frame.total):
            raise Stop("no hunt target or movement after three unsuccessful selections")
        if self._retries >= 3 or now - self._selected_at < (2.5 if self._retries else .65):
            return None
        return Click(7, "select objective or engaged ally target")

    def _close_range(self, frame: Frame, now: float) -> Move | None:
        """Approach only after two matching client refusals for this NPC.

        Keep a per-recipient allowance until actual feedback. Toggling
        through an ordinary wait or a brief loss of selection cannot buy
        another eight units of movement. Retain a ranged stand-off even
        when the height difference accounts for part of the distance.
        """
        previous, self._range_sample = self._range_sample, frame
        if (previous is None or not same_range_refusal(previous, frame)
                or (frame.sequence-previous.sequence) % 65536 != 1
                or not 0 < (frame.clock-previous.clock) % (2**24) <= 20):
            return None
        limit, expires = self._range_limits.setdefault(
            frame.target, (self.nav.travelled+min(8., frame.reach/3.), now+8.))
        remaining = limit-self.nav.travelled
        if remaining < .9 or now >= expires:
            raise Stop("RIFT still reports out of range after a bounded approach")
        gap = horizontal(frame.position, frame.destination)
        return self.nav.approach(frame, now, stop_at=max(.60*frame.reach, gap-remaining))

    def _covered(self, frame: Frame, now: float) -> bool:
        """Recheck at aim, hover and release. No geometry creates a button."""
        if self.sight is None:
            return False
        measured = self.nav.facing is not None
        withheld = self.sight.check(frame, now, self.nav.travelled,
                                    task_exit=self._combat_timing >= 4 and measured,
                                    turn_room=self._combat_timing >= 5 and measured)
        self.nav.sight = self.sight if self.sight.active else None
        return withheld

    def _around(self, frame: Frame, now: float, stop_at: float) -> Move | None:
        """Hold during search. Only follow a prepared, still valid route."""
        if self.nav.sight is not None:
            return self.nav.approach(frame, now, stop_at=stop_at)
        return None

    def _engage(self, frame: Frame, now: float) -> Action | None:
        if not frame.bound or not frame.destination or not frame.target_health:
            return None
        interrupt = self._combat_timing and frame.action == 6
        if self._interrupted or self._spent or (self._expect and not interrupt):
            return None
        if frame.range_refused:
            return self._close_range(frame, now)
        if self._covered(frame, now):
            return self._around(frame, now, max(1., frame.reach*.85))
        if self.nav.covered(frame):
            # A ready button does not establish line of sight. Only an
            # explicit offline field can supply this extra observation.
            return self.nav.approach(frame, now, stop_at=max(1., frame.reach*.85))
        if self._face and frame.action and not interrupt:
            # Align first. A second failure can mean cover. Spend a
            # bounded distance on each retry, even when the NPC retreats.
            # Counting measured travel avoids chasing into melee simply
            # because a ranged ability was rejected at maximum range.
            budget = 0. if self._failures == 1 else min(8., frame.reach/3)
            remaining = budget - (self.nav.travelled-self._miss_start)
            gap = horizontal(frame.position, frame.destination)
            # Do not restart W just to spend the last fraction of a
            # step. Still check facing at the new location.
            stop = gap if remaining < .9 else max(min(4., frame.reach*.85), gap-remaining)
            # Once the final approach is spent, face the recipient
            # below. A new forward probe cannot support a fifth shot.
            if not (self._failures == 3 and remaining < .9 and fixed_approach(frame)):
                if step := self.nav.approach(frame, now, stop_at=stop, face=True):
                    return step
            self._face = False
        if frame.action:
            # Stationary turns consume the same independent release and
            # observation checks as any other movement. Read the freshly
            # selected target and its ready action again after the turn.
            if turn := self.nav.aim(frame, now):
                return turn
            return Click(frame.action, "interrupt" if frame.action == 6 else "use ready ability")
        # A cooldown can coincide with a new hit, before the combat flag
        # is visible. The approach margin is a destination, never the
        # range test. Stay put for a target already within spell reach.
        if frame.outside_reach:
            return self.nav.approach(frame, now, stop_at=max(1., frame.reach*.85))
        watch = self._ambush
        if (watch and frame.health < watch.first.health and now-watch.since >= .65
                and now-watch.still_since >= .2):
            return self.nav.face_attacker(frame, now)
        return None  # resource cost, cooldown or unavailable spell

    def choose(self, frame: Frame, now: float, *, heading: float | None = None,
               settle_only: bool = False) -> Action | None:
        """Return a single proposal or just record motion after release.

        With the optional sensor, the observation that proves forward
        travel has stopped has no current heading. Wait for the next
        measurement before issuing a turn or casting from that position.
        """
        # Never carry direct orientation across a missing sample. The
        # ordinary optical path uses only independently measured travel.
        self.nav.facing = heading
        self.nav.clearance = self.sight
        if self.sight is not None:
            self.sight.bind(frame)
            if not self.sight.active:
                self.nav.sight = None
        self._feedback(frame, now)
        if not frame.range_refused:
            self._range_sample = None
        # Group progress can advance indefinitely while our own character
        # has no usable target. Allow time for the rotating unit scan but
        # never keep a motionless search alive on other players' counters.
        complete = frame.total and frame.done is not None and frame.done >= frame.total
        if (not (frame.interaction_goal or frame.waiting_for) or not frame.objective or complete
                or frame.combat or frame.casting):
            self._waiting_for_unit = None
        elif self._waiting_for_unit is None:
            self._waiting_for_unit = now
        elif now - self._waiting_for_unit >= 30:
            raise Stop(frame.waiting_for or "no usable interaction target for 30 seconds")
        # Permit the first hover sample during the short post-shot wait.
        # Do not bypass healing, selection, motion settlement, facing,
        # independent hover confirmation or the final resample before DOWN.
        urgent = frame.action == 6 and frame.combat and not frame.recovery_ready
        if (not self.nav.observe(frame, now) or settle_only or now < self._next
                or now < self._shot_wait and not urgent):
            return None
        if (not frame.quest or not frame.objective or frame.blocked or frame.casting
                or frame.kind in (Kind.IDLE, Kind.CONFIRM) or complete):
            return None
        if frame.health < 55:
            self._recovering = True
        if frame.health >= 80:
            self._recovering = False
            self._heal_attempts = 0
        # Recovery has a separate budget per low-health episode. A
        # repeated packet, missing response or partial heal cannot spend
        # every combat tick on the same unsuccessful self-cast.
        if frame.recovery_ready and self._heal_attempts < 2 and now-self._last_heal >= 4:
            return Click(9, "use ready self-heal")
        if frame.action == 9:
            return None
        if frame.health < 35 or self._recovering and not frame.combat:
            return None
        if frame.source == Source.INTERACTION:
            if (frame.objective, frame.target) in self._used:
                return None
            if self._covered(frame, now):
                choice = self._around(frame, now, 2.4)
            elif frame.interaction_ready:
                choice = Click(frame.action, "use targeted quest ability" if frame.kind == Kind.USE
                               else "interact with verified target")
            else:
                choice = self.nav.approach(frame, now, stop_at=2.4)
        elif frame.source >= Source.OBJECTIVE:
            choice = self._engage(frame, now)
        elif frame.following:
            self._guide_goal = frame.objective
            choice = self.nav.approach(frame, now, stop_at=4.5)
        elif (frame.kind == Kind.ESCORT and self._guide_goal == frame.objective
              and frame.source != Source.NEARBY):
            # The fallback journal marker can be the destination of the
            # entire escort. Wait for the guide to reappear after a fight
            # rather than abandoning it to run ahead.
            return None
        elif frame.kind == Kind.TOOL:
            if not frame.placement_site:
                return None
            # Placement is an attempt. Marker jitter and group credit
            # cannot authorize spending the tool twice at the same site.
            # Require positive journal progress even if the visible point
            # changes. A new position alone could just be a moving marker.
            if any(goal == frame.objective and (done is None or frame.done is None
                   or frame.done <= done or math.dist(point, frame.destination) <= 3.)
                   for goal, point, done in self._sites):
                return None
            if self._covered(frame, now):
                choice = self._around(frame, now, 2.2)
            else:
                choice = (Click(10, "use verified quest tool at point marker") if frame.placement_ready
                          else self.nav.approach(frame, now, stop_at=2.2))
        elif frame.kind == Kind.TRAVEL:
            choice = self.nav.approach(frame, now, stop_at=1.8)
        elif frame.kind in _FIGHT or frame.interaction_goal:
            choice = self._select(frame, now)
            if not choice and not frame.combat:
                # Stop close to an interaction marker. The client still
                # has to publish progress. No blind world clicks here.
                radius = 2. if frame.interaction_goal else min(8., max(2., frame.radius*.20))
                if frame.source == Source.NEARBY:
                    radius = max(2., frame.reach*.75)
                choice = self.nav.approach(frame, now, stop_at=radius, search_area=True)
        else:
            return None
        return choice if choice and permits(frame, choice) else None
