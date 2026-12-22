"""Fabricated released observations for overlapping offline encounters."""
from dataclasses import replace
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.journey_safety import HealthSample
from rift_taxi.offline_wave import WaveRoute
from rift_taxi.saved_route import CombatFrame


ORIGIN = (0., 1., 0.)


def make_wave():
    start = dict(name="Origin", xyz=list(ORIGIN), action="travel", radius=None, kind="guide")
    end = dict(start, name="End", xyz=[0.,1.,12.], kind="destination")
    return WaveRoute(dict(schema="taxi.route-plan/1", name="Group route", zone="Field", mapId="test",
                          mapSha256=None, intent="travel_and_defend", axisOrder=["x","y","z"],
                          upAxis="y", requiresFreshQualification=True, executionEligible=False,
                          points=[start,end]), "actor")


def step(route, n, *, fighting=True, xyz=ORIGIN, **flags):
    sample = HealthSample(n/20, "actor", 85 if fighting else 100, 100, fighting, False,
                          fighting, True, fighting, False, True)
    frame = CombatFrame(xyz, True, True) if fighting else CombatFrame(area_clear=True)
    return route.update(xyz, 0, replace(sample, **flags), frame)


class WaveRouteTests(unittest.TestCase):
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
