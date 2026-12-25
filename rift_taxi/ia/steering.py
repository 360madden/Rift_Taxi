"""Geometry for bounded local corrections during one Instant Adventure.

Use observed actor and target positions, never the model's private yaw.
All horizontal distances are in world units and angles in radians from
+X toward +Z. Time is monotonic seconds. No clocks, input or map access.
Navigator checks the trial envelope and feedback before every proposal.
These calculations do not certify a clear path, legal cast or hit.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math

from .link import Frame, Kind, Point, Source


def horizontal(start: Point, end: Point) -> float:
    """Plan distance on the XZ plane. Vertical checks are independent."""
    return math.hypot(end[0]-start[0], end[2]-start[2])


def wrap_angle(delta: float) -> float:
    """Shortest signed angle in radians for either turn convention."""
    return math.atan2(math.sin(delta), math.cos(delta))


def approach_state(frame: Frame) -> tuple:
    """Bind obstruction feedback to one unchanged approach, including readiness."""
    return (frame.quest, frame.objective, frame.kind, frame.done, frame.total, frame.source,
            frame.target, frame.target_health, frame.destination, frame.radius, frame.reach,
            frame.hits, frame.controls, frame.action, frame.range_edge, frame.flags, frame.health >= 55)


def same_range_refusal(first: Frame, current: Frame) -> bool:
    """Allow a short patrol drift during an explicit range correction.

    Compare both with the starting frame and between consecutive running
    ticks. Cap total drift at three units and speed at four units/second
    plus the worst rounding error of two published XYZs. A changed
    recipient, hit, health, readiness or control still ends the hold.
    """
    start, goal = first.destination, current.destination
    if (not first.range_refused or not current.range_refused or not start or not goal
            or first.health != current.health or first.named_hits != current.named_hits
            or approach_state(replace(first, destination=goal)) != approach_state(current)):
        return False
    elapsed = (current.clock-first.clock) % 2**24 / 100.
    return start == goal or (0 < elapsed <= 8. and math.dist(start, goal) <= min(3., 4.*elapsed+.03))


def fixed_approach(frame: Frame) -> bool:
    """Eligible for a short correction only while the point remains unchanged."""
    if frame.flags or frame.health < 55 or not frame.destination:
        return False
    if frame.placement_site:
        return not frame.action
    return bool(frame.bound and frame.target and (frame.target_health or frame.zero_health_interaction)
                and frame.reach and
                ((frame.source == Source.OBJECTIVE and frame.kind in (Kind.KILL, Kind.DEFEND)
                  and frame.action in (0, 1, 2, 3, 4))
                 or (frame.source == Source.INTERACTION and frame.named_interaction
                     and not frame.action)))


def close_attacker(frame: Frame) -> bool:
    """Frame-level prerequisites for a turn while a spell is unavailable.

    A unit almost on top of the player has an unstable bearing. Restrict
    the correction to a nearby live attacker within the actual attack
    envelope. A rounded range-edge reading cannot license a turn.
    """
    goal = frame.destination
    return bool(goal and frame.source == Source.ATTACKER and frame.combat
                and frame.bound and frame.target and frame.target_health
                and not (frame.action or frame.casting or frame.blocked or frame.range_edge)
                and frame.health >= 55 and 1.5 <= horizontal(frame.position, goal) <= 6.
                and math.dist(frame.position, goal) <= frame.reach)


def search_turn(frame: Frame, origin: Point, rate: float) -> str | None:
    """Choose a side after stalling outside a known-height combat area.

    The sign of the horizontal cross product points back toward the
    original approach line. This test alone cannot authorize a waypoint.
    Unknown elevation, a changed or selected target and actual combat
    retain the ordinary short probes. Rate is the measured D response.
    """
    pos, goal = frame.position, frame.destination
    if (frame.source != Source.MARKER or frame.kind not in (Kind.KILL, Kind.DEFEND)
            or not frame.bound or not frame.reach or frame.target or frame.flags or frame.health < 55
            or not goal or not goal[1] or not 0 < frame.radius < horizontal(pos, goal)):
        return None
    toward = ((goal[0]-pos[0])*(origin[2]-pos[2]) - (goal[2]-pos[2])*(origin[0]-pos[0]))
    if not toward:
        return None
    return "A" if toward*rate < 0 else "D"


def high_marker_turn(origin: Point, previous: Point, pos: Point, center: Point,
                     lookahead: float) -> float | None:
    """Consider a level traverse before the direct approach runs out.

    An area marker can be high above locally gentle ground. Leave the
    original height limit intact. Only consider a turn when straight
    travel would consume the remaining margin within one forward lease,
    and the actor is already making progress on a definite side of the
    approach line. Never descend, reverse sides or infer a climbable wall.
    """
    height = center[1]-pos[1]
    gap = horizontal(pos, center)
    if (height <= 4. or not 0. < gap-height/.45 <= lookahead
            or horizontal(previous, center)-gap < .25
            or not 0. <= pos[1]-previous[1] <= .2*horizontal(previous, pos)):
        return None
    axis = math.atan2(center[2]-origin[2], center[0]-origin[0])
    side = (pos[2]-origin[2])*math.cos(axis)-(pos[0]-origin[0])*math.sin(axis)
    if abs(side) <= 1.:
        return None
    bearing = math.atan2(center[2]-pos[2], center[0]-pos[0])
    # A small outward bias leaves room for an imprecise measured turn.
    return bearing+math.copysign(math.pi/2+.15, side)


@dataclass(frozen=True)
class Slide:
    """A single slowed, sideways step in the last free course's basis.

    A collision can remove movement normal to an edge partway through a
    tick. The missing velocity must be nearly perpendicular to the next
    step along that edge. Testing this dot product avoids treating a very
    short quantized loss as an accurate angle. Neither sample describes
    the wall's extent or proves a passable route.
    """
    speed: float  # expected free speed, world units per second
    ratio: float  # measured speed divided by that reference speed
    angle: float  # signed radians from the approach direction

    @classmethod
    def sample(cls, start: Point, end: Point, course: float, speed: float, elapsed: float) -> Slide | None:
        distance = horizontal(start, end)
        if distance < .14 or speed*elapsed <= 0.:
            return None
        angle = wrap_angle(math.atan2(end[2]-start[2], end[0]-start[0])-course)
        ratio = distance/(speed*elapsed)
        # A late contact may only deflect the first step slightly. Still
        # require lateral travel greater than three 1/64-unit grid cells.
        if (.08 <= abs(angle) <= 1.38 and .18 <= ratio <= .95
                and distance*abs(math.sin(angle)) > 3/64):
            return cls(speed, ratio, angle)
        return None

    def confirms(self, first: Slide) -> bool:
        """Require compatible projections in two adjacent publications."""
        # Both samples should carry the same component along the edge
        # as the free approach. Only the second must lie entirely along
        # it. Allow for publication timing, especially the start of W.
        tangent = math.cos(self.angle)
        return (self.angle*first.angle > 0 and .63 <= abs(self.angle) <= 1.36
                and self.ratio <= .82 and abs(self.ratio-tangent) <= .25
                and abs(first.ratio*math.cos(self.angle-first.angle)-tangent) <= .18)


@dataclass(frozen=True)
class Opening:
    """One bearing and length, with extra turning room for long diagonals."""
    angle: float
    length: float
    diagonal: bool = False


def opening(origin: Point, first: Point, pos: Point, goal: Point,
             reach: float, budget: float) -> Opening | None:
    """Compute an aim, never a clearance or permission to fire.

    All arguments come from observed positions and the current ability.
    Near max range two successive straight advances can leave all four
    attempts behind the very same obstruction. After a real approach,
    aim for a tangent to the remaining two-retry travel circle. Use
    only one retry at a time. The next attempt needs a new rejection,
    a measured heading and progress along the chosen side.
    """
    dx, dz = goal[0]-first[0], goal[2]-first[2]
    axis = math.atan2(dz, dx)
    gap = math.hypot(dx, dz)
    cross = ((first[2]-origin[2])*math.cos(axis) - (first[0]-origin[0])*math.sin(axis))
    moved = horizontal(first, pos)
    # If already uphill of both the admission point and the recipient,
    # the intervening ground may block a shot. Preserve direct closing
    # distance for the whole retry, subject to the usual grade checks.
    # Neither a crest nor a wall can be inferred for sure.
    if first[1]-max(origin[1], goal[1]) > .5:
        return None
    if (gap > .8*reach and budget >= 4. and horizontal(origin, first) >= budget
            and gap > 2*budget):
        # Prefer the existing side of the approach. If already far off
        # that line, work toward the inside of the admitted area.
        side = -cross if abs(cross) > reach/2 else cross
        angle = axis + math.copysign(math.acos(2*budget/gap), side)
        if moved > 2.:
            progress = (pos[0]-first[0])*math.cos(angle)+(pos[2]-first[2])*math.sin(angle)
            if progress < .7*moved:
                return None
        # Allow for a new course measurement. A bend that would lead
        # away from the subject cannot continue on that bearing.
        bearing = math.atan2(goal[2]-pos[2], goal[0]-pos[0])
        if abs(wrap_angle(angle-bearing)) >= math.pi/2:
            return None
        return Opening(angle, budget-.35, diagonal=True)

    # Inside normal range a previous transverse move already spent
    # this opportunity. Only change the line once here.
    if math.dist(pos, goal) > .8*reach:
        return None
    lateral = (pos[2]-first[2])*math.cos(axis) - (pos[0]-first[0])*math.sin(axis)
    if abs(lateral) > 2.:
        return None
    bearing = math.atan2(goal[2]-pos[2], goal[0]-pos[0])
    side = -1 if cross < -1. else 1
    remaining = horizontal(pos, goal)
    if (budget >= 4. and gap >= 2.5*budget and remaining >= 1.5*budget
            and horizontal(origin, first) >= budget and abs(cross) <= remaining/2):
        # The target could still be behind cover after a short step.
        # Aim tangent to this single retry's travel circle to maximize
        # the change of angle. Never extend the four-attempt limit.
        return Opening(bearing+side*math.acos(budget/remaining), budget-.35, diagonal=True)
    offset = 60 if moved > 3. else 75
    return Opening(bearing+side*math.radians(offset), min(5., .75*budget))


FLANK_LIMIT = 8.  # measured travel, including escape probes and bends


def slope_deflection(origin: Point, course: float, path: list[Frame], intent: tuple) -> float | None:
    """Detect a sustained lateral bend during a straight, short grade probe.

    The first moving sample can span the input and its release. Require
    two successive, separately published translations before treating a
    sideways chord as contact. The final settling jitter adds no evidence.
    Return a signed travel angle, never a new yaw or a free-speed estimate.
    """
    if len(path) < 3 or any(approach_state(f) != intent for f in path):
        return None
    if any((b.sequence-a.sequence) % 65536 != 1 or not 0 < (b.clock-a.clock) % 2**24 <= 20
           for a, b in zip(path, path[1:])):
        return None
    last = path[-1].position
    if horizontal(origin, last) < 1. or last[1] > origin[1]-.25:
        return None
    angle = wrap_angle(math.atan2(last[2]-origin[2], last[0]-origin[0])-course)
    if not .55 <= abs(angle) <= 1.4:
        return None
    consecutive = 0
    confirmed = False
    previous = origin
    for frame in path:
        pos = frame.position
        dx, dz = pos[0]-previous[0], pos[2]-previous[2]
        previous = pos
        if math.hypot(dx, dz) < .12:
            consecutive = 0
            continue
        bend = wrap_angle(math.atan2(dz, dx)-course)
        if bend*angle <= 0 or abs(bend-angle) > .55:
            return None
        if abs(bend) >= .40 and abs(dz*math.cos(course)-dx*math.sin(course)) >= .16:
            consecutive += 1
            # Inspect the entire settling path. A subsequent reversal
            # vetoes two agreeing samples even if the net chord survives.
            confirmed = confirmed or consecutive >= 2
        else:
            consecutive = 0
    return angle if confirmed else None


@dataclass
class Contact:
    """A short search for lateral clearance after a stall or two rejected casts.

    The initial direction is only a travel observation, never a wall
    normal. After a stall, wait for a translation to choose a flank. Both
    time and measured travel are bounded independently of quest progress.
    """
    origin: Point
    course: float
    limit: float
    expires: float
    point: Point | None = None
    turn: str = "D"
    remaining: float = 0.
    # Only a diagonal spell retry uses a projected travel allowance.
    # Zero means the last retry needs no subsequent course probe.
    probe_reserve: float | None = None
    side: float | None = None
    slid: bool = False
    grade_target: Frame | None = None
    stationary: bool = False  # in-place steering can turn back toward the wall sooner

    def widen(self) -> None:
        """Rotate an obstructed side path farther away without extending it.

        A second contact after a real step can reveal a protruding corner.
        Leave the origin, escape radius, side, time and travel limits fixed.
        A spell retry, slide or unmeasured side never gets this adjustment.
        """
        if not self.stationary or not self.point or not self.side or self.grade_target:
            return
        x, y, z = self.origin
        angle = math.atan2(self.point[2]-z, self.point[0]-x)
        lateral = self.side*wrap_angle(angle-self.course)
        if not 0 < lateral < 5*math.pi/6:
            return
        angle += self.side*math.pi/12
        radius = horizontal(self.origin, self.point)
        self.point = x+radius*math.cos(angle), y, z+radius*math.sin(angle)

    def track_patrol(self, frame: Frame) -> bool:
        """Revalidate a downhill escape point against the same moving NPC.

        A new destination still interrupts a running retry. Between inputs
        the physical edge can remain relevant while the patrol moves along
        the same approach. Require a plausible displacement and direction
        from the original contact. Never move the point or renew the budget.
        """
        prior, goal = self.grade_target, frame.destination
        if (not prior or not prior.destination or not goal or not fixed_approach(frame)
                or frame.health != prior.health
                or approach_state(replace(prior, destination=goal)) != approach_state(frame)):
            return False
        if goal != prior.destination:
            elapsed = (frame.clock-prior.clock) % 2**24 / 100.
            bearing = math.atan2(goal[2]-self.origin[2], goal[0]-self.origin[0])
            if (not 0 < elapsed <= .4 or math.dist(prior.destination, goal) > .12+12*elapsed
                    or abs(wrap_angle(bearing-self.course)) > .45
                    or horizontal(frame.position, goal) < 7.
                    or math.dist(frame.position, goal) > frame.reach+.03):
                return False
        self.grade_target = frame
        return True

    def note_slide(self, pos: Point) -> None:
        """Keep lateral motion above settling jitter on a short failed probe.

        A partial step can still show which way out of a corner is open.
        It cannot establish a heading or clear the consecutive stall count.
        """
        if self.side is not None and self.point is None:
            cross = ((pos[2]-self.origin[2])*math.cos(self.course)
                     - (pos[0]-self.origin[0])*math.sin(self.course))
            self.slid = cross*self.side > .06

    def plan_turn(self, origin: Point, rate: float, *, gap: float = math.inf,
                  previous: Contact | None = None, slope: bool = False) -> None:
        """Use a measured turn response to continue on the current side.

        Aim just behind perpendicular to escape a head-on obstruction.
        The turn consists of at most two independent holds. Keep each
        below the 400 ms stationary limit even at low measured rates.
        """
        cross = ((self.origin[2]-origin[2])*math.cos(self.course)
                 - (self.origin[0]-origin[0])*math.sin(self.course))
        # Prefer the current side on a short approach. When the cross
        # track distance exceeds a round trip to the selected unit,
        # favor a turn back toward the inside of the visited area.
        if abs(cross) > 2*gap:
            cross = -cross
        self.side = math.copysign(1., cross)
        if slope:
            # On uneven ground stay near the last stable sample. A short
            # perpendicular aim avoids retracing the grade. Navigator
            # still requires a new, settled step before allowing a run.
            angle = self.course+self.side*math.pi/2
            x, y, z = self.origin
            self.point = x+4.5*math.cos(angle), y, z+4.5*math.sin(angle)
        elif (previous and previous.side is not None
                and 2. < horizontal(previous.origin, self.origin) < FLANK_LIMIT):
            # Don't zigzag at the next post of the same fence. Only two
            # distinct, mainly lateral contacts suggest an edge to follow.
            self.side = previous.side
            x, y, z = self.origin
            tangent = math.atan2(z-previous.origin[2], x-previous.origin[0])
            if math.sin(tangent-self.course)*self.side > .65:
                # With measured turns we can pivot precisely onto this
                # line. Leave half the radius outward for protrusions.
                # The travel-only probe already adds some clearance.
                angle = tangent+(math.pi/6 if self.stationary else .23)*self.side
                self.point = x+5.7*math.cos(angle), y, z+5.7*math.sin(angle)
        self.turn = "D" if self.side*rate > 0 else "A"
        self.remaining = min(.77, (math.pi/2 if slope else 2.05)/abs(rate))

    def after_turn(self, key: str, duration: float) -> bool:
        """Permit only the second part of a two-part redirect.

        Account for actual held time. The second part is always shorter
        than the first hold limit so an early release cannot cause a
        third part. Every change of intent cancels the entire redirect.
        """
        requested, self.remaining = self.remaining, 0.
        left = requested-duration
        if key != self.turn or requested <= .39 or left <= .045:
            return False
        self.remaining = min(.38, left)
        return True

    def flank(self, pos: Point, course: float | None, travelled: float) -> Point | None:
        """Select a side from actual escape motion, or retire this steering aim.

        Call only with an existing point or a measured post-turn course.
        The first step can be away from the wall as well as along it.
        Once lateral travel is covered, never turn back to touch the point.
        """
        if self.point is None:
            if course is None:
                return None
            lateral = math.sin(course-self.course)
            if abs(lateral) < .35:
                if self.side is None or math.cos(course-self.course) >= 0:
                    return None
                # A straight retreat can open the side we slid toward.
                # If that probe was completely blocked, keep turning
                # past the reversal to try the other side.
                lateral = self.side if self.slid else -self.side
            # Keep a little space behind the impact plane while moving
            # across. Reserve the rest of the eight units for arc error.
            # A precise pivot has no incidental forward probe between
            # corrections. Reserve half the radius for stepping back.
            offset = 120 if self.stationary and self.side else 110
            angle = self.course+math.copysign(math.radians(offset), lateral)
            x, y, z = self.origin
            self.point = x+6.4*math.cos(angle), y, z+6.4*math.sin(angle)
        length = horizontal(self.origin, self.point)
        progress = ((pos[0]-self.origin[0])*(self.point[0]-self.origin[0])
                    + (pos[2]-self.origin[2])*(self.point[2]-self.origin[2]))
        if progress >= length*(length-1.15) or self.limit-travelled < 1.65:
            return None
        # A curved escape can leave the nominal edge outside the rest
        # of the travel allowance. Keep the bearing but bring the aim
        # inside it, reserving space for the last motion sample. Never
        # stretch the path or time limit, or alter a reserved spell retry.
        span, room = horizontal(pos, self.point), self.limit-travelled
        if self.probe_reserve is None and span-1.15 > room:
            scale = (room-.25)/span
            self.point = (pos[0]+scale*(self.point[0]-pos[0]), self.point[1],
                          pos[2]+scale*(self.point[2]-pos[2]))
        return self.point
