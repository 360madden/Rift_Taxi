"""Offline short returns to one measured pre-combat position.

Never search for a new route index. Both the complete return path and each
requested step require independent support and swept-clearance callbacks.
"""
from __future__ import annotations

from itertools import pairwise
import math

from .contracts import TraceError
from .corridor_follow import Corridor, CorridorFollower, Intent, _xyz, bearing
from .simulation import _bounded_number
from .steering import _angle_delta, _xz_distance


class _Obstacle(TraceError):
    """Only a collision veto can start a local detour search."""


def _alternatives(start, end):
    """At most 20 one- or two-bend offsets, all monotone toward the same anchor."""
    dx, dz = end[0]-start[0], end[2]-start[2]
    length = math.hypot(dx, dz)
    for offset in (.45, .75, 1.05, 1.35, 1.65):
        for fractions in ((.5,), (.2, .8)):
            for side in (-offset, offset):
                yield [(start[0]+t*dx-side*dz/length, start[2]+t*dz+side*dx/length)
                       for t in fractions]


class RejoinPolicy:
    """A displacement of at most three horizontal units, on the original span."""
    def __init__(self, surface_profile, height_at, validate_sweep):
        if not all(callable(f) for f in (surface_profile, height_at, validate_sweep)):
            raise TraceError("missing-rejoin-validators")
        self.profile = surface_profile
        self.height_at = height_at
        self.validate_sweep = validate_sweep

    def _height(self, x, z):
        return _bounded_number(self.height_at(x, z), "rejoin height", -1e6, 1e6)

    def ground(self, xyz):
        x, y, z = xyz
        actual = self._height(x, z)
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
        try:
            result = self.validate_sweep(a, b)
        except TraceError as exc:
            if str(exc).startswith("mapped obstacle "):
                raise _Obstacle(str(exc)) from exc
            raise
        if result is False:
            raise _Obstacle("unsafe-rejoin-sweep")
        if result is not None and result is not True:
            raise TraceError("unsafe-rejoin-sweep")

    def preflight(self, path, progress, anchor, xyz):
        """A safe landing allows stationary defense even with a sealed return.

        Only a path obstacle is deferrable. Support, stop plane and displacement
        checks still apply immediately. After quiet, follower() must plan anew.
        """
        try:
            self.plan(path, progress, anchor, xyz)
        except _Obstacle:
            self.sweep(xyz, xyz)

    def plan(self, path, progress, anchor, xyz):
        """Try the direct return first. Never route around unknown support."""
        anchor, xyz = _xyz(anchor), _xyz(xyz)
        progress = _bounded_number(progress, "held station", 0., path.length)
        station, error = path.project(anchor, progress, 0.)
        if error > path.width or abs(path.at(station)[1]-anchor[1]) > .10:
            raise TraceError("invalid-rejoin-anchor")
        start, end = (self.check(path, progress, anchor, p) for p in (xyz, anchor))
        try:
            return self._checked(path, progress, anchor, xyz, [start, end])
        except _Obstacle:
            for bends in _alternatives(start, end):
                try:
                    via = [(x, self._height(x,z), z) for x,z in bends]
                    return self._checked(path, progress, anchor, xyz, [start, *via, end])
                except TraceError:
                    continue
            raise  # Keep the original collision, including its source name.

    def _checked(self, path, progress, anchor, xyz, guides):
        if sum(_xz_distance(a, b) for a,b in pairwise(guides)) > 5.:
            raise TraceError("rejoin-path-too-long")
        for p in guides[1:-1]:
            self.check(path, progress, anchor, p)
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
        if len(guides) > 2:
            # Profile edges and actual pulses can have different endpoints.
            # Check the nominal .30 sweeps too, restarting at every bend.
            previous = xyz
            for start, end in pairwise(leg.stations):
                for i in range(1, math.ceil((end-start)/.30)+1):
                    p = leg.at(min(start+i*.30, end))
                    self.sweep(previous, self.check(path, progress, anchor, p))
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
        self._next = 1
        self._travel = 0.

    def _steer(self, xyz, yaw, remaining, on_final):
        if len(self.path.guides) == 2:
            return super()._steer(xyz, yaw, remaining, on_final)
        # A normal lookahead can cut straight through the avoided object.
        # Reach each bend from observations, then align before moving again.
        guides = self.path.guides
        if self._next < len(guides)-1 and _xz_distance(xyz, guides[self._next]) <= .01:
            self._next += 1
        goal = guides[self._next]
        delta = _angle_delta(bearing(xyz, goal), yaw)
        if abs(delta) > 1e-6:
            turn = min(self.rate*self.dt, max(-self.rate*self.dt, delta))
            self.intent = Intent("aligning", "detour-heading", False, turn)
            return self.intent
        step = min(self.speed*self.dt, .30, _xz_distance(xyz, goal))
        if self._next == len(guides)-1:
            step = min(step, self.path.end_room(xyz)-.02)
        if step <= 0.:
            return self._end("blocked", "no-terminal-room")
        return self._advance(xyz, yaw, step, 0.)

    def update(self, xyz, yaw, sample):
        if self._terminal is not None:
            return self._terminal
        last = self._previous
        intent = super().update(xyz, yaw, sample)
        if intent.state in ("blocked", "stopped"):
            return intent
        try:
            xyz = _xyz(xyz)
            self.policy.check(self.original, self.station, self.anchor, xyz)
            if len(self.path.guides) > 2:
                if self.progress > self.path.stations[self._next]+.01:
                    raise TraceError("missed-rejoin-bend")
                if last and xyz != last[1]:
                    self._travel += _xz_distance(last[1], xyz)
                    self.policy.sweep(last[1], xyz)
                if self._travel+self.speed*intent.forward_seconds > 5.+1e-9:
                    raise TraceError("rejoin-path-too-long")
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
