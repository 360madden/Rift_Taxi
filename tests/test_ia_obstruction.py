"""Default IA navigator on flat, blocking surfaces with no map or yaw feed.

Run python -B -m unittest discover -s tests -p test_ia_obstruction.py.
The world owns collision. Driver sees only a targeted hostile's fixed point
and the sampled actor position. The mock never grants hits or quest credit.
"""
from dataclasses import replace
import math
import unittest

from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Frame, Kind, Source
from rift_taxi.ia.motion_lab import MotionLab
from rift_taxi.ia.navigation import Move, Navigator
from rift_taxi.ia.policy import Click, Pilot
from rift_taxi.ia.steering import Contact, opening
from scripts.ia_field.encounter import Encounter
from scripts.ia_field.geometry import Field
from test_ia_field import floor, wall
from test_ia_link import example


def selected(**kwargs):
    present = replace(Frame.decode(example()), kind=Kind.KILL, source=Source.OBJECTIVE,
                      position=(0., 8., 0.), destination=(22., 8., 0.), flags=0,
                      target=401, target_health=100, health=100, done=0, total=2,
                      action=0, hover=0, reach=4)
    return replace(present, **kwargs)


class Blocked(Encounter):
    def _render(self, tick):
        pos = tuple(round(v*64)/64 for v in self.coordinates())
        self.frame = selected(position=pos, sequence=tick, clock=11*tick)


class Outpost(Blocked):
    """Independent directional and cover checks. Nothing grants fake hits.

    With a selected ranged opponent and no map, the simulated server
    ignores blocked shots. End at the first attempt both within a
    120-degree forward cone and clear of cover. Only the test reads yaw.
    """

    def __init__(self, field, rate, heading, speed, *, target_x=50., reach=32):
        # Set these before the first observation during construction.
        self.goal, self.reach = (target_x, 8., 0.), reach
        self.aim, self.attempts, self.opened = 0, [], False
        super().__init__(field, None, (0., 0.), heading=heading, speed=speed, rate=rate, seconds=40)

    def position(self, x, y):
        self.pointer = x, y
        self.aim = next(i for i in range(1, 11) if self.layout.control(i) == (x, y))
        return True

    def _render(self, tick):
        if self.opened:
            raise Stop("open shot")
        super()._render(tick)
        ready = math.dist(self.frame.position, self.goal) <= self.reach
        self.frame = replace(self.frame, destination=self.goal, reach=self.reach,
                             hover=self.aim, action=int(ready))

    def send(self, key, down):
        # The in-memory plant owns the mock inputs, with no Lua client.
        ok = MotionLab.send(self, key, down)
        if key == "MOUSE_LEFT" and not down:
            if not self.aim == self.frame.action == 1:
                raise AssertionError("unconfirmed modeled cast")
            gap = math.atan2(-self.z, self.goal[0]-self.x)-self.heading
            self.attempts.append(self.distance)
            self.opened = math.cos(gap) >= .5 and not self.field.sight(
                (self.x, self.z), (self.goal[0], self.goal[2]))
        return ok


class FeedbackTests(unittest.TestCase):
    def test_recent_aligned_impacts_continue_along_the_same_edge(self):
        for rate in (math.pi, -2.4):
            for side in (1., -1.):
                nav = Navigator()
                nav.observe(selected(), 0.)
                nav._measured, nav._rate = True, rate
                first = selected(position=(9., 8., side))
                nav._note_contact(first, 1., stalled_run=True)
                prior = nav._contact
                nav._contact = None  # left the first detour
                nav.travelled = 6.
                second = selected(position=(9., 8., 5.*side))
                nav._note_contact(second, 6., stalled_run=True)
                self.assertEqual(prior.turn, nav._contact.turn)
                x, y, z = nav._contact.point
                self.assertLess(x, 9.)
                self.assertGreater(side*z, 9.)
                self.assertLess(math.dist(second.position, (x, y, z)), 6.)

    def test_edge_cannot_be_inherited_from_distant_old_or_other_contacts(self):
        for delay, path, dz, changed in ((8., 6., 4., False), (4., 14., 4., False),
                                         (4., 6., 1., False), (4., 9., 8., False),
                                         (4., 6., 4., True)):
            nav = Navigator()
            nav.observe(selected(), 0.)
            nav._measured = True
            first = selected(position=(9., 8., 1.))
            nav._note_contact(first, 1., stalled_run=True)
            nav._contact = None
            nav.travelled = path
            if changed:
                nav.observe(replace(first, target=999), 2.)
                nav.observe(first, 3.)  # switching back must not revive it
            second = selected(position=(9., 8., 1.+dz))
            nav._note_contact(second, 1.+delay, stalled_run=True)
            self.assertIsNone(nav._contact.point)

    def test_backing_off_the_wall_continues_the_measured_turn(self):
        for rate in (math.pi, -2.4):
            for side in (-1., 1.):
                contact = Contact((0., 8., 2.*side), 0., 8., 10.)
                contact.plan_turn((0., 8., 0.), rate)
                pos = (-.8, 8., 2.*side)
                self.assertIsNone(contact.flank(pos, .1, .8))
                self.assertLess(contact.flank(pos, math.pi, .8)[2]*side, 0.)
                self.assertIsNone(contact.flank(pos, math.pi, 7.))
        unknown = Contact((0., 8., 0.), 0., 8., 10.)
        self.assertIsNone(unknown.flank((-.8, 8., 0.), math.pi, .8))

    def test_stall_on_a_grade_takes_a_short_cross_slope_probe_after_calibration(self):
        # A moderate slope ends the long run. On a subsequent stall,
        # short opposite turns can both point into the same incline.
        # Steer across the approach, with no long hold until level again.
        for rate in (math.pi, -2.4):
            for measured in (True, False):
                nav = Navigator()
                f = selected()
                nav.observe(f, 0.)
                nav._rate, nav._measured = rate, measured
                nav.sent(f, Move("W", .14, "approach"), .14, .14)
                f = replace(f, position=(.9, 7.5, 0.))
                nav.observe(f, .21)
                self.assertTrue(nav.observe(f, .33))
                move = nav.approach(f, .33, stop_at=3.)
                self.assertEqual(move.key, "W")
                self.assertIsNone(nav.begin_run(f, move, .33))
                nav.sent(f, move, .47, move.seconds)
                nav.observe(f, .54)
                self.assertTrue(nav.observe(f, .65))
                redirect = nav.approach(f, .65, stop_at=3.)
                if not measured:
                    self.assertIsNone(nav._contact)
                    continue
                self.assertEqual(redirect.key, "D" if rate>0 else "A")
                self.assertAlmostEqual(nav._contact.point[0], f.position[0])
                self.assertAlmostEqual(nav._contact.point[2], 4.5)
                self.assertLessEqual(nav._contact.expires, .65+8.)
                self.assertLessEqual(nav._contact.limit, nav.travelled+8.)
                self.assertEqual(nav.recoveries, 1)
                nav.observe(replace(f, target=402), .75)
                self.assertIsNone(nav._contact)

    def test_distinguish_a_small_slide_into_a_gap_from_frozen_or_opposite_motion(self):
        for rate in (math.pi, -2.4):
            for side in (-1., 1.):
                for slide in (.11, .03, 0., -.11):
                    nav = Navigator()
                    nav.observe(selected(), 0.)
                    nav._measured, nav._rate = True, rate
                    nav._note_contact(selected(position=(8., 8., side)), 1., stalled_run=True)
                    nav._stalled = 1
                    nav._note_contact(selected(position=(8., 8., side*(1.+slide))),
                                      2., stalled_run=False)
                    point = nav._contact.flank((7., 8., side), math.pi, 1.2)
                    self.assertEqual((point[2]-side)*side > 0., slide > .06)

    def test_redirect_uses_actual_time_and_never_a_third_part(self):
        # The second release can happen much earlier than intended.
        # Leftover duration is not authorization for a third input.
        for rate in (-2.4, math.pi):
            contact = Contact((0., 8., 1.), 0., 8., 12.)
            contact.plan_turn((0., 8., 0.), rate)
            self.assertEqual(contact.turn, "D" if rate > 0 else "A")
            initial = contact.remaining
            self.assertTrue(contact.after_turn(contact.turn, .395))
            self.assertAlmostEqual(contact.remaining, initial-.395)
            self.assertFalse(contact.after_turn(contact.turn, .04))
            self.assertEqual(contact.remaining, 0.)
            contact.plan_turn((0., 8., 0.), rate)
            other = "A" if rate > 0 else "D"
            self.assertFalse(contact.after_turn(other, .39))
            self.assertEqual(contact.remaining, 0.)

    def test_turn_back_inside_after_large_cross_track_displacement(self):
        # Two stalls with identical bearings can occur early and late
        # in a long multi-objective route. Keep the initial side nearby.
        # Far off the line through admission, favor coming back inside.
        for rate in (-2.4, math.pi):
            for sign in (-1., 1.):
                near = Contact((10., 8., 4.*sign), 0., 8., 12.)
                marker = Contact((10., 8., 40.*sign), 0., 8., 12.)
                far = Contact((10., 8., 40.*sign), 0., 8., 12.)
                marker.plan_turn((0., 8., 0.), rate)
                for c in (near, far):
                    c.plan_turn((0., 8., 0.), rate, gap=12.)
                self.assertEqual(near.turn, "D" if rate*sign > 0 else "A")
                self.assertEqual(near.turn, marker.turn)
                self.assertNotEqual(near.turn, far.turn)
                self.assertEqual(near.remaining, far.remaining)

    def test_bent_lateral_walk_keeps_the_original_travel_ceiling(self):
        # Motion after an escape turn can leave the old point outside
        # the rest of the eight-unit arc. Never extend the deadline or
        # the allowance to force a return to that point.
        contact = Contact((0., 8., 0.), 0., 8., 12., (0., 8., 6.))
        pos = (-2., 8., 1.)
        point = contact.flank(pos, math.pi/2, 4.8)
        self.assertLess(math.dist(pos, point), 3.2)
        self.assertGreater(point[2], pos[2])
        self.assertEqual((contact.limit, contact.expires), (8., 12.))
        self.assertIsNone(contact.flank(point, math.pi/2, 7.8))

    def test_only_an_observed_approach_can_begin_a_long_diagonal(self):
        # The same target at the same range can need a different
        # recovery depending on previous motion and elevation.
        origin, first, goal = (0., 8., 0.), (15., 8., 0.), (45., 8., 0.)
        current = opening(origin, first, first, goal, 32., 8.)
        self.assertTrue(current.diagonal)
        self.assertLess(current.length, 8.)
        self.assertIsNone(opening(first, first, first, goal, 32., 8.))
        self.assertIsNone(opening(origin, (15., 9., 0.), first, goal, 32., 8.))
        self.assertIsNone(opening(origin, first, (15., 8., -5.), goal, 32., 8.))
        close = opening(origin, first, first, (32., 8., 0.), 32., 8.)
        self.assertFalse(close.diagonal)
        self.assertLessEqual(close.length, 5.)

    def test_medium_range_cover_uses_the_available_angle_after_an_approach(self):
        # When a shot still has room to spare, a short sidestep followed
        # by a straight run can intersect the same piece of cover. The
        # second line should be tangent to the available retry circle.
        first, goal = (12., 8., 0.), (36., 8., 0.)
        for sign in (-1., 1.):
            origin = (0., 8., -3.*sign)
            for at in (first, (19., 8., 0.)):
                aim = opening(origin, first, at, goal, 35., 8.)
                self.assertTrue(aim.diagonal)
                self.assertGreater(aim.angle*sign, 0.)
                self.assertAlmostEqual(math.cos(aim.angle)*math.dist(at, goal), 8.)
                self.assertLess(aim.length, 8.)
        # No prior movement, prior transverse displacement or a late
        # turn far off the approach line cannot authorize a long retry.
        self.assertFalse(opening(first, first, first, goal, 35., 8.).diagonal)
        self.assertFalse(opening((0., 8., 25.), first, first, goal, 35., 8.).diagonal)
        self.assertIsNone(opening(origin, first, (14., 8., 6.), goal, 35., 8.))

    def test_ranged_retry_needs_a_clear_line_after_a_measured_approach(self):
        # The wall blocks the initial shot and often the first adjusted
        # line. Check all casts and integrated walking distance, even for
        # the turn convention learned only after contacting cover.
        field = Field(floor(64), wall(36., -6., 6.))
        for heading in (0., math.pi/2, -math.pi/2):
            for rate in (math.pi, -2.4):
                for speed in (5.8, 7.3):
                    with self.subTest(heading=heading, rate=rate, speed=speed):
                        p = Outpost(field, rate, heading, speed)
                        result = p.run()
                        self.assertEqual(result["reason"], "open shot")
                        self.assertTrue(result["released"])
                        self.assertFalse(result["matchingModelEvent"] or result["contacts"])
                        self.assertLessEqual(len(p.attempts), 4)
                        self.assertGreaterEqual(len(p.attempts), 3)
                        for a, b in zip(p.attempts, p.attempts[1:]):
                            self.assertLessEqual(b-a, 8.)

    def test_fire_back_toward_the_enemy_after_clearing_cover(self):
        # The two early shots are blocked. The next sidestep clears
        # the wall but points well away from the intended recipient.
        # Turn in place before spending another of the four attempts.
        field = Field(floor(), wall(1.5, -1., 4.))
        for rate in (math.pi, -2.4):
            with self.subTest(rate=rate):
                plant = Outpost(field, rate, math.pi, 6.4, target_x=22.)
                result = plant.run()
                self.assertTrue(result["contacts"])
                self.assertTrue(result["released"])
                self.assertEqual(result["reason"], "open shot")
                self.assertEqual(len(plant.attempts), 3)

    def test_medium_reach_clears_cover_inside_its_smaller_retry_budget(self):
        # Standing 12 units from a target leaves four units per retry.
        # Closing straight twice runs into this wall. The second bearing
        # needs to stay lateral even after the gap falls below ten.
        field = Field(floor(64), wall(37., -2., 2.))
        for heading in (0., math.pi/2, -math.pi/2):
            for rate in (math.pi, -2.4):
                for speed in (5.8, 7.3):
                    with self.subTest(heading=heading, rate=rate, speed=speed):
                        p = Outpost(field, rate, heading, speed, target_x=42., reach=12)
                        result = p.run()
                        self.assertTrue(result["released"])
                        self.assertEqual(result["reason"], "open shot")
                        self.assertFalse(result["contacts"])
                        self.assertGreaterEqual(len(p.attempts), 3)
                        self.assertLessEqual(len(p.attempts), 4)
                        for a, b in zip(p.attempts, p.attempts[1:]):
                            self.assertLessEqual(b-a, 4.)

    def test_stalled_search_favors_the_side_we_came_from(self):
        # The player drifted to +Z on the first approach. A turn back
        # toward the admission line requires opposite keys on reversed
        # bindings. A marker without a floor keeps the small default tap.
        for sign in (1, -1):
            for height in (8., 0.):
                with self.subTest(sign=sign, height=height):
                    nav = Navigator()
                    f = selected(source=Source.MARKER, target=0, target_health=0,
                                 destination=(31., height, 0.), radius=15, controls=5)
                    nav.observe(f, 0.)
                    for key, dt, t, pos in (("W", .16, .18, (0., 8., 1.)),
                                            ("A" if sign > 0 else "D", .25, .7, (0., 8., 1.)),
                                            ("W", .14, 1.1, (.6, 8., 1.6)),
                                            ("W", .14, 1.5, (.6, 8., 1.6))):
                        nav.sent(f, Move(key, dt, "approach"), t, dt)
                        f = replace(f, position=pos)
                        self.assertFalse(nav.observe(f, t+.08))
                        self.assertTrue(nav.observe(f, t+.18))
                    turn = nav.approach(f, 1.72, stop_at=3., search_area=True)
                    # A second idle observation outside the area does
                    # not cancel this ordinary stall response.
                    self.assertTrue(nav.observe(f, 1.8))
                    self.assertEqual(nav.approach(f, 1.8, stop_at=3., search_area=True), turn)
                    self.assertEqual(nav.recoveries, 1)
                    self.assertLessEqual(turn.seconds, .39)
                    if height:
                        self.assertEqual(turn.key, "A" if sign > 0 else "D")
                        self.assertGreater(turn.seconds, .3)
                    else:
                        self.assertEqual((turn.key, turn.seconds), ("D", .19))

    def test_a_measured_reversal_is_limited_to_the_same_approach(self):
        # Measure a turn using two translations. Reversing the controls
        # changes the key, not the amount of physical clearance needed.
        # Neither a late hit nor a different quest step may inherit a
        # second in-place turn from the earlier leg.
        for sign in (1, -1):
            for change in ({}, dict(target=992), dict(flags=129), dict(hits=19),
                           dict(target_health=85), dict(done=1), dict(controls=0)):
                with self.subTest(sign=sign, change=change):
                    nav = Navigator()
                    f = selected()
                    nav.observe(f, 0.)

                    def settle(key, dt, at, pos):
                        nonlocal f
                        nav.sent(f, Move(key, dt, "test"), at, dt)
                        f = replace(f, position=pos)
                        self.assertFalse(nav.observe(f, at+.07))
                        self.assertTrue(nav.observe(f, at+.18))

                    settle("W", .17, .2, (0., 8., 1.))
                    settle("A" if sign > 0 else "D", .25, .7, f.position)
                    settle("W", .14, 1.1, (.6, 8., 1.6))
                    f = replace(f, destination=(-15., 8., -9.))
                    first = nav.approach(f, 1.3, stop_at=3.)
                    self.assertEqual(first.key, "D" if sign > 0 else "A")
                    settle(first.key, first.seconds, 1.65, f.position)
                    f = replace(f, **change)
                    nav.observe(f, 1.86)
                    second = nav.approach(f, 1.86, stop_at=3.)
                    if change:
                        self.assertEqual(second.key, "W")
                        continue
                    self.assertEqual(second.key, first.key)
                    self.assertLessEqual(second.seconds, .28)
                    # Even for a near 180 degree turn, observed movement
                    # must confirm the response before extrapolating pi.
                    settle(second.key, second.seconds, 2.2, f.position)
                    duration = first.seconds+second.seconds
                    third = nav.approach(f, 2.4, stop_at=3.)
                    if third.key != "W":
                        self.assertEqual(third.key, first.key)
                        duration += third.seconds
                        settle(third.key, third.seconds, 2.7, f.position)
                        self.assertEqual(nav.approach(f, 2.9, stop_at=3.).key, "W")
                    self.assertLessEqual(duration*math.pi, 2.45+1e-6)

    def test_aim_before_firing_uses_recent_course_and_never_starts_a_walk(self):
        # Establish +X travel then turn toward +Z. An enemy to the
        # rear needs more than one stationary confirmation. An old
        # measurement or a combat transition cannot start that turn.
        for sign in (1, -1):
            for change in ("stable", "stale", "target", "combat", "progress"):
                with self.subTest(sign=sign, change=change):
                    pilot = Pilot()
                    f = selected()
                    pilot.nav.observe(f, 0.)

                    def sample(key, dt, at, position):
                        nonlocal f
                        pilot.sent(f, Move(key, dt, "observe"), at, dt)
                        f = replace(f, position=position)
                        self.assertFalse(pilot.nav.observe(f, at+.08))
                        self.assertTrue(pilot.nav.observe(f, at+.17))

                    sample("W", .16, .16, (1., 8., 0.))
                    sample("D" if sign > 0 else "A", .25, .62, f.position)
                    sample("W", .14, .96, (1.6, 8., .6))
                    f = replace(f, destination=(-9., 8., -8.), action=1, reach=30)
                    if change == "combat":
                        f = replace(f, flags=129)
                    action = pilot.choose(f, 6. if change == "stale" else 1.2)
                    if change in ("stale", "combat"):
                        self.assertIsInstance(action, Click)
                        continue
                    self.assertIsInstance(action, Move)
                    self.assertIn(action.key, ("A", "D"))
                    sample(action.key, action.seconds, 1.2+action.seconds, f.position)
                    if change == "target":
                        f = replace(f, target=993)
                    elif change == "progress":
                        f = replace(f, done=1)
                    second = pilot.choose(f, 1.7)
                    if change != "stable":
                        self.assertIsInstance(second, Click)
                        continue
                    self.assertEqual(second.key, action.key)
                    sample(second.key, second.seconds, 1.7+second.seconds, f.position)
                    third = pilot.choose(f, 2.2)
                    if isinstance(third, Move):
                        self.assertEqual(third.key, action.key)
                        sample(third.key, third.seconds, 2.2+third.seconds, f.position)
                        third = pilot.choose(f, 2.7)
                    self.assertIsInstance(third, Click)
                    self.assertEqual(pilot.casts, 0)  # proposals are not proof of an actual cast

    def test_nearby_attacker_after_rejected_cast_does_not_trigger_a_walking_circle(self):
        # A fresh, known course is about to expire when a close attacker
        # is behind us. Every W probe at this range can move the attacker
        # to the other side of the player. Verify bounded stationary
        # correction after rejection, even with reversed controls.
        for sign in (1, -1):
            with self.subTest(sign=sign):
                pilot = Pilot()
                f = selected()
                pilot.nav.observe(f, 0.)
                for key, duration, up, position in (("W", .16, .18, (1., 8., 0.)),
                                                    ("D" if sign > 0 else "A", .25, .7, (1., 8., 0.)),
                                                    ("W", .14, 1.1, (1.6, 8., .6))):
                    pilot.sent(f, Move(key, duration, "observe"), up, duration)
                    f = replace(f, position=position)
                    pilot.nav.observe(f, up+.08)
                    self.assertTrue(pilot.nav.observe(f, up+.18))
                f = replace(f, source=Source.ATTACKER, flags=129, action=1,
                            destination=(0., 8., -.5), reach=30)
                first = pilot.choose(f, 3.1)
                self.assertIsInstance(first, Click)
                pilot.sent(f, first, 3.15, .05)
                now, held = 4.1, 0.
                for _ in range(6):
                    action = pilot.choose(f, now)
                    if isinstance(action, Click):
                        break
                    self.assertIn(action.key, ("A", "D"))
                    self.assertLessEqual(action.seconds, .28)
                    held += action.seconds*(1 if action.key == "D" else -1)
                    now += action.seconds
                    pilot.sent(f, action, now, action.seconds)
                    self.assertIsNone(pilot.choose(f, now+.08))
                    now += .22
                self.assertIsInstance(action, Click)
                self.assertEqual(pilot.casts, 1)
                self.assertLessEqual(abs(held)*math.pi, 2.45+1e-6)
                yaw = math.pi/4+sign*math.pi*held
                self.assertGreater(math.cos(yaw-math.atan2(-1.1, -1.6)), .5)

    def test_a_stationary_in_range_rejection_can_try_another_angle_once(self):
        # Two misses at a static NPC well inside nominal range can
        # justify moving sideways. A moving target or newly incurred
        # combat cannot inherit that evidence. The first attempt still
        # only checks facing. No fake success is fed to the controller.
        for update in ({}, dict(destination=(21., 8., 0.)), dict(flags=129)):
            pilot = Pilot()
            frame = selected(action=1, reach=35)
            now, course = 1., 0.
            after = []
            for _ in range(150):
                action = pilot.choose(frame, now)
                if action:
                    if isinstance(action, Click) and pilot.casts == 2:
                        break
                    duration = action.seconds if isinstance(action, Move) else .045
                    now += duration
                    pilot.sent(frame, action, now, duration)
                    if isinstance(action, Move):
                        if pilot.casts == 2:
                            after.append(action.key)
                        if action.key == "W":
                            x, y, z = frame.position
                            frame = replace(frame, position=(x+6*duration*math.cos(course), y,
                                                             z+6*duration*math.sin(course)))
                        else:
                            course += math.pi*duration*(1 if action.key == "D" else -1)
                    elif pilot.casts == 2:
                        frame = replace(frame, **update)
                now += .11
            self.assertEqual(pilot.missed, 2)
            self.assertTrue(after)
            if update:
                self.assertEqual(after[0], "W")
            else:
                self.assertIn(after[0], ("A", "D"))
                self.assertGreater(abs(frame.position[2]), 2.)
                self.assertLess(pilot.nav.travelled, 11.)
                self.assertEqual(pilot.nav.recoveries, 1)

    def test_head_on_contact_finds_space_with_either_turn_sign(self):
        for rate in (math.pi, -2.4):
            for speed in (5.8, 7.3):
                with self.subTest(rate=rate, speed=speed):
                    field = Field(floor(), wall(7., -2., 2.))
                    player = Blocked(field, None, (0., 0.), heading=0., speed=speed,
                                     rate=rate, seconds=20)
                    self.assertIsNone(player.driver.pilot.nav.guide)
                    result = player.run()
                    self.assertTrue(result["contacts"] and result["released"])
                    self.assertLess(math.dist((player.x, player.z), (22., 0.)), 4., result)
                    self.assertLessEqual(result["recoveries"], 3)
                    self.assertFalse(result["modelCompleted"])
                    # An intermediate aim is not the unit's new position.
                    # Require a continuous cross-wall leg, not a series
                    # of 110 ms DOWN/UP cycles at the publication rate.
                    holds = [dt for _, key, _, dt, _ in player.commands if key == "W"]
                    self.assertGreater(max(holds[1:-1]), .4)
                    self.assertLessEqual(len(holds), 8)

    def test_max_range_retry_can_change_the_line_after_closing(self):
        # At 27/30 the first retry must check facing, then approach.
        # At 19/30 another miss warrants one new angle with the same
        # overall limit of four spell attempts. No simulated hit occurs.
        pilot = Pilot()
        f = selected(action=1, reach=30, destination=(27., 8., 0.))
        now, heading = 0., 0.
        casts = []
        with self.assertRaisesRegex(Stop, "four confirmed spell attempts"):
            for _ in range(200):
                choice = pilot.choose(f, now)
                if choice:
                    dt = choice.seconds if isinstance(choice, Move) else .045
                    now += dt
                    pilot.sent(f, choice, now, dt)
                    if isinstance(choice, Click):
                        casts.append(f.position)
                    elif choice.key == "W":
                        x, y, z = f.position
                        f = replace(f, position=(x+6*dt*math.cos(heading), y,
                                                 z+6*dt*math.sin(heading)))
                    else:
                        heading += math.pi*dt*(1 if choice.key == "D" else -1)
                now += .11
        self.assertEqual(len(casts), 4)
        self.assertLess(casts[1][0], 1.)
        self.assertGreater(casts[2][0], 6.)
        self.assertEqual(casts[2][2], 0.)
        self.assertGreater(abs(casts[3][2]), 2.)
        self.assertGreater(casts[3][0]-casts[2][0], 5.)
        self.assertEqual(pilot.nav.recoveries, 1)
        self.assertLess(pilot.nav.travelled, 18.)

    def test_closing_after_rejection_needs_a_fresh_course_and_the_same_target(self):
        # A ready attack normally precludes running. A straight closing
        # retry has a short distance allowance from the pilot. It can
        # maintain W only on unchanged observations of the original NPC.
        for change in ({}, dict(target_health=80), dict(hits=21),
                       dict(destination=(22., 8., .25)), dict(flags=129), dict(action=2)):
            with self.subTest(change=change):
                nav = Navigator()
                f = selected(action=1, reach=25)
                nav.observe(f, 0.)
                probe = nav.approach(f, 0., stop_at=15., face=True)
                self.assertIsNone(nav.begin_run(f, probe, 0.))
                nav.sent(f, probe, .14, .14)
                f = replace(f, position=(.84, 8., 0.))
                self.assertFalse(nav.observe(f, .2))
                self.assertTrue(nav.observe(f, .33))
                move = nav.approach(f, .33, stop_at=15., face=True)
                run = nav.begin_run(f, move, .33)
                self.assertIsNotNone(run)
                newer = replace(f, position=(1.5, 8., 0.), clock=f.clock+11, **change)
                self.assertIsNone(run.advance(newer, .44, turning=False))
                if change:
                    self.assertLessEqual(run.until, .44)
                else:
                    self.assertGreater(run.until, .53)
                    for i in range(2, 10):
                        t = .33+i*.11
                        observation = replace(f, position=(.84+i*.66, 8., 0.), clock=f.clock+i*11)
                        run.advance(observation, t, turning=False)
                    self.assertLessEqual(run.until, .33+(22.-.84-15.)/6.)

    def test_named_interaction_and_bound_placement_can_recover_without_clicking(self):
        for kind, source, controls, target in ((Kind.TOOL, Source.MARKER, 21, 0),
                                               (Kind.INTERACT, Source.INTERACTION, 133, 402)):
            with self.subTest(kind=kind):
                class Approach(Blocked):
                    def _render(self, tick):
                        super()._render(tick)
                        self.frame = replace(self.frame, kind=kind, source=source,
                                             controls=controls, target=target, reach=3, radius=1,
                                             target_health=100 if target else 0).validated()

                field = Field(floor(), wall(7., -2., 2.))
                p = Approach(field, None, (0., 0.), heading=0., seconds=20)
                r = p.run()
                self.assertLess(math.dist((p.x, p.z), (22., 0.)), 3.)
                self.assertEqual(r["placements"]+r["interactions"], 0)
                self.assertTrue(r["released"])
                # The tool's point marker and a named interaction both
                # permit a continuous traverse. A point has no search
                # circle and must not fail its in-area test every tick.
                holds = [dt for _, key, _, dt, _ in p.commands if key == "W"]
                self.assertGreater(max(holds[1:-1]), .4)
                self.assertLessEqual(len(holds), 6)

    def test_stopped_run_needs_settled_feedback_and_the_original_target(self):
        # A fresh moving sample followed by a stationary one and the
        # full forward horizon is enough to *suspect* an obstruction.
        # A last translation after W-up, earlier stop, missing stationary
        # tick or changed goal must not authorize the redirect.
        for event in ("stalled", "tail", "early", "no-tick", "target", "retreat"):
            with self.subTest(event=event):
                f = selected()
                nav = Navigator()
                nav.observe(f, 0.)
                step = nav.approach(f, 0., stop_at=3.)
                run = nav.begin_run(f, step, 0.)
                x = -.7 if event == "retreat" else .7
                moved = replace(f, clock=f.clock+11, position=(x, 8., 0.))
                run.advance(moved, .11, turning=False)
                if event != "no-tick":
                    tick = replace(moved, clock=f.clock+22)
                    run.advance(tick, .22, turning=False)
                up = .24 if event == "early" else .31
                nav.sent(f, step, up, up)
                if event == "target":
                    moved = replace(moved, target=990)
                elif event == "tail":
                    moved = replace(moved, position=(1., 8., 0.))
                self.assertFalse(nav.observe(moved, up+.08))
                self.assertTrue(nav.observe(moved, up+.20))
                self.assertEqual(nav.recoveries, int(event == "stalled"))
                if event == "stalled":
                    self.assertEqual(nav.approach(moved, up+.20, stop_at=3.).reason,
                                     "clear obstruction")

    def test_a_confirmed_stall_cannot_turn_for_the_next_target(self):
        # Same location, new actor/goal. A detour learned on one target
        # does not justify a lateral turn on another.
        for change in (dict(target=404), dict(objective=500), dict(done=1),
                       dict(destination=(22., 8., 1.))):
            nav = Navigator()
            f = selected()
            nav.observe(f, 0.)
            nav.sent(f, Move("W", .14, "measure course"), .14, .14)
            moved = selected(position=(.9, 8., 0.))
            self.assertFalse(nav.observe(moved, .2))
            self.assertTrue(nav.observe(moved, .33))
            nav.sent(moved, Move("W", .2, "close distance"), .55, .2)
            self.assertFalse(nav.observe(moved, .63))
            self.assertTrue(nav.observe(moved, .76))
            other = replace(moved, **change)
            nav.observe(other, .88)
            self.assertEqual(nav.approach(other, .88, stop_at=3.).key, "W", change)

    def test_blockage_during_a_running_turn_has_no_trustworthy_heading(self):
        # A five-degree approach starts a small steering correction just
        # as the player meets the wall. Both opposite small turns still
        # face it. Each attempt must require its own observed W result.
        for rate in (math.pi, -2.4):
            with self.subTest(rate=rate):
                p = Blocked(Field(floor(), wall(7., -2., 2.)), None, (0., 0.),
                            heading=math.radians(5.), speed=5.8, rate=rate, seconds=18)
                result = p.run()
                self.assertTrue(result["contacts"] and result["released"])
                self.assertLess(math.dist((p.x, p.z), (22., 0.)), 4.)
                self.assertLessEqual(result["recoveries"], 5)
                self.assertFalse(result["matchingModelEvent"])

    def test_sealed_or_frozen_scene_still_stops_and_releases(self):
        for speed in (0., 6.4):
            field = Field(floor(), wall(7., -20., 20.))
            player = Blocked(field, None, (0., 0.), heading=0., speed=speed, seconds=25)
            result = player.run()
            self.assertFalse(result["modelCompleted"])
            self.assertTrue(result["released"])
            self.assertLess(player.x, 7.)
            self.assertLessEqual(result["recoveries"], 5)
            self.assertIn("obstructed", result["reason"])
