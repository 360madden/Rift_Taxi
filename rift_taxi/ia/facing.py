"""Optional self-only stationary facing for an already admitted IA.

Use Facing.read on a pin-checked, read-only session while no input is
owned. Facing.course is pure and also checks private playback receipts.
The two orientation bases share a component and are a consistency check,
not independent proof of physical body yaw, line of sight or server state.
This module never opens a process, chooses a target or grants input.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass

from ..ability_facing import IA_FACING_BUILD, describe_ability_facing
from ..native_candidate import CandidateReadSource, decode_current_build_candidate
from .link import Frame, Point, fingerprint
from .steering import wrap_angle


@dataclass(frozen=True)
class Facing:
    """Two matrices from one owner-checked sample, host time in seconds."""
    actor: int
    position: Point
    primary: tuple[int, ...]
    secondary: tuple[int, ...]
    started: float
    observed: float

    @classmethod
    def read(cls, source: CandidateReadSource, *, clock=time.monotonic) -> Facing:
        """Use RIFT's uppercase 16-hex unit representation to match the grid."""
        raw = decode_current_build_candidate(source, clock=clock, include_position_basis=True)
        if raw.build_sha256 != IA_FACING_BUILD or not raw.position_basis:
            raise ValueError("unsupported IA facing build")
        return cls(fingerprint(f"u{raw.owner_key:016X}"), raw.xyz_candidate,
                   *raw.position_basis, raw.native_read_started_monotonic_s, raw.observed_monotonic_s)

    def course(self, frame: Frame, build: str, now: float) -> float:
        """Check identity, age and a stationary XYZ match, then convert axes.

        The grid rounds each coordinate to 1/64. One grid step covers
        the maximum combined error of three half steps. Do not match a
        nearby character or extrapolate through a pending translation.
        """
        if (build != IA_FACING_BUILD or type(self.actor) is not int or self.actor != frame.actor
                or not isinstance(self.position, (tuple, list)) or len(self.position) != 3
                or not all(type(n) in (float, int) and math.isfinite(n)
                           for n in (*self.position, self.started, self.observed, now))
                or not 0 <= self.started <= self.observed <= now <= self.started+.050
                or math.dist(self.position, frame.position) > 1/64):
            raise ValueError("stale or mismatched stationary facing")
        angles = [describe_ability_facing(build, matrix)["planarBearingDegreesCandidate"]
                  for matrix in (self.primary, self.secondary)]
        if None in angles or abs(math.remainder(angles[0]-angles[1], 360.)) > .5:
            raise ValueError("inconsistent stationary facing")
        # The client diagnostic measures from +Z toward -X. The local
        # pilot uses +X toward +Z. No camera direction enters either.
        return wrap_angle(math.radians(angles[0])+math.pi/2)
