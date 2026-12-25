"""Adversarial one-click and post-loading tests with a fake clock and input ledger."""

from dataclasses import replace
import unittest

from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import InvalidFrame
from rift_taxi.ia.prompt import recognize
from rift_taxi.ia.teleport import Crossing
from test_ia_driver import Plant
from test_ia_guard import sample
from test_ia_prompt import words


class TeleportTests(unittest.TestCase):
    def setUp(self):
        # This plant only acknowledges a press after reserve and records
        # every edge separately. A test never touches a desktop or worker.
        p = self.p = Plant()
        self.start = p.frame = replace(p.frame, done=0, flags=0)
        self.point = p.point
        self.offer = recognize(p.layout, words())
        self.picture = bytes([15, 235])*(520*120)
        p.question = lambda point=None: self.picture
        p.hook = lambda: setattr(p, "frame", sample(self.start, int((p.t-1)*10)))
        self.trip = Crossing(p, p, self.start, self.point, 361., clock=lambda: p.t, sleep=p.elapse)

    def send(self):
        self.trip.press(self.p, self.offer, self.picture)

    def test_one_click_then_reacquire_on_an_advancing_stable_pair(self):
        self.send()
        self.assertEqual([x for x, _ in self.p.events], ["point", "reserve", "down", "up", "clear"])
        self.assertFalse(self.p.held or self.p.ledger)
        with self.assertRaises(Stop):
            self.send()
        def load():
            if self.p.t < 1.55:
                raise InvalidFrame("loading")
            return sample(self.p.frame, zone=656, position=(50., 0., 20.))
        self.p.read = load
        arrived = self.trip.arrive()
        self.assertEqual(arrived.zone, 656)
        self.assertGreater(self.p.t, 1.59)
        self.assertEqual(self.p.events.count(("down", "MOUSE_LEFT")), 1)

    def test_paused_old_scene_does_not_mean_teleport_success(self):
        self.send()
        # A changing sequence alone is not arrival.
        with self.assertRaisesRegex(Stop, "arrival"):
            self.trip.arrive()
        self.assertLess(self.p.t, 33.)

    def test_refuse_foreign_identity_combat_and_group_progress(self):
        for change in (dict(actor=7), dict(epoch=5), dict(character=42), dict(flags=1),
                       dict(flags=2), dict(flags=8), dict(done=1), dict(objective=17),
                       dict(zone=7), dict(position=(1., 2., 3.))):
            with self.subTest(change=change):
                self.setUp()
                self.p.frame = sample(self.start, **change)
                with self.assertRaises(Stop):
                    self.send()
                self.assertFalse(self.p.events)

    def test_after_reserve_recheck_pixels_counter_focus_stop_and_expiry(self):
        for k in ("picture", "progress", "focus", "stop", "late", "worker", "cursor"):
            with self.subTest(k=k):
                self.setUp()
                original = self.p.reserve
                def reserve(key):
                    reply = original(key)
                    if k == "picture":
                        self.picture = bytes(len(self.picture))
                    elif k == "progress":
                        self.p.frame = sample(self.p.frame, done=1)
                    elif k == "focus":
                        self.p.refused = True
                    elif k == "stop":
                        self.p.cancelled = True
                    elif k == "late":
                        self.p.t += .9
                    elif k == "worker":
                        self.p.alive = False
                    else:
                        self.p.point = (99, 11)
                    return reply
                self.p.reserve = reserve
                with self.assertRaises(Stop):
                    self.send()
                self.assertIn(("reserve", "MOUSE_LEFT"), self.p.events)
                self.assertNotIn(("down", "MOUSE_LEFT"), self.p.events)
                self.assertFalse(self.p.held or self.p.ledger)

    def test_failed_release_retains_emergency_coverage(self):
        self.p.fail_up = True
        with self.assertRaises(Stop):
            self.send()
        self.assertEqual(self.p.ledger, {"MOUSE_LEFT"})
        self.assertEqual(self.p.events[-1], ("up", "MOUSE_LEFT"))

    def test_arrival_cannot_switch_identity_or_credit_another_quest(self):
        for change in (dict(epoch=5), dict(actor=7), dict(quest=42), dict(done=1),
                       dict(finished=17), dict(character=42), dict(objective=17)):
            with self.subTest(change=change):
                self.setUp()
                self.send()
                self.p.read = lambda: sample(self.p.frame, zone=656, position=(50., 0., 20.), **change)
                with self.assertRaises(Stop):
                    self.trip.arrive()
                self.assertFalse(self.p.held or self.p.ledger)
                self.assertEqual(self.p.events.count(("down", "MOUSE_LEFT")), 1)
