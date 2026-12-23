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
from .tree_bypass import TreeSearch


_MAX_SWITCHBACKS = 8
_GUIDE_NOISE = .15
_MIN_ALIGNMENT = math.cos(math.radians(10.))
_CORNER_COS = math.cos(math.radians(20.))


def _linked_limits(turns):
    """Bound both surveyed progress and actual travel per switchback."""
    if turns == 1:
        return 26., 34.
    return (48., 60.) if turns == 2 else (28.*turns, 33.*turns)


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


def _turn_ends(points):
    """Indices of complete convex reversals, alternating left and right.

    A clipped end may turn through three or four authored corners. Require
    material deflection at each, without a hidden inflection or extra loop.
    """
    directions = []
    for a,b in pairwise(points):
        if _xz_distance(a,b) < .01:
            break  # Never extend through a short leg beyond a valid exit.
        directions.append(_direction(a,b))
    angles = [math.atan2(x*v-z*u, x*u+z*v)
              for (x,z),(u,v) in pairwise(directions)]
    exits = []
    start = 0
    while start+2 < len(directions) and len(exits) < _MAX_SWITCHBACKS:
        if start and angles[start]*angles[start-1] >= 0.:
            break
        x,z = directions[start]
        for count in (4,3,2):
            end = start+count
            if end >= len(directions):
                continue
            u,v = directions[end]
            if x*u+z*v >= -.86:
                continue
            bends = angles[start:end]
            if count == 2:
                if math.sin(bends[0])*math.sin(bends[1]) <= .25:
                    continue
            elif (any(a*b <= 0. for a,b in pairwise(bends))
                  or any(not 20. <= abs(math.degrees(a)) <= 100. for a in bends)):
                continue
            exits.append(end)
            start = end
            break
        else:
            break
    return tuple(exits)


def _parallel(points, offset, turns=()):
    """Keep the same side on linked reversals. Round the outside corners."""
    directions = [_direction(a,b) for a,b in pairwise(points)]
    hx,hz = _direction(points[0],points[-1])
    result, exits = [], []
    linked = len(turns) if len(turns) >= 2 else 0
    tight = bool(turns)
    for i,p in enumerate(points):
        dx,dz = directions[max(i-1,0)]
        ex,ez = directions[min(i,len(directions)-1)]
        dot = dx*ex+dz*ez
        tight |= dx*hx+dz*hz < .25
        cross = dx*ez-dz*ex
        inside = dot < .15 and cross*offset >= 0.
        # Opposite U turns share a continuous side lane. Its inside
        # intersection must stay within three units of the actual bend.
        if dot < -.95 or inside and (not linked or (linked < 3 and dot < -.50)
                                     or 2*offset**2 > 9*(1.+dot)):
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
        if linked and i in turns:
            exits.append(len(result)-1)
    return result, tight, exits


def _leg_distance(a,b,p):
    """Horizontal distance to a closed leg, including a single-point clip.

    Adjacent stations can round to the same world XZ at a corner. Keep
    that endpoint in clearance checks without granting a direction or
    changing the authored route, station order or mandatory stops.
    """
    dx,dz = b[0]-a[0], b[2]-a[2]
    square = dx*dx+dz*dz
    if square == 0.:
        return _xz_distance(a,p)
    t = min(1.,max(0.,((p[0]-a[0])*dx+(p[2]-a[2])*dz)/square))
    return math.hypot(p[0]-a[0]-t*dx,p[2]-a[2]-t*dz)


def _near(a,b,c,d,margin):
    """Exact XZ segment separation, including crossings and collinear contact."""
    def side(a,b,p):
        return (b[0]-a[0])*(p[2]-a[2]) - (b[2]-a[2])*(p[0]-a[0])

    if side(a,b,c)*side(a,b,d) < 0 and side(c,d,a)*side(c,d,b) < 0:
        return True
    return min(_leg_distance(a,b,c), _leg_distance(a,b,d),
               _leg_distance(c,d,a), _leg_distance(c,d,b)) <= margin


def _separate(points, margin, *, turns=(), corner_margin=None, originals=()):
    segments = list(pairwise(points))
    for i,(a,b) in enumerate(segments):
        for j in range(i+2,len(segments)):
            c,d = segments[j]
            gap = margin
            # Two consecutive clips on one convex shoulder can share a
            # side lane through <=90 degrees. Across a reversal, between
            # turns or on opposing arms, always reserve both lanes.
            if (j == i+2 and any(lo <= i and j <= hi for lo,hi in pairwise((0,*turns)))
                    and (b[0]-a[0])*(d[0]-c[0])+(b[2]-a[2])*(d[2]-c[2]) >= 0.):
                gap = corner_margin
            if _near(a,b,c,d,gap):
                raise TraceError("unsafe-switchback-separation")
            # Near a limit, test every source segment as well as its chord.
            if (originals and _near(a,b,c,d,gap+2*_GUIDE_NOISE+1e-8)
                    and any(_near(*u,*v,gap) for u in pairwise(originals[i])
                            for v in pairwise(originals[j]))):
                raise TraceError("unsafe-switchback-separation")


def _aligned(points):
    """One chord for the entire run. Every measured leg must follow it."""
    a,b = points[0],points[-1]
    dx,dz = b[0]-a[0], b[2]-a[2]
    length = math.hypot(dx,dz)
    if length < .01:
        return False
    for p,q in pairwise(points):
        along = (q[0]-p[0])*dx+(q[2]-p[2])*dz
        if (along < _MIN_ALIGNMENT*length*_xz_distance(p,q)
                or _leg_distance(a,b,p) > _GUIDE_NOISE+1e-10):
            return False
    return True


def _drawn_arms(points, indices):
    # Find real corners once. Never average points or merge short fits
    # repeatedly, which could erase a long arc or a branch.
    ends = [0]
    for i in range(1,len(indices)-1):
        a,b,c = (points[k] for k in indices[i-1:i+2])
        dot = (b[0]-a[0])*(c[0]-b[0])+(b[2]-a[2])*(c[2]-b[2])
        if dot <= _CORNER_COS*_xz_distance(a,b)*_xz_distance(b,c):
            ends.append(i)
    ends.append(len(indices)-1)
    keep = [0]
    for i,j in pairwise(ends):
        if j > i+1 and not _aligned(points[indices[i]:indices[j]+1]):
            keep.extend(indices[i+1:j])
        keep.append(indices[j])
    return keep


class _Arms:
    """Classify forward XZ runs within this mandatory span.

    Geometry uses the original stations. Profiling, sweep cuts, entry checks
    and progress still use the complete source corridor with every height.
    """
    def __init__(self, path, *, drawn=False):
        points = path.guides
        indices = [0]
        for i in range(1,len(points)-1):
            a,b,c = points[indices[-1]],points[i],points[i+1]
            u,v = b[0]-a[0], b[2]-a[2]
            x,z = c[0]-b[0], c[2]-b[2]
            # Only absorb floating-point interpolation error, never a
            # near-straight authored bend or a reversal on the same line.
            rounding = 4*max(math.ulp(q[k]) for q in (a,b,c) for k in (0,2))
            if u*x+v*z <= 0. or abs(u*z-v*x) > rounding*math.hypot(u+x,v+z):
                indices.append(i)
        indices.append(len(points)-1)
        # Do not allow tiny local residuals to accumulate into a bent arm.
        keep = [0]
        for first,last in pairwise(indices):
            a,b = points[first], points[last]
            rounding = 4*max(math.ulp(q[k]) for q in (a,b) for k in (0,2))
            if any(_leg_distance(a,b,p) > rounding for p in points[first+1:last]):
                keep.extend(range(first+1,last))
            keep.append(last)
        self.originals = ()
        if drawn:
            simplified = _drawn_arms(points, keep)
            if len(simplified) < len(keep):
                keep = simplified
                self.originals = tuple(points[i:j+1] for i,j in pairwise(keep))
        self.guides = tuple(points[i] for i in keep)
        self.stations = tuple(path.stations[i] for i in keep)


class _ForwardSpan:
    """Bound each correction to a contiguous sequence of ordinary guides."""
    def __init__(self, path, arms, index, base, advance, anchor, guides, bridges, *,
                 bypass=False, tight=False, offset=0., turn_exits=()):
        self.bypass, self.tight = bypass, tight
        self.turn_exits = tuple(turn_exits)
        self.max_travel = 34. if bypass else 8.
        self.goal, self.advance = base+advance, advance
        self.start, self.end = path.at(base), path.at(self.goal)
        last = bisect_right(arms.stations, self.goal)-1
        self.bends = last-index
        self.center = [self.start, *arms.guides[index+1:last+1], self.end]
        turns = _turn_ends(self.center) if self.bends >= 2 else ()
        self.switchbacks = len(turns)
        self.actual = ()
        if arms.originals:
            if not tight or not turns or turns[-1] != self.bends:
                raise TraceError("incomplete-drawn-switchback")
            self.actual = (self.start, *(p for s,p in zip(path.stations,path.guides)
                                        if base+1e-9 < s < self.goal-1e-9), self.end)
            # Measured entry and exit can lie inside a noisy arm.
            for i in (0,self.bends):
                lo = base if not i else arms.stations[last]
                hi = arms.stations[index+1] if not i else self.goal
                section = [self.center[i], *(p for s,p in zip(path.stations,path.guides)
                                             if lo+1e-9 < s < hi-1e-9), self.center[i+1]]
                if not _aligned(section):
                    raise TraceError("crooked-switchback-approach")
        if self.bends > (3 if bypass else 0):
            if (not bypass or not tight or not turns or turns[-1] != self.bends
                    or self.switchbacks >= 2 and len(self.turn_exits) != self.switchbacks):
                raise TraceError("too-many-bypass-bends")
            maximum, self.max_travel = _linked_limits(self.switchbacks)
            if advance > maximum:
                raise TraceError("switchback-range")
        if tight:
            # The candidate side lane must not reach a different source arm.
            clearance = abs(offset)+.40
            if self.switchbacks >= 2:
                clearance *= 2  # Reserve room for both inside lanes.
            _separate(arms.guides[index:last+2], max(1.,2*path.width,clearance),
                      turns=turns, corner_margin=max(1.,2*path.width,abs(offset)+.40),
                      originals=arms.originals[index:last+1])
            _separate(guides, .25)
        # Allow .05 observation error within the checked envelope and
        # reserve another .35 for the actor at every point, including turns.
        points = [anchor, *self.center, *guides]
        points.extend(p for s,p in zip(path.stations,path.guides) if base < s < self.goal)
        self.bounds = _box(points, .05)
        clearance = _box(points, .40)
        if any(_overlap(clearance, box) for box in bridges):
            raise TraceError("bridge-near-rejoin")
        for s, segment in zip(path.stations, pairwise(path.guides)):
            if (arms.stations[index] <= s < arms.stations[last+1]
                    or not _overlap(clearance, _box(segment))):
                continue
            # A future arm can lie inside a chain's bounding rectangle
            # yet remain well away from both the original and offset paths.
            if self.switchbacks < 2 or any(
                    _near(a,b,*segment,.40) for line in (self.center,self.actual,guides)
                    for a,b in pairwise(line)):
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
                or self.actual and distance >= 3.-_GUIDE_NOISE and all(
                    _leg_distance(a,b,xyz) > 3.+1e-9 for a,b in pairwise(self.actual))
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

    def _source(self, path, base, advance, origin, end):
        # Check every authored floor, even knots closer to the endpoints
        # than Corridor's minimum guide spacing. Never replace authored Y.
        knots = []
        for s,p in zip(path.stations, path.guides):
            if base < s < base+advance:
                self.ground(p)
                if base+1e-5 < s < base+advance-1e-5:
                    knots.append(p)
        return [origin, *knots, end]

    def _profile(self, path, guides, source=False):
        knots = self.profile(guides.copy())
        length = sum(_xz_distance(a,b) for a,b in pairwise(guides))
        cap = 256*min(5,max(1,math.ceil(length/60.)))
        if source:
            cap += len(guides)-2  # Each original guide consumes a mandatory knot.
        if type(knots) not in (list, tuple) or not 2 <= len(knots) <= cap:
            raise TraceError("invalid-rejoin-profile")
        return Corridor(guides, min(.5, path.width), profile=knots)

    def _checked(self, path, progress, anchor, xyz, guides, forward=None, *, source=False):
        limit = forward.max_travel if forward else 5.
        if sum(_xz_distance(a, b) for a,b in pairwise(guides)) > limit:
            raise TraceError("rejoin-path-too-long")
        for p in guides[1:-1]:
            self.check(path, progress, anchor, p, forward)
        leg = self._profile(path, guides, source=source)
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
        arms = _Arms(path)
        index = bisect_right(arms.stations, base)-1
        limit = min(path.length-1., arms.stations[index+1]-.40)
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
                    span = _ForwardSpan(path, arms, index, base, advance, anchor, guides, self.bridges)
                    span.check(start)
                    # Both the original guide and the actual correction require
                    # known support and clearance. Never jump over a closed leg.
                    original = self._source(path, base, advance, origin, end)
                    self._checked(path, progress, anchor, origin, original, span, source=True)
                    return self._checked(path, progress, anchor, xyz, guides, span), span
                except TraceError:
                    continue
        return None

    def _windows(self, path, arms, base, index):
        """Reach longer arms only through complete alternating turn pairs."""
        tip = path.length-1.-base
        stations = arms.stations
        # Straight, then ordinary connected bends, then complete switchbacks.
        for first,last in ((0,1),(1,4)):
            left = stations[index+first]-base+1. if first else 0.
            right = min(26.,tip,stations[min(index+last,len(stations)-1)]-base-.40)
            if right >= max(left,1.5):
                yield left, right, ()
        exits = _turn_ends(arms.guides[index:index+4*_MAX_SWITCHBACKS+2])
        for turns,bend in enumerate(exits,1):
            if bend <= 3:
                continue  # Already covered by the ordinary window.
            last = index+bend
            left = stations[last]-base+1.
            right = min(_linked_limits(turns)[0],tip,stations[last+1]-base-.40)
            if right >= left:
                yield left, right, exits[:turns]

    def _openings(self, path, base, origin, windows):
        """Survey each centerline sweep once, trying the earliest clear return."""
        start = origin
        last_block = None
        cursor = 0.
        for minimum, limit, turns in windows:
            retry_after, attempts = 0., 0
            # Split at every crossed guide. A chord cutting across a bend
            # cannot establish continuous support along the authored path.
            cuts = {i*.30 for i in range(1,math.ceil(limit/.30)) if cursor < i*.30 < limit}
            cuts.update(s-base for s in path.stations if cursor < s-base < limit)
            for advance in sorted(cuts | {limit}):
                end = self.ground(path.at(base+advance))
                try:
                    self.sweep(start, end)
                except _Obstacle as exc:
                    if not str(exc).startswith("mapped obstacle "):
                        raise
                    last_block = advance
                start = end
                # Two clear steps at an arm boundary, four elsewhere.
                # Each proposed approach and exit still gets a full sweep.
                needed = .60 if advance >= limit else 1.20
                if (last_block is not None and advance-last_block >= needed-1e-9
                        and advance >= max(minimum, retry_after) and attempts < 3):
                    yield advance, end, turns
                    attempts += 1
                    retry_after = advance+1.5
            cursor = limit

    def _bypass(self, path, progress, anchor, xyz, base, *, tree=False):
        """Validate the earliest feasible return on this mandatory span."""
        base = _bounded_number(base, "held arc", 0., path.length)
        measured = entry_station(path, anchor, 0., max_lateral=path.width, max_elevation=.10)
        if abs(measured-base) > .05 or base < progress-.05 or base >= path.length-1.:
            return None
        origin = self.ground(path.at(base))
        start = self.check(path, progress, anchor, xyz)
        self.sweep(xyz, xyz)
        for drawn in (False, True):
            arms = _Arms(path, drawn=drawn)
            if drawn and not arms.originals:
                break
            result = self._along(path, progress, anchor, xyz, base, origin, start, arms)
            if result is not None:
                return result
        # On a hillside every perpendicular step can be steeper than
        # the allowed grade, even though a diagonal clears the trunk.
        # Only try this after an observed tree veto on ordinary travel.
        # A knock, denied support, or settled stop cannot enable it.
        if tree and _xz_distance(anchor,xyz) <= .02 and _xz_distance(start,origin) <= .30:
            return self._around_tree(path, progress, anchor, xyz, base, origin, start)
        return None

    def _around_tree(self, path, progress, anchor, xyz, base, origin, start):
        """Find an angled approach on the same arm with all existing vetoes."""
        arms = _Arms(path)
        index = bisect_right(arms.stations, base)-1
        windows = self._windows(path, arms, base, index)
        search = TreeSearch(self.profile, self._height, self.sweep)
        available = base-arms.stations[index]

        def proposals():
            cleared = []
            for advance, end, linked in self._openings(path, base, origin, windows):
                # Never widen the corridor, switch arms or choose a new exit
                # beyond the ordinary cleared opening and its stop reserve.
                if (linked or advance > 12. or base+advance > arms.stations[index+1]-.40
                        or search.remaining <= 0):
                    break
                original = self._source(path, base, advance, origin, end)
                self._profile(path, original, source=True)
                cleared.append((advance, end))
                yield advance, search.candidates(start, origin, end, advance, available)
            # Preserve all ordinary choices first. Only retry those same
            # exits, using the unused part of the same tree search budget.
            for advance, end in cleared:
                if search.remaining <= 0:
                    break
                yield advance, search.candidates(start, origin, end, advance, available, oblique=True)

            # A blocked .30 sweep can end just beyond the trunk. When no
            # ordinary opening was found on a straight leg, measure the
            # last .60 again from the exact reserve. Keep the full unit
            # before the mandatory stop and check both sweeps both ways.
            goal = path.length-1.
            advance = goal-base
            if cleared or len(path.guides) != 2 or not 1.5 <= advance <= 12.:
                return
            tail = [self.ground(path.at(goal-d)) for d in (.60, .30, 0.)]
            try:
                for a,b in pairwise(tail):
                    self.sweep(a,b)
                    self.sweep(b,a)
            except _Obstacle:
                return
            end = tail[-1]
            self._profile(path, self._source(path, base, advance, origin, end), source=True)
            yield advance, search.candidates(start, origin, end, advance, available,
                                             oblique=True, terminal=True)

        for advance, candidates in proposals():
            for guides in candidates:
                try:
                    _separate(guides, .25)
                    span = _ForwardSpan(path, arms, index, base, advance, anchor, guides,
                                        self.bridges, bypass=True)
                    span.check(start)
                    return self._checked(path, progress, anchor, xyz, guides, span), span
                except TraceError:
                    continue
        return None

    def _along(self, path, progress, anchor, xyz, base, origin, start, arms):
        index = bisect_right(arms.stations, base)-1
        windows = self._windows(path, arms, base, index)
        for advance, end, linked in self._openings(path, base, origin, windows):
            last = bisect_right(arms.stations, base+advance)-1
            if (base+advance-arms.stations[last] < .8 or
                    arms.stations[last+1]-base-advance < .40):
                continue
            interior = arms.guides[index+1:last+1]
            self._profile(path, self._source(path, base, advance, origin, end), source=True)
            dx, dz = _direction(origin, end)
            if (end[0]-start[0])*dx+(end[2]-start[2])*dz < .30:
                continue
            for back in (0., .60):
                # A conservative swept box may block a sideways step close
                # to a fence. Turn and walk back on the same guide if clear.
                if back and (base-arms.stations[index] < back or _xz_distance(start, origin) > .30):
                    break
                corner = self.ground(path.at(base-back))
                for offset in (1., -1., 1.5, -1.5, 2., -2., 2.5, -2.5, 3., -3.):
                    try:
                        guides = [start, corner] if back else [start]
                        parallel, tight, exits = _parallel([corner, *interior, end], offset, linked)
                        turn_exits = []
                        for i,(x,z) in enumerate(parallel):
                            if math.hypot(guides[-1][0]-x, guides[-1][2]-z) >= .01:
                                guides.append((x, self._height(x,z), z))
                            if i in exits:
                                turn_exits.append(len(guides)-1)
                        guides.append(end)
                        span = _ForwardSpan(path, arms, index, base, advance, anchor, guides,
                                            self.bridges, bypass=True, tight=tight, offset=offset,
                                            turn_exits=turn_exits)
                        span.check(start)
                        return self._checked(path, progress, anchor, xyz, guides, span), span
                    except TraceError:
                        continue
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
            choice = self._bypass(path, progress, _xyz(anchor), _xyz(xyz), forward_from,
                                  tree=str(obstacle).startswith("mapped obstacle tree "))
            if choice is None:
                raise TraceError(obstacle)
            leg, forward = choice
        return _ReturnFollower(leg, identity, speed=speed, yaw_rate=yaw_rate, interval=interval,
                               policy=self, original=path, station=progress, anchor=_xyz(anchor),
                               forward=forward)


def _approach_step(remaining, limit, minimum, tolerance=0.):
    """Avoid creating a tiny final correction where two steps will fit.

    Keep the same number of observation intervals and never round up the
    distance or angle. The last two steps share the remaining amount when
    an ordinary full request would leave less than 10 ms for the next one.
    """
    if limit+tolerance < remaining < limit+minimum and remaining >= 2*minimum:
        return remaining/2
    return min(remaining, limit)


class _ReturnFollower(CorridorFollower):
    """Keep the original stop plane in force during any correction."""
    _arrival_radius = .05

    def __init__(self, *args, policy, original, station, anchor, forward, **kwargs):
        super().__init__(*args, **kwargs)
        self.policy, self.original = policy, original
        self.station, self.anchor = station, anchor
        self._next = 1
        self._travel = 0.
        self._parked = None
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

    @property
    def rejoin_turn_exits(self):
        return self.forward.turn_exits if self.forward else ()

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
            size = _approach_step(abs(delta), self.rate*self.dt, self.rate*.010, 1e-6)
            turn = math.copysign(size, delta)
            self.intent = Intent("aligning", "detour-heading", False, turn)
            return self.intent
        room, tolerance = _xz_distance(xyz, goal), .01
        if self._next == len(guides)-1:
            room = min(room, self.path.end_room(xyz)-.02)
            tolerance = self._arrival_radius-.02
        if room <= 0.:
            return self._end("blocked", "no-terminal-room")
        # A step that already lands inside the observed acceptance radius
        # has no remainder to split. Preserve the timing of that arrival.
        step = _approach_step(room, min(self.speed*self.dt, .30), self.speed*.010, tolerance)
        return self._advance(xyz, yaw, step, 0.)

    def update(self, xyz, yaw, sample):
        if self._terminal is not None:
            return self._terminal
        last, previous_intent = self._previous, self.intent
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
            if self.rejoin_switchbacks >= 2 and last:
                # Turns and combat cannot silently accumulate distance.
                if previous_intent.forward:
                    self._parked = None
                    if _xz_distance(last[1], xyz) > self.speed*previous_intent.forward_seconds+.02:
                        raise TraceError("excess-switchback-motion")
                else:
                    self._parked = self._parked or last[1]
                    if _xz_distance(self._parked, xyz) > .02:
                        raise TraceError("uncommanded-switchback-motion")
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
