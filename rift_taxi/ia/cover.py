"""Local firing-position advice for a single, confirmed IA recipient.

SightGuide.check is called while stationary by Pilot before firing.
Search is incremental across confirmed observations. Navigator can only
follow an already prepared suggestion during a held run. Its normal
identity, eligibility, turn, distance, deadline and release rules remain
independent. This module opens no files, calls no game and owns no input.
The scene is partial. A predicted opening never supplies a ready button.
"""
from __future__ import annotations

import heapq
from functools import partial
import math

from .geometry import XZ, interpolate
from .link import Frame, Kind, Point, Source
from .navigation import ApproachStop
from .sight import Scene, View
from .steering import FLANK_LIMIT, fixed_approach, horizontal


_APPROACH = 60.  # maximum measured travel, inclusive of bends
_ARRIVAL = .35  # horizontal radius shared by search and steering
_TURN_OFFSET = .32  # lateral drift checked inside the planned corridor


def _task(f: Frame) -> bool:
    """A selected quest subject or a specific, bound placement site.

    A corpse and a healthless prop need their own positive link evidence.
    Area markers, escort routes and nearby unselected units never qualify.
    """
    return f.placement_site or (f.source == Source.INTERACTION and f.named_interaction
                                and f.bound and f.target and f.destination is not None
                                and f.zero_health_interaction == (f.target_health == 0))


def _reach(f: Frame) -> int:
    return 3 if f.placement_site else f.reach


def prediction(scene: Scene, zone: int, frame: Frame) -> View:
    """Only a confirmed recipient or a bound quest site has a usable line."""
    if not zone or zone != frame.zone:
        return View("unknown", "zone mismatch")
    if _task(frame):
        return scene.predict(frame.position, frame.destination)
    if (not frame.target or not frame.target_health or not frame.destination
            or frame.source not in (Source.OBJECTIVE, Source.ATTACKER, Source.ASSIST)):
        return View("unknown", "no selected enemy")
    # An engaged enemy can leap over a stump and land at the player's
    # feet. Only its observed location supplies the elevated endpoint.
    # A route still requires both actors on matched ground.
    if frame.combat and math.dist(frame.position, frame.destination) <= frame.reach:
        return scene.predict(frame.position, frame.destination, elevated=True)
    return scene.predict(frame.position, frame.destination)


def _key(f: Frame) -> tuple:
    """Patrol coordinates can change. Unit, task and trial identity cannot."""
    return (f.character, f.actor, f.zone, f.epoch, f.quest, f.objective, f.kind, f.done, f.total,
            f.target, f.source, f.reach, f.combat, f.secure, f.destination if _task(f) else None)


def _waiting(f: Frame) -> bool:
    """Only a healthy, confirmed pre-combat objective can move during a wait."""
    # Check the entire prospective leg as soon as it fits, keeping one
    # lateral correction in reserve within the same travel envelope.
    return bool(not f.action and not f.range_refused and (f.source == Source.OBJECTIVE or _task(f))
                and fixed_approach(f)
                and 1.5 <= math.dist(f.position, f.destination) <= _reach(f)+_APPROACH-FLANK_LIMIT)


def _continuous(a: Frame, b: Frame) -> bool:
    """Two unbroken observations of the same idle player and patrol."""
    return bool(_key(a) == _key(b) and a.position == b.position
                and (a.hits, a.named_hits, a.target_health, a.health, a.controls)
                == (b.hits, b.named_hits, b.target_health, b.health, b.controls)
                and (b.sequence-a.sequence) % 65536 == 1
                and 0 < (b.clock-a.clock) % (2**24) <= 20
                and math.dist(a.destination, b.destination) <= 1.)


def _stance(scene: Scene, node: XZ, goal: Point, reach: int) -> bool:
    """Require actual 3D reach and a firing line, including on a slope."""
    floor = scene.floor(node)
    if not floor:
        return False
    p = node[0], sum(floor)*.5, node[1]
    if not .8 < math.dist(p, goal) <= reach-.50:
        return False
    return scene.predict(p, goal).window


def _obstructed(scene: Scene, f: Frame) -> bool:
    """Check the *approach* to reach, separate from the shot at this instant.

    A melee player may see over a fence. Check a swept straight approach
    only to the intended stopping distance, then check the shot from there.
    An in-range ranged player does not need a walkable lane to the enemy.
    """
    start, goal = f.position[::2], f.destination[::2]
    gap = math.dist(start, goal)
    reach = _reach(f)
    if gap <= .8*reach:
        return False
    end = interpolate(start, goal, 1.-.8*reach/gap)
    return not scene.lane(start, end, .45) or not _stance(scene, end, f.destination, reach)


def _turn_lane(lane, start: XZ, end: XZ, radius: float) -> bool:
    """Check the nominal sweep and the ground either side of a planned bend.

    The body sweep already covers nearby objects. Terrain grade, however,
    is directional and sampled only along the chord. A small running turn
    can cross a steep cell that a centerline along a cell edge never sees.
    Probe both edges from the same feet, entirely inside the original
    corridor. Both search and shortcut selection use this test.
    """
    if not lane(start, end, radius):
        return False
    # room() separately checks the actual heading and two braking rays.
    # Leave those body-width sweeps and sub-arrival distances unchanged.
    length = math.dist(start, end)
    if radius <= _TURN_OFFSET or length < _ARRIVAL:
        return True
    dx = (end[1]-start[1])*_TURN_OFFSET/length
    dz = (start[0]-end[0])*_TURN_OFFSET/length
    return all(lane(start, (end[0]+side*dx, end[1]+side*dz), radius-_TURN_OFFSET)
               for side in (-1, 1))


class _Search:
    """Bounded weighted A* toward *any* firing position in range.

    Bias the queue toward the enemy to avoid exploring the entire rear
    half of a range circle. An opening must also pass the swept approach
    test on every edge. No goal snapping, diagonal corner cuts or claim
    of shortest path. The turn controller looks across nodes after search.
    """
    def __init__(self, scene: Scene, start: XZ, width: float, limit: float, lane):
        self.scene, self.start, self.width, self.limit = scene, start, width, limit
        self.lane = lane
        self.queue = [(0., 0., start)]
        self.cost = {start: 0.}
        self.parent = {start: None}
        self.visited = 0

    def advance(self, goal: Point, reach: int) -> list[XZ] | None:
        """Spend a deterministic work slice with no key down. Never block a hold."""
        step = 1.5
        for _ in range(12):
            if not self.queue or self.visited >= 480:
                return []  # exhausted, distinct from another pending slice
            _, cost, point = heapq.heappop(self.queue)
            if cost != self.cost[point]:
                continue
            self.visited += 1
            if point != self.start and _stance(self.scene, point, goal, reach):
                route = []
                while point != self.start:
                    route.append(point)
                    point = self.parent[point]
                return route[::-1]
            x, z = (step*round(v/step) for v in point)
            for u in (x-step, x, x+step):
                for v in (z-step, z, z+step):
                    other = u, v
                    length = math.dist(point, other)
                    distance = cost+length
                    # A grid point already within our arrival radius is
                    # unusable even if reached via a different neighbor.
                    # Otherwise steering consumes the entire new path
                    # without moving and the same search repeats.
                    if (distance > self.limit or distance >= self.cost.get(other, math.inf)
                            or math.dist(self.start, other) < _ARRIVAL):
                        continue
                    if not self.lane(point, other, self.width):
                        continue
                    self.cost[other] = distance
                    self.parent[other] = point
                    gap = math.dist(other, goal[::2])
                    score = distance+1.5*gap+max(0., gap-reach)
                    heapq.heappush(self.queue, (score, distance, other))
        return None


class SightGuide:
    """Veto well-supported occlusion and seek a bounded alternate angle.

    An unavailable map or a mixed ray result cannot establish a block.
    A detached trial must construct its own guide. The only shared
    evidence is immutable geometry, never a prior recipient or bearing.
    """
    def __init__(self, scene: Scene, zone: int):
        self.scene, self.zone = scene, zone
        self.checks = self.blocks = self.plans = self.openings = self.unknown = 0
        self._sample = self._result = None
        self._key = None
        self._reset()

    def summary(self) -> dict:
        """Count decisions, never hits or saved attacks."""
        return dict(checks=self.checks, blockedChecks=self.blocks, plans=self.plans,
                    openings=self.openings, unknown=self.unknown)

    def _drop_path(self):
        self._search = None
        self._task_exit = False
        self._route = []
        self._goal = None
        self._width = .45
        self._lane = self.scene.lane
        self._wait = None

    def _reset(self):
        self._drop_path()
        self._deadline = self._limit = None
        self._opened = False

    def released(self):
        """Only an actual release ends rechecking through aim and hover."""
        self._reset()

    def allowance(self, now: float, travelled: float) -> float:
        """The same per-encounter clock and distance limit apply while running."""
        return max(0., self._limit-travelled) if self._deadline and now < self._deadline else 0.

    @property
    def active(self) -> bool:
        return bool(self._route)

    @property
    def task_exit(self) -> bool:
        """This direct departure requires a measured, clear initial heading."""
        return self._task_exit and self.active

    def bind(self, f: Frame):
        """Drop guidance on any recipient change, unavailable action or hold."""
        key = _key(f)
        if key != self._key:
            self._reset()
            self._key = key
        elif (f.blocked or f.casting or (not f.target_health and not _task(f))
              or not f.destination or f.health < 55
              or (f.action not in (1, 2, 3, 4) and (not _waiting(f) or self._wait is None))):
            # A transient zero button cannot renew the detour allowance.
            self._drop_path()
        if f.action:
            self._wait = None

    def _view(self, f: Frame) -> View:
        # Sharing one calculation within a single confirmed sample avoids
        # doing all five traces again for steering, aim and path admission.
        if f != self._sample:
            self._sample, self._result = f, prediction(self.scene, self.zone, f)
        return self._result

    def check(self, f: Frame, now: float, travelled: float, *, task_exit: bool = False,
              turn_room: bool = False) -> bool:
        """True withholds this shot. Only a prepared route may request motion."""
        waiting = _waiting(f)
        task = _task(f)
        if not waiting and f.action not in (1, 2, 3, 4, 6) and not (
                task and (f.interaction_ready or f.placement_ready)):
            return False
        view = self._view(f)
        self.checks += 1
        self.unknown += view.state == "unknown"
        ordinary = fixed_approach(f) and (task or (f.kind in (Kind.KILL, Kind.DEFEND)
                                                  and f.source == Source.OBJECTIVE))
        # Keep a corridor until we are in usable range. A chest-high
        # opening halfway along the corridor is not yet a firing position.
        seeking = self._deadline is not None
        approach = (waiting and view.state != "unknown"
                    and math.dist(f.position, f.destination) > _reach(f)
                    and (self.active or self._search is not None or _obstructed(self.scene, f)))
        if view.window and not approach:
            if seeking and not self._opened:
                self.openings += 1
                self._opened = True
            # Keep the same deadline through a turn and the second
            # hover sample. A patrolling unit can slip behind the edge
            # again between the first clear proposal and mouse DOWN.
            self._drop_path()
            return False
        if not (view.state == "blocked" or seeking or approach or (ordinary and view.screened)):
            self._drop_path()
            return False
        self._opened = False
        if view.state == "unknown":
            if f.combat:
                # A charge can close the entire span between samples.
                # End this leg. An absent bearing must not end defense
                # or create a new movement allowance.
                self._drop_path()
                return False
            raise ApproachStop("lost terrain during firing position search")
        self.blocks += view.state == "blocked"
        if f.combat and not self.scene.matches(f.destination):
            self._drop_path()
            return True
        if waiting:
            previous, self._wait = self._wait, f
            if not self.active and not self._search and (
                    not previous or not _continuous(previous, f)):
                # Suppress an ordinary straight-line approach while
                # confirming cover. Never manufacture a ready button.
                return True
        # A ready one-shot tool must not be spent through a wall. Its
        # original eligibility rules do not permit a new movement here.
        if f.action in (6, 8, 10) or f.health < 55:
            return True
        defensive = f.combat and f.source in (Source.OBJECTIVE, Source.ATTACKER, Source.ASSIST)
        reach = _reach(f)
        if not (ordinary or defensive) or not reach or horizontal(f.position, f.destination) < .8:
            return True
        if self._deadline is None:
            # Never take a long path to an engaged enemy. Movement here
            # is subject to the normal no-running-in-combat rule too.
            self._deadline = now+(5. if defensive else 24.)
            self._limit = travelled+(4. if defensive else _APPROACH)
        remaining = self.allowance(now, travelled)
        if remaining < .5:
            raise ApproachStop("firing position search budget exhausted")

        pos, goal = f.position[::2], f.destination
        if self.active:
            # A small patrol change does not necessarily invalidate the
            # corridor. Test the actual endpoint against the changed aim.
            if (goal == self._goal or _stance(self.scene, self._route[-1], goal, reach)):
                self._goal = goal
                return True
            self._route = []
        if (not self._search or self._search.start != pos
                or math.dist(goal, self._goal) > (.5 if defensive else 6.)):
            # Allow the actor to depart from near a known edge with the
            # body radius still reserved. Never phase through an overlap.
            support = self.scene.footing(f.position)
            self._lane = partial(self.scene.lane, support=support) if support else self.scene.lane
            self._width = .45 if self._lane(pos, pos, .45) else .25
            if turn_room and ordinary and not (defensive or task) and self._width > _TURN_OFFSET:
                self._lane = partial(_turn_lane, self._lane)
            self._goal = goal
            self.plans += 1
            # At a portal, a high corner behind the player can exclude
            # the entire supporting triangle from general pathfinding.
            # Test only the straight approach to a selected quest unit,
            # after the two idle samples above. Never give the search a
            # reusable exemption for the ramp, a wall or a firing line.
            self._task_exit = False
            if (task_exit and waiting and task and f.source == Source.INTERACTION
                    and view.window and not self._lane(pos, pos, .32)):
                gap = math.dist(pos, goal[::2])
                distance = gap-.8*reach
                if _ARRIVAL <= distance <= remaining:
                    end = interpolate(pos, goal[::2], distance/gap)
                    if (_stance(self.scene, end, goal, reach)
                            and self._exit_lane(f.position, end, .32)):
                        # Ordinary support can cover only part of the
                        # ramp. Never reuse even that part on a new chord.
                        self._lane = self.scene.lane
                        self._task_exit = True
                        self._width = .32
                        self._route = [end]
                        return True
            self._search = _Search(self.scene, pos, self._width, remaining, self._lane)
        path = self._search.advance(goal, reach)
        if path == [] and not defensive:
            if task:
                raise ApproachStop("no reachable interaction point in the local sight model")
            raise ApproachStop("no reachable firing position in the local sight model")
        # A melee attacker can clear the wall on its way to us. Keep
        # the exhausted defensive search until it moves or time runs out.
        if path:
            self._route = path
            self._goal = goal
            self._search = None
        return True

    def _exit_lane(self, feet: Point, end: XZ, radius: float) -> bool:
        """Keep the underfoot test local, including on a longer direct approach.

        The sweep can use only the real player's measured XYZ. On a long
        segment the second sweep overlaps the first at a common, ordinary
        clear point. No projected point may seed a new support check.
        """
        start = feet[::2]
        length = math.dist(start, end)
        if length <= 4.:
            return self.scene.departure_lane(feet, end, radius, trailing=True)
        # Stay strictly below the four-unit cap after world-coordinate rounding.
        joint = interpolate(start, end, 3.99/length)
        return (self.scene.departure_lane(feet, joint, radius, trailing=True)
                and self.scene.lane(joint, end, radius))

    def _clear(self, f: Frame, end: XZ, radius: float) -> bool:
        """Check the current chord again after each turn or change in position."""
        return (self._lane(f.position[::2], end, radius)
                or (self._task_exit and self._exit_lane(f.position, end, radius)))

    def covered(self, f: Frame) -> bool:
        """A fresh opening, changed objective or lost line ends this leg."""
        if not (self.active and _key(f) == self._key and f.destination
                and (f.action in (1, 2, 3, 4) or _waiting(f)) and f.health >= 55
                and self.scene.matches(f.destination)):
            return False
        view = self._view(f)
        return view.state != "unknown" and (
            not view.window or (not f.action and math.dist(f.position, f.destination) > _reach(f)))

    def steer(self, f: Frame, goal: Point, stop_at: float) -> tuple[float, float]:
        """Steer to a visible bend. Zero distance brakes without replanning."""
        if (not self.covered(f) or f.destination != goal
                or math.dist(goal, self._goal) > 2.):
            return 0., 0.
        p = f.position[::2]
        # Once we have reached a bend, it and its predecessors are no
        # longer steering targets. A small stop offset can temporarily
        # hide the next chord. Replan there instead of repeatedly turning
        # around toward a stale fallback and then back toward this bend.
        for i in reversed(range(min(6, len(self._route)))):
            if math.dist(p, self._route[i]) < _ARRIVAL:
                del self._route[:i+1]
                break
        # Look through several grid points using a swept chord. Do not
        # require a full stop at each vertex or shortcut through a wall.
        for i in reversed(range(min(6, len(self._route)))):
            q = self._route[i]
            length = math.dist(p, q)
            if length < _ARRIVAL or not self._clear(f, q, self._width):
                continue
            distance = length+sum(math.dist(a, b) for a, b in zip(self._route[i:], self._route[i+1:]))
            # Keep the preceding bend until we actually pass it. The
            # observed chord after a running turn may cut nearer a wall
            # than the proposal, making the longer shortcut disappear.
            del self._route[:max(0, i-1)]
            return math.atan2(q[1]-p[1], q[0]-p[0]), distance
        self._route = []
        return 0., 0.

    def marker_turn(self, f: Frame, course: float, error: float, angle: float) -> float:
        """Choose one of two short forward arcs on an existing hunt approach.

        Only a known triangle on our current heading and positive room on
        the alternative justify turning. Neither the far marker nor the
        sampled direction is a walkable route or a recipient.
        """
        if (f.zone != self.zone or f.flags or f.action or f.target or f.health < 55
                or f.source != Source.MARKER or f.kind not in (Kind.KILL, Kind.DEFEND)
                or not (f.bound and f.can_target and f.reach and f.destination and f.destination[1])
                or not 0 < f.radius < horizontal(f.position, f.destination)
                or not self.scene.matches(f.position)):
            return 0.
        p = f.position[::2]

        def ahead(bearing):
            return p[0]+3.*math.cos(bearing), p[1]+3.*math.sin(bearing)

        if self.scene.clearance(p, ahead(course), .32) is False:
            toward = math.copysign(angle, error)
            for delta in (toward, -toward):
                # Keep a body radius and a small angular reserve on
                # either side of the measured turn response.
                if all(self.scene.lane(p, ahead(course+delta+r), .32)
                       for r in (0., -.08, .08)):
                    return delta
        return 0.

    def search_room(self, f: Frame, course: float, distance: float) -> bool:
        """Veto restarting a marker approach into the same immediate wall.

        The caller has already established that the actor is inside the
        hunt. A sweep beginning on an overlapping floor cannot identify
        a wall ahead, so leave that case to the measured chord check.
        """
        if f.zone != self.zone or not self.scene.matches(f.position):
            return True
        p = f.position[::2]
        if not self.scene.lane(p, p, .32):
            return True
        end = p[0]+distance*math.cos(course), p[1]+distance*math.sin(course)
        return self.scene.lane(p, end, .32)

    def straight_room(self, f: Frame, previous: Point, speed: float, *,
                      departure: bool = False) -> bool:
        """Check one measured chord ahead for an otherwise unplanned W hold.

        A search marker supplies no NPC or firing position. Its approach
        can still meet an obstacle. This is strictly a braking check on
        existing movement, never authority to start a route or turn.
        """
        if (f.zone != self.zone or f.flags or f.action or f.health < 55
                or not (fixed_approach(f) or f.source in (Source.MARKER, Source.NEARBY))
                or not self.scene.matches(f.position)):
            return True
        p, origin = f.position[::2], previous[::2]
        length = math.dist(p, origin)
        if length < .14:
            return True
        # Cover the same renewal and braking horizon as a planned
        # corridor. Avoid doing a path search while keys are held.
        end = interpolate(p, origin, -.27*speed/length)
        if self.scene.lane(p, end, .32):
            return True
        # A shallow static ramp can appear to intersect the player.
        # Only after a measured downhill chord in a hunt can we recheck
        # from the last feet. Never use this for a new W or a firing line.
        drop = previous[1]-f.position[1]
        return (departure and f.source == Source.MARKER and f.kind in (Kind.KILL, Kind.DEFEND)
                and f.quest != 0 and f.objective != 0 and f.bound and f.can_target and f.reach > 0
                and f.destination is not None and 16 <= f.radius < 255
                and not f.target and 0. < drop <= .70*length
                and self.scene.departure_lane(previous, end, .32))

    def room(self, f: Frame, course: float | None, speed: float) -> bool:
        """Reject a held run near a blind corner. Short controls remain guarded."""
        if course is None or not self.covered(f):
            return False
        p = f.position[::2]
        # One .20 s renewal horizon plus braking margin. Near a bend
        # check the whole actor even if the preferred path buffer is wider.
        horizon = .27*speed
        for angle in (course, course-.12, course+.12):
            q = p[0]+horizon*math.cos(angle), p[1]+horizon*math.sin(angle)
            if not self._clear(f, q, min(self._width, .32)):
                return False
        return True
