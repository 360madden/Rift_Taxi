"""Offline combat returns and obstacle bypasses within a checked route span.

Never change the mandatory stop. Both the complete correction and each
requested step require independent support and swept-clearance callbacks.
"""
from __future__ import annotations

from bisect import bisect_right
from itertools import pairwise
import math

from .contracts import TraceError
from .corridor_follow import Corridor, CorridorFollower, Intent, _xyz, bearing
from .journey_entry import entry_station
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


def _box(points, pad=0.):
    return tuple((min(p[k] for p in points)-pad, max(p[k] for p in points)+pad)
                 for k in (0, 2))


def _overlap(a, b):
    return all(lo <= right and hi >= left for (lo,hi),(left,right) in zip(a,b))


def _bridge_bounds(boxes):
    """Copy the closed XZ bounds so later mutation cannot erase a veto."""
    try:
        for (x0,x1),(z0,z1) in boxes:
            for value in (x0,x1,z0,z1):
                _bounded_number(value, "bridge bound", -1e6, 1e6)
            if x0 > x1 or z0 > z1:
                raise TraceError("reversed bridge bounds")
            yield ((x0,x1), (z0,z1))
    except (TypeError, ValueError) as exc:
        raise TraceError("invalid-bridge-bounds") from exc


def _direction(a,b):
    distance = _xz_distance(a,b)
    if distance < .01:
        raise TraceError("short-bypass-leg")
    return (b[0]-a[0])/distance, (b[2]-a[2])/distance


def _switchbacks(points):
    """Count non-overlapping pairs of turns that reverse travel on separated arms."""
    directions = [_direction(a,b) for a,b in pairwise(points)]
    turns = []
    i = 0
    while i+2 < len(directions):
        (x,z), (u,v), (a,b) = directions[i:i+3]
        first, second = x*v-z*u, u*b-v*a
        if x*a+z*b < -.86 and first*second > .25:
            turns.append(first)
            i += 2
        else:
            i += 1
    if len(turns) == 2 and turns[0]*turns[1] >= 0.:
        return 0
    return len(turns)


def _parallel(points, offset, linked=False):
    """Keep the same side on linked reversals. Round the outside corners."""
    directions = [_direction(a,b) for a,b in pairwise(points)]
    hx,hz = _direction(points[0],points[-1])
    result = []
    tight = False
    for i,p in enumerate(points):
        dx,dz = directions[max(i-1,0)]
        ex,ez = directions[min(i,len(directions)-1)]
        dot = dx*ex+dz*ez
        tight |= dx*hx+dz*hz < .25
        cross = dx*ez-dz*ex
        inside = dot < .15 and cross*offset >= 0.
        # Opposite U turns share a continuous side lane. Its inside
        # intersection must stay within three units of the actual bend.
        if dot < -.95 or inside and (not linked or dot < -.50 or
                                     2*offset**2 > 9*(1.+dot)):
            raise TraceError("unsafe-bypass-turn")
        tight |= inside
        if dot < .15 and not inside:
            tight = True
            angle = math.atan2(cross,dot)
            count = math.ceil(abs(angle)/(math.pi/4))
            first = math.atan2(dx,-dz)
            arc = [first+angle*k/count for k in range(count+1)]
            corner = [(p[0]+offset*math.cos(a), p[2]+offset*math.sin(a)) for a in arc]
        else:
            corner = [(p[0]-(dz+ez)*offset/(1.+dot), p[2]+(dx+ex)*offset/(1.+dot))]
        x,z = corner[0]
        if result and (x-result[-1][0])*dx+(z-result[-1][1])*dz < .30:
            raise TraceError("collapsed-bypass-bend")
        result.extend(corner)
    return result, tight


def _leg_distance(a,b,p):
    dx,dz = b[0]-a[0], b[2]-a[2]
    t = min(1.,max(0.,((p[0]-a[0])*dx+(p[2]-a[2])*dz)/(dx*dx+dz*dz)))
    return math.hypot(p[0]-a[0]-t*dx,p[2]-a[2]-t*dz)


def _separate(points, margin):
    """Reject crossing or touching nonadjacent arms, including their endpoints."""
    def side(a,b,p):
        return (b[0]-a[0])*(p[2]-a[2]) - (b[2]-a[2])*(p[0]-a[0])

    segments = list(pairwise(points))
    for i,(a,b) in enumerate(segments):
        for c,d in segments[i+2:]:
            crossing = side(a,b,c)*side(a,b,d) < 0 and side(c,d,a)*side(c,d,b) < 0
            if crossing or min(_leg_distance(a,b,c), _leg_distance(a,b,d),
                               _leg_distance(c,d,a), _leg_distance(c,d,b)) <= margin:
                raise TraceError("unsafe-switchback-separation")


class _ForwardSpan:
    """Bound each correction to a contiguous sequence of ordinary guides."""
    def __init__(self, path, index, base, advance, anchor, guides, bridges, *,
                 bypass=False, tight=False, offset=0.):
        self.bypass, self.tight = bypass, tight
        self.max_travel = 34. if bypass else 8.
        self.goal, self.advance = base+advance, advance
        self.start, self.end = path.at(base), path.at(self.goal)
        last = bisect_right(path.stations, self.goal)-1
        self.bends = last-index
        self.center = [self.start, *path.guides[index+1:last+1], self.end]
        self.switchbacks = _switchbacks(self.center) if self.bends >= 2 else 0
        if bypass and self.bends == 4 and self.switchbacks == 2 and tight:
            self.max_travel = 60.
        elif self.bends > (3 if bypass else 0):
            raise TraceError("too-many-bypass-bends")
        if tight:
            # The candidate side lane must not reach a different source arm.
            clearance = abs(offset)+.40
            if self.switchbacks == 2:
                clearance *= 2  # Reserve room for both inside lanes.
            _separate(path.guides[index:last+2], max(1.,2*path.width,clearance))
            _separate(guides, .25)
        # Allow .05 observation error within the checked envelope and
        # reserve another .35 for the actor at every point, including turns.
        points = [anchor, *self.center, *guides]
        self.bounds = _box(points, .05)
        clearance = _box(points, .40)
        if any(_overlap(clearance, box) for box in bridges):
            raise TraceError("bridge-near-rejoin")
        for i, segment in enumerate(pairwise(path.guides)):
            if not index <= i <= last and _overlap(clearance, _box(segment)):
                raise TraceError("another-guide-near-rejoin")

    def check(self, xyz):
        # The initial knock still has a three-unit radius. Once advancing,
        # keep the same lateral limit along this selected portion only.
        distance, nearest = min((_leg_distance(a,b,xyz), i)
                                for i,(a,b) in enumerate(pairwise(self.center)))
        dx,dz = _direction(self.center[-2],self.end)
        # A switchback can start beyond the return arm's infinite end plane.
        # This is the temporary join plane. Mandatory stop checks stay in force.
        on_approach = not self.tight or nearest == self.bends
        if (distance > 3.+1e-9 or not _overlap(self.bounds, _box([xyz]))
                or on_approach and (xyz[0]-self.end[0])*dx+(xyz[2]-self.end[2])*dz > 1e-7):
            raise TraceError("outside-forward-rejoin")


class RejoinPolicy:
    """A displacement of at most three horizontal units, on the original span."""
    def __init__(self, surface_profile, height_at, validate_sweep, *, bridge_bounds=()):
        if not all(callable(f) for f in (surface_profile, height_at, validate_sweep)):
            raise TraceError("missing-rejoin-validators")
        self.profile = surface_profile
        self.height_at = height_at
        self.validate_sweep = validate_sweep
        self.bridges = tuple(_bridge_bounds(bridge_bounds))

    def _height(self, x, z):
        return _bounded_number(self.height_at(x, z), "rejoin height", -1e6, 1e6)

    def ground(self, xyz):
        x, y, z = xyz
        actual = self._height(x, z)
        if abs(actual-y) > .10:
            raise TraceError("wrong-rejoin-floor")
        return x, actual, z

    def check(self, path, progress, anchor, xyz, forward=None):
        if forward:
            forward.check(xyz)
        elif _xz_distance(anchor, xyz) > 3. + 1e-9:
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

    def _profile(self, path, guides):
        knots = self.profile(guides.copy())
        if type(knots) not in (list, tuple) or not 2 <= len(knots) <= 256:
            raise TraceError("invalid-rejoin-profile")
        return Corridor(guides, min(.5, path.width), profile=knots)

    def _checked(self, path, progress, anchor, xyz, guides, forward=None):
        limit = forward.max_travel if forward else 5.
        if sum(_xz_distance(a, b) for a,b in pairwise(guides)) > limit:
            raise TraceError("rejoin-path-too-long")
        for p in guides[1:-1]:
            self.check(path, progress, anchor, p, forward)
        leg = self._profile(path, guides)
        previous = xyz
        for a, b in pairwise(leg.points):
            n = math.ceil(_xz_distance(a.xyz, b.xyz)/.30)
            for k in range(1, n+1):
                p = tuple(l+(h-l)*k/n for l,h in zip(a.xyz, b.xyz))
                self.check(path, progress, anchor, p, forward)
                self.sweep(previous, p)
                previous = p
        if len(guides) > 2 or forward:
            # Profile edges and actual pulses can have different endpoints.
            # Check the nominal .30 sweeps too, restarting at every bend.
            previous = xyz
            for start, end in pairwise(leg.stations):
                for i in range(1, math.ceil((end-start)/.30)+1):
                    p = leg.at(min(start+i*.30, end))
                    self.sweep(previous, self.check(path, progress, anchor, p, forward))
                    previous = p
        return leg

    def _forward(self, path, progress, anchor, xyz, base):
        """Try straight corrections before a single bend parallel to the leg."""
        base = _bounded_number(base, "held arc", 0., path.length)
        try:
            measured = entry_station(path, anchor, 0., max_lateral=path.width, max_elevation=.10)
        except TraceError:
            return None
        if abs(measured-base) > .05 or base < progress-.05 or base >= path.length:
            return None
        index = bisect_right(path.stations, base)-1
        limit = min(path.length-1., path.stations[index+1]-.40)
        origin = self.ground(path.at(base))
        start = self.check(path, progress, anchor, xyz)
        self.sweep(xyz, xyz)
        for bend in (False, True):
            for i in range(1, 13):
                advance = i*.5
                if base+advance > limit:
                    break
                try:
                    end = self.ground(path.at(base+advance))
                    dx, dz = (end[k]-origin[k] for k in (0,2))
                    remaining = sum((end[k]-start[k])*d for k,d in ((0,dx),(2,dz))) / advance
                    if remaining < .30:
                        continue  # The knock alone cannot count as progress.
                    guides = [start, end]
                    if bend:
                        x = start[0]+dx*remaining/advance
                        z = start[2]+dz*remaining/advance
                        guides.insert(1, (x, self._height(x,z), z))
                    span = _ForwardSpan(path, index, base, advance, anchor, guides, self.bridges)
                    span.check(start)
                    # Both the original guide and the actual correction require
                    # known support and clearance. Never jump over a closed leg.
                    self._checked(path, progress, anchor, origin, [origin, end], span)
                    return self._checked(path, progress, anchor, xyz, guides, span), span
                except TraceError:
                    continue
        return None

    def _openings(self, path, base, limit, origin, minimum=0., linked=False):
        """Survey the authored chord only. Never authorize travel through a veto."""
        start = origin
        last_block, retry_after, attempts = None, 0., 0
        if limit < 1.5:
            return
        # Split at every crossed guide too. A sweep between two legs
        # would survey a diagonal that the authored path never takes.
        cuts = {i*.30 for i in range(1,math.ceil(limit/.30)) if i*.30 < limit}
        cuts.update(s-base for s in path.stations if 0. < s-base < limit)
        for advance in sorted(cuts | {limit}):
            end = self.ground(path.at(base+advance))
            try:
                self.sweep(start, end)
            except _Obstacle as exc:
                if not str(exc).startswith("mapped obstacle "):
                    raise
                last_block = advance
            if (linked and last_block is not None and advance < minimum
                    and advance-last_block >= 1.20-1e-9):
                return  # Independent barriers need separate measured rejoins.
            # At the search boundary allow two clear full steps, with the
            # entire entrance, side and exit still independently swept.
            needed = .60 if advance >= limit else 1.20
            if (last_block is not None and advance-last_block >= needed-1e-9
                    and advance >= max(minimum, retry_after)):
                yield advance, end
                attempts += 1
                if attempts == 3:
                    return
                retry_after = advance+1.5
            if advance >= limit:
                return
            start = end

    def _bypass(self, path, progress, anchor, xyz, base, *, bends=False, linked=False):
        """Expand only after the shorter straight and ordinary bend searches fail."""
        base = _bounded_number(base, "held arc", 0., path.length)
        measured = entry_station(path, anchor, 0., max_lateral=path.width, max_elevation=.10)
        if abs(measured-base) > .05 or base < progress-.05 or base >= path.length-1.:
            return None
        index = bisect_right(path.stations, base)-1
        boundary = min(index+(4 if bends else 1), len(path.stations)-1)
        limit = min(26., path.length-1.-base, path.stations[boundary]-.40-base)
        minimum = path.stations[index+1]-base+1. if bends else 0.
        if linked:
            if index+5 >= len(path.guides) or _switchbacks(path.guides[index:index+6]) != 2:
                return None
            minimum = path.stations[index+4]-base+1.
            limit = min(48., path.length-1.-base, path.stations[index+5]-.40-base)
        if bends and limit < minimum:
            return None
        origin = self.ground(path.at(base))
        start = self.check(path, progress, anchor, xyz)
        self.sweep(xyz, xyz)
        for advance, end in self._openings(path, base, limit, origin, minimum, linked):
            last = bisect_right(path.stations, base+advance)-1
            if (base+advance-path.stations[last] < .8 or
                    path.stations[last+1]-base-advance < .40):
                continue
            interior = path.guides[index+1:last+1]
            # Recheck the original profile around each corner, never across
            # the chord joining the endpoints of the entire route portion.
            self._profile(path, [origin, *interior, end])
            dx, dz = _direction(origin, end)
            if (end[0]-start[0])*dx+(end[2]-start[2])*dz < .30:
                continue
            for back in (0., .60):
                # A conservative swept box may block a sideways step close
                # to a fence. Turn and walk back on the same guide if clear.
                if back and (base-path.stations[index] < back or _xz_distance(start, origin) > .30):
                    break
                corner = self.ground(path.at(base-back))
                for offset in (1., -1., 1.5, -1.5, 2., -2., 2.5, -2.5, 3., -3.):
                    try:
                        guides = [start, corner] if back else [start]
                        parallel, tight = _parallel([corner, *interior, end], offset, linked)
                        for x,z in parallel:
                            if math.hypot(guides[-1][0]-x, guides[-1][2]-z) >= .01:
                                guides.append((x, self._height(x,z), z))
                        guides.append(end)
                        span = _ForwardSpan(path, index, base, advance, anchor, guides,
                                            self.bridges, bypass=True, tight=tight, offset=offset)
                        span.check(start)
                        return self._checked(path, progress, anchor, xyz, guides, span), span
                    except TraceError:
                        continue
        if not linked and index+2 < len(path.stations):
            return self._bypass(path, progress, anchor, xyz, base, bends=True, linked=bends)
        return None

    def follower(self, path, progress, anchor, xyz, identity, *, speed=6., yaw_rate=172.,
                 interval=.05, forward_from=None, obstacle=None):
        forward = None
        if obstacle is None:
            try:
                leg = self.plan(path, progress, anchor, xyz)
            except _Obstacle as exc:
                # Stations never grant permission to advance along the route.
                if forward_from is None or not str(exc).startswith("mapped obstacle "):
                    raise
                choice = self._forward(path, progress, _xyz(anchor), _xyz(xyz), forward_from)
                if choice is None:
                    try:
                        choice = self._bypass(path, progress, _xyz(anchor), _xyz(xyz), forward_from)
                    except TraceError as refusal:
                        raise exc from refusal
                if choice is None:
                    raise
                leg, forward = choice
        else:
            if not str(obstacle).startswith("mapped obstacle ") or forward_from is None:
                raise TraceError("invalid-obstacle-bypass")
            choice = self._bypass(path, progress, _xyz(anchor), _xyz(xyz), forward_from)
            if choice is None:
                raise TraceError(obstacle)
            leg, forward = choice
        return _ReturnFollower(leg, identity, speed=speed, yaw_rate=yaw_rate, interval=interval,
                               policy=self, original=path, station=progress, anchor=_xyz(anchor),
                               forward=forward)


class _ReturnFollower(CorridorFollower):
    """Keep the original stop plane in force during any correction."""
    _arrival_radius = .05

    def __init__(self, *args, policy, original, station, anchor, forward, **kwargs):
        super().__init__(*args, **kwargs)
        self.policy, self.original = policy, original
        self.station, self.anchor = station, anchor
        self._next = 1
        self._travel = 0.
        self.forward = forward

    @property
    def rejoin_anchor(self):
        return self.path.guides[-1] if self.forward else self.anchor

    @property
    def rejoin_advance(self):
        return self.forward.advance if self.forward else 0.

    @property
    def rejoin_bypass(self):
        return self.forward is not None and self.forward.bypass

    @property
    def rejoin_bends(self):
        return self.forward.bends if self.forward else 0

    @property
    def rejoin_tight(self):
        return self.forward is not None and self.forward.tight

    @property
    def rejoin_switchbacks(self):
        return self.forward.switchbacks if self.forward else 0

    def _steer(self, xyz, yaw, remaining, on_final):
        if len(self.path.guides) == 2 and not self.forward:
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
            self.policy.check(self.original, self.station, self.anchor, xyz, self.forward)
            if self.rejoin_bypass:
                self.policy.sweep(xyz, xyz)
            if self.rejoin_tight:
                a,b = self.path.guides[self._next-1:self._next+1]
                if _leg_distance(a,b,xyz) > .05:
                    raise TraceError("left-switchback-leg")
            if len(self.path.guides) > 2 or self.forward:
                if self.progress > self.path.stations[self._next]+.01:
                    raise TraceError("missed-rejoin-bend")
                if last and xyz != last[1]:
                    self._travel += _xz_distance(last[1], xyz)
                    self.policy.sweep(last[1], xyz)
                limit = self.forward.max_travel if self.forward else 5.
                if self._travel+self.speed*intent.forward_seconds > limit+1e-9:
                    raise TraceError("rejoin-path-too-long")
            if intent.forward:
                run = self.speed*intent.forward_seconds
                mid = math.radians(yaw + intent.turn_degrees/2)
                x, z = xyz[0]-run*math.sin(mid), xyz[2]+run*math.cos(mid)
                arc, _ = self.path.project((x,xyz[1],z), self.progress, run)
                end = self.policy.check(self.original, self.station, self.anchor,
                                        (x, self.path.at(arc)[1], z), self.forward)
                self.policy.sweep(xyz, end)
            if self.forward and intent.state == "arrived":
                self.settled_arc = entry_station(self.original, xyz, yaw,
                                                 max_lateral=.05, max_elevation=.10)
                if abs(self.settled_arc-self.forward.goal) > .05:
                    raise TraceError("wrong-rejoin-station")
            return intent
        except TraceError as exc:
            return self._end("blocked", str(exc) or "unsafe-rejoin")
