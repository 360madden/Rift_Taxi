"""Offline regressions for selecting and reaching a distant hunt area.

The marker is translated and rounded from the Frostpaw encounter. Terrain,
walls and combat are synthetic. Run with unittest discovery, without RIFT,
desktop access, native orientation reads or an installed map.
"""
from dataclasses import replace
import math
import unittest

from test_ia_policy import search
from test_ia_sight import Cell, flat, wall
from rift_taxi.ia.cover import SightGuide
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.navigation import Move, horizontal
from rift_taxi.ia.policy import Pilot, permits


def hunt(**changes):
    # The far marker is outside both the 210 horizontal and 24 vertical
    # limits. The near rim is only 76 units away. No selected target.
    return replace(search(position=(0., 8., 0.), destination=(216., 40., 0.),
                          radius=140, reach=35, done=0, total=9, hits=0,
                          named_hits=0, health=100), **changes)


def missed(f, scene, **options):
    """Count an actual release before asking the pilot for movement."""
    pilot = Pilot(sight=SightGuide(scene, f.zone), **options)
    selection = pilot.choose(f, 1., heading=0.)
    assert selection.button == 7
    pilot.sent(f, selection, 1.05, .05)
    return pilot


class HuntEntryTests(unittest.TestCase):
    def test_stopped_inside_the_search_does_not_repress_forward_into_a_building(self):
        # A forward hold already braked inside the area. The unchanged
        # marker is still ahead but cannot justify walking through cover.
        f = hunt(destination=(63., 8., 0.), radius=75, total=8)
        scene = flat(*wall(34., z0=-18., z1=18.))
        there = replace(f, position=(32., 8., 0.))
        for revision in (2, 3):
            p = missed(f, scene, combat_timing=revision)
            step = p.choose(there, 1.6, heading=0.)
            if revision == 2:
                self.assertEqual(step.key, "W")
                continue
            self.assertIsNone(step)
            self.assertEqual(p.choose(there, 4., heading=0.).button, 7)
            # A real recipient on this side still gets its own range
            # and sight checks on the next independent publication.
            unit = replace(there, destination=(32., 8., 10.), source=Source.OBJECTIVE,
                           target=417, target_health=100, controls=5, action=2)
            self.assertEqual(p.choose(unit, 4.1, heading=math.pi/2).button, 2)

    def test_ramp_clearance_is_bound_to_an_observed_descending_hunt_chord(self):
        from rift_taxi.ia.geometry import Surface

        a, b = (-2., 8.75, -2.), (-2., 8.75, 2.)
        c, d = (3., 8., 2.), (3., 8., -2.)
        scene = flat(Surface("building", (a, b, c)), Surface("building", (a, c, d)))
        f = hunt(position=(.625, 8.421875, 0.), destination=(63., 8., 0.), radius=75)
        before = (0., 8.515625, 0.)
        guide = SightGuide(scene, f.zone)
        self.assertFalse(guide.straight_room(f, before, 6.4))
        self.assertTrue(guide.straight_room(f, before, 6.4, departure=True))
        for change in (dict(target=902), dict(kind=Kind.TRAVEL), dict(position=(.625, 8.53, 0.)),
                       dict(controls=5), dict(radius=255), dict(reach=0)):
            self.assertFalse(guide.straight_room(replace(f, **change), before, 6.4, departure=True))

    def test_wall_before_a_small_hunt_uses_one_clear_bend_and_keeps_the_marker(self):
        # A central wall leaves a path to the circle, but no direct line
        # to the near rim. The first steer must occur before reaching it.
        scene = flat(*wall(45., z0=-5., z1=5.))
        f = hunt(destination=(131., 8., 0.), radius=20, total=2)
        old = missed(f, scene, combat_timing=2)
        self.assertEqual(old.choose(f, 1.6, heading=0.).key, "W")
        p = missed(f, scene)
        for i in range(15):
            step = p.choose(f, 1.6+i*.1, heading=0.)
            if step:
                break
        self.assertIsNotNone(step)
        self.assertIsNotNone(p.nav.guide)
        desired, remaining = p.nav.guide.steer(f, f.destination, 4.)
        self.assertGreater(abs(desired), .12)
        self.assertGreater(remaining, 121.)
        self.assertLess(remaining, 130.)
        step = p.choose(f, 3.1, heading=desired)
        self.assertEqual(step.key, "W")
        run = p.nav.begin_run(f, step, 3.1)
        self.assertTrue(run._mapped_entry)
        self.assertEqual(run.goal, f.destination)
        self.assertEqual(run.start.target, 0)
        # The advice does not create a line of fire or survive a new
        # search, a selected unit or an uncorroborated displacement.
        advice = p.nav.guide
        self.assertFalse(advice.covered(f))
        # A fast approach drifted just inside the wall at the corner.
        # Correct while the swept body is still in the surveyed lane.
        s, c = math.sin(desired), math.cos(desired)
        offset = (42*c-.68*s, 8., 42*s+.68*c)
        correction, _ = advice.steer(replace(f, position=offset), f.destination, 4.)
        self.assertGreater(desired-correction, .13)
        for changes in (dict(actor=7), dict(epoch=11), dict(total=5),
                        dict(objective=27), dict(target=37), dict(flags=128),
                        dict(destination=(135., 8., 0.)), dict(radius=25), dict(action=1)):
            changed = replace(f, **changes)
            self.assertEqual(advice.steer(changed, f.destination, 4.)[1], 0.)
            self.assertFalse(advice.room(changed, desired, 6.4))
        pt = (.625*math.cos(desired), 7.82, .625*math.sin(desired))
        run.advance(replace(f, position=pt, sequence=f.sequence+1, clock=f.clock+10),
                    3.2, turning=False)
        self.assertLessEqual(run.until, 3.2)

    def test_no_walk_through_a_known_wall_or_unsafe_second_leg(self):
        f = hunt(destination=(131., 8., 0.), radius=20, total=2)
        for scene in (
            flat(*wall(45., z0=-75., z1=75.)),
            flat(*wall(45.), floor=lambda x, z: None if x == 90 else Cell(8., 8., 8., 8.)),
            flat(*wall(45.), *wall(85., z0=-60., z1=60.)),
        ):
            p = missed(f, scene)
            for i in range(18):
                self.assertIsNone(p.choose(f, 1.6+i*.1, heading=0.))
        # Ordinary travel and out-of-map cells are not evidence of a
        # wall. The existing approach remains responsible in both cases.
        for scene in (flat(), flat(floor=lambda x, z: None if x == 16 else Cell(8., 8., 8., 8.))):
            p = missed(f, scene)
            self.assertEqual(p.choose(f, 1.6, heading=0.).key, "W")
            self.assertIsNone(p.nav.guide)

    def test_group_kills_do_not_buy_stationary_target_clicks(self):
        for rev in (1, 2):
            # Preserve the old decision stream for receipts predating this fix.
            pilot = Pilot(combat_timing=rev) if rev == 1 else Pilot()
            for index in range(7):
                f = hunt(done=index)
                now = 1.+3.*index
                action = pilot.choose(f, now)
                if action:
                    self.assertEqual(action.button, 7)
                    pilot.sent(f, action, now+.05, .05)
            self.assertEqual(pilot.selections, 7 if rev == 1 else 3)
            # An actual new candidate, objective or position still qualifies.
            self.assertEqual(pilot.choose(replace(f, source=Source.NEARBY), 23.).button, 7)

    def test_three_misses_and_no_movement_stop_even_on_group_progress(self):
        pilot = Pilot()
        for index in range(3):
            f = hunt(done=index)
            action = pilot.choose(f, 1.+index*3.)
            pilot.sent(f, action, 1.05+index*3., .05)
        self.assertIsNone(pilot.choose(hunt(done=4), 20.))
        with self.assertRaisesRegex(Stop, "hunt"):
            pilot.choose(hunt(done=7), 40.)

    def test_route_uses_the_floor_at_the_rim_instead_of_the_high_center(self):
        f = hunt()
        old = missed(f, flat(), combat_timing=1)
        self.assertIsNone(old.choose(f, 1.6, heading=0.))
        p = missed(f, flat())
        step = p.choose(f, 1.6, heading=0.)
        self.assertIsInstance(step, Move)
        self.assertTrue(permits(f, step))
        run = p.nav.begin_run(f, step, 1.6)
        self.assertIsNotNone(run)
        self.assertAlmostEqual(horizontal(run.goal, f.destination), f.radius-10.)
        self.assertEqual(run.start.destination, f.destination)
        self.assertAlmostEqual(run.stop_at, 2.)

    def test_inside_high_hunt_can_finish_the_original_lane_after_descending(self):
        # The marker rises 28 units while the actual ground falls by six.
        # A second objective may still be just beyond the visible units.
        # Keep the old radial stop and never walk toward the high center.
        def slope(x, z):
            return Cell(8.-x*.225, 8.-(x+2)*.225, 8.-x*.225, 8.-(x+2)*.225)

        start = hunt(destination=(101., 36., 0.), radius=175, total=6)
        there = replace(start, position=(27., 1.921875, 0.))
        for revision, scene, allowed in (
            (2, flat(floor=slope), False),
            (3, flat(floor=slope), True),
            (3, flat(), False),
            (3, flat(*wall(31., low=-3.), floor=slope), False),
            (3, flat(floor=lambda x, z: None if x == 32 else slope(x, z)), False),
        ):
            p = missed(start, scene, combat_timing=revision)
            step = p.choose(there, 1.6, heading=0.)
            if not allowed:
                self.assertIsNone(step)
                continue
            self.assertEqual(step.key, "W")
            run = p.nav.begin_run(there, step, 1.6)
            self.assertTrue(run._mapped_entry)
            self.assertAlmostEqual(run.goal[0], 101.-28./.45-2.)
            self.assertEqual(run.start.destination, start.destination)
            self.assertEqual(run.stop_at, 2.)
        # No reset of the radius on shared progress, no blind continuation.
        for change in (dict(position=(38., -.55, 0.), done=3), dict(flags=128),
                       dict(health=54), dict(controls=5)):
            p = missed(start, flat(floor=slope))
            self.assertIsNone(p.choose(replace(there, **change), 1.6, heading=0.))
        p = missed(start, flat(floor=slope))
        self.assertIsNone(p.choose(there, 1.6))

    def test_open_side_is_checked_against_real_geometry(self):
        # A thin tree trunk crosses the radial line. A small lateral offset
        # is enough. The chosen path must clear the whole trunk.
        scene, f = flat(*wall(60., z0=-.6, z1=.6)), hunt()
        p = missed(f, scene)
        for tick in range(12):
            step = p.choose(f, 1.6+tick*.1, heading=0.)
            if step:
                break
        self.assertIsInstance(step, Move)
        run = p.nav.begin_run(f, step, 3.)
        self.assertIsNotNone(run)
        self.assertGreater(abs(run.goal[2]), 1.)
        self.assertTrue(scene.lane((0., 0.), run.goal[::2], .45))
        self.assertLess(horizontal(run.goal, f.destination), f.radius)

    def test_mapped_descent_requires_ground_agreement_and_room_to_brake(self):
        # A short downhill stretch with a 55% grade, followed by level
        # ground. The ordinary 45% probe threshold is not a cliff. Only
        # matched, surveyed descent may keep the existing forward hold.
        def hill(x, z):
            def level(u):
                return 8.-min(6., max(0., u))*.55
            return Cell(level(x), level(x+2), level(x), level(x+2))

        f = hunt()
        for scene, position, smooth in (
            (flat(floor=hill), (.625, 7.65625, 0.), True),
            (flat(), (.625, 7.65625, 0.), False),
            (flat(floor=hill), (.625, 7.50, 0.), False),
            (flat(floor=hill), (.625, 8.34375, 0.), False),
            (flat(*wall(1.75, z0=1.1, z1=2.), floor=hill), (.625, 7.65625, .3), False),
        ):
            with self.subTest(position=position, smooth=smooth):
                pilot = missed(f, scene)
                step = pilot.choose(f, 1.6, heading=0.)
                run = pilot.nav.begin_run(f, step, 1.6)
                current = replace(f, position=position, clock=f.clock+10, sequence=f.sequence+1)
                run.advance(current, 1.7, turning=False)
                self.assertEqual(run.until > 1.7, smooth)
                self.assertLessEqual(run.until, 1.7 + run.horizon)

    def test_level_motion_cannot_keep_the_hold_after_losing_map_support(self):
        # The initial lane is open along X. Unexpected lateral movement
        # enters an unsurveyed adjacent cell without triggering a grade
        # or a speed stop. A planned entry needs positive ground evidence.
        scene = flat(floor=lambda x, z: None if z >= 2 else Cell(8., 8., 8., 8.))
        f = hunt(position=(0., 8., .95), destination=(216., 40., .95))
        p = missed(f, scene)
        run = p.nav.begin_run(f, p.choose(f, 1.6, heading=0.), 1.6)
        self.assertIsNotNone(run)
        sample = replace(f, position=(.25, 8., 2.015625), sequence=f.sequence+1, clock=f.clock+10)
        run.advance(sample, 1.7, turning=False)
        self.assertLessEqual(run.until, 1.7)

    def test_running_steering_corrects_drift_before_leaving_the_lane(self):
        # A modest heading error can miss the entire corridor over a
        # long leg. Correct in motion, without demanding a W release.
        f = hunt()
        p = missed(f, flat())
        run = p.nav.begin_run(f, p.choose(f, 1.6, heading=0.), 1.6)
        for tick in range(1, 9):
            sample = replace(f, position=(tick*.625, 8., tick*.0625),
                             sequence=f.sequence+tick, clock=f.clock+10*tick)
            move = run.advance(sample, 1.6+.1*tick, turning=False)
            if move:
                break
        self.assertIsInstance(move, Move)
        self.assertEqual(move.key, "A")
        self.assertGreater(run.until, 1.6+.1*tick)

    def test_no_route_from_untrusted_or_unreachable_markers(self):
        for change in (dict(health=54), dict(radius=255), dict(radius=8),
                       dict(flags=128), dict(kind=Kind.ESCORT), dict(target=42),
                       dict(kind=Kind.INTERACT), dict(destination=(216., 0., 0.)),
                       dict(destination=(216., -40., 0.)), dict(reach=0),
                       dict(controls=5), dict(destination=(400., 40., 0.))):
            f = hunt(**change)
            p = Pilot(sight=SightGuide(flat(), f.zone))
            p.nav.observe(f, 1.)
            p.nav.clearance, p.nav.facing = p.sight, 0.
            self.assertIsNone(p.nav.approach(f, 1.5, stop_at=8., search_area=True), change)

    def test_missing_ground_middle_cliff_and_blocked_lanes_are_not_shortcuts(self):
        f = hunt()

        def ground(x, z):
            # Endpoints agree. A gentle valley between them would consume
            # the entire height budget before getting back to level ground.
            def height(u):
                return 8.-max(0., 25.-.625*abs(u-40.))
            return Cell(height(x), height(x+2), height(x), height(x+2))

        for scene in (flat(*wall(18., z0=-200., z1=200.)), flat(floor=ground),
                      flat(floor=lambda x, z: None if x == 16 else Cell(8., 8., 8., 8.)),
                      flat(floor=lambda x, z: Cell(6., 6., 6., 6.))):
            p = missed(f, scene)
            for i in range(18):
                self.assertIsNone(p.choose(f, 1.5+.1*i, heading=0.))
        for mismatch in ("zone", "distance", "facing"):
            p = missed(f, flat())
            if mismatch == "zone":
                p.sight.zone += 1
            elif mismatch == "distance":
                p.nav.travelled = 300.
            self.assertIsNone(p.choose(f, 1.5, heading=None if mismatch == "facing" else 0.))
