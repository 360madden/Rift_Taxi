"""Observation faults in the second offline Instant Adventure.

Independent synthetic rows exercise interruption, delayed responses and
actor/object binding. No planner, private survey, game or I/O is required.
"""
import unittest

from rift_taxi.adventure_signal import SignalParticipant


class SignalTests(unittest.TestCase):
    def setUp(self):
        marker = dict(id="cache-1", zoneId="west", xyz=[30,900,30])
        task = dict(id="supplies", name="Supplies", done=0, total=2,
                    complete=False, markers=[marker])
        self.quest = dict(id="signal", name="Signal", domain="instant", complete=False,
                          failed=False, objectives=[task])
        self.frame = dict(zoneId="west", xyz=[30,900,30], alive=True,
                          instance=False, combat=False, quest=self.quest)
        self.obj = dict(marker, usable=True)
        self.actor = SignalParticipant("west")

    def step(self, t, *, released=True, **changes):
        return self.actor.step(dict(self.frame,time=t,**changes), self.obj, released=released)

    def test_one_request_then_wait_for_credit_even_if_cache_disappears(self):
        self.assertEqual(self.step(0, released=False)["action"], "release")
        self.assertEqual(self.step(1)["action"], "interact")
        self.assertEqual(self.step(2)["action"], "wait")
        self.obj = None
        self.assertEqual(self.step(3)["state"], "awaiting-progress")
        self.assertEqual(self.step(4)["action"], "wait")
        self.assertEqual(self.quest["objectives"][0]["done"], 0)

    def test_refuse_wrong_object_or_feed_at_the_correct_position(self):
        original = self.obj
        for change in (dict(zoneId="east"),dict(id="cache-2"),dict(usable=False),dict(xyz=[31,900,30])):
            self.actor = SignalParticipant("west")
            self.obj = dict(original, **change)
            self.assertEqual(self.step(0)["action"], "wait")
        self.obj = original
        self.actor = SignalParticipant("west")
        self.assertEqual(self.step(0, combat=True)["action"], "wait")
        self.assertEqual(self.step(7)["action"], "wait")
        self.assertEqual(self.step(8, instance=True)["action"], "wait")
        self.assertEqual(self.step(9, quest=dict(self.quest,domain="regular"))["action"], "wait")
        self.assertEqual(self.step(10, quest=dict(self.quest,id="other"))["action"], "wait")
        self.assertEqual(self.step(11, alive=False)["action"], "wait")

    def test_premature_quest_flag_cannot_finish_the_chain(self):
        self.quest["complete"] = True
        self.assertEqual(self.step(0)["state"], "hold")

    def test_only_explicit_release_permits_using_an_object(self):
        for value in (1, "yes", None, False):
            with self.subTest(value=value):
                self.actor = SignalParticipant("west")
                self.assertEqual(self.step(0, released=value)["action"],"release")

    def test_lost_acknowledgement_stops_without_reusing_the_object(self):
        self.assertEqual(self.step(0)["action"], "interact")
        for t in (1,2,3,4,5):
            self.assertEqual(self.step(t)["state"], "awaiting-progress")
        self.assertEqual(self.step(6)["state"], "hold")
        self.assertEqual(self.step(7)["action"], "wait")

    def test_old_count_cannot_reopen_a_collected_cache(self):
        self.assertEqual(self.step(0)["action"], "interact")
        task = self.quest["objectives"][0]
        second = dict(task, done=1, markers=[dict(task["markers"][0],id="cache-2")])
        self.obj = dict(self.obj,id="cache-2")
        self.assertEqual(self.step(1, quest=dict(self.quest,objectives=[second]))["action"], "interact")
        self.obj = dict(self.obj,id="cache-1")
        self.assertEqual(self.step(2)["state"], "hold")

    def test_same_zone_as_marker_is_insufficient_after_actor_changes_zone(self):
        self.assertEqual(self.step(0, combat=True)["action"], "wait")
        task = self.quest["objectives"][0]
        other = dict(task, markers=[dict(task["markers"][0],zoneId="east")])
        self.obj = dict(self.obj,zoneId="east")
        feed = dict(zoneId="east", quest=dict(self.quest,objectives=[other]))
        self.assertEqual(self.step(1, **feed)["action"], "wait")
        self.assertEqual(self.step(2, **feed)["action"], "wait")
