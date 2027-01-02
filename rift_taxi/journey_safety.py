"""Offline travel decisions from a caller's ordered health observations.

TravelSafety.update consumes one HealthSample per driver step. A hold or stop
requires the driver to relinquish movement immediately. This standard-library
policy has no clock, game, input or combat interface. It cannot verify the
producer's release, freshness or identity claims or detect silence on its own.
The driver must report a missed observation with fresh=False and never reuse
a previous move decision. Other movement and route checks still apply.
"""
from dataclasses import dataclass
import math
from typing import Literal


@dataclass(frozen=True, slots=True)
class HealthSample:
    """One observation on a single monotonic seconds clock.

    Identity binds the same session and actor throughout the journey. Target
    means a hostile target is selected. Attacked includes intervening attacks
    even when healing has hidden the damage. Released confirms all keys up.
    Every flag is explicit so missing evidence cannot default to a safe value.
    """

    tick: float
    identity: str
    current: int
    maximum: int
    combat: bool
    dead: bool
    target: bool
    released: bool
    attacked: bool
    stop: bool
    fresh: bool


def _seconds(value: object) -> bool:
    """Reject booleans, non-finite times and integers outside float range."""
    try:
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


class TravelSafety:
    """Gate one offline journey with a bounded hold and a permanent STOP.

    The caller supplies the expected identity independently of the stream.
    Durations are simulation parameters in seconds. The overall deadline runs
    from first danger, even while later hazards restart the quiet period.
    """

    def __init__(self, identity: str, *, quiet_seconds: float = 2.0,
                 max_wait_seconds: float = 12.0, max_gap_seconds: float = 0.6):
        if type(identity) is not str or not identity or identity.strip() != identity:
            raise ValueError("expected a nonempty journey identity")
        if (not all(_seconds(t) and t > 0 for t in (quiet_seconds, max_wait_seconds, max_gap_seconds))
                or quiet_seconds >= max_wait_seconds):
            raise ValueError("invalid journey safety timing")
        self._identity = identity
        self._quiet = quiet_seconds
        self._wait = max_wait_seconds
        self._gap = max_gap_seconds
        self._maximum: int | None = None
        self._previous: float | None = None
        self._held_since: float | None = None
        self._deadline: float | None = None
        self._hold_peak = 0
        self._sample: HealthSample | None = None
        self._previous_hp = None
        self._rest_only = False
        self._quiet_since: float | None = None
        self._stopped = False
        self.reason = "awaiting-sample"
        self.resumes = 0

    @property
    def hold_deadline(self) -> float | None:
        """Elapsed seconds on the sample clock at which this hold must stop."""
        return self._deadline

    @property
    def rest_only(self):
        return self._rest_only

    def _credit_rest(self, sample, peers):
        """Grant a single post-emergency wait on an observed HP increase."""
        if (type(sample) is not HealthSample or not sample.released or sample.combat
                or sample.target or sample.attacked):
            return False
        guards = (self, *peers)
        for gate in guards:
            if (gate._sample is not sample or gate._stopped or gate._held_since is None
                    or gate._rest_only or gate._previous_hp is None
                    or sample.current <= gate._previous_hp or sample.tick >= gate._deadline):
                return False
        deadline = min(sample.tick+4., min(gate._held_since for gate in guards)+30.)
        if deadline <= self._deadline:
            return False
        for gate in guards:
            gate._deadline = deadline
            gate._rest_only = True
        return True

    def _credit_reduction(self, sample, before, remaining, peers) -> bool:
        """Extend one modeled hold only after a confirmed reduction of 1–2.

        The route supplies every active observer. Validate the full set before
        changing any deadline. A newly arrived group's younger clock can never
        move the absolute ceiling set by the original interruption.
        """
        if (type(sample) is not HealthSample or not sample.combat or not sample.released
                or not sample.target or type(before) is not int or type(remaining) is not int
                or remaining < 0 or not 1 <= before-remaining <= 2):
            return False
        guards = (self, *peers)
        for gate in guards:
            if (gate._sample is not sample or gate._stopped or gate._rest_only or gate._held_since is None
                    or sample.tick >= gate._deadline or sample.current < gate._hold_peak
                    or 2*sample.current <= sample.maximum):
                return False
        deadline = min(sample.tick+5., min(gate._held_since for gate in guards)+30.)
        if deadline <= self._deadline:
            return False
        for gate in guards:
            gate._deadline = deadline
        return True

    def _stop(self, reason: str) -> Literal["stop"]:
        self._stopped = True
        self.reason = reason
        return "stop"

    def update(self, sample: HealthSample) -> Literal["move", "hold", "stop"]:
        """Decide this step only. Faults latch until a separate journey starts."""
        if self._stopped:
            return "stop"
        if type(sample) is not HealthSample:
            return self._stop("invalid-sample")
        if sample.stop is True:
            return self._stop("stop-requested")
        if any(type(flag) is not bool for flag in (sample.stop, sample.fresh, sample.dead,
                sample.combat, sample.target, sample.released, sample.attacked)):
            return self._stop("invalid-sample")
        if type(sample.identity) is not str or sample.identity != self._identity:
            return self._stop("identity-changed")
        now = sample.tick
        if (not sample.fresh or not _seconds(now)
                or self._previous is not None and not self._previous < now <= self._previous + self._gap):
            return self._stop("stale-feed")
        if sample.dead or sample.current == 0:
            return self._stop("dead")
        # A changing denominator could make an injured actor appear healed.
        if (type(sample.current) is not int or type(sample.maximum) is not int
                or not 0 < sample.current <= sample.maximum
                or self._maximum is not None and self._maximum != sample.maximum):
            return self._stop("invalid-health")
        self._maximum = sample.maximum

        # The first hazard can arrive while moving. The very next observation
        # must acknowledge release, even if combat has already ended.
        if (self._previous is None or self._held_since is not None) and not sample.released:
            return self._stop("release-failed")
        self._previous = now
        self._previous_hp = self._sample.current if self._sample else None
        self._sample = sample
        if self._deadline is not None and now >= self._deadline:
            return self._stop("recovery-timeout")
        if self._rest_only and (sample.combat or sample.target or sample.attacked
                                or sample.current < self._previous_hp):
            return self._stop("rest-interrupted")
        if self._held_since is not None:
            self._hold_peak = max(self._hold_peak, sample.current)
        if sample.attacked or sample.combat or sample.target or sample.current < sample.maximum:
            if self._held_since is None:
                self._held_since = now
                self._deadline = now+self._wait
                self._hold_peak = sample.current
            self._quiet_since = None
            self.reason = ("attacked" if sample.attacked else "combat" if sample.combat
                           else "hostile-target" if sample.target else "injured")
            return "hold"
        if self._held_since is not None:
            # Only uninterrupted, full-health, released samples count. Time
            # spent fighting or waiting for the first clean sample earns none.
            if self._quiet_since is None:
                self._quiet_since = now
            if now < self._quiet_since + self._quiet:
                self.reason = "awaiting-quiet"
                return "hold"
            self._held_since = self._quiet_since = self._deadline = None
            self._rest_only = False
            self.resumes += 1
        self.reason = "clear"
        return "move"
