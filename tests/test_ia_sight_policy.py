"""Local IA tactics on synthetic geometry. No game or real input.

Run python -B -m unittest discover -s tests -p test_ia_sight*.py.
A cast still depends on an observed button. A point with modeled
visibility is only a steering hint and never a replacement recipient.
"""
from dataclasses import replace
import math
import unittest

from rift_taxi.ia.cover import SightGuide, _turn_lane, prediction
from rift_taxi.ia.geometry import Surface
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Frame, Kind, Source
from rift_taxi.ia.navigation import Move
from rift_taxi.ia.policy import Click, Pilot
from test_ia_link import example
from test_ia_sight import Cell, flat, wall


def ready(**changes):
    frame = replace(Frame.decode(example(action=1)), position=(0., 8., 0.),
                    destination=(12., 8., 0.), reach=20, source=Source.OBJECTIVE,
                    flags=0, health=100)
    return replace(frame, **changes).validated()


def pilot(scene):
    return Pilot(sight=SightGuide(scene, ready().zone))


def decide(p, f, heading=0.):
    for n in range(50):
        current = replace(f, sequence=f.sequence+n, clock=f.clock+10*n)
        if action := p.choose(current, n/10, heading=heading):
            return action
    raise AssertionError("no action")


class SightPolicyTests(unittest.TestCase):
    @staticmethod
    def hillside(rise, cross, edge):
        # A grade across the approach can be gentle along the exact
        # chord and too steep just one step to the side. The grade
        # levels off in X at the wall, leaving an opening on each side.
        def ground(x, z):
            h = 8.+rise*min(4., x)+cross*z
            dx = 2.*rise if x < 4. else 0.
            return Cell(h, h+dx, h+2.*cross, h+dx+2.*cross)
        low, high = (-edge, 3.) if cross < 0 else (-3., edge)
        scene = flat(*wall(4., low=6., high=22., z0=low, z1=high), floor=ground)
        return scene, ready(destination=(12., 8.+4.*rise, 0.))

    def test_measured_hunt_plans_for_drift_on_both_sides_of_a_grade(self):
        for side in (-1, 1):
            scene, f = self.hillside(.65, .31*side, 2.2)
            self.assertTrue(scene.lane((0., 0.), (1.5, 1.5*side), .45))
            self.assertFalse(scene.lane((0., 0.), (1.72, 1.28*side), .13))
            # A revision 4 receipt must still choose the old diagonal.
            # A grid-only launch also lacks a measured turn direction.
            for revision, bearing, expected in ((4, 0., side), (5, None, side), (5, 0., -side)):
                p = Pilot(sight=SightGuide(scene, f.zone), combat_timing=revision)
                self.assertIsInstance(decide(p, f, heading=bearing), Move)
                angle, length = p.sight.steer(f, f.destination, 3.)
                self.assertGreater(angle*expected, 0., (revision, bearing, side))
                self.assertGreater(length, 0.)
                self.assertEqual((p.casts, p.sight.plans), (0, 1))

    def test_turn_checks_preserve_the_original_body_sweep_in_a_narrow_gap(self):
        for left, right, clear in ((.46, .46, True), (.44, .46, False), (.46, .44, False)):
            scene = flat(*wall(-left, z1=5.), *wall(right, z1=5.))
            for start, end in (((0., 0.), (0., 3.)), ((0., 3.), (0., 0.))):
                self.assertEqual(_turn_lane(scene.lane, start, end, .45), clear)

    def test_shortcut_cannot_undo_the_planned_turn_margin(self):
        scene, f = self.hillside(.50, -.53, 1.)
        self.assertTrue(scene.lane((0., 0.), (3., -1.5), .45))
        self.assertFalse(scene.lane((0., 0.), (2.86, -1.79), .13))
        p = pilot(scene)
        self.assertIsInstance(decide(p, f), Move)
        # The route goes east, then south. Looking straight through
        # that bend would put the right edge onto the steep grade.
        angle, distance = p.sight.steer(f, f.destination, 3.)
        self.assertAlmostEqual(angle, 0.)
        self.assertGreater(distance, 3.)

    def test_search_does_not_return_to_a_firing_spot_inside_the_arrival_radius(self):
        # Through a narrow opening the nearest lattice point has a clear
        # shot. The actual stopping position a fraction away does not.
        # A loop via an adjacent cell must not resurrect that near point.
        scene = flat(*wall(1., z1=-.16), *wall(1., z0=.16))
        f = ready(position=(0., 8., .34))
        self.assertTrue(scene.predict((0., 8., 0.), f.destination).window)
        self.assertEqual(scene.predict(f.position, f.destination).state, "blocked")
        p = pilot(scene)
        self.assertIsInstance(decide(p, f), Move)
        self.assertEqual(p.sight.plans, 1)
        self.assertEqual((p.casts, p.missed), (0, 0))

    def test_arriving_beside_a_bend_cannot_pull_us_back_to_the_previous_one(self):
        # The next chord was safe from the planned bend but the actual
        # character stopped 0.20 units short of it. Retaining the PREVIOUS
        # node as a fallback produced repeated 180-degree turns at crates.
        scene = flat(*wall(.75, z0=.49, z1=2.))
        f = ready(position=(0., 8., .2), destination=(5., 8., 5.))
        guide = SightGuide(scene, f.zone)
        guide.bind(f)
        guide._goal = f.destination
        guide._route = [(0., 1.5), (0., 0.), (1.5, 0.)]
        self.assertTrue(scene.lane((0., 0.), (1.5, 0.), .45))
        self.assertFalse(scene.lane(f.position[::2], (1.5, 0.), .45))
        self.assertTrue(guide.covered(f))
        angle, remaining = guide.steer(f, f.destination, 3.)
        self.assertTrue(remaining == 0. or math.sin(angle) < 0.)
        self.assertNotIn((0., 1.5), guide._route)

    def test_reposition_before_first_attempt_and_recheck_target(self):
        f = ready()
        p = pilot(flat(*wall(4., z0=-1., z1=4.)))
        self.assertIsInstance(Pilot().choose(f, 0., heading=0.), Click)
        move = decide(p, f)
        self.assertIsInstance(move, Move)
        self.assertEqual(move.key, "A")
        self.assertEqual((p.casts, p.missed), (0, 0))
        self.assertTrue(p.sight.active)
        # The same target walks around the edge during hover. No old
        # waypoint should pull the player away from a current opening.
        goal = replace(f, destination=(10., 8., -9.))
        self.assertIsInstance(p.choose(goal, 5.1, heading=-.7), Click)
        self.assertFalse(p.sight.active)

    def test_cannot_spend_another_recipients_plan(self):
        f, scene = ready(), flat(*wall(4.))
        for change in (dict(target=931, destination=(0., 8., 9.)), dict(action=0),
                       dict(flags=2, action=0), dict(target_health=0, action=0)):
            p = pilot(scene)
            decide(p, f)
            other = replace(f, **change)
            result = p.choose(other, 6., heading=math.pi/2)
            self.assertFalse(p.sight.active)
            self.assertIsInstance(result, Click if "target" in change else type(None))

    def test_head_peeking_over_an_edge_does_not_cancel_a_confirmed_detour(self):
        # The high ray clears the lip as the player climbs. The actual
        # central line is still blocked. Keep aiming for the opening.
        f = ready()
        p = pilot(flat(*wall(4., high=9.8)))
        decide(p, f)
        step = replace(f, position=(0., 8.45, 0.))
        self.assertEqual(prediction(p.sight.scene, f.zone, step).state, "uncertain")
        self.assertNotIsInstance(p.choose(step, 1., heading=0.), Click)
        self.assertTrue(p.sight.active)

    def test_target_can_return_to_partial_cover_during_the_same_hover(self):
        f = ready()
        p = pilot(flat(*wall(4., z0=-2., z1=2.)))
        decide(p, f)
        exposed = replace(f, destination=(12., 8., -9.))
        self.assertIsInstance(p.choose(exposed, 1., heading=-.64), Click)
        # Center is just hidden again. This is a proposal only, so no
        # previous input has consumed the cover observation.
        grazing = replace(f, destination=(12., 8., -5.95))
        view = prediction(p.sight.scene, f.zone, grazing)
        self.assertEqual(view.state, "uncertain")
        self.assertFalse(view.window)
        self.assertNotIsInstance(p.choose(grazing, 1.1, heading=-.46), Click)
        self.assertEqual(p.casts, 0)

    def test_unavailable_map_and_partial_cover_have_no_new_authority(self):
        f = ready()
        for scene in (flat(floor=lambda x, z: None), flat(*wall(4., high=9.3))):
            p = pilot(scene)
            for action in (0, 1):
                fr = replace(f, action=action)
                self.assertEqual(p.choose(fr, float(action)), Pilot().choose(fr, float(action)))
                self.assertFalse(p.sight.active)
        self.assertEqual(prediction(flat(), f.zone+1, f).state, "unknown")
        self.assertEqual(prediction(flat(), f.zone, replace(f, target=0)).state, "unknown")

    def test_thin_vertical_clearance_favors_a_better_opening_before_combat(self):
        # The nominal chest ray passes over a railing, but the midpoint
        # between waist and chest is hidden. A lower railing stays usable.
        f = ready()
        for height, expected in ((9.08, Click), (9.14, Move)):
            p = pilot(flat(*wall(4., high=height)))
            view = prediction(p.sight.scene, f.zone, f)
            self.assertEqual(view.state, "uncertain")
            self.assertIsInstance(decide(p, f), expected)
            self.assertEqual(p.sight.blocks, 0)
            enemy = replace(f, source=Source.ATTACKER, flags=129, action=6)
            self.assertIsInstance(p.choose(enemy, 1., heading=0.), Click)

    def test_look_for_a_better_angle_when_only_the_head_or_one_side_is_visible(self):
        f = ready()
        # A hanging flap can hide chest and head along the centerline
        # even when one edge and the waist are exposed.
        for faces in (wall(4., high=9.55), wall(4., z0=-2., z1=.02),
                      wall(4., low=9.14, z0=-2., z1=.02)):
            p = pilot(flat(*faces))
            view = prediction(p.sight.scene, f.zone, f)
            self.assertEqual(view.state, "uncertain")
            self.assertIsInstance(decide(p, f), Move)
            self.assertEqual(p.sight.blocks, 0)
            # A partial model cannot veto an interrupt or defense.
            for button in (1, 6):
                enemy = replace(f, source=Source.ATTACKER, flags=129, action=button)
                self.assertIsInstance(p.choose(enemy, 1., heading=0.), Click)

    def test_a_prior_avoidance_point_cannot_replace_the_enemy_during_a_sight_approach(self):
        from rift_taxi.ia.steering import Contact, approach_state
        f = ready()
        p = pilot(flat(*wall(4., z0=-1., z1=4.)))
        p.nav._obstruction = approach_state(f)
        p.nav._contact = Contact(f.position, 0., 8., 8., (0., 8., 5.))
        move = decide(p, f)
        self.assertEqual(move.key, "A")
        self.assertEqual(p.nav.recoveries, 0)
        with self.assertRaisesRegex(Stop, "bounded|budget"):
            p.choose(f, 8.1, heading=0.)

    def test_open_shot_over_a_fence_does_not_mean_melee_can_run_through_it(self):
        f = ready(action=0, reach=4)
        layer = flat(*wall(4., high=8.7, z0=-1., z1=4.))
        p = pilot(layer)
        self.assertEqual(prediction(layer, f.zone, f).state, "open")
        self.assertIsInstance(decide(p, f), Move)
        self.assertTrue(p.sight.active)
        self.assertEqual(p.sight.blocks, 0)
        self.assertEqual(p.casts, 0)
        # In-range characters already have the firing position they need.
        ranged = pilot(layer)
        self.assertIsInstance(ranged.choose(ready(), 0., heading=0.), Click)
        self.assertFalse(ranged.sight.active)
        self.assertEqual(ranged.sight.plans, 0)

    def test_long_melee_approach_accounts_for_a_low_barrier_near_the_destination(self):
        # The whole leg may fit into one W hold. Waiting for the target
        # to enter a smaller radius before checking the lane is too late.
        f = ready(action=0, reach=4, destination=(51., 8., 0.))
        scene = flat(*wall(43., high=8.75))
        p = pilot(scene)
        self.assertIsInstance(decide(p, f), Move)
        self.assertTrue(p.sight.active)
        self.assertLessEqual(p.sight.allowance(1., 0.), 60.)

    def test_quest_targets_get_an_approach_without_inventing_a_button(self):
        scene = flat(*wall(4., z0=-1., z1=4.))
        for kind in (Kind.USE, Kind.COLLECT, Kind.DELIVER, Kind.LOOT, Kind.PROP, Kind.TOOL):
            if kind == Kind.TOOL:
                f = ready(action=0, kind=kind, source=Source.MARKER, radius=0,
                          target=0, target_health=0, controls=16, reach=0)
            else:
                f = ready(action=0, kind=kind, source=Source.INTERACTION, controls=129,
                          target_health=0 if kind in (Kind.LOOT, Kind.PROP) else 100, reach=3)
            p = pilot(scene)
            self.assertIsInstance(decide(p, f), Move)
            self.assertTrue(p.sight.active)
            self.assertFalse(p.casts or p.interactions or p.placements)
            button = 10 if kind in (Kind.USE, Kind.TOOL) else 8
            close = replace(f, position=(10., 8., 0.), action=button).validated()
            self.assertEqual(p.choose(close, 5., heading=0.).button, button)
            p.sent(close, Click(button, "fixture"), 5.1, .045)
            self.assertIsNone(p.choose(close, 6.2))
            self.assertFalse(p.sight.active)

    def test_selected_quest_unit_can_leave_the_low_side_of_a_sloping_portal(self):
        """The far rear vertex is high, the actual downhill chord is clear.

        Use the same geometry as the short swept ramp check. The approach
        still needs a selected unit, two observations, sight and heading.
        An earlier decision revision must reproduce its original refusal.
        """
        a, b = (-2., 8.75, -2.), (-2., 8.75, 2.)
        c, d = (3., 8., 2.), (3., 8., -2.)
        ramp = [Surface("building", (a, b, c)), Surface("building", (a, c, d))]
        scene = flat(*ramp)
        f = ready(position=(0., 8.51, 0.), destination=(6., 8., 0.), action=0, reach=3,
                  kind=Kind.USE, source=Source.INTERACTION, controls=129, target_health=100)
        for frame in (f, replace(f, kind=Kind.PROP, target_health=0), replace(f, destination=(10., 8., 0.))):
            p = pilot(scene)
            self.assertIsNone(p.choose(frame, 0., heading=0.))
            self.assertEqual(decide(p, frame).key, "W")
            self.assertTrue(p.sight.active and p.sight.room(frame, 0., 6.4))
            self.assertFalse(p.sight.room(frame, math.pi, 6.4))
            self.assertFalse(p.sight.room(replace(frame, target=12345), 0., 6.4))
            self.assertFalse(p.interactions or p.casts)
        with self.assertRaisesRegex(Stop, "no reachable"):
            decide(Pilot(sight=SightGuide(scene, f.zone), combat_timing=3), f)
        with self.assertRaisesRegex(Stop, "no reachable"):
            decide(pilot(scene), f, heading=None)
        # Just before the ramp ends the center can lie on its lower
        # triangle while the body's rear still overlaps a high corner.
        # Partial ordinary support must not exclude a safe local sweep.
        left, right = (-.1, 8.18, -2.), (-.1, 8.18, 2.)
        low = (1., 7.90, 0.)
        seam = flat(Surface("building", (left, right, low)),
                    Surface("building", (left, right, (-2., 8.82, 0.))))
        edge = replace(f, position=(0., 8.22, 0.))
        support = seam.footing(edge.position)
        self.assertTrue(support)
        self.assertFalse(seam.lane((0., 0.), (0., 0.), .32, support))
        self.assertEqual(decide(pilot(seam), edge).key, "W")
        # A walkable line to the goal does not authorize a different,
        # unchecked chord. Turn first on the ramp, even on a short leg.
        self.assertEqual(decide(pilot(scene), f, heading=.26).key, "A")
        lip = flat(*ramp, *wall(.5, z0=.345, z1=1.))
        self.assertTrue(lip.departure_lane(f.position, (3.6, 0.), .32))
        self.assertFalse(lip.departure_lane(f.position, (.7, .06), .32))
        p = pilot(lip)
        for n in range(4):
            current = replace(f, sequence=f.sequence+n, clock=f.clock+10*n)
            move = p.choose(current, n/10, heading=.08)
            self.assertTrue(move is None or move.key != "W")
        # An apparently open shot over the sill cannot clear a body.
        # Check the prefix, the tail beyond the ramp, and head room.
        for barrier in (wall(2., high=8.35), wall(5., high=8.35), wall(2., low=10.3),
                        [Surface.box("proxy", (1., 8., -.1), (1.1, 9., .1))]):
            with self.assertRaisesRegex(Stop, "no reachable"):
                decide(pilot(flat(*ramp, *barrier)), replace(f, destination=(10., 8., 0.)))

    def test_selected_tool_cannot_be_spent_through_a_wall(self):
        p = pilot(flat(*wall(1.)))
        f = ready(action=10, kind=Kind.TOOL, source=Source.MARKER, radius=0, reach=0,
                  controls=16, target=0, target_health=0, destination=(2., 8., 0.))
        self.assertIsNone(p.choose(f, 0., heading=0.))
        self.assertEqual(p.placements, 0)
        self.assertFalse(p.sight.active)
        unblocked = replace(f, destination=(0., 8., 2.))
        self.assertEqual(p.choose(unblocked, .3, heading=0.).button, 10)

    def test_leave_tight_edge_outward_without_cutting_through_it(self):
        # The actor can stand beside a thin wall. A slightly larger
        # preferred margin may overlap it after a movement observation.
        scene = flat(*wall(.27, z0=-.45, z1=2.))
        p = pilot(scene)
        f = ready()
        self.assertIsInstance(decide(p, f), Move)
        point = p.sight._route[0]
        self.assertTrue(scene.lane(f.position[::2], point, .25))
        self.assertLessEqual(point[0], 0.)

    def test_waiting_under_confirmed_cover_can_approach_but_no_button_never_fires(self):
        # The visible action can be zero for a long time even with a
        # selected hostile in range. Require continuous, independently
        # blocked sight before moving. No inferred ready button.
        f = ready(action=0)
        p = pilot(flat(*wall(4., z0=-1., z1=4.)))
        self.assertIsNone(p.choose(f, 0., heading=0.))
        next_frame = replace(f, sequence=f.sequence+1, clock=f.clock+10)
        self.assertIsInstance(decide(p, next_frame), Move)
        self.assertEqual(p.casts, 0)
        clean = replace(next_frame, destination=(1., 8., 8.))
        self.assertIsNone(p.choose(clean, 2., heading=0.))
        self.assertFalse(p.sight.active)

    def test_no_unsolicited_reposition_based_on_a_single_wait_or_a_cooldown(self):
        f = ready(action=0)
        for changed in (dict(sequence=f.sequence+2), dict(clock=f.clock+56),
                        dict(hits=f.hits+1), dict(target=72), dict(flags=129),
                        dict(destination=(0., 8., 4.)), dict(health=45)):
            p = pilot(flat(*wall(4.)))
            p.choose(f, 0.)
            fields = dict(sequence=f.sequence+1, clock=f.clock+10)
            fields.update(changed)
            self.assertIsNone(p.choose(replace(f, **fields), .1), changed)
            self.assertEqual(p.sight.plans, 0)
        clear = pilot(flat())
        for n in range(20):
            update = replace(f, sequence=f.sequence+n, clock=f.clock+n*10)
            self.assertIsNone(clear.choose(update, .1*n))
        self.assertEqual(clear.sight.plans, 0)

    def test_firing_solution_expires_even_when_an_unready_button_flickers(self):
        f = ready()
        p = pilot(flat(*wall(4.)))
        decide(p, f)
        self.assertIsNone(p.choose(replace(f, action=0), 1.))
        with self.assertRaisesRegex(Stop, "budget"):
            p.choose(f, 26.)

    def test_two_unmeasured_stalls_turn_out_of_the_same_face(self):
        # Two opposite taps can leave both probes pointing into a tree.
        # Keep the existing two corrections, but explore beyond a right
        # angle at the nominal turn speed.
        p = pilot(flat(*wall(4.)))
        f = ready()
        decide(p, f)
        nav = p.nav
        nav.facing = None
        nav._detour = True
        turns = []
        for count in (1, 2):
            nav._stalled = count
            turns.append(nav.approach(f, 1., stop_at=12.))
        self.assertEqual(turns[0].key, turns[1].key)
        self.assertGreater(sum(t.seconds for t in turns), .5)

    def test_no_path_ends_without_a_blind_shot_or_step(self):
        # A strip of known ground narrower than the wall. No steering
        # through the wall or through missing data at either end.
        from rift_taxi.ia.sight import Cell
        p = pilot(flat(*wall(4., z0=-9., z1=9.), floor=lambda x, z:
                       Cell(8., 8., 8., 8.) if -4 <= x < 16 and -4 <= z < 4 else None))
        with self.assertRaisesRegex(Stop, "firing position"):
            decide(p, ready())
        self.assertEqual(p.nav.travelled, 0.)

    def test_no_long_chase_of_an_assist_or_interrupt_through_cover(self):
        for source in (Source.ATTACKER, Source.ASSIST, Source.OBJECTIVE):
            p = pilot(flat(*wall(4.)))
            f = ready(flags=129, source=source, action=6)
            self.assertIsNone(p.choose(f, 0., heading=0.))
            self.assertFalse(p.sight.active)
            self.assertIsInstance(p.choose(replace(f, destination=(0., 8., 3.)), .2,
                                           heading=math.pi/2), Click)

    def test_approaching_enemy_can_jump_over_cover_without_ending_the_fight(self):
        f = ready(flags=129, source=Source.ATTACKER, destination=(6., 8., 0.))
        p = pilot(flat(*wall(2., z0=-.5, z1=1.)))
        self.assertIsInstance(decide(p, f), Move)
        self.assertLessEqual(p.sight.allowance(.1, 0.), 4.)
        # The unit rises over the lip of the obstacle. Use its reported
        # XYZ, without projecting it down or chasing it onto a new floor.
        high = replace(f, destination=(4., 15., 0.))
        self.assertEqual(prediction(p.sight.scene, f.zone, high).state, "open")
        self.assertIsInstance(p.choose(high, .4, heading=0.), Click)
        self.assertFalse(p.sight.active)
        self.assertEqual(p.nav.travelled, 0.)
        # A high enemy does not qualify the actor on a different floor.
        lifted = replace(high, position=(0., 13., 0.))
        self.assertEqual(prediction(p.sight.scene, f.zone, lifted).state, "unknown")

    def test_under_cover_no_chasing_a_flying_enemy_or_a_different_deck(self):
        f = ready(flags=129, source=Source.ATTACKER, destination=(6., 8., 0.))
        p = pilot(flat(*wall(2., high=20., z0=-.5, z1=1.)))
        decide(p, f)
        high = replace(f, destination=(5., 13., 0.))
        self.assertEqual(prediction(p.sight.scene, f.zone, high).state, "blocked")
        self.assertIsNone(p.choose(high, .6, heading=0.))
        self.assertFalse(p.sight.active)
        # The enemy can land almost on top of the actor. Its bearing
        # and ray are indeterminate, but the ordinary interaction survives.
        landed = replace(f, destination=(.1, 8., 0.))
        self.assertIsInstance(p.choose(landed, 1.2, heading=0.), Click)

    def test_unreachable_defensive_position_gives_the_attacker_time_to_approach(self):
        f = ready(flags=129, source=Source.ATTACKER)
        p = pilot(flat(*wall(4., z0=-20., z1=20.)))
        for n in range(12):
            self.assertIsNone(p.choose(f, n*.1, heading=0.))
        self.assertEqual(p.sight.plans, 1)
        self.assertIsInstance(p.choose(replace(f, destination=(2., 8., 0.)), 1.3,
                                       heading=0.), Click)
        with self.assertRaisesRegex(Stop, "budget"):
            p.choose(f, 5.1)

    def test_open_direct_approach_brakes_before_drifting_into_side_cover(self):
        # Straight to the target was clear. The actual W chord skews
        # toward a low rack beside that lane. Only veto renewal here.
        f = ready(action=0, reach=4)
        for obstacle in (False, True):
            p = pilot(flat(*wall(2., high=8.8, z0=.7, z1=1.7)) if obstacle else flat())
            move = p.choose(f, 0., heading=0.)
            self.assertEqual(move.key, "W")
            self.assertFalse(p.sight.active)
            run = p.nav.begin_run(f, move, .01)
            newer = replace(f, position=(.60, 8., .18), sequence=f.sequence+1, clock=f.clock+10)
            run.advance(newer, .11, turning=False)
            self.assertEqual(run.until <= .11, obstacle)
            self.assertEqual(p.sight.plans, 0)

    def test_braking_on_the_first_straight_probe_preserves_the_measured_course(self):
        # With no stationary facing feed, the first probe can reveal that
        # we are pointing away from the target and toward a fence. Reuse
        # that measurement to turn instead of probing into it again.
        f = ready(action=0, reach=4)
        p = pilot(flat(*wall(-2., high=8.8)))
        move = p.choose(f, 0.)
        run = p.nav.begin_run(f, move, .01)
        newer = replace(f, position=(-.60, 8., 0.), sequence=f.sequence+1, clock=f.clock+10)
        self.assertIsNone(run.advance(newer, .11, turning=False))
        self.assertLessEqual(run.until, .11)
        p.nav.sent(f, move, .11, .10)
        self.assertIsNone(p.choose(replace(newer, sequence=f.sequence+2, clock=f.clock+20), .21))
        next_move = p.choose(replace(newer, sequence=f.sequence+3, clock=f.clock+30), .31)
        self.assertIn(next_move.key, ("A", "D"))

    def test_straight_marker_approach_can_turn_away_from_a_confirmed_edge(self):
        # The last motion and the marker point through the end of a
        # fence. One forward-facing correction clears it. No selected
        # target, shot or firing-position route can be inferred here.
        f = ready(action=0, reach=4, source=Source.MARKER, destination=(60., 8., 0.),
                  radius=15, target=0, target_health=0, controls=7)
        scene = flat(*wall(1.5, z0=-2., z1=.2))

        def approach(layer, rate, frame=f, *, calibrated=True, recoveries=0):
            p = pilot(layer)
            nav = p.nav
            nav.clearance, nav.facing = p.sight, 0.
            nav._rate, nav._measured = rate, calibrated
            nav.recoveries = recoveries
            move = nav.approach(frame, 0., stop_at=3., search_area=True)
            self.assertFalse(p.sight.active)
            self.assertEqual(p.sight.plans, 0)
            if move.key != "W":
                self.assertLessEqual(move.seconds, .28)
                self.assertEqual(nav.recoveries, recoveries+1)
                self.assertIsNone(nav.begin_run(frame, Move("W", .1, "no pending run"), 0.))
            return move.key

        self.assertEqual(approach(scene, -2.4), "A")
        self.assertEqual(approach(scene, 3.1), "D")
        self.assertEqual(approach(flat(), 3.1), "W")
        box = Surface.box("approximate", (1.5, 8., -2.), (1.6, 10., .2))
        self.assertEqual(approach(flat(box), 3.1), "W")
        self.assertEqual(approach(scene, 3.1, recoveries=1), "W")
        self.assertEqual(approach(scene, 3.1, calibrated=False), "W")
        self.assertEqual(approach(flat(floor=lambda x, z: None), 3.1), "W")
        self.assertEqual(approach(scene, 3.1, replace(f, destination=(60., 0., 0.))), "W")
        self.assertEqual(approach(scene, 3.1, replace(f, zone=f.zone+1)), "W")

    def test_losing_sight_while_running_brakes_without_replanning_held(self):
        f = ready()
        p = pilot(flat(*wall(4., z0=-1., z1=4.)))
        decide(p, f)
        guide = p.sight
        self.assertTrue(guide.active)
        old = guide.plans
        for changed in (replace(f, target=951), replace(f, destination=(2., 8., 2.)),
                        replace(f, position=(0., 15., 0.))):
            self.assertEqual(guide.steer(changed, changed.destination, 18.)[1], 0.)
        self.assertEqual(guide.plans, old)
