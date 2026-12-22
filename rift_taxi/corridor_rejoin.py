"""Offline short returns to one measured pre-combat position.

Never search for a new route index. Both the complete direct return and each
requested step require independent support and swept-clearance callbacks.
"""
from __future__ import annotations

from itertools import pairwise
import math

from .contracts import TraceError
from .corridor_follow import Corridor, CorridorFollower, _xyz
from .simulation import _bounded_number
from .steering import _xz_distance


class RejoinPolicy:
    """A displacement of at most three horizontal units, on the original span."""
    def __init__(self, surface_profile, height_at, validate_sweep):
        if not all(callable(f) for f in (surface_profile, height_at, validate_sweep)):
            raise TraceError("missing-rejoin-validators")
        self.profile = surface_profile
        self.height_at = height_at
        self.validate_sweep = validate_sweep

    def ground(self, xyz):
        x, y, z = xyz
        actual = _bounded_number(self.height_at(x, z), "rejoin height", -1e6, 1e6)
        if abs(actual-y) > .10:
            raise TraceError("wrong-rejoin-floor")
        return x, actual, z

    def check(self, path, progress, anchor, xyz):
        if _xz_distance(anchor, xyz) > 3. + 1e-9:
            raise TraceError("rejoin-too-far")
        # A winding route may run behind the destination's infinite plane.
        # Enforce it on the final leg and within knock + arrival range.
        near_stop = (progress >= path.stations[-2] or path.length-progress <= 3.30
                     or min(_xz_distance(p, path.guides[-1]) for p in (anchor, xyz)) <= 3.30)
        if near_stop and path.end_room(xyz) < .01:
            raise TraceError("past-stop-plane")
        return self.ground(xyz)

    def sweep(self, a, b):
        result = self.validate_sweep(a, b)
        if result is not None and result is not True:
            raise TraceError("unsafe-rejoin-sweep")

    def plan(self, path, progress, anchor, xyz):
        """Return a checked, direct corridor back to the recorded XZ only."""
        anchor, xyz = _xyz(anchor), _xyz(xyz)
        progress = _bounded_number(progress, "held station", 0., path.length)
        station, error = path.project(anchor, progress, 0.)
        if error > path.width or abs(path.at(station)[1]-anchor[1]) > .10:
            raise TraceError("invalid-rejoin-anchor")
        guides = [self.check(path, progress, anchor, p) for p in (xyz, anchor)]
        knots = self.profile(guides.copy())
        if type(knots) not in (list, tuple) or not 2 <= len(knots) <= 256:
            raise TraceError("invalid-rejoin-profile")
        leg = Corridor(guides, min(.5, path.width), profile=knots)
        previous = xyz
        for a, b in pairwise(leg.points):
            n = math.ceil(_xz_distance(a.xyz, b.xyz)/.30)
            for k in range(1, n+1):
                p = tuple(l+(h-l)*k/n for l,h in zip(a.xyz, b.xyz))
                self.check(path, progress, anchor, p)
                self.sweep(previous, p)
                previous = p
        return leg

    def follower(self, path, progress, anchor, xyz, identity, *, speed=6., yaw_rate=172., interval=.05):
        leg = self.plan(path, progress, anchor, xyz)
        return _ReturnFollower(leg, identity, speed=speed, yaw_rate=yaw_rate, interval=interval,
                               policy=self, original=path, station=progress, anchor=_xyz(anchor))


class _ReturnFollower(CorridorFollower):
    """Keep the original stop plane in force while returning to the hold."""
    _arrival_radius = .05

    def __init__(self, *args, policy, original, station, anchor, **kwargs):
        super().__init__(*args, **kwargs)
        self.policy, self.original = policy, original
        self.station, self.anchor = station, anchor

    def update(self, xyz, yaw, sample):
        if self._terminal is not None:
            return self._terminal
        intent = super().update(xyz, yaw, sample)
        if intent.state in ("blocked", "stopped"):
            return intent
        try:
            xyz = _xyz(xyz)
            self.policy.check(self.original, self.station, self.anchor, xyz)
            if intent.forward:
                run = self.speed*intent.forward_seconds
                mid = math.radians(yaw + intent.turn_degrees/2)
                x, z = xyz[0]-run*math.sin(mid), xyz[2]+run*math.cos(mid)
                arc, _ = self.path.project((x,xyz[1],z), self.progress, run)
                end = self.policy.check(self.original, self.station, self.anchor,
                                        (x, self.path.at(arc)[1], z))
                self.policy.sweep(xyz, end)
            return intent
        except TraceError as exc:
            return self._end("blocked", str(exc) or "unsafe-rejoin")
