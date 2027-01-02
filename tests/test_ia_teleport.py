"""Adversarial one-click and post-loading tests with a fake clock and input ledger."""

from dataclasses import replace
from itertools import chain, repeat
import unittest
from unittest.mock import Mock, patch

from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import InvalidFrame
from rift_taxi.ia.prompt import recognize
from rift_taxi.ia.teleport import Crossing
from test_ia_driver import Plant
from test_ia_guard import sample
from test_ia_prompt import highlight, words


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

    def light_button(self):
        """Change the actual picture only after the pointer reaches Teleport."""
        self.picture, self.lit, active = highlight()
        self.p.question = lambda point=None: self.lit if self.p.point == self.offer.point else self.picture
        return active

    def test_enlarged_button_is_recognized_again_before_any_reservation(self):
        active = self.light_button()
        def reread(layout, picture, *, hover):
            self.assertEqual((layout, picture, hover), (self.p.layout, self.lit, self.offer.words[-2]))
            self.assertEqual(self.p.events, [("point", self.offer.point)])
            return active
        with patch("rift_taxi.ia.teleport.read_words", side_effect=reread) as reader:
            self.send()
        reader.assert_called_once()
        self.assertTrue(self.trip.hover_verified)
        self.assertEqual([e[0] for e in self.p.events], ["point", "reserve", "down", "up", "clear"])
        self.assertFalse(self.p.held or self.p.ledger)

    def test_first_repaint_cannot_supply_the_hover_reading_or_spend_a_zero(self):
        # The first publication after the move can coincide with a font
        # transition. A modelled blend can qualify for a reread despite
        # lacking legible text. Wait through a second update without
        # reserving a button, and keep checking the original counter.
        for progress in (False, True):
            with self.subTest(progress=progress):
                self.setUp()
                active = self.light_button()
                blend = bytes((a+9*b)//10 for a, b in zip(self.picture, self.lit))
                self.assertTrue(self.offer.can_read_hover(self.picture, blend))
                def panel(point=None):
                    if self.p.point != self.offer.point:
                        return self.picture
                    return blend if self.p.t < 1.2 else self.lit
                self.p.question = panel
                if progress:
                    def tick():
                        n = int((self.p.t-1)*10)
                        self.p.frame = sample(self.start, n, done=int(n >= 2))
                    self.p.hook = tick
                with patch("rift_taxi.ia.teleport.read_words", return_value=active) as reader:
                    if progress:
                        with self.assertRaisesRegex(Stop, "zero"):
                            self.send()
                        reader.assert_not_called()
                        self.assertEqual(self.p.events, [("point", self.offer.point)])
                    else:
                        self.send()
                        reader.assert_called_once()
                        self.assertIs(reader.call_args.args[1], self.lit)
                        self.assertTrue(self.trip.clicked and self.trip.hover_verified)
                self.assertFalse(self.p.held or self.p.ledger)

    def test_hover_never_repairs_an_unrelated_or_preexisting_change(self):
        for changed in ("before", "title", "ignore", "blank", "short"):
            with self.subTest(changed=changed):
                self.setUp()
                active = self.light_button()
                if changed == "before":
                    self.p.question = lambda point=None: self.lit
                elif changed in ("title", "ignore"):
                    word = self.offer.words[0 if changed == "title" else -1]
                    ink = bytearray(self.lit)
                    for row in range(word.y, word.y+word.h):
                        start = row*520+word.x
                        ink[start:start+word.w] = bytes(word.w)
                    self.lit = bytes(ink)
                else:
                    self.lit = bytes(len(self.lit)) if changed == "blank" else self.lit[:-1]
                with patch("rift_taxi.ia.teleport.read_words", return_value=active) as reader:
                    with self.assertRaises(Stop):
                        self.send()
                    reader.assert_not_called()
                self.assertFalse(self.trip.attempted or self.p.held or self.p.ledger)

    def test_hover_recheck_cannot_spend_an_old_zero_or_change_the_question(self):
        for failure in ("label", "swap", "title", "progress", "stop", "cursor", "worker", "late",
                        "changed-during-ocr", "changed-after-reserve"):
            with self.subTest(failure=failure):
                self.setUp()
                active = self.light_button()
                reserve = self.p.reserve
                def replace_after_reserve(key):
                    ack = reserve(key)
                    self.lit = self.picture
                    return ack
                def reread(*args, **kwargs):
                    if failure == "label":
                        return words(left="Telepart")
                    if failure == "swap":
                        return words(left="Ignore", right="Teleport")
                    if failure == "title":
                        return words("Your Adventure in Morban awaits!")
                    if failure == "progress":
                        self.p.hook = lambda: None
                        self.p.frame = sample(self.p.frame, done=1)
                    if failure == "stop":
                        self.p.cancelled = True
                    if failure == "cursor":
                        self.p.point = (33, 55)
                    if failure == "worker":
                        self.p.alive = False
                    if failure == "late":
                        self.p.t = 362.
                    if failure == "changed-during-ocr":
                        self.lit = self.picture
                    if failure == "changed-after-reserve":
                        self.p.reserve = replace_after_reserve
                    return active
                with patch("rift_taxi.ia.teleport.read_words", side_effect=reread) as reader:
                    with self.assertRaises(Stop):
                        self.send()
                    reader.assert_called_once()
                self.assertEqual(("reserve", "MOUSE_LEFT") in self.p.events,
                                 failure == "changed-after-reserve")
                self.assertFalse(self.trip.attempted or self.p.held or self.p.ledger)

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
        ended = self.p.t
        with self.assertRaisesRegex(Stop, "unused"):
            self.trip.arrive()
        self.assertEqual(ended, self.p.t)

    def test_shared_progress_after_release_can_only_establish_location(self):
        """Keep the first lost zero through loading, even after a counter reset.

        The old scene can repaint before the loading gap. No later zero,
        delayed second sample or advancing group can grant a new start.
        The destination still needs two consecutive, stationary samples.
        """
        for change in (dict(done=1), dict(other_objectives_clear=False)):
            with self.subTest(change=change):
                self.setUp()
                self.send()
                advanced = sample(self.p.frame, **change)
                landing = replace(self.p.frame, zone=656, position=(50., 0., 20.))
                final = sample(landing, 5)
                reads = iter([advanced, sample(landing, 2), InvalidFrame("loading"),
                              sample(landing, 3), sample(landing, 3), sample(landing, 4), final])
                def read():
                    item = next(reads)
                    if isinstance(item, InvalidFrame):
                        raise item
                    return item
                self.p.read = read
                with self.assertRaisesRegex(Stop, "fresh"):
                    self.trip.arrive()
                self.assertEqual(self.trip.lost_zero, advanced)
                self.assertEqual(self.trip.prior, sample(landing, 3))
                self.assertEqual(self.trip.landing, sample(landing, 4))
                self.assertEqual(next(reads), final)
                self.assertFalse(self.p.held or self.p.ledger)
                self.assertEqual(self.p.events.count(("down", "MOUSE_LEFT")), 1)

    def test_health_loss_after_release_never_repeats_travel(self):
        self.send()
        before = list(self.p.events)
        self.p.read = Mock(return_value=sample(self.p.frame, health=0, zone=656))
        with self.assertRaisesRegex(Stop, "Graveyard"):
            self.trip.arrive()
        self.assertEqual(before, self.p.events)
        self.assertIsNone(self.trip.landing)
        with self.assertRaises(Stop):
            self.trip.arrive()

    def test_progress_cannot_hide_a_replacement_or_supply_a_missing_pair(self):
        """Arrival reporting is held to the same identity, health and clock limits."""
        for change in (dict(epoch=5), dict(actor=7), dict(quest=42), dict(objective=17),
                       dict(total=10), dict(done=None), dict(other_objectives_clear=None),
                       dict(health=0), dict(finished=9), dict(character=42), None):
            with self.subTest(change=change):
                self.setUp()
                self.send()
                first = replace(self.p.frame, zone=656, position=(50., 0., 20.), done=1)
                # A duplicate is a timeout, even when its coordinates look convincing.
                following = sample(first, **change) if change else first
                self.p.read = Mock(side_effect=chain([first], repeat(following)))
                with self.assertRaises(Stop):
                    self.trip.arrive()
                self.assertIsNone(self.trip.landing)
                self.assertFalse(self.p.held or self.p.ledger)

    def test_refuse_foreign_identity_combat_and_group_progress(self):
        for change in (dict(actor=7), dict(epoch=5), dict(character=42), dict(flags=1),
                       dict(flags=2), dict(flags=8), dict(done=1), dict(objective=17),
                       dict(zone=7), dict(position=(1., 2., 3.)), dict(other_objectives_clear=False)):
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
                       dict(finished=17), dict(character=42), dict(objective=17),
                       dict(other_objectives_clear=False)):
            with self.subTest(change=change):
                self.setUp()
                self.send()
                self.p.read = lambda: sample(self.p.frame, zone=656, position=(50., 0., 20.), **change)
                with self.assertRaises(Stop):
                    self.trip.arrive()
                self.assertFalse(self.p.held or self.p.ledger)
                self.assertEqual(self.p.events.count(("down", "MOUSE_LEFT")), 1)
