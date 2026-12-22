"""Synthetic group fights for saved plan rehearsals only.

This private model has no device interface. Each wave spawns a fixed group
near the encounter origin. Only a confirmed simulated hit removes members.
The ordinary SavedRoute policy and its single-action limit stay independent.
"""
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


class _Recovery:
    """Offline request budget for one hold. No ability names or bindings."""

    def __init__(self, emergency):
        self.emergency = emergency
        self.available = 0.
        self.reset_hold()

    def reset_hold(self):
        self.previous = self.last_drop = self.pending = None
        self.deadline = None
        self.rest_considered = False
        self.charges = 0

    def observe(self, sample, eligible, survivors):
        """Use only frames already admitted by the route and release guards."""
        now, hp, maximum = sample.tick, sample.current, sample.maximum
        if 5*hp <= maximum:
            raise TraceError("danger-health")
        previous, self.previous = self.previous, hp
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

    def __init__(self, *args, prolonged=False, recovery=False, emergency=False, **kwargs):
        if type(prolonged) is not bool:
            raise TraceError("invalid-prolonged-mode")
        if type(recovery) is not bool:
            raise TraceError("invalid-recovery-mode")
        if type(emergency) is not bool or emergency and not recovery:
            raise TraceError("emergency-requires-recovery")
        super().__init__(*args, **kwargs)
        self._recovery = _Recovery(emergency) if recovery else None
        self.emergency_request = None
        self.recovery_request = None
        self.recovery_confirmed = False
        self.prolonged = prolonged
        self.extensions = 0
        self._waves = {}
        self._observed = {}
        self._unconfirmed = False
        self.last_cast = self.hit = None

    @property
    def survivors(self):
        return sum(len(w.members) for w in self._waves.values())

    @property
    def emergency_active(self):
        return bool(self._recovery and self._recovery.deadline is not None
                    and self._waves and not self.terminal)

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
        if (len(token) > 126 or type(count) is not int or not 2 <= count <= 6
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
        self._observed[token] = (count,recovered)
        self._waves[token] = _Wave(OfflineGroup(self.identity, token), members, recovered)

    def update(self, xyz, yaw, sample, combat=CombatFrame()):
        """Refresh actor position independently of arrivals, including knockbacks."""
        self.actor = xyz
        self.hit = None
        self.emergency_request = None
        self.recovery_request = None
        self.recovery_confirmed = False
        previous_hp = self._recovery.previous if self._recovery else None
        try:
            result = super().update(xyz, yaw, sample, combat)
        except TraceError as exc:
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

    def _strike(self, sample, combat, planned):
        """Admit at most one cast while feeding every active group each frame."""
        eligible = (not self.was_moving and sample.released and sample.combat
                    and bool(self._waves) and (planned or self.defend))
        request, confirmed, emergency = None, False, None
        if self._recovery:
            request, confirmed, emergency = self._recovery.observe(sample, eligible, bool(self._waves))
        if not eligible:
            return None
        stop = self.points[self.target] if planned else None
        ready = (emergency is None and not self._unconfirmed and combat.ready and combat.in_reach
                 and (self._recovery is None or self._recovery.pending is None)
                 and (self.last_cast is None or sample.tick >= self.last_cast+1.))
        choice = None
        for token, wave in self._waves.items():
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
            for key in selected:
                del wave.members[key]
            if not wave.members:
                del self._waves[token]
            if self.prolonged and self.guard._credit_reduction(
                    sample, before, self.survivors, self._active_guards()):
                self.extensions += 1
        self.hit = dict(attackers=before, remaining=self.survivors, waveRemaining=len(wave.members),
                        targets=list(selected), encounter=token)
        return "sweeping-strike"
