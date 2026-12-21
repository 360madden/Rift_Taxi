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
        self._quiet_since: float | None = None
        self._stopped = False
        self.reason = "awaiting-sample"
        self.resumes = 0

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
        if self._held_since is not None and now >= self._held_since + self._wait:
            return self._stop("recovery-timeout")
        if sample.attacked or sample.combat or sample.target or sample.current < sample.maximum:
            if self._held_since is None:
                self._held_since = now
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
            self._held_since = self._quiet_since = None
            self.resumes += 1
        self.reason = "clear"
        return "move"
