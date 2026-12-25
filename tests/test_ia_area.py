"""Area indicators from a shared IA, with no game, desktop or real clock."""
from dataclasses import replace
import math
import unittest

from test_ia_policy import search
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.navigation import Move, horizontal
from rift_taxi.ia.policy import Pilot, permits


def area(**fields):
    # A translated marker from No Light Home. The horizontal center is
    # 245 units away, the near side 45. No unit is visible at this point.
    base = search(kind=Kind.INTERACT, position=(0., 20., 0.), destination=(195., 12., -149.),
                  reach=3, controls=133, radius=200, done=0, total=10, hits=0, named_hits=0)
    return replace(base, **fields)


class HighHuntTests(unittest.TestCase):
    """An area on an uphill approach with no visible enemy at admission."""

    @staticmethod
    def ravine(**fields):
        # Rounded relative X/Z and elevation from Winter Yetis. Only
        # the shape and count matter. No game session data is needed.
        return replace(search(position=(0., 8., 0.), destination=(89., 44.25, 111.5),
                              done=0, total=8, radius=140, reach=35, health=100,
                              hits=0, named_hits=0), **fields)

    def test_missed_selection_allows_a_local_search_but_never_a_trip_to_the_center(self):
        f, pilot = self.ravine(), Pilot()
        select = pilot.choose(f, 1.)
        self.assertEqual(select.button, 7)
        pilot.sent(f, select, 1.1, .05)
        move = pilot.choose(f, 1.6)
        self.assertIsInstance(move, Move)
        self.assertTrue(permits(f, move))
        run = pilot.nav.begin_run(f, move, 1.6)
        self.assertIsNotNone(run)
        self.assertEqual(run.goal, f.destination)
        self.assertLessEqual(run.stop_at, f.radius-8)
        self.assertGreaterEqual(run.stop_at, horizontal(f.position, f.destination)-40)
        self.assertIsNone(pilot.nav.approach(f, 2., stop_at=8))

    def test_limited_to_an_eligible_uphill_search_near_the_player(self):
        for changes in (dict(kind=Kind.TRAVEL), dict(kind=Kind.TOOL), dict(kind=Kind.ESCORT),
                        dict(kind=Kind.INTERACT), dict(kind=Kind.UNKNOWN), dict(radius=0),
                        dict(radius=255), dict(radius=110), dict(flags=1), dict(flags=128),
                        dict(controls=0), dict(controls=5), dict(health=54), dict(target=87),
                        dict(reach=0), dict(action=1), dict(destination=(89., -28., 111.5)),
                        dict(destination=(89., 74., 111.5)), dict(destination=(240., 45., 0.))):
            nav, f = Pilot().nav, self.ravine(**changes)
            nav.observe(f, 1.)
            self.assertIsNone(nav.approach(f, 1.2, stop_at=8, search_area=True), changes)

    def test_search_has_one_fixed_end_and_keeps_path_and_height_guards(self):
        nav = Pilot().nav
        start = self.ravine(destination=(143., 44., 0.))
        nav.observe(start, 1.)

        def approach(f):
            return nav.approach(f, 2., stop_at=8, search_area=True)

        # A new tick, a kill or a closer position must not slide the
        # end of this search forward. Landing past it must not backtrack.
        for x in (40., 50., 82.):
            there = replace(start, position=(x, 18., 0.), done=1, hits=3)
            self.assertIsNone(approach(there))
        self.assertIsNone(approach(replace(start, position=(20., 26., 0.))))
        nav.travelled = 290.
        self.assertIsNone(approach(start))
        nav.travelled = 0.
        self.assertIsInstance(approach(start), Move)
        with self.assertRaisesRegex(Stop, "left the trial area"):
            nav.observe(replace(start, position=(20., 33., 0.)), 3.)

    def test_rising_ground_ends_a_running_search_with_room_to_settle(self):
        nav, start = Pilot().nav, self.ravine(destination=(143., 44., 0.))
        nav.observe(start, 1.)
        # Start an otherwise ordinary leg just below the search ceiling.
        # The next tick stays well under the slope and overall height caps.
        f = replace(start, position=(32., 25.875, 0.))
        nav.observe(f, 2.)
        step = nav.approach(f, 2., stop_at=8., search_area=True)
        run = nav.begin_run(f, step, 2.)
        self.assertIsNotNone(run)
        after = replace(f, position=(32.625, 26., 0.), clock=f.clock+10, sequence=f.sequence+1)
        self.assertIsNone(run.advance(after, 2.1, turning=False))
        self.assertEqual(run.until, 2.1)

    def test_real_driver_searches_until_an_enemy_is_visible_or_stops_at_the_near_band(self):
        # Change only the simulated marker and when the first enemy is
        # exposed. No yaw, encounter geometry or spawn list goes to Taxi.
        from rift_taxi.ia.winterguard import Winterguard

        class Hill(Winterguard):
            expose = True

            def _walk(self, dx, dz):
                self.x += dx
                self.z += dz
                self.visible = self.expose and self.x >= 29.

            def _render(self, tick):
                super()._render(tick)
                if self.frame.source == Source.MARKER:
                    self.frame = replace(self.frame, destination=(142.5, 44.25, 0.), radius=140)

        for style, rate in (("ranged", math.pi), ("melee", -2.5)):
            with self.subTest(style=style):
                result = Hill(style, rate=rate).run()
                self.assertTrue(result["released"])
                self.assertTrue(result["modelCompleted"], result["reason"])
                self.assertEqual(result["killStepsWithHits"], 8)
                self.assertGreater(result["longestForward"], 3.)
        field = Hill("ranged")
        field.expose = False
        result = field.run()
        self.assertFalse(result["modelCompleted"])
        self.assertTrue(result["released"])
        self.assertEqual(result["casts"], 0)
        self.assertGreater(field.x, 35.)
        self.assertLess(field.x, 42.)
        self.assertLess(result["travel"], 47.)
        self.assertLessEqual(result["forwardPresses"], 3)


class AreaTests(unittest.TestCase):
    def test_stops_at_the_near_side_then_requires_a_real_interaction(self):
        for heading, rate in ((0., math.pi), (math.pi, -2.3), (-1.1, 4.)):
            pilot, f, now = Pilot(), area(), 1.
            for _ in range(450):
                step = pilot.choose(f, now)
                if step is not None:
                    self.assertIsInstance(step, Move)
                    self.assertTrue(permits(f, step))
                    now += step.seconds
                    pilot.sent(f, step, now, step.seconds)
                    if step.key == "W":
                        x, y, z = f.position
                        d = 6.5*step.seconds
                        f = replace(f, position=(x+d*math.cos(heading), y, z+d*math.sin(heading)))
                    else:
                        heading += (1 if step.key == "D" else -1)*rate*step.seconds
                elif not pilot.nav.settling:
                    break
                now += .11
            distance = horizontal(f.position, f.destination)
            self.assertLess(distance, f.radius)
            self.assertGreater(distance, f.radius-12)
            self.assertLess(pilot.nav.travelled, 65)
            self.assertIsNone(pilot.choose(f, now+.4))
            self.assertEqual(pilot.interactions, 0)
            nearby = replace(f, source=Source.NEARBY, controls=7, destination=f.position)
            self.assertEqual(pilot.choose(nearby, now+1).button, 7)
            target = replace(nearby, source=Source.INTERACTION, target=514, target_health=100,
                             action=8, controls=5)
            self.assertEqual(pilot.choose(target, now+2).button, 8)

    def test_no_partial_trip_to_point_or_untrusted_area(self):
        for delta in (dict(radius=0), dict(radius=5), dict(radius=255),
                      dict(destination=(430., 12., 0.)), dict(destination=(245., 50., 0.)),
                      dict(destination=(245., 0., 0.)), dict(kind=Kind.UNKNOWN),
                      dict(kind=Kind.TRAVEL), dict(kind=Kind.ESCORT), dict(kind=Kind.TOOL),
                      dict(reach=35), dict(controls=0), dict(controls=5), dict(flags=1), dict(flags=128)):
            self.assertIsNone(Pilot().choose(area(**delta), 1.), delta)
        for kind in (Kind.KILL, Kind.DEFEND):
            self.assertIsInstance(Pilot().choose(area(kind=kind, controls=5, reach=35), 1.), Move)

    def test_projected_entry_stays_bound_to_the_admission_and_path_budget(self):
        p, f = Pilot(), area()
        p.nav.observe(f, 1.)
        # A marker outside the original envelope still looks reachable
        # from a position already 60 units down the course.
        moved = replace(f, position=(60., 20., 0.), destination=(420., 15., 0.))
        self.assertIsNone(p.choose(moved, 3.))
        p.nav.travelled = 291.
        self.assertIsNone(p.choose(f, 4.))

    def test_shared_updates_cannot_keep_an_idle_interaction_running(self):
        f = area(destination=(0., 20., 0.))
        p = Pilot()
        self.assertIsNone(p.choose(f, 1.))
        self.assertIsNone(p.choose(replace(f, done=1), 12.))
        with self.assertRaisesRegex(Stop, "interaction target"):
            p.choose(replace(f, done=2), 32.)

    def test_no_idle_timeout_while_following_a_confirmed_unit_or_engaged(self):
        f = area(destination=(0., 20., 0.))
        p = Pilot()
        self.assertIsNone(p.choose(f, 1.))
        attacker = replace(f, flags=1, source=Source.ATTACKER, target=7,
                           target_health=97, reach=35, action=2)
        self.assertEqual(p.choose(attacker, 28.).button, 2)
        self.assertIsNone(p.choose(f, 32.))
        target = replace(f, source=Source.INTERACTION, target=58, action=8, target_health=100)
        self.assertEqual(p.choose(target, 55.).button, 8)

    def test_full_counter_waits_for_real_credit_even_after_target_wait(self):
        p = Pilot()
        f = area(destination=(0., 20., 0.))
        self.assertIsNone(p.choose(f, 1.))
        self.assertIsNone(p.choose(replace(f, done=10), 31.))
        self.assertIsNone(p.choose(replace(f, done=10), 62.))
