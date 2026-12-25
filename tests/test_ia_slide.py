"""Offline regression for glancing contact during an IA marker search.

A simulated actor moves straight and is then deflected by an angled face.
The controller gets only quantized frame positions and actual held times.
No client, raw player data, private heading or desktop access is used.
"""
from dataclasses import replace
import math
import unittest

from test_ia_guard import sample
from test_ia_policy import search
from test_ia_ridge import settle
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.navigation import Move, Navigator
from rift_taxi.ia.winterguard import Winterguard


def approach(*, rate=3., **fields):
    """Learn the signed response from a short arc before a level approach."""
    nav = Navigator()
    start = replace(search(position=(0., 8., 0.), destination=(32., 8., 0.),
                           done=0, total=8, hits=0, named_hits=0, radius=60), **fields)
    nav.observe(start, 0.)
    # One displacement before and one after a D turn. The pre-turn
    # course is -0.2*rate. Both key layouts end up walking east.
    prior = (-1.25*math.cos(.2*rate), 8., 1.25*math.sin(.2*rate))
    nav.sent(replace(start, position=prior), Move("W", .2, "probe"), .2, .2)
    assert not nav.observe(start, .29) and nav.observe(start, .4)
    settle(nav, start, Move("D", .2, "turn"), start.position, .6)
    first = settle(nav, start, Move("W", .2, "probe"), (1.25, 8., 0.), 1.)
    move = nav.approach(first, 1.3, stop_at=8., search_area=True)
    run = nav.begin_run(first, move, 1.3)
    assert run is not None
    return nav, run, move


def tick(run, index, x, z, *, turning=False, **changes):
    """Publish one sample while W is down, including 1/64-unit rounding."""
    frame = sample(run.start, index, position=(round(x*64)/64, 8., round(z*64)/64), **changes)
    return run.advance(frame, 1.3+.1*index, turning=turning)


class SlideTests(unittest.TestCase):
    def test_melee_reach_does_not_split_the_detour_into_short_holds(self):
        game = Winterguard("melee")
        result = game.run()
        self.assertTrue(result["modelCompleted"])
        # Between contact and actual NPC visibility the temporary aim
        # cannot enter spell range. Crossing it needs one forward hold.
        events = {entry["event"]:entry["seconds"] for entry in result["timeline"]}
        presses = [t for t, key, down, _ in game.keys if key == "W" and down
                   and events["Sliding along the wall"] < t < events["Cleared the corner"]]
        self.assertEqual(len(presses), 1)

    def test_projected_motion_is_not_a_new_course(self):
        # Project 6.25 units/s onto a plane at +/-60 degrees. Correcting
        # back toward the marker now drives into the same plane. A single
        # measurement, even above the course threshold, is insufficient.
        for rate in (3., -3.):
            for side in (-1, 1):
                with self.subTest(rate=rate, side=side):
                    nav, run, move = approach(rate=rate)
                    self.assertIsNone(tick(run, 1, 1.875, 0.))
                    self.assertIsNone(tick(run, 2, 2.5, 0.))
                    self.assertIsNone(tick(run, 3, 2.66, side*.28))
                    self.assertGreater(run.until, 1.6)
                    self.assertEqual(nav.recoveries, 0)
                    self.assertIsNone(tick(run, 4, 2.82, side*.55))
                    self.assertLessEqual(run.until, 1.71)
                    end = run.last
                    nav.sent(run.start, move, 1.71, .41)
                    self.assertFalse(nav.observe(end, 1.80))
                    self.assertIsNone(nav.approach(end, 1.81, stop_at=8., search_area=True))
                    self.assertTrue(nav.observe(end, 1.91))
                    turn = nav.approach(end, 1.92, stop_at=8., search_area=True)
                    self.assertEqual(turn.key, "D" if side*rate > 0 else "A")
                    self.assertLessEqual(turn.seconds, .28)
                    self.assertEqual(nav.recoveries, 1)

    def test_first_observation_can_straddle_free_motion_and_a_collision(self):
        # Four tenths of the sample in free space, the rest projected
        # along the face. Its bearing alone understates the deflection.
        nav, run, _ = approach()
        tick(run, 1, 1.875, 0.)
        tick(run, 2, 2.5, 0.)
        self.assertIsNone(tick(run, 3, 2.844, .162))
        self.assertEqual(nav.recoveries, 0)
        self.assertIsNone(tick(run, 4, 3., .433))
        self.assertEqual(nav.recoveries, 1)
        self.assertLessEqual(run.until, 1.71)

    def test_no_offset_when_evidence_is_missing_or_conflicting(self):
        for fields in (dict(target=17), dict(radius=255), dict(radius=18),
                       dict(kind=Kind.TRAVEL), dict(source=Source.NEARBY),
                       dict(destination=(32., 0., 0.)), dict(controls=0)):
            with self.subTest(fields=fields):
                nav, run, _ = approach(**fields)
                tick(run, 1, 1.875, 0.)
                tick(run, 2, 2.5, 0.)
                tick(run, 3, 2.66, .28)
                tick(run, 4, 2.82, .55)
                self.assertEqual(nav.recoveries, 0)
        for za, zb, turning in ((.54, 1.08, False), (.28, 0., False), (.28, .55, True)):
            nav, run, _ = approach()
            tick(run, 1, 1.875, 0.)
            tick(run, 2, 2.5, 0.)
            tick(run, 3, 2.66, za, turning=turning)
            tick(run, 4, 2.82, zb, turning=turning)
            self.assertEqual(nav.recoveries, 0)

    def test_small_initial_loss_has_an_uncertain_direction_on_a_quantized_grid(self):
        # Just three or four lateral cells can give a poor normal. The
        # next projected step independently corroborates the same side.
        nav, run, _ = approach()
        tick(run, 1, 1.875, 0.)
        tick(run, 2, 2.5, 0.)
        self.assertIsNone(tick(run, 3, 3.078, .063))
        self.assertIsNone(tick(run, 4, 3.234, .334))
        self.assertEqual(nav.recoveries, 1)

    def test_changed_goal_cancels_the_turn_even_if_the_marker_returns(self):
        for changed in (dict(done=1), dict(source=Source.NEARBY), dict(radius=70),
                        dict(health=45), dict(flags=1), dict(objective=555)):
            nav, run, move = approach()
            tick(run, 1, 1.875, 0.)
            tick(run, 2, 2.5, 0.)
            tick(run, 3, 2.66, .28)
            tick(run, 4, 2.82, .55)
            end = run.last
            nav.sent(run.start, move, 1.71, .41)
            self.assertFalse(nav.observe(replace(end, **changed), 1.80))
            self.assertTrue(nav.observe(end, 1.91))
            self.assertEqual(nav.approach(end, 1.92, stop_at=8., search_area=True).key, "W", changed)

    def test_no_extra_allowance_after_five_recoveries(self):
        nav, run, _ = approach()
        nav.recoveries = 5
        tick(run, 1, 1.875, 0.)
        tick(run, 2, 2.5, 0.)
        tick(run, 3, 2.66, -.28)
        with self.assertRaisesRegex(Stop, "obstructed"):
            tick(run, 4, 2.82, -.55)
        self.assertEqual(nav.recoveries, 5)

    def test_impact_at_a_publication_or_after_a_selection_pause(self):
        # Change the contact phase relative to the 10 Hz display clock.
        # A small initial deflection can still provoke a wrong turn. At
        # a range probe the first sample after W resumes can already be
        # on the wall. Mirror each case, including the turn convention.
        for style, rate, speed in (("melee", 3.5, 7.3), ("ranged", 2.4, 6.4),
                                   ("ranged", -2.4, 7.3)):
            for side in (-1, 1):
                with self.subTest(style=style, rate=rate, speed=speed, side=side):
                    game = Winterguard(style, side=side, rate=rate, speed=speed)
                    result = game.run()
                    self.assertTrue(game.contact and result["released"])
                    self.assertTrue(result["modelCompleted"], result["reason"])
                    self.assertEqual(result["killStepsWithHits"], 8)
                    self.assertEqual(result["recoveries"], 1)

    def test_wall_reached_just_after_a_small_running_correction(self):
        # The last turn ends so close to the wall that a full new free
        # chord never arrives. The two follow-up observations must not
        # assign the entire deflection to that tiny steering tap.
        for rate, speed, angle in ((-2.45893, 5.62523, -.26265),
                                   (2.78985, 5.15048, -.91613),
                                   (-3.01094, 6.41836, -.87119),
                                   (-4.18957, 5.81181, -.26848)):
            for side in (-1, 1):
                with self.subTest(rate=rate, side=side):
                    game = Winterguard("melee", side=side, rate=rate, speed=speed)
                    game.heading = side*angle
                    result = game.run()
                    self.assertTrue(game.contact and result["released"])
                    self.assertTrue(result["modelCompleted"], result["reason"])
                    self.assertEqual(result["killStepsWithHits"], 8)
                    self.assertEqual(result["recoveries"], 1)

    def test_clear_a_high_marker_on_the_existing_side_before_the_grade_limit(self):
        # At these approach angles the center becomes too steep before
        # two useful contact samples can be acquired. Cross the flattish
        # ground on the current flank before entering that region.
        for style, rate, speed, angle in (("melee", 3.878979, 5.506955, -.448349),
                                          ("ranged", 3.812988, 5.065229, -.343703)):
            for side in (-1, 1):
                with self.subTest(style=style, side=side):
                    game = Winterguard(style, side=side, rate=rate, speed=speed)
                    game.heading = side*angle
                    result = game.run()
                    self.assertTrue(result["released"])
                    self.assertTrue(result["modelCompleted"], result["reason"])
                    self.assertFalse(game.contact)
                    self.assertEqual(result["killStepsWithHits"], 8)
                    self.assertEqual(result["recoveries"], 1)

    def test_no_opening_no_enemy_and_no_quest_event_remain_distinct(self):
        # Keep the same release worker and public frames. Change only
        # what the simulated client allows after the first contact.
        class Sealed(Winterguard):
            def _walk(self, dx, dz):
                if not self.contact or self.z < -1.:
                    super()._walk(dx, dz)

        class Empty(Winterguard):
            def _render(self, tick):
                self.visible = False
                super()._render(tick)

        class NoCredit(Winterguard):
            def _click(self):
                super()._click()
                self.finish = math.inf

        for client in (Sealed, Empty, NoCredit):
            with self.subTest(client=client.__name__):
                game = client("ranged")
                result = game.run()
                self.assertFalse(result["modelCompleted"])
                self.assertTrue(result["released"])
                self.assertLessEqual(result["seconds"], 90.1)
                self.assertLessEqual(result["recoveries"], 5)
                if client == Sealed:
                    self.assertFalse(game.visible)
                    self.assertIn("obstructed", result["reason"])
                if client == NoCredit:
                    self.assertEqual(game.kills, 8)
                    self.assertEqual(result["objectiveHits"], 16)
                else:
                    self.assertEqual((game.kills, result["casts"], result["objectiveHits"]), (0, 0, 0))
