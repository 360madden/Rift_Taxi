"""Synthetic group fights for saved plan rehearsals only.

This private model has no device interface. Each wave spawns a fixed group
near the encounter origin. Only a confirmed simulated hit removes members.
The ordinary SavedRoute policy and its single-action limit stay independent.
"""
from collections import deque
from dataclasses import dataclass
import math

from .contracts import TraceError
from .corridor_follow import _xyz
from .offline_group import Attacker, GroupFrame, OfflineGroup, _token
from .saved_route import CombatFrame, SavedRoute


@dataclass
class _Wave:
    policy: OfflineGroup
    members: dict
    recovered: bool


@dataclass
class _Finish:
    deadline: float
    roster: frozenset
    loss_limit: int
    regular: bool
    clear: bool = False
    waves: int = 0
    last_arrival: float | None = None
    casts: int = 0


class _Recovery:
    """Offline request budget for one hold. No ability names or bindings."""

    def __init__(self, emergency, repeated):
        self.emergency = emergency
        self.repeated = repeated
        self.available = 0.
        self.reset_hold()

    def reset_hold(self):
        self.previous = self.last_drop = self.pending = None
        self.deadline = None
        self.rest_considered = False
        self.charges = 0
        self.reduced_at = self.finish = None
        self.losses = deque()
        self.peak_loss = 0
        self.regular_intervals = 0

    def observe(self, sample, eligible, survivors):
        """Use only frames already admitted by the route and release guards."""
        now, hp, maximum = sample.tick, sample.current, sample.maximum
        if 5*hp <= maximum:
            raise TraceError("danger-health")
        previous, self.previous = self.previous, hp
        if previous is not None and hp < previous:
            if self.losses:
                gap = now-self.losses[-1][0]
                if abs(gap-.5) < 1e-8:
                    self.regular_intervals += 1
                elif gap < .5 or abs(gap-round(gap*2)/2) > 1e-8:
                    # The loss opening a stand must also respect the known
                    # cadence. Don't erase it before the first projection.
                    if self.repeated and self.deadline is not None and self.regular_intervals >= 3:
                        raise TraceError("last-stand-damage-rate")
                    self.regular_intervals = 0
                # Integer multiples can include suppressed pulses during a
                # shield. They preserve phase but add no timing evidence.
            while self.losses and now >= self.losses[0][0]+.5-1e-9:
                self.losses.popleft()
            self.losses.append((now,previous-hp))
            self.peak_loss = max(self.peak_loss, sum(loss for _,loss in self.losses))
        if self.finish is not None:
            if not survivors and not (sample.combat or sample.attacked or sample.target):
                if not self.finish.clear and now > self.finish.deadline:
                    raise TraceError("last-stand-expired")
                if hp < previous:
                    raise TraceError("last-stand-health")
                self.finish.clear = True
            elif self.finish.clear:
                raise TraceError("last-stand-reengaged")
            return None, False, None
        if self.deadline is not None:
            # Suppression is a scenario input. Never infer it from the
            # request, adjust HP or renew the window for reinforcements.
            if survivors and now >= self.deadline:
                raise TraceError("emergency-expired")
            if (survivors or sample.combat) and hp < previous:
                raise TraceError("emergency-health-loss")
            return None, False, None
        try:
            request, confirmed = self._observe_response(now,hp,maximum,previous,eligible)
            return request, confirmed, None
        except TraceError as exc:
            reason = str(exc)
            if (not self.emergency or not eligible or not sample.target
                    or reason not in ("recovery-unconfirmed","recovery-depleted","recovery-cooldown")):
                raise
            self.pending = None
            self.deadline = now+2.5
            return None, False, dict(time=now,before=hp,maximum=maximum,
                                     reason=reason,deadline=self.deadline)

    def _observe_response(self, now, hp, maximum, previous, eligible):
        if self.pending is not None:
            issued, before = self.pending
            if issued < now <= issued+1. and 10*(hp-before) >= maximum:
                self.pending = self.last_drop = None
                return None, True
            if now >= issued+1.:
                raise TraceError("recovery-unconfirmed")
            return None, False
        if previous is None or hp > previous:
            self.last_drop = None
        elif hp < previous:
            # Two distinct losses within one second distinguish falling HP
            # from a single low observation repeated at the sample cadence.
            prior, self.last_drop = self.last_drop, now
            if eligible and prior is not None and now <= prior+1. and 5*hp <= 3*maximum:
                if self.charges >= 2:
                    raise TraceError("recovery-depleted")
                if now < self.available:
                    raise TraceError("recovery-cooldown")
                self.pending = (now,hp)
                self.available = now+3.
                self.charges += 1
                return dict(time=now,before=hp,maximum=maximum,charge=self.charges), False
        return None, False


class WaveRoute(SavedRoute):
    """Each active roster has its own policy. All share a single cooldown."""

    def __init__(self, *args, prolonged=False, recovery=False, emergency=False,
                 last_stand=False, reinforce=False, repeated=False, **kwargs):
        if type(prolonged) is not bool:
            raise TraceError("invalid-prolonged-mode")
        if type(recovery) is not bool:
            raise TraceError("invalid-recovery-mode")
        if type(emergency) is not bool or emergency and not recovery:
            raise TraceError("emergency-requires-recovery")
        if type(last_stand) is not bool or last_stand and not emergency:
            raise TraceError("last-stand-requires-emergency")
        if type(reinforce) is not bool or reinforce and not last_stand:
            raise TraceError("reinforcement-requires-last-stand")
        if type(repeated) is not bool or repeated and not reinforce:
            raise TraceError("repeated-requires-reinforcement")
        super().__init__(*args, **kwargs)
        self._last_stand = last_stand
        self._reinforce = reinforce
        self._repeated = repeated
        self._inactive_solo = False
        self.reinforcement_admitted = None
        self.reserve_refusal = None
        self.last_stand_request = None
        self._recovery = _Recovery(emergency, repeated) if recovery else None
        self.emergency_request = None
        self.recovery_request = None
        self.recovery_confirmed = False
        self.prolonged = prolonged
        self.extensions = 0
        self._waves = {}
        self._observed = {}
        self._unconfirmed = False
        self._awaiting_clear = False
        self.last_cast = self.hit = None

    @property
    def survivors(self):
        return sum(len(w.members) for w in self._waves.values())

    def live_count(self, tokens):
        """Count survivors of the named encounters, never counting a wave twice."""
        if isinstance(tokens, str):
            tokens = (tokens,)
        names = {_token(token) for token in tokens}
        return sum(len(w.members) for key,w in self._waves.items() if key in names)

    @property
    def emergency_active(self):
        return bool(self._recovery and self._recovery.deadline is not None
                    and self._recovery.finish is None and self._waves and not self.terminal)

    @property
    def last_stand_active(self):
        return bool(self._recovery and self._recovery.finish and
                    not self._recovery.finish.clear and not self.terminal)

    @property
    def rest_only(self):
        return self.guard.rest_only and not self.terminal

    @property
    def members(self):
        return {key: xyz for wave in self._waves.values() for key,xyz in wave.members.items()}

    def _active_guards(self):
        # A settled span's follower is terminal. During a return the original
        # corridor and its short correction may both be consuming the frame.
        follower = self.station_return if self.station is not None else self.follower
        while follower is not None:
            yield follower.safety
            if follower.active is follower:
                break
            follower = follower.active
        for wave in self._waves.values():
            yield wave.policy._guard

    def observe_wave(self, token, xyz, count, recovered):
        """Add one fixed roster. Re-observing a token cannot reset its state."""
        token, xyz = _token(token), _xyz(xyz)
        minimum = 1 if self._repeated else 2
        if (len(token) > 126 or type(count) is not int or not minimum <= count <= 6
                or type(recovered) is not bool):
            raise TraceError("invalid-wave")
        if token in self._observed:
            if self._observed[token] != (count,recovered):
                raise TraceError("contradictory-wave")
            return
        if len(self._waves) >= 128 or self.terminal:
            raise TraceError("wave-unavailable")
        members = {}
        for n in range(count):
            angle = 2*math.pi*n/count
            members[f"{token}-{n}"] = (xyz[0]+.45*math.cos(angle), xyz[1], xyz[2]+.45*math.sin(angle))
        solo = None
        if count == 1:
            if self.last_stand_active:
                solo = next(iter(members))
            else:
                # Keep the unresolved hostile visible. The next observation
                # must stop through the normal health and release guards.
                self._inactive_solo = True
        policy = OfflineGroup(self.identity, token, _late_solo=solo)
        self._observed[token] = (count,recovered)
        self._waves[token] = _Wave(policy, members, recovered)

    def update(self, xyz, yaw, sample, combat=CombatFrame()):
        """Refresh actor position independently of arrivals, including knockbacks."""
        self.actor = xyz
        self.hit = None
        self.emergency_request = None
        self.last_stand_request = None
        self.reinforcement_admitted = None
        self.recovery_request = None
        self.recovery_confirmed = False
        previous_hp = self._recovery.previous if self._recovery else None
        try:
            result = super().update(xyz, yaw, sample, combat)
        except TraceError as exc:
            self.last_stand_request = None
            self.reinforcement_admitted = None
            return self._end("stopped", str(exc))
        if (result.motion.state not in ("stopped","blocked") and self._waves
                and not sample.combat):
            return self._end("stopped", "unresolved-hostiles")
        if self._recovery and self.guard.hold_deadline is None:
            self._recovery.reset_hold()
        elif (self.prolonged and self._recovery and self._recovery.deadline is not None
              and not self._recovery.rest_considered and not self._waves
              and result.motion.state == "holding" and sample.released and not sample.combat
              and not sample.target and not sample.attacked and sample.current > previous_hp):
            self._recovery.rest_considered = True
            self.guard._credit_rest(sample,self._active_guards())
        return result

    def _finish_budget(self, sample, combat, planned, opening):
        """Recheck the remaining casts, residual combat and HP at every tick."""
        policy = self._recovery
        now = sample.tick
        members = self.members
        # Opening withholds the strike. If targets remain, the original
        # progress evidence must still be valid on the next 50 ms frame.
        check_at = now+.05 if opening and members else now
        if (not sample.released or self.was_moving or not sample.combat
                or self._unconfirmed or policy.reduced_at is None
                or check_at > policy.reduced_at+1.+1e-9 or len(members) > 4
                or not (planned or self.defend)):
            raise TraceError("last-stand-no-progress")
        loss = max(policy.peak_loss, (sample.maximum+24)//25)
        if opening:
            # Reserve a fixed window once. Arrivals and further strikes never
            # shift its end, and the overarching hold can still expire first.
            window = 5.5 if self._repeated else 2.5
            policy.finish = _Finish(min(now+window, self.guard.hold_deadline), frozenset(members),
                                    loss, self._repeated and policy.regular_intervals >= 3)
        finish = policy.finish
        if self._repeated and loss > finish.loss_limit:
            raise TraceError("last-stand-damage-rate")
        # A late arrival must be one intact, never-targeted wave. Recheck the
        # entire combined roster before recording the admission. No waiting
        # for a better HP estimate and no new clock, shield or strike slot.
        new = members.keys() - finish.roster
        if new:
            if (not self._reinforce or len(new) > 2 or (len(new) == 1 and not self._repeated)
                    or finish.waves >= (4 if self._repeated else 1)
                    or not self._repeated and len(finish.roster)+len(new) > 4
                    or finish.last_arrival is not None and policy.reduced_at <= finish.last_arrival):
                raise TraceError("last-stand-reinforced")
            token = next((key for key,wave in self._waves.items()
                          if wave.members.keys() == new and wave.policy.strikes == 0), None)
            if token is None or now+.05 > policy.reduced_at+1.+1e-9:
                raise TraceError("last-stand-reinforced")
        if members and (not sample.target or not combat.in_reach):
            raise TraceError("last-stand-target")
        for xyz in members.values():
            if math.dist(self.actor,xyz) > 4.:
                raise TraceError("last-stand-range")
            if planned:
                point = self.points[self.target]
                if math.dist(xyz[::2],point["xyz"][::2]) > point["radius"]:
                    raise TraceError("last-stand-area")
        casts = 0
        for wave in self._waves.values():
            needed = (len(wave.members)+1)//2
            if needed+wave.policy.strikes > 3:
                raise TraceError("last-stand-no-progress")
            casts += needed
        # Different groups cannot share one cast. Keep the normal one-second
        # cooldown and reserve the model's full .8s residual combat interval.
        last = self.last_cast
        if casts:
            last = max(now+(.05 if opening or new else 0.),last+1.) + casts-1
        if (casts > 2 or finish.casts+casts > (5 if self._repeated else 2)
                or now >= finish.deadline or last+.8 > finish.deadline
                or now > last+.8+1e-9):
            raise TraceError("last-stand-expired")
        # Project the worst observed half-second of damage, at least 4%
        # of maximum HP, with one extra pulse and a strict 25% reserve.
        pulses = math.ceil(max(0.,last+.8-now)*2)
        if finish.regular and now-policy.losses[-1][0] < .5:
            # Count future pulses from the last actual loss. Missing recent
            # evidence falls back to the full unphased interval above.
            pulses = max(0,math.floor((last+.8-policy.losses[-1][0])*2+1e-8))
        reserve = sample.current-loss*(1+pulses)
        if 4*reserve <= sample.maximum:
            # Keep the actual failing estimate separate from admissions.
            # A previous successful estimate must not explain this STOP.
            self.reserve_refusal = dict(time=now, current=sample.current, maximum=sample.maximum,
                                        loss=loss, pulses=pulses+1, reserve=reserve,
                                        minimum=sample.maximum//4+1)
            raise TraceError("last-stand-health")
        if new:
            finish.roster = finish.roster.union(new)
            finish.waves += 1
            finish.last_arrival = now
            self.reinforcement_admitted = dict(time=now, encounter=token, count=len(new),
                remaining=len(members), before=sample.current, maximum=sample.maximum,
                deadline=finish.deadline, reserve=reserve)
            if self._repeated:
                self.reinforcement_admitted["ordinal"] = finish.waves
        return reserve

    def _strike(self, sample, combat, planned):
        """Admit at most one cast while feeding every active group each frame."""
        if self._inactive_solo:
            raise TraceError("last-stand-reengaged" if self._recovery.finish else "last-stand-reinforced")
        if self._awaiting_clear and self.last_stand_active and sample.tick > self.last_cast+.8+1e-9:
            # Check the old empty roster before a new arrival can replace
            # its expired residual interval with a future cast projection.
            raise TraceError("last-stand-expired")
        if self._awaiting_clear and not (self._waves or sample.combat or sample.attacked or sample.target):
            if not combat.area_clear:
                raise TraceError("area-unconfirmed")
            self._awaiting_clear = False
        eligible = (not self.was_moving and sample.released and sample.combat
                    and bool(self._waves) and (planned or self.defend))
        stop = self.points[self.target] if planned else None
        if eligible and sample.target and combat.in_reach:
            hostile = combat.hostile_xyz
            if (hostile is None or math.dist(self.actor,hostile) > 4.
                    or planned and math.dist(hostile[::2],stop["xyz"][::2]) > stop["radius"]):
                raise TraceError("last-stand-target" if self.last_stand_active else "invalid-target")
        request, confirmed, emergency = None, False, None
        if self._recovery:
            try:
                request, confirmed, emergency = self._recovery.observe(sample, eligible, bool(self._waves))
            except TraceError as exc:
                if not self._last_stand or str(exc) not in ("emergency-expired","emergency-health-loss"):
                    raise
                reserve = self._finish_budget(sample,combat,planned,True)
                self.last_stand_request = dict(reason=str(exc),time=sample.tick,before=sample.current,
                    maximum=sample.maximum,remaining=self.survivors,deadline=self._recovery.finish.deadline,
                    reserve=reserve)
            else:
                if self.last_stand_active:
                    self._finish_budget(sample,combat,planned,False)
        if not eligible:
            return None
        self._awaiting_clear = False
        ready = (emergency is None and self.last_stand_request is None and self.reinforcement_admitted is None
                 and not self._unconfirmed and combat.ready and combat.in_reach
                 and (self._recovery is None or self._recovery.pending is None)
                 and (self.last_cast is None or sample.tick >= self.last_cast+1.))
        choice = None
        waves = self._waves.items()
        if ready and self._repeated and self.last_stand_active and len(self._waves) > 1:
            # The budget verified the entire roster in range and excluded
            # unconfirmed strikes. Prefer two recipients, then the least
            # engaged group. Equal scores retain observation order.
            waves = sorted(waves, key=lambda item: (-min(2,len(item[1].members)),
                                                    item[1].policy.strikes))
        for token, wave in waves:
            targets = tuple(Attacker(key, pos, math.dist(self.actor,pos) <= 4, True)
                            for key,pos in wave.members.items())
            ordinal = wave.policy.strikes
            frame = GroupFrame(sample.tick, token, targets, ready and choice is None,
                               ordinal if wave.recovered else 0, ordinal)
            selected = wave.policy.update(sample, frame, origin=self.actor,
                                          center=stop["xyz"] if stop else None,
                                          radius=stop["radius"] if stop else None)
            if selected:
                choice = token, wave, selected
        self.recovery_request, self.recovery_confirmed = request, confirmed
        self.emergency_request = emergency
        if choice is None:
            return None
        token, wave, selected = choice
        self.last_cast = sample.tick
        before = self.survivors
        self._unconfirmed = not wave.recovered
        if wave.recovered:
            if self._recovery:
                self._recovery.reduced_at = sample.tick
                if self.last_stand_active:
                    self._recovery.finish.casts += 1
            for key in selected:
                del wave.members[key]
            if not wave.members:
                del self._waves[token]
            self._awaiting_clear = not self._waves
            if self.prolonged and not self.last_stand_active and self.guard._credit_reduction(
                    sample, before, self.survivors, self._active_guards()):
                self.extensions += 1
        self.hit = dict(attackers=before, remaining=self.survivors, waveRemaining=len(wave.members),
                        targets=list(selected), encounter=token)
        return "sweeping-strike"
