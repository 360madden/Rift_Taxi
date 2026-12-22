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

    def __init__(self):
        self.available = 0.
        self.reset_hold()

    def reset_hold(self):
        self.previous = self.last_drop = self.pending = None
        self.charges = 0

    def observe(self, sample, eligible):
        """Use only frames already admitted by the route and release guards."""
        now, hp, maximum = sample.tick, sample.current, sample.maximum
        if 5*hp <= maximum:
            raise TraceError("danger-health")
        previous, self.previous = self.previous, hp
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

    def __init__(self, *args, prolonged=False, recovery=False, **kwargs):
        if type(prolonged) is not bool:
            raise TraceError("invalid-prolonged-mode")
        if type(recovery) is not bool:
            raise TraceError("invalid-recovery-mode")
        super().__init__(*args, **kwargs)
        self._recovery = _Recovery() if recovery else None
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
        self.recovery_request = None
        self.recovery_confirmed = False
        try:
            result = super().update(xyz, yaw, sample, combat)
        except TraceError as exc:
            return self._end("stopped", str(exc))
        if (result.motion.state not in ("stopped","blocked") and self._waves
                and not sample.combat):
            return self._end("stopped", "unresolved-hostiles")
        if self._recovery and self.guard.hold_deadline is None:
            self._recovery.reset_hold()
        return result

    def _strike(self, sample, combat, planned):
        """Admit at most one cast while feeding every active group each frame."""
        eligible = (not self.was_moving and sample.released and sample.combat
                    and bool(self._waves) and (planned or self.defend))
        request, confirmed = None, False
        if self._recovery:
            request, confirmed = self._recovery.observe(sample, eligible)
        if not eligible:
            return None
        stop = self.points[self.target] if planned else None
        ready = (not self._unconfirmed and combat.ready and combat.in_reach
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
