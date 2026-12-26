"""A slope after two rejected ranged shots can turn displacement sideways.

Synthetic X/Z projections approximate the shape of the Snow Furies approach
on flat coordinates with a step. No original locations, game data or inputs.
"""
import math
import unittest

from test_ia_guard import sample
from test_ia_obstruction import selected
from test_ia_ridge import settle
from rift_taxi.ia.navigation import ApproachStop, Move, Navigator
from rift_taxi.ia.steering import approach_state, slope_deflection


def downhill(rate, side, *, changes=None, jump=False, clean=False, ready=1):
    """Acquire a signed turn response, then crest a rise on an aligned retry."""
    nav = Navigator()
    start = -1.2-1.2*math.cos(.2*rate), 8., 1.2*math.sin(.2*rate)
    f = selected(position=start, action=ready, reach=35, destination=(18., 8., 0.))
    nav.observe(f, 0.)
    f = settle(nav, f, Move("W", .2, "probe"), (-1.2, 8., 0.), .2)
    f = settle(nav, f, Move("D", .2, "turn"), f.position, .65)
    f = settle(nav, f, Move("W", .2, "probe"), (0., 8., 0.), 1.1)
    f = settle(nav, f, Move("W", .2, "climb"), (1.2, 8.65, 0.), 1.5)
    assert nav._measured and nav._slope
    speed, course = nav._speed, nav._course
    step = nav.approach(f, 1.8, stop_at=10., face=True)
    assert step.key == "W" and step.seconds == .14
    nav.sent(f, step, 2., .14)
    # A level opening into the downhill grade redirects two steps. The
    # input has already been released. No turn was commanded in between.
    for i, (dx, dy, dz) in enumerate(((.58, .02, .4), (1.03, -.27, .91), (1.36, -.61, 1.43),
                                     (1.39, -.67, 1.46), (1.39, -.67, 1.46)), 1):
        now = 1.95+.10*i
        pos = 1.2+dx, 8.65+dy, 0. if clean else side*dz
        frame = sample(f, i+int(jump and i>1), position=pos, **(changes if changes and i==2 else {}))
        if nav.observe(frame, now):
            break
    assert not nav.settling
    return nav, frame, speed, course, now


class GradeTests(unittest.TestCase):
    def test_late_correction_invalidates_an_apparent_slide(self):
        # Two matching steps followed by a return toward the old course
        # can still leave the overall chord angled well off that course.
        f = selected(reach=35, action=1)
        path = [sample(f, i, position=pos) for i, pos in enumerate(
            ((.5, 8., .6), (.9, 7.7, 1.3), (1.1, 7.5, 1.05)), 1)]
        self.assertIsNone(slope_deflection((0., 8., 0.), 0., path, approach_state(f)))

    def test_redirect_after_oblique_contact_without_learning_a_false_heading(self):
        for rate in (2.4, -3.4):
            for side in (1., -1.):
                nav, frame, speed, _, now = downhill(rate, side)
                self.assertEqual(nav.recoveries, 1)
                self.assertEqual(nav._speed, speed)
                self.assertIsNone(nav._course)
                turn = nav.approach(frame, now, face=True, stop_at=13.)
                self.assertEqual(turn.key, "D" if rate*side>0 else "A")
                self.assertLessEqual(turn.seconds, .39)
                self.assertGreater(nav.travelled, 5.5)
                self.assertAlmostEqual(nav._rate, rate)
                # A moving target cancels the side plan, even before the
                # next click. No heading can be manufactured from this turn.
                moved = sample(frame, destination=(20., 8., .2))
                nav.observe(moved, now+.1)
                self.assertIsNone(nav._contact)
                self.assertIsNone(nav._course)

    def test_no_redirect_from_ambiguous_motion_or_interrupted_observations(self):
        for params in (dict(clean=True), dict(jump=True), dict(ready=0),
                       dict(changes=dict(target=999)), dict(changes=dict(flags=1)),
                       dict(changes=dict(action=2)), dict(changes=dict(destination=(17., 8., 1.)))):
            with self.subTest(params=params):
                nav, *_ = downhill(math.pi, 1., **params)
                self.assertEqual(nav.recoveries, 0)
                self.assertIsNone(nav._contact)

    def test_recheck_a_nearby_patrol_without_forgetting_the_observed_face(self):
        nav, f, _, _, now = downhill(math.pi, 1.)
        contact = nav._contact
        original = contact.point, contact.limit, contact.expires
        for i in range(1, 6):
            # A smooth half-unit per tick along the same line can
            # revalidate the detour. It may never extend its budget.
            current = sample(f, i, destination=(18.+i*.5, 8., .1*i))
            nav.observe(current, now+.1*i)
            self.assertIs(nav._contact, contact)
            self.assertEqual((contact.point, contact.limit, contact.expires), original)
        for params in (dict(target=777), dict(action=2), dict(flags=1), dict(health=74),
                       dict(destination=(18., 8., 9.)), dict(target_health=55)):
            with self.subTest(params=params):
                nav, f, _, _, now = downhill(math.pi, 1.)
                nav.observe(sample(f, **params), now+.1)
                self.assertIsNone(nav._contact)

    def test_genuinely_unresponsive_turn_bindings_still_stop(self):
        nav = Navigator()
        f = selected(reach=35, action=1)
        nav.observe(f, .1)
        f = settle(nav, f, Move("W", .2, "probe"), (1., 8., 0.), .3)
        for index in range(2):
            f = settle(nav, f, Move("D", .2, "turn"), f.position, .7+index)
            if index == 0:
                f = settle(nav, f, Move("W", .2, "probe"), (2., 8., 0.), 1.1)
            else:
                with self.assertRaisesRegex(ApproachStop, "two turns"):
                    settle(nav, f, Move("W", .2, "probe"), (3., 8., 0.), 2.1)

    def test_wall_projection_cannot_reverse_an_already_measured_turn_sign(self):
        # An oblique contact can give the W chord a small negative angle
        # after a positive turn. Reversing the measured sign can cause a
        # series of ever longer corrections in the wrong direction.
        for sign in (-1, 1):
            nav = Navigator()
            f = selected(reach=35, action=1)
            nav.observe(f, .1)
            f = settle(nav, f, Move("W", .2, "probe"), (1., 8., 0.), .3)
            f = settle(nav, f, Move("D", .2, "turn"), f.position, .7)
            f = settle(nav, f, Move("W", .2, "probe"), (1.+math.cos(.6), 8., sign*math.sin(.6)), 1.1)
            self.assertAlmostEqual(nav._rate, sign*3.)
            f = settle(nav, f, Move("D", .2, "turn"), f.position, 1.5)
            x, y, z = f.position
            settle(nav, f, Move("W", .2, "slide"), (x+.5*math.cos(.3), y, z+sign*.5*math.sin(.3)), 1.9)
            self.assertAlmostEqual(nav._rate, sign*3.)
            self.assertEqual(nav._failed_turns, 1)
