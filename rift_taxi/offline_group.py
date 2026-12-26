"""Bounded target selection for a single synthetic group encounter.

Only an explicitly modeled group uses this policy. It emits candidate labels
for the simulator and never sends input or certifies damage. Range, cooldown
and target counts are model assumptions. The route owns the movement hold.
"""
from dataclasses import dataclass
import math

from .contracts import TraceError
from .corridor_follow import _xyz
from .journey_safety import HealthSample, TravelSafety, _seconds
from .simulation import _bounded_number


@dataclass(frozen=True, slots=True)
class Attacker:
    """Verified means this token still identifies a living attacking hostile."""
    token: str
    xyz: tuple
    in_reach: bool
    verified: bool


@dataclass(frozen=True, slots=True)
class GroupFrame:
    """Same-tick survivors plus cumulative strike and key-up acknowledgments."""
    tick: float
    encounter_id: str
    attackers: tuple[Attacker, ...]
    ready: bool
    confirmed: int = 0
    released: int = 0


def _token(value):
    if type(value) is not str or not 1 <= len(value) <= 128 or value.strip() != value:
        raise TraceError("invalid-group-token")
    return value


class OfflineGroup:
    """One group of 2–6 or a single target pinned by a late wave.

    Select up to two different attackers per strike. The offline model
    uses a four-unit XYZ reach and a one-second minimum
    interval. Each repeat also requires a fresh ready transition and both
    later acknowledgments. Stop after three selections or roster exhaustion.
    """

    def __init__(self, identity, encounter_id, *, _late_solo=None):
        self._guard = TravelSafety(identity, max_gap_seconds=.1)
        self._encounter = _token(encounter_id)
        self._fault = self._remaining = self._area = None
        # Only the repeated-wave model supplies a prebound single target.
        # A changed or lost observation must never grant a replacement.
        self._late_solo = _late_solo
        if _late_solo is not None:
            if _token(_late_solo) != self._encounter+"-0":
                raise TraceError("invalid-late-solo")
            self._remaining = {_late_solo}
        self._strikes = self._confirmed = self._released = 0
        self._cooling = False
        self._next = 0.

    @property
    def strikes(self):
        return self._strikes

    def update(self, sample: HealthSample, frame: GroupFrame, *, origin, center=None, radius=None):
        """Call once per released hold frame. Faults permanently close the group."""
        if self._fault:
            raise TraceError(self._fault)
        try:
            if self._guard.update(sample) == "stop":
                raise TraceError(self._guard.reason)
            if (type(frame) is not GroupFrame or not _seconds(frame.tick)
                    or frame.tick != sample.tick or _token(frame.encounter_id) != self._encounter
                    or type(frame.ready) is not bool or type(frame.attackers) is not tuple
                    or len(frame.attackers) > 6):
                raise TraceError("invalid-group-frame")
            for count, prior in ((frame.confirmed, self._confirmed), (frame.released, self._released)):
                if type(count) is not int or not prior <= count <= self._strikes:
                    raise TraceError("invalid-strike-acknowledgment")
            self._confirmed, self._released = frame.confirmed, frame.released
            origin = _xyz(origin)
            if center is not None or radius is not None:
                center = _xyz(center)
                radius = _bounded_number(radius, "fight radius", 1., 50.)
            if self._area is not None and self._area != (center, radius):
                raise TraceError("group-area-changed")
            self._area = (center, radius)
            seen, verified, candidates = set(), set(), []
            for attacker in frame.attackers:
                if (type(attacker) is not Attacker or _token(attacker.token) in seen
                        or type(attacker.in_reach) is not bool or type(attacker.verified) is not bool):
                    raise TraceError("invalid-group-attacker")
                seen.add(attacker.token)
                xyz = _xyz(attacker.xyz)
                if not attacker.verified:
                    continue
                verified.add(attacker.token)
                distance = math.dist(origin, xyz)
                if (attacker.in_reach and distance <= 4.
                        and (center is None or math.dist(xyz[::2], center[::2]) <= radius)):
                    candidates.append((distance, attacker.token))
            if self._late_solo is not None and (len(seen) != 1 or verified != {self._late_solo}):
                raise TraceError("invalid-late-solo")
        except TraceError as exc:
            self._fault = str(exc)
            raise

        if self._remaining is not None:
            # A stale roster, a new arrival or a recycled token cannot grant
            # a second selection. Only continuously observed survivors remain.
            self._remaining.intersection_update(verified)
        elif len(verified) < 2:
            return ()
        if not frame.ready:
            self._cooling = True
            return ()
        if (not sample.released or not sample.target or not (sample.combat or sample.attacked)
                or self._strikes >= 3 or sample.tick < self._next
                or self._strikes and not self._cooling
                or self._confirmed != self._strikes or self._released != self._strikes):
            return ()
        remaining = verified if self._remaining is None else self._remaining
        selected = tuple(token for _, token in sorted(candidates) if token in remaining)[:2]
        if selected:
            self._remaining = remaining.difference(selected)
            self._strikes += 1
            self._cooling = False
            self._next = sample.tick + 1.
        return selected
