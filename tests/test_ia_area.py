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
