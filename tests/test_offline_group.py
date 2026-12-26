"""Only fabricated observations and synthetic target labels are used here."""
from dataclasses import replace
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.journey_safety import HealthSample
from rift_taxi.offline_group import Attacker, GroupFrame, OfflineGroup


ORIGIN = (0,1,0)
MEMBERS = tuple(Attacker(str(i), (0,1,i/2), True, True) for i in range(1,7))


def frame(n, members=MEMBERS, ready=True, confirmed=0, released=0):
    return GroupFrame(n/20, "wave", members, ready, confirmed, released)


def step(group, observation, *, area=None, **flags):
    health = HealthSample(observation.tick, "actor", 85,100,True,False,True,True,True,False,True)
    return group.update(replace(health, **flags), observation, origin=ORIGIN, **(area or {}))


class OfflineGroupTests(unittest.TestCase):
    def test_three_strikes_require_distinct_observed_survivors(self):
        group = OfflineGroup("actor", "wave")
        selected = []
        for n in range(85):
            count = group.strikes
            members = MEMBERS[2*count:] if count < 3 else MEMBERS
            result = step(group, frame(n, members[::-1], n%20 == 0, count, count),
                          current=95-n//3)
            if result:
                selected.append((n, result))
        self.assertEqual(selected, [(0,("1","2")), (20,("3","4")), (40,("5","6"))])
        self.assertEqual(group.strikes, 3)

    def test_time_alone_is_never_confirmation_release_or_cooldown(self):
        for fault in ("confirmation","release","cooldown","not-ready"):
            with self.subTest(fault=fault):
                group = OfflineGroup("actor","wave")
                self.assertEqual(step(group,frame(0)), ("1","2"))
                for n in range(1,42):
                    ready = fault == "cooldown" or (n > 1 and fault != "not-ready")
                    f = frame(n, MEMBERS[2:], ready, int(fault!="confirmation"), int(fault!="release"))
                    self.assertEqual(step(group,f), ())
                self.assertEqual(group.strikes,1)

    def test_no_early_repeat_even_with_both_acknowledgments(self):
        group = OfflineGroup("actor","wave")
        step(group,frame(0))
        for n in range(1,20):
            self.assertEqual(step(group,frame(n,MEMBERS[2:],n!=1,1,1)),())
        self.assertEqual(step(group,frame(20,MEMBERS[2:],True,1,1)), ("3","4"))

    def test_new_replayed_or_missing_tokens_cannot_refill_roster(self):
        group = OfflineGroup("actor","wave")
        self.assertEqual(step(group,frame(0,MEMBERS[:4])),("1","2"))
        step(group,frame(1,MEMBERS[3:],False,1,1))
        for n in range(2,20):
            step(group,frame(n,MEMBERS,False,1,1))
        # 1 and 2 were selected, 3 disappeared, 5 and 6 were never admitted.
        self.assertEqual(step(group,frame(20,MEMBERS,True,1,1)),("4",))

    def test_selection_obeys_verified_reach_area_and_current_target(self):
        members = (replace(MEMBERS[0],verified=False), replace(MEMBERS[1],in_reach=False),
                   replace(MEMBERS[2],xyz=(0,5.01,0)), MEMBERS[3], MEMBERS[4], MEMBERS[5])
        group = OfflineGroup("actor","wave")
        area = dict(center=ORIGIN, radius=2)
        self.assertEqual(step(group,frame(0,members),area=area,target=False),())
        self.assertEqual(step(group,frame(1,members),area=area),("4",))
        with self.assertRaisesRegex(TraceError,"area-changed"):
            step(group,frame(2,members))

    def test_one_hostile_cannot_trigger_group_mode(self):
        group = OfflineGroup("actor","wave")
        self.assertEqual(step(group,frame(0,MEMBERS[:1])),())
        self.assertEqual(step(group,frame(1,tuple(replace(a,verified=False) for a in MEMBERS))),())
        self.assertEqual(group.strikes,0)

    def test_bound_late_solo_cannot_select_an_unknown_or_second_target(self):
        solo = replace(MEMBERS[0], token="wave-0")
        for invalid in (True, "", "other-0", "wave-1"):
            with self.assertRaises(TraceError):
                OfflineGroup("actor","wave",_late_solo=invalid)
        for roster in ((), MEMBERS[:1], (solo,MEMBERS[0]), (replace(solo, verified=False),)):
            group = OfflineGroup("actor","wave",_late_solo=solo.token)
            self.assertEqual(step(group,frame(0,(solo,),False)),())
            with self.assertRaisesRegex(TraceError,"invalid-late-solo"):
                step(group,frame(1,roster))
            with self.assertRaises(TraceError):
                step(group,frame(2,(solo,)))
            self.assertEqual(group.strikes,0)
        group = OfflineGroup("actor","wave",_late_solo=solo.token)
        self.assertEqual(step(group,frame(0,(replace(solo,in_reach=False),))),())
        self.assertEqual(step(group,frame(1,(solo,))),("wave-0",))
        for n in range(2,25):
            self.assertEqual(step(group,frame(n,(solo,),n>2,1,1)),())
        self.assertEqual(group.strikes,1)

    def test_fault_evidence_is_terminal(self):
        for fault in (dict(dead=True),dict(stop=True),dict(identity="other"),dict(fresh=False),
                      dict(released=False),dict(maximum=200)):
            with self.subTest(fault=fault):
                group = OfflineGroup("actor","wave")
                step(group,frame(0))
                with self.assertRaises(TraceError):
                    step(group,frame(1),**fault)
                with self.assertRaises(TraceError):
                    step(group,frame(2))
                self.assertEqual(group.strikes,1)

    def test_cross_tick_group_cannot_be_combined_with_fresh_health(self):
        group = OfflineGroup("actor","wave")
        with self.assertRaisesRegex(TraceError,"invalid-group-frame"):
            step(group,frame(0),tick=.05)
        with self.assertRaises(TraceError):
            step(group,frame(2))
        self.assertEqual(group.strikes,0)

    def test_persistent_pressure_never_gets_a_timer_based_repeat(self):
        group = OfflineGroup("actor","wave")
        step(group,frame(0))
        for n in range(1,240):
            self.assertEqual(step(group,frame(n,ready=n>=20,released=1)),())
        with self.assertRaisesRegex(TraceError,"recovery-timeout"):
            step(group,frame(240,confirmed=1,released=1))
        self.assertEqual(group.strikes,1)

    def test_stale_or_invalid_confirmation_is_terminal(self):
        for invalid in (frame(0),frame(4),frame(1,confirmed=2),frame(1,released=True),
                        replace(frame(1),encounter_id="other"),
                        frame(1,MEMBERS[:1]*2),frame(1,MEMBERS*2),
                        frame(1,(replace(MEMBERS[0],verified=1),))):
            with self.subTest(invalid=invalid):
                group = OfflineGroup("actor","wave")
                step(group,frame(0))
                with self.assertRaises(TraceError):
                    step(group,invalid)
                self.assertEqual(group.strikes,1)
        group = OfflineGroup("actor","wave")
        step(group,frame(0))
        step(group,frame(1,MEMBERS[2:],False,1,1))
        with self.assertRaises(TraceError):
            step(group,frame(2,MEMBERS[2:],False,0,1))
