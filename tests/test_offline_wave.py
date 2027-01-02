"""Fabricated released observations for overlapping offline encounters."""
from dataclasses import replace
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.journey_safety import HealthSample
from rift_taxi.offline_wave import WaveRoute
from rift_taxi.saved_route import CombatFrame


ORIGIN = (0., 1., 0.)


def make_wave(**kwargs):
    start = dict(name="Origin", xyz=list(ORIGIN), action="travel", radius=None, kind="guide")
    end = dict(start, name="End", xyz=[0.,1.,12.], kind="destination")
    return WaveRoute(dict(schema="taxi.route-plan/1", name="Group route", zone="Field", mapId="test",
                          mapSha256=None, intent="travel_and_defend", axisOrder=["x","y","z"],
                          upAxis="y", requiresFreshQualification=True, executionEligible=False,
                          points=[start,end]), "actor", **kwargs)


def step(route, n, *, fighting=True, xyz=ORIGIN, **flags):
    sample = HealthSample(n/20, "actor", 85 if fighting else 100, 100, fighting, False,
                          fighting, True, fighting, False, True)
    frame = CombatFrame(xyz, True, True) if fighting else CombatFrame(area_clear=True)
    return route.update(xyz, 0, replace(sample, **flags), frame)


class WaveRouteTests(unittest.TestCase):
    def test_live_count_uses_unique_encounters_and_retains_unconfirmed_survivors(self):
        route = make_wave()
        route.observe_wave("first",ORIGIN,3,True)
        route.observe_wave("second",ORIGIN,2,False)
        self.assertEqual(route.live_count(["first","second","first","missing"]),5)
        self.assertEqual(route.live_count([]),0)
        step(route,0)
        self.assertEqual(route.live_count("first"),1)
        self.assertEqual(route.live_count({"second"}),2)
        for n in range(1,42):
            step(route,n)
        self.assertEqual(route.live_count({"first"}),0)
        self.assertEqual(route.live_count({"second"}),2)
        self.assertEqual(route.live_count(("second","first")),route.survivors)

    def test_repeated_stand_prioritizes_two_recipients_on_the_existing_clock(self):
        for initial,extra,order in ((5,2,["new","old"]),(6,2,["new","old"]),(6,1,["old","new"])):
            route = make_wave(recovery=True,emergency=True,last_stand=True,
                              reinforce=True,repeated=True)
            route.observe_wave("old",ORIGIN,initial,True)
            hits = []
            for n in range(82):
                if n == 55:
                    route.observe_wave("new",ORIGIN,extra,True)
                result = step(route,n,current=62-n//10)
                if result.ability and n >= 50:
                    hits.append((n,route.hit["encounter"]))
                    self.assertEqual(route.live_count([hits[-1][1]]),0)
                self.assertEqual(result.motion.state,"holding")
            self.assertEqual(hits,list(zip((61,81),order)))
            self.assertEqual(route.survivors,0)

    def test_equal_priorities_keep_arrival_order_even_when_the_strike_will_fail(self):
        route = make_wave(recovery=True,emergency=True,last_stand=True,
                          reinforce=True,repeated=True)
        route.observe_wave("initial",ORIGIN,4,True)
        for n in range(62):
            if n == 42:
                route.observe_wave("untouched",ORIGIN,2,False)
            if n == 55:
                route.observe_wave("another",ORIGIN,2,True)
            step(route,n,current=62-n//10)
        self.assertEqual(route.hit["encounter"],"untouched")
        self.assertEqual(route.live_count(["untouched","another"]),4)
        result = step(route,62,current=56)
        self.assertEqual(result.motion.reason,"last-stand-no-progress")
        self.assertIsNone(result.ability)

    def _repeated(self, repeated=True, *, prolonged=False):
        route = make_wave(recovery=True,emergency=True,last_stand=True,
                          reinforce=True,repeated=repeated,prolonged=prolonged)
        route.observe_wave("first",ORIGIN,4,True)
        for n in range(51):
            step(route,n,current=62-n//10)
        self.assertEqual(route.last_stand_request["remaining"],0)
        return route

    def test_four_pairs_share_the_original_clock_and_need_actual_clear(self):
        self._check_late_waves((2,2,2,2))

    def test_mixed_late_sizes_need_one_cast_each_on_the_same_clock(self):
        for sizes in ((1,2,1,2),(2,1,2,1),(1,1,1,1)):
            with self.subTest(sizes=sizes):
                self._check_late_waves(sizes)

    def _check_late_waves(self, sizes):
        route = self._repeated()
        deadline = route.last_stand_request["deadline"]
        self.assertEqual(deadline,8.)
        casts = []
        for n in range(51,137):
            arrival = n in (55,75,95,115)
            if arrival:
                count = sizes[len(casts)]
                route.observe_wave(str(n),ORIGIN,count,True)
                expected = {f"{n}-{i}" for i in range(count)}
                self.assertEqual(set(route.members),expected)
            result = step(route,n,current=62-n//10)
            self.assertTrue(route.last_stand_active)
            self.assertEqual(result.motion.state,"holding")
            self.assertIsNone(route.emergency_request)
            self.assertIsNone(route.recovery_request)
            self.assertEqual(bool(route.reinforcement_admitted),arrival)
            if arrival:
                event = route.reinforcement_admitted
                self.assertEqual(event["ordinal"],(n-55)//20+1)
                self.assertEqual((event["count"],event["remaining"]),(count,count))
                self.assertEqual(event["deadline"],deadline)
                self.assertGreater(event["reserve"],25)
                self.assertIsNone(result.ability)
            if result.ability:
                casts.append(n)
                self.assertEqual(set(route.hit["targets"]),expected)
                self.assertEqual(route.hit["remaining"],0)
                route.observe_wave(route.hit["encounter"],ORIGIN,count,True)
                self.assertEqual(route.survivors,0)
        self.assertEqual(casts,[61,81,101,121])
        self.assertEqual(route.guard.hold_deadline,12.)
        self.assertEqual(step(route,137,current=49,fighting=False).motion.state,"holding")
        self.assertFalse(route.last_stand_active)

    def test_late_solo_needs_a_live_repeated_stand_and_valid_frame(self):
        with self.assertRaisesRegex(TraceError,"invalid-wave"):
            self._repeated(False).observe_wave("solo",ORIGIN,1,True)
        route = make_wave(recovery=True,emergency=True,last_stand=True,
                          reinforce=True,repeated=True)
        route.observe_wave("solo",ORIGIN,1,True)
        self.assertEqual(step(route,0).motion.state,"stopped")
        for fault,reason in ((dict(fresh=False),"stale-feed"),(dict(stop=True),"stop-requested"),
                             (dict(released=False),"release-failed"),(dict(target=False),"last-stand-target"),
                             (dict(current=26),"last-stand-damage-rate")):
            route = self._repeated()
            route.observe_wave("solo",ORIGIN,1,True)
            result = step(route,51,**dict({"current":57},**fault))
            self.assertEqual(result.motion.reason,reason)
            self.assertIsNone(result.ability)
            self.assertIsNone(route.reinforcement_admitted)
            self.assertEqual(route.survivors,1)

    def test_late_solo_after_clear_or_too_early_for_progress_is_a_latched_stop(self):
        for case in ("clear","simultaneous","no-progress","unconfirmed"):
            route = self._repeated()
            if case == "clear":
                step(route,51,fighting=False,current=57)
            else:
                route.observe_wave("first-late",ORIGIN,1,case!="unconfirmed")
                if case != "simultaneous":
                    step(route,51,current=57)
            if case == "unconfirmed":
                for n in range(52,62):
                    result = step(route,n,current=57)
                self.assertTrue(result.ability)
                self.assertEqual(route.survivors,1)
                n = 62
            else:
                route.observe_wave("another",ORIGIN,1,True)
                n = 51 if case == "simultaneous" else 52
            result = step(route,n,current=57)
            self.assertEqual(result.motion.state,"stopped",case)
            self.assertIsNone(result.ability)
            self.assertIsNone(route.reinforcement_admitted)
            self.assertGreater(route.survivors,0)
            self.assertIs(step(route,n+1,fighting=False),result)

    def test_solo_during_extended_rest_stays_visible_and_cannot_rearm(self):
        route = self._repeated(prolonged=True)
        for n in range(51,162):
            step(route,n,fighting=False,current=57 if n<161 else 67)
        self.assertTrue(route.rest_only)
        route.observe_wave("late",ORIGIN,1,True)
        result = step(route,162,current=67)
        self.assertEqual(result.motion.reason,"rest-interrupted")
        self.assertEqual(set(route.members),{"late-0"})
        self.assertIsNone(route.reinforcement_admitted)
        self.assertIsNone(result.ability)
        self.assertIs(step(route,163,fighting=False),result)

    def test_repeated_solo_needs_observed_hostile_not_just_a_ready_flag(self):
        route = self._repeated()
        route.observe_wave("late",ORIGIN,1,True)
        sample = HealthSample(51/20,"actor",57,100,True,False,True,True,True,False,True)
        result = route.update(ORIGIN,0,sample,CombatFrame(in_reach=True,ready=True))
        self.assertEqual(result.motion.reason,"last-stand-target")
        self.assertIsNone(result.ability)
        self.assertIsNone(route.reinforcement_admitted)

    def test_nonuniform_arrival_cannot_reopen_an_expired_empty_roster(self):
        for arrival in (57,58):
            for clear in (False,True):
                route = self._repeated()
                # Last strike at 2.05, so 2.85 is the last residual frame.
                for n in range(51,arrival):
                    step(route,n,current=57)
                if not clear:
                    route.observe_wave("solo",ORIGIN,1,True)
                result = step(route,arrival,current=57,fighting=not clear)
                if arrival == 57:
                    self.assertEqual(result.motion.state,"holding")
                    self.assertEqual(bool(route.reinforcement_admitted),not clear)
                else:
                    self.assertEqual(result.motion.reason,"last-stand-expired")
                    self.assertIsNone(route.reinforcement_admitted)
                    self.assertIs(step(route,59,fighting=False),result)
                self.assertIsNone(result.ability)

    def test_clear_requires_a_positive_observation_before_rest_or_resume(self):
        route = self._repeated()
        quiet = HealthSample(51/20,"actor",100,100,False,False,False,True,False,False,True)
        result = route.update(ORIGIN,0,quiet,CombatFrame())
        self.assertEqual(result.motion.reason,"area-unconfirmed")
        self.assertIs(step(route,52,fighting=False),result)
        self.assertFalse(result.motion.forward)

    def test_no_strike_on_missing_or_contradictory_position_at_cooldown(self):
        for late in (False,True):
            for position in (None,(0.,50.,0.)):
                route = self._repeated() if late else make_wave()
                route.observe_wave("foes",ORIGIN,2 if late else 4,True)
                due = 61 if late else 20
                for n in range(51 if late else 0,due):
                    step(route,n,current=57)
                sample = HealthSample(due/20,"actor",57,100,True,False,True,True,True,False,True)
                result = route.update(ORIGIN,0,sample,CombatFrame(position,True,True))
                self.assertEqual(result.motion.reason,"last-stand-target" if late else "invalid-target")
                self.assertIsNone(result.ability)
                self.assertIsNone(route.hit)
                self.assertEqual(route.survivors,2)
                self.assertIs(step(route,due+1,current=57),result)

    def test_off_phase_damage_on_the_opening_frame_cannot_erase_prior_cadence(self):
        route = make_wave(recovery=True,emergency=True,last_stand=True,
                          reinforce=True,repeated=True)
        route.observe_wave("first",ORIGIN,6,True)
        for n in range(49):
            step(route,n,current=62-n//10)
        self.assertTrue(route.emergency_active)
        result = step(route,49,current=56)
        self.assertEqual(result.motion.reason,"last-stand-damage-rate")
        self.assertIsNone(route.last_stand_request)
        self.assertIsNone(result.ability)

    def test_unearned_disabled_or_fifth_reinforcement_stops_before_an_action(self):
        with self.assertRaises(TraceError):
            make_wave(repeated=True)
        for repeated,arrivals in ((False,[55,75]),(True,[55,56]),(True,[55,75,95,115,135])):
            route = self._repeated(repeated)
            for n in range(51,arrivals[-1]+1):
                if n in arrivals:
                    route.observe_wave(str(n),ORIGIN,2,True)
                result = step(route,n,current=62-n//10)
            self.assertEqual(result.motion.reason,"last-stand-reinforced")
            self.assertIsNone(route.reinforcement_admitted)
            self.assertIsNone(result.ability)

    def test_repeated_projection_tracks_real_pulses_and_refuses_faster_losses(self):
        for n,hp in ((56,56),(60,52),(61,56)):
            route = self._repeated()
            for i in range(51,n):
                if i==55:
                    route.observe_wave("late",ORIGIN,2,True)
                step(route,i,current=57)
                if i==55:
                    # 2.75s through 3.85s has two expected losses after the
                    # latest observed 2.50s pulse, plus one reserve pulse.
                    self.assertEqual(route.reinforcement_admitted["reserve"],57-3*4)
            result = step(route,n,current=hp)
            self.assertEqual(result.motion.reason,"last-stand-damage-rate")
            self.assertIsNone(result.ability)

    def _missed_shield(self, *counts, reinforce=False, hp=60):
        route = make_wave(recovery=True,emergency=True,last_stand=True,reinforce=reinforce)
        for i,count in enumerate(counts):
            route.observe_wave(str(i),ORIGIN,count,True)
        for n in range(30):
            step(route,n,current=max(hp,hp+2-n))
        self.assertTrue(route.emergency_active or not route.survivors)
        return route

    def test_late_pair_must_fit_original_deadline_and_existing_strikes(self):
        route = self._missed_shield(6,reinforce=True)
        step(route,30,current=57)
        deadline = route.last_stand_request["deadline"]
        casts = []
        for n in range(31,79):
            if n in (35,36):
                route.observe_wave("pair", ORIGIN,2,True)
            result = step(route,n,current=57)
            self.assertEqual(result.motion.state,"holding")
            self.assertIsNone(route.emergency_request)
            self.assertIsNone(route.last_stand_request)
            if result.ability:
                casts.append((n,route.hit["encounter"]))
            if n==35:
                event = route.reinforcement_admitted
                self.assertEqual(event["encounter"],"pair")
                self.assertEqual((event["count"],event["remaining"]),(2,4))
                self.assertEqual(event["deadline"],deadline)
                self.assertGreater(event["reserve"],25)
                self.assertIsNone(result.ability)
            else:
                self.assertIsNone(route.reinforcement_admitted)
        self.assertEqual(casts,[(43,"0"),(63,"pair")])
        self.assertEqual(route.survivors,0)
        self.assertEqual(route.guard.hold_deadline,12.)
        self.assertEqual(step(route,79,fighting=False,current=57).motion.state,"holding")
        self.assertFalse(route.last_stand_active)

    def test_equal_projected_floor_is_rejected_immediately(self):
        route = self._missed_shield(6,reinforce=True,hp=52)
        for n in range(30,35):
            step(route,n,current=49)
        route.observe_wave("pair",ORIGIN,2,True)
        result = step(route,35,current=49)
        self.assertEqual(result.motion.reason,"last-stand-health")
        self.assertIsNone(route.reinforcement_admitted)
        self.assertIsNone(result.ability)
        self.assertIs(step(route,36,current=100),result)

    def test_late_wave_cannot_spend_stale_or_unreleased_observations(self):
        for fault,reason in ((dict(fresh=False),"stale-feed"),(dict(stop=True),"stop-requested"),
                             (dict(released=False),"release-failed"),(dict(target=False),"last-stand-target")):
            route = self._missed_shield(6,reinforce=True)
            step(route,30,current=57)
            route.observe_wave("new",ORIGIN,2,True)
            result = step(route,31,current=57,**fault)
            self.assertEqual(result.motion.reason,reason)
            self.assertIsNone(route.reinforcement_admitted)
            self.assertIsNone(result.ability)
            self.assertEqual(route.survivors,4)

    def test_reinforcement_only_once_and_never_out_of_range_or_oversized(self):
        with self.assertRaises(TraceError):
            make_wave(reinforce=True)
        for case in ("distant","oversized","simultaneous","second","late"):
            route = self._missed_shield(6,reinforce=True)
            for n in range(30,43 if case=="late" else 35):
                step(route,n,current=57)
            route.observe_wave("new",(6,1,0) if case=="distant" else ORIGIN,
                               3 if case=="oversized" else 2,True)
            if case=="second":
                step(route,35,current=57)
                self.assertTrue(route.reinforcement_admitted)
            if case in ("simultaneous","second"):
                route.observe_wave("excess",ORIGIN,2,True)
            n = 43 if case=="late" else 36 if case=="second" else 35
            result = step(route,n,current=57)
            self.assertEqual(result.motion.state,"stopped",case)
            self.assertIsNone(route.reinforcement_admitted)
            self.assertIsNone(result.ability)

    def test_last_stand_uses_only_ordinary_strikes_and_waits_for_observed_clear(self):
        route = self._missed_shield(6,2)
        self.assertIsNone(step(route,30,current=57).ability)
        self.assertEqual(route.last_stand_request["reason"],"emergency-health-loss")
        self.assertEqual(route.last_stand_request["remaining"],4)
        self.assertTrue(route.last_stand_active)
        self.assertFalse(route.emergency_active)
        casts = []
        for n in range(31,79):
            result = step(route,n,current=57)
            self.assertEqual(result.motion.state,"holding")
            self.assertIsNone(route.last_stand_request)
            self.assertIsNone(route.recovery_request)
            self.assertFalse(result.motion.forward or result.motion.turn_degrees)
            if result.ability:
                self.assertEqual(result.ability,"sweeping-strike")
                casts.append(n)
        self.assertEqual(casts,[43,63])
        self.assertEqual(route.survivors,0)
        self.assertEqual(route.guard.hold_deadline,12.)
        self.assertEqual(step(route,79,fighting=False,current=57).motion.state,"holding")
        self.assertFalse(route.last_stand_active)
        self.assertEqual(step(route,80).motion.reason,"last-stand-reengaged")

    def test_last_stand_rejects_excess_targets_and_low_margin(self):
        with self.assertRaises(TraceError):
            make_wave(recovery=True,last_stand=True)
        for counts,hp,reason in (((6,4),57,"last-stand-no-progress"),
                                 ((6,),36,"last-stand-health"),((4,),18,"danger-health")):
            route = self._missed_shield(*counts)
            result = step(route,30,current=hp)
            self.assertEqual(result.motion.reason,reason)
            self.assertIsNone(route.last_stand_request)
            self.assertIsNone(result.ability)

    def test_last_stand_stops_on_new_arrival_loss_of_release_or_accelerating_damage(self):
        for reason in ("last-stand-reinforced","last-stand-health","release-failed","stop-requested"):
            route = self._missed_shield(6)
            step(route,30,current=57)
            if reason == "last-stand-reinforced":
                route.observe_wave("extra",ORIGIN,2,True)
            result = step(route,31,current=42 if reason=="last-stand-health" else 57,
                          released=reason!="release-failed", stop=reason=="stop-requested")
            self.assertEqual(result.motion.reason,reason)
            self.assertIsNone(result.ability)
            self.assertIs(step(route,32),result)

    def test_residual_damage_alone_is_bounded_and_never_rearms(self):
        route = self._missed_shield(4)
        self.assertEqual(route.survivors,0)
        self.assertIsNone(step(route,30,current=57).ability)
        self.assertEqual(route.last_stand_request["remaining"],0)
        for n in range(31,41):
            result = step(route,n,current=57)
            self.assertIsNone(result.ability)
        self.assertEqual(result.motion.reason,"last-stand-expired")

    def test_last_stand_does_not_extend_missing_strike_readiness(self):
        route = self._missed_shield(6)
        step(route,30,current=57)
        for n in range(31,45):
            sample = HealthSample(n/20,"actor",57,100,True,False,True,True,False,False,True)
            result = route.update(ORIGIN,0,sample,CombatFrame(ORIGIN,True,False))
            self.assertIsNone(result.ability)
        self.assertEqual(result.motion.reason,"last-stand-no-progress")

    def test_opening_must_leave_a_released_frame_for_the_first_strike(self):
        for due,hp in ((43,57),(72,60)):
            route = self._missed_shield(6,2)
            for n in range(30,due):
                sample = HealthSample(n/20,"actor",60,100,True,False,True,True,False,False,True)
                route.update(ORIGIN,0,sample,CombatFrame(ORIGIN,True,n>=due-20))
            # Shield damage or expiry on the exact next cooldown. The
            # opening frame cannot itself strike or renew prior progress.
            self.assertAlmostEqual(route.last_cast+1.,due/20)
            self.assertGreater(route.survivors,0)
            result = step(route,due,current=hp)
            self.assertEqual(result.motion.reason,"last-stand-no-progress")
            self.assertIsNone(route.last_stand_request)
            self.assertIsNone(result.ability)
            self.assertIs(step(route,due+1,current=hp),result)

        route = self._missed_shield(6)
        for n in range(30,42):
            step(route,n,current=60)
        self.assertIsNone(step(route,42,current=57).ability)
        self.assertTrue(route.last_stand_active)
        self.assertTrue(step(route,43,current=57).ability)
        self.assertEqual(route.survivors,0)

    def test_unconfirmed_emergency_holds_keys_and_stops_on_further_damage(self):
        for count in (4,6):
            route = make_wave(recovery=True, emergency=True)
            route.observe_wave("first",ORIGIN,count,True)
            for n in range(23):
                result = step(route,n,current=max(60,62-n))
            self.assertTrue(route.emergency_active)
            self.assertEqual(route.emergency_request["reason"],"recovery-unconfirmed")
            self.assertIsNone(result.ability)
            self.assertFalse(result.motion.forward or result.motion.turn_degrees)
            self.assertTrue(step(route,23,current=60).ability)
            self.assertEqual(route.survivors,count-4)
            # A hit during residual combat matters even after the last target.
            result = step(route,24,current=59)
            self.assertEqual(result.motion.reason,"emergency-health-loss")
            self.assertIsNone(result.ability)

    def test_emergency_cannot_roll_forward_or_rearm_on_reinforcement(self):
        route = make_wave(recovery=True,emergency=True)
        route.observe_wave("first",ORIGIN,6,True)
        requests = []
        for n in range(73):
            if n in (25,50):
                route.observe_wave(str(n),ORIGIN,6,True)
            result = step(route,n,current=max(60,62-n))
            if route.emergency_request:
                requests.append(n)
        self.assertEqual(requests,[22])
        self.assertEqual(result.motion.reason,"emergency-expired")
        self.assertGreater(route.survivors,0)
        self.assertIsNone(result.ability)

    def test_depletion_can_finish_on_confirmed_progress_and_real_rest(self):
        route = make_wave(prolonged=True,recovery=True,emergency=True)
        for i,count in enumerate((6,6,4)):
            route.observe_wave(str(i),ORIGIN,count,True)
        for n in range(141):
            hp = 60 if n in (2,62) or n>=122 else 63 if n in (1,61,121) else 95
            result = step(route,n,current=hp)
            if n==122:
                self.assertEqual(route.emergency_request["reason"],"recovery-depleted")
                self.assertIsNone(result.ability)
        self.assertEqual(route.survivors,0)
        for n in range(141,181):
            step(route,n,current=60,fighting=False)
        self.assertFalse(route.rest_only)
        for n in range(181,211):
            result = step(route,n,current=70,fighting=False)
            self.assertTrue(route.rest_only)
            self.assertEqual(route.guard.hold_deadline,181/20+4)
            self.assertIsNone(result.ability)
        for n in range(211,251):
            self.assertEqual(step(route,n,fighting=False).motion.state,"holding")
        self.assertTrue(step(route,251,fighting=False).motion.forward)
        self.assertFalse(route.rest_only)

    def test_falling_health_preempts_a_due_strike_until_a_verified_response(self):
        route = make_wave(recovery=True)
        route.observe_wave("a",ORIGIN,6,True)
        for n in range(26):
            result = step(route,n,current=95 if n==25 else 66-3*(n//10))
            self.assertEqual(result.motion.state,"holding")
            self.assertEqual(bool(route.recovery_request),n==20)
            self.assertEqual(route.recovery_confirmed,n==25)
            self.assertEqual(bool(result.ability),n in (0,25))
            if n==20:
                self.assertEqual(route.recovery_request,dict(time=1.,before=60,maximum=100,charge=1))
                self.assertEqual(route.survivors,4)
            self.assertFalse(result.motion.forward or result.motion.turn_degrees)
        self.assertEqual(route.survivors,2)

    def test_weak_or_missing_response_stops_without_a_second_action(self):
        for response in (0,9):
            route = make_wave(recovery=True)
            route.observe_wave("a",ORIGIN,6,True)
            for n in range(23):
                result = step(route,n,current=62-n if n<=2 else 60+response)
                if n:
                    self.assertIsNone(result.ability)
            self.assertEqual(result.motion.reason,"recovery-unconfirmed")
            self.assertIs(step(route,23,current=100),result)
            self.assertFalse(route.recovery_confirmed)

    def test_repeated_damage_must_be_observed_before_request(self):
        route = make_wave(recovery=True)
        route.observe_wave("a",ORIGIN,6,True)
        for n in range(24):
            step(route,n,current=65 if n==0 else 59 if n<23 else 58)
            self.assertIsNone(route.recovery_request)
        self.assertIsNone(step(route,24,current=57).ability)
        self.assertTrue(route.recovery_request)

    def test_health_limits_and_terminal_gates_precede_requests(self):
        for fault,reason in ((dict(current=20),"danger-health"),(dict(stop=True),"stop-requested"),
                             (dict(fresh=False),"stale-feed"),(dict(dead=True),"dead"),
                             (dict(released=False),"release-failed")):
            route = make_wave(recovery=True)
            route.observe_wave("a",ORIGIN,6,True)
            step(route,0,current=66)
            step(route,1,current=63)
            result = step(route,2,**dict({"current":60},**fault))
            self.assertEqual(result.motion.reason,reason)
            self.assertIsNone(route.recovery_request)
            self.assertIsNone(result.ability)

    def test_recovery_is_opt_in_and_cannot_be_triggered_by_pressure_alone(self):
        route = make_wave()
        route.observe_wave("a",ORIGIN,6,True)
        for n in range(4):
            self.assertEqual(step(route,n,current=45-n*10).motion.state,"holding")
            self.assertIsNone(route.recovery_request)
        with self.assertRaises(TraceError):
            make_wave(recovery=1)
        route = make_wave(recovery=True)
        route.observe_wave("a",ORIGIN,6,True)
        for n in range(41):
            step(route,n,current=40)
            self.assertIsNone(route.recovery_request)

    def test_new_foes_cannot_restore_charges_or_bypass_cooldown(self):
        for last,reason in ((5,"recovery-cooldown"),(122,"recovery-depleted")):
            route = make_wave(recovery=True)
            charges = []
            for n in range(last+1):
                if n in (0,4,61,121):
                    route.observe_wave(str(n),ORIGIN,6,True)
                hp = 60 if n in (2,62,last) else 63 if n in (1,61,121,last-1) else 95
                result = step(route,n,current=hp)
                if route.recovery_request:
                    self.assertIsNone(result.ability)
                    charges.append(route.recovery_request["charge"])
            self.assertEqual(result.motion.reason,reason)
            self.assertIsNone(result.ability)
            self.assertEqual(charges,[1] if last==5 else [1,2])

    def test_long_fight_while_returning_keeps_all_active_followers_in_sync(self):
        for at_stop in (False,True):
            route = make_wave(prolonged=True, surface_profile=lambda g:g,
                              height_at=lambda x,z:1., validate_sweep=lambda a,b:None)
            # Interrupt either a moving span or its settled destination.
            for n in range(46):
                z = min(.3*n,11.9)
                result = step(route,n,xyz=(0.,1.,z),fighting=False)
                if not at_stop or result.motion.state == "settled":
                    break
            start = n+1
            origin = (0.,1.,z if at_stop else .3)
            landed = (1.,1.,origin[2])
            route.observe_wave("first",origin,2,True)
            for n in range(start,start+45):
                step(route,n,xyz=origin if n < start+2 else landed,fighting=n < start+3)
            self.assertEqual(route.rejoin_anchor,origin)
            for i in range(5):
                route.observe_wave(str(i),landed,6,True)
            for n in range(start+45,start+335):
                self.assertEqual(step(route,n,xyz=landed).motion.state,"holding")
            self.assertEqual(route.survivors,0)
            self.assertEqual(route.rejoin_anchor,origin)
            active = route.station_return if at_stop else route.follower.active
            self.assertIsNot(active,route.follower)
            self.assertEqual(active.safety.hold_deadline,route.guard.hold_deadline)
            if not at_stop:
                self.assertEqual(route.follower.safety.hold_deadline,route.guard.hold_deadline)

    def test_only_opted_in_progress_can_extend_the_original_hold(self):
        for prolonged in (False,True):
            route = make_wave(prolonged=prolonged)
            for i in range(5):
                route.observe_wave(str(i),ORIGIN,6,True)
            for n in range(281):
                result = step(route,n)
                if result.motion.state == "stopped":
                    break
                if n==220 and prolonged:
                    self.assertEqual(route.guard.hold_deadline,16.)
                    self.assertEqual(route.follower.safety.hold_deadline,16.)
                    for w in route._waves.values():
                        self.assertEqual(w.policy._guard.hold_deadline,16.)
            if not prolonged:
                self.assertEqual((n,result.motion.reason,route.extensions),(240,"recovery-timeout",0))
                continue
            self.assertEqual(route.survivors,0)
            self.assertEqual(route.extensions,7)
            for n in range(281,321):
                self.assertEqual(step(route,n,fighting=False).motion.state,"holding")
            self.assertTrue(step(route,321,fighting=False).motion.forward)
            self.assertIsNone(route.guard.hold_deadline)
            route.observe_wave("next",ORIGIN,2,True)
            step(route,322)
            self.assertAlmostEqual(route.guard.hold_deadline,322/20+12)

    def test_no_extensions_for_low_or_deteriorating_health(self):
        for initial, later in ((50,50),(85,84)):
            route = make_wave(prolonged=True)
            for i in range(5):
                route.observe_wave(str(i),ORIGIN,6,True)
            for n in range(241):
                result = step(route,n,current=initial if n==0 else later)
            self.assertEqual(result.motion.reason,"recovery-timeout")
            self.assertEqual(route.extensions,0)

    def test_unacknowledged_stall_and_new_arrivals_cannot_keep_hold_alive(self):
        route = make_wave(prolonged=True)
        for i in range(3):
            route.observe_wave(str(i),ORIGIN,6,True)
        route.observe_wave("stalled",ORIGIN,6,False)
        for n in range(261):
            if n in (225,255):
                route.observe_wave(str(n),ORIGIN,6,True)
            result = step(route,n)
        self.assertEqual(result.motion.reason,"recovery-timeout")
        self.assertEqual(route.extensions,1)
        self.assertEqual(route.survivors,18)
        self.assertIs(step(route,261),result)

    def test_absolute_ceiling_applies_even_with_uninterrupted_progress(self):
        route = make_wave(prolonged=True)
        for i in range(11):
            route.observe_wave(str(i),ORIGIN,6,True)
        for n in range(600):
            self.assertEqual(step(route,n).motion.state,"holding")
        self.assertEqual(route.guard.hold_deadline,30.)
        self.assertEqual(step(route,600).motion.reason,"recovery-timeout")
        self.assertEqual(route.survivors,6)

    def test_three_overlapping_groups_keep_every_survivor_and_share_one_clock(self):
        for count in (4,6):
            with self.subTest(count=count):
                route = make_wave()
                hits, selected = [], set()
                for n in range(181):
                    if n in (0,4,8):
                        route.observe_wave(str(n), ORIGIN, count, True)
                    result = step(route,n)
                    self.assertEqual(result.motion.state, "holding")
                    if result.ability:
                        hits.append(n)
                        hit = route.hit
                        self.assertEqual(hit["attackers"]-2, hit["remaining"])
                        self.assertEqual(hit["remaining"], route.survivors)
                        self.assertTrue(selected.isdisjoint(hit["targets"]))
                        selected.update(hit["targets"])
                    expected = count*(1+(n>=4)+(n>=8))-len(selected)
                    self.assertEqual(route.survivors, expected)
                    self.assertEqual(len(route.members), expected)
                self.assertEqual(hits, list(range(0,30*count,20)))
                self.assertEqual(len(selected), 3*count)
                self.assertEqual(route.survivors, 0)
                self.assertFalse(route._waves)

    def test_reinforcement_during_healing_keeps_global_cooldown_and_quiet_requirement(self):
        route = make_wave()
        route.observe_wave("a", ORIGIN, 2, True)
        self.assertTrue(step(route,0).ability)
        for n in range(1,16):
            self.assertEqual(step(route,n,fighting=False,current=92).motion.state, "holding")
        route.observe_wave("b", ORIGIN, 2, True)
        for n in range(16,20):
            self.assertIsNone(step(route,n).ability)
        self.assertTrue(step(route,20).ability)
        self.assertEqual(route.hit["encounter"], "b")
        for n in range(21,61):
            self.assertEqual(step(route,n,fighting=False).motion.state, "holding")
        self.assertTrue(step(route,61,fighting=False).motion.forward)

    def test_duplicate_observation_cannot_resurrect_or_move_attackers(self):
        route = make_wave()
        route.observe_wave("a", ORIGIN, 4, True)
        step(route,0)
        old = dict(route.members)
        route.observe_wave("b", ORIGIN, 2, True)
        route.observe_wave("a", (9.,1.,1.), 4, True)
        self.assertEqual(route.survivors,4)
        self.assertTrue(old.items() <= route.members.items())
        for n in range(1,41):
            step(route,n)
        route.observe_wave("a", ORIGIN, 4, True)
        self.assertEqual(route.survivors,0)
        self.assertIsNone(step(route,41).ability)

    def test_actor_pose_updates_without_respawning_a_distant_roster(self):
        route = make_wave()
        # With the actor at X=0 the closest member is 4.03 away. An
        # observed .05 movement puts just that member inside reach.
        route.observe_wave("far", (4.48,1.,0.), 2, True)
        self.assertIsNone(step(route,0).ability)
        self.assertTrue(step(route,1,xyz=(.05,1.,0.)).ability)
        self.assertEqual(route.hit["targets"], ["far-1"])
        route.observe_wave("near", ORIGIN, 2, True)
        for n in range(2,21):
            self.assertIsNone(step(route,n).ability)
        self.assertTrue(step(route,21).ability)
        self.assertEqual(route.hit["encounter"], "near")
        self.assertEqual(route.hit["waveRemaining"], 0)
        self.assertEqual(set(route.members), {"far-0"})

    def test_unconfirmed_cast_blocks_rearming_and_clear_claim(self):
        route = make_wave()
        route.observe_wave("a", ORIGIN, 4, False)
        self.assertTrue(step(route,0).ability)
        route.observe_wave("b", ORIGIN, 6, True)
        for n in range(1,42):
            self.assertIsNone(step(route,n).ability)
        self.assertEqual(route.survivors,10)
        result = step(route,42,fighting=False)
        self.assertEqual(result.motion.reason,"unresolved-hostiles")
        self.assertIs(step(route,43),result)

    def test_terminal_health_faults_take_priority_over_a_false_clear(self):
        for fault, reason in ((dict(dead=True,current=0),"dead"),(dict(stop=True),"stop-requested"),
                              (dict(fresh=False),"stale-feed"),(dict(released=False),"release-failed")):
            route = make_wave()
            route.observe_wave("a", ORIGIN, 6, True)
            step(route,0)
            result = step(route,1,fighting=False,**fault)
            self.assertEqual(result.motion.reason,reason)
            self.assertIsNone(result.ability)

    def test_malformed_or_conflicting_arrival_refused(self):
        route = make_wave()
        route.observe_wave("a", ORIGIN, 2, True)
        for token,count,confirm in (("a",3,True),("a",2,False),("b",7,True),
                                    ("b",True,True),("b",3,1),("",3,True)):
            with self.assertRaises(TraceError):
                route.observe_wave(token, ORIGIN, count, confirm)
        self.assertEqual(route.survivors,2)
