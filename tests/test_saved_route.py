"""Inert observation sequences for continuous route and combat decisions."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.journey_safety import HealthSample
from rift_taxi.route_plan import save_plan
from rift_taxi.saved_route import CombatFrame, SavedRoute


def route():
    def point(z, kind, fight=False):
        return dict(name=str(z), kind=kind, action="fight" if fight else "travel",
                    xyz=[0, 1, z], radius=3 if fight else None)
    return dict(schema="taxi.route-plan/1", name="Demo", zone="Practice", mapId="test",
                mapSha256=None, intent="travel_and_defend", axisOrder=["x", "y", "z"],
                upAxis="y", requiresFreshQualification=True, executionEligible=False,
                points=[point(0,"guide"), point(4,"hard_stop",True), point(8,"destination")])


class SavedRouteTests(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "example.route.json"
        save_plan(path, route())
        self.driver = SavedRoute.from_file(path, "actor")
        self.now = 0
        self.hostile = CombatFrame((0,1,2), True, True)
        self.clean = HealthSample(0,"actor",100,100,False,False,False,True,False,False,True)
        self.hit = replace(self.clean, combat=True, attacked=True, target=True, current=90)

    def step(self, z, health=None, evidence=CombatFrame(), yaw=0):
        self.now += 1
        return self.driver.update((0,1,z),yaw,replace(health or self.clean,tick=self.now*.05),evidence)

    def settle(self):
        for i in range(14):
            self.step(.3*i)
        for _ in range(6):
            if self.step(3.9).motion.state=="settled":
                return
        self.fail("did not reach fight area")

    def test_shorter_corner_step_requires_its_own_support_and_sweep(self):
        plan = route()
        plan["points"].insert(1, dict(plan["points"][0], name="Corner", xyz=[0,1,.3]))
        # A full prediction leaves the supported height band next to the
        # guide. Only the shorter pulse can be admitted on this fixture.
        for allowed in (False,True):
            sweeps = []
            def validate(a,b):
                sweeps.append(b)
                return allowed
            self.driver = SavedRoute(plan,"actor",surface_profile=list,
                                     height_at=lambda x,z: 1.11 if x < -.025 else 1.,
                                     validate_sweep=validate)
            step = self.step(0,yaw=10)
            self.assertEqual(len(sweeps),1)
            self.assertLess(sweeps[0][2],.16)
            if allowed:
                self.assertEqual(step.motion.reason,"terrain-half-step")
                self.assertAlmostEqual(step.motion.forward_seconds,.025)
                self.assertEqual(step.next_xyz,sweeps[0])
            else:
                self.assertEqual(step.motion.reason,"unsafe-sweep")
                self.assertFalse(step.motion.forward)

    def test_corner_retry_includes_the_half_pulse_but_stays_local(self):
        for distance, reason in ((.604, "terrain-half-step"), (.76, "outside-ground-support")):
            plan = route()
            plan["points"].insert(1, dict(plan["points"][0], name="Corner", xyz=[0,1,distance]))
            self.driver = SavedRoute(plan, "actor", surface_profile=list,
                                     height_at=lambda x,z: 1.11 if x < -.025 else 1.,
                                     validate_sweep=lambda a,b: True)
            self.assertEqual(self.step(0, yaw=10).motion.reason, reason)

    def test_ambush_releases_strikes_once_then_realigns_after_uninterrupted_quiet(self):
        self.assertTrue(self.step(0).motion.forward)
        first = self.step(.3,replace(self.hit,released=False),self.hostile)
        self.assertFalse(first.motion.forward)
        self.assertIsNone(first.ability)
        self.assertEqual(self.step(.3,self.hit,self.hostile).ability,"sweeping-strike")
        self.assertIsNone(self.step(.3,self.hit,self.hostile).ability)
        for _ in range(35):
            self.assertEqual(self.step(.3).motion.state,"holding")
        self.assertIsNone(self.step(.3,self.hit,self.hostile).ability)
        for _ in range(40):
            self.assertEqual(self.step(.3,yaw=90).motion.state,"holding")
        result = self.step(.3,yaw=90)
        if result.motion.state == "holding":  # rounded tick just short of two seconds
            result = self.step(.3,yaw=90)
        self.assertEqual(result.motion.state,"aligning")
        self.assertTrue(self.step(.3).motion.forward)
        self.assertEqual(self.driver.target,1)

    def test_invalid_surface_never_falls_back_to_the_authored_chord(self):
        def missing(_):
            raise TraceError("missing-terrain")

        for profile in (missing, lambda g: None, lambda g: [],
                        lambda g: [(0,1.11,0), g[1]], lambda g: [g[0], (0,1,5)],
                        lambda g: [g[0], (0,3,1), g[1]]):
            with self.subTest(profile=profile):
                self.driver = SavedRoute(route(), "actor", surface_profile=profile)
                failed = self.step(0)
                self.assertEqual(failed.motion.state, "blocked")
                self.assertFalse(failed.motion.forward)
                self.assertIsNone(failed.ability)
                self.assertIs(self.step(0, self.hit, self.hostile), failed)

    def test_new_span_accepts_small_height_residual_without_repositioning(self):
        origins, sweeps = [], []

        def terrain(guides):
            origins.append(guides[0])
            if len(origins) == 1:
                return guides
            # 5 cm is within observation error. Replacing this first profile
            # knot with actor XYZ would invent a cliff to the second knot.
            return [(0,1.05,3.9), (0,1.05,3.91), guides[-1]]

        self.driver = SavedRoute(route(), "actor", surface_profile=terrain,
                                 validate_sweep=lambda a,b: sweeps.append((a,b)))
        self.settle()
        self.step(3.9, evidence=CombatFrame(area_clear=True))
        result = self.step(3.9)
        self.assertTrue(result.motion.forward)
        self.assertEqual(origins, [(0,1,0), (0,1,3.9)])
        self.assertEqual(sweeps[-1][0], origins[1])
        self.assertGreater(sweeps[-1][1][1], 1.04)

    def test_ground_is_supplied_before_building_close_profile_knots(self):
        def terrain(guides):
            self.assertEqual(guides, [(0,1.05,0),(0,1.05,2),(0,1.05,4)])
            return [guides[0], (0,1.05,.01), guides[1], (0,1.05,3.99), guides[-1]]

        plan = route()
        plan["points"].insert(1, dict(plan["points"][0], xyz=[0,1,2]))
        self.driver = SavedRoute(plan, "actor", surface_profile=terrain,
                                 height_at=lambda x,z: 1.05)
        result = self.step(0)
        self.assertTrue(result.motion.forward)
        self.assertEqual(result.next_xyz[1], 1.05)
        self.assertEqual(self.driver.points, plan["points"])
        plan["points"][1]["xyz"][1] = 1.2
        self.driver = SavedRoute(plan, "actor", surface_profile=terrain,
                                 height_at=lambda x,z: 1.05)
        self.assertEqual(self.step(0).motion.reason, "outside-ground-support")

    def test_midstep_ground_gap_blocks_the_whole_motion(self):
        self.driver = SavedRoute(route(), "actor",
                                 height_at=lambda x,z: None if .1 < z < .2 else 1.)
        result = self.step(0)
        self.assertEqual(result.motion.reason, "missing-ground")
        self.assertFalse(result.motion.forward)
        self.assertIsNone(result.next_xyz)

    def test_missing_current_ground_precedes_defense_and_failed_sweep_precedes_motion(self):
        def veto(a, b):
            raise TraceError("unsafe-span")

        self.driver = SavedRoute(route(), "actor", height_at=lambda x,z: None)
        decision = self.step(0, self.hit, self.hostile)
        self.assertEqual(decision.motion.state, "blocked")
        self.assertIsNone(decision.ability)
        self.driver = SavedRoute(route(), "actor", validate_sweep=veto)
        failed = self.step(0)
        self.assertEqual(failed.motion.reason, "unsafe-span")
        self.assertFalse(failed.motion.forward)
        self.assertIs(self.step(0), failed)

    def test_fight_needs_verified_hostile_within_radius_and_ready(self):
        self.settle()
        for bad in (replace(self.hostile,ready=False),replace(self.hostile,in_reach=False),
                    replace(self.hostile,hostile_xyz=(4,1,4)),CombatFrame()):
            self.assertIsNone(self.step(3.9,self.hit,bad).ability)
        self.assertEqual(self.step(3.9,self.hit,self.hostile).ability,"sweeping-strike")
        for _ in range(41):
            result = self.step(3.9)
        self.assertEqual(result.motion.state,"quiet")
        self.assertEqual(self.step(3.9).target,2)

    def test_empty_area_requires_observation_and_injury_alone_cannot_cast(self):
        self.settle()
        self.assertEqual(self.step(3.9).motion.reason,"checking-area")
        self.assertEqual(self.step(3.9,evidence=CombatFrame(area_clear=True)).motion.state,"quiet")
        self.assertIsNone(self.step(3.9,replace(self.clean,current=90)).ability)

    def test_unresolved_attacker_cannot_be_treated_as_quiet(self):
        self.assertEqual(self.step(0,self.clean,self.hostile).motion.state,"stopped")
        self.driver=SavedRoute(route(),"actor")
        self.settle()
        self.step(3.9,self.hit,replace(self.hostile,hostile_xyz=(5,1,4)))
        for _ in range(45):
            result=self.step(3.9)
        self.assertEqual(result.motion.reason,"checking-area")

    def test_drift_across_stop_plane_cannot_complete_fight(self):
        for i in range(13):
            self.step(i*.3)
        for _ in range(7):
            self.step(3.95)
        result=self.step(4.03,self.hit,self.hostile)
        self.assertEqual(result.motion.reason,"outside-settled-stop")
        self.assertIsNone(result.ability)

    def test_displaced_actor_and_stale_feed_latch(self):
        self.step(0,self.hit,self.hostile)
        result=self.step(.15)
        self.assertEqual(result.motion.state,"blocked")
        self.assertIs(self.step(0),result)
        self.driver=SavedRoute(route(),"actor")
        self.assertEqual(self.step(0,replace(self.hit,fresh=False),self.hostile).motion.reason,"stale-feed")
        self.assertIsNone(self.step(0,self.hit,self.hostile).ability)

    def test_travel_only_never_engages_unplanned_fight(self):
        self.driver=SavedRoute(dict(route(),intent="travel"),"actor")
        for _ in range(3):
            result=self.step(0,self.hit,self.hostile)
            self.assertEqual(result.motion.state,"holding")
            self.assertIsNone(result.ability)

    def test_new_id_alone_and_replayed_id_cannot_trigger_extra_strikes(self):
        a = replace(self.hostile,encounter_id="a")
        b = replace(self.hostile,encounter_id="b")
        self.assertEqual(self.step(0,self.hit,a).ability,"sweeping-strike")
        self.assertIsNone(self.step(0,self.hit,b).ability)
        self.step(0,evidence=CombatFrame(area_clear=True))
        self.assertIsNone(self.step(0,self.hit,a).ability)
        self.step(0,evidence=CombatFrame(area_clear=True))
        self.assertEqual(self.step(0,self.hit,b).ability,"sweeping-strike")
