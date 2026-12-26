"""Decision-level adventure fixtures. No clock polling, desktop or game input."""
from dataclasses import replace
import unittest

from test_ia_link import example
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Frame, Kind, Source
from rift_taxi.ia.navigation import Move
from rift_taxi.ia.policy import Click, Pilot, permits


def combat(**fields):
    return replace(Frame.decode(example()), **fields)


def search(**fields):
    clear = combat(flags=0, source=Source.MARKER, target=0, target_health=0,
                   action=0, controls=7, destination=(60., -9., 15.))
    return replace(clear, **fields)


class PolicyTests(unittest.TestCase):
    def test_hit_or_party_damage_does_not_refresh_a_still_ready_button(self):
        # A swing arrived 40 ms after release in a recorded fight. The
        # previous ready slot was still published at the next hover.
        for change in (dict(hits=23), dict(target_health=85), dict(done=2)):
            pilot = Pilot()
            first = combat()
            pilot.sent(first, pilot.choose(first, 1.), 1.05, .05)
            changed = replace(first, **change)
            self.assertIsNone(pilot.choose(changed, 1.09))
            self.assertIsNone(pilot.choose(changed, 1.49))
            self.assertEqual(pilot.choose(changed, 1.91).button, 2)
            self.assertEqual(pilot.missed, 0)

    def test_new_ready_slot_cooldown_or_recipient_ends_duplicate_guard(self):
        for change in (dict(action=3), dict(target=991), dict(action=0)):
            pilot = Pilot()
            first = combat()
            pilot.sent(first, pilot.choose(first, 1.), 1.05, .05)
            changed = replace(first, hits=23, **change)
            if not changed.action:
                self.assertIsNone(pilot.choose(changed, 1.31))
                changed = replace(changed, action=2)
            self.assertEqual(pilot.choose(changed, 1.48).button, changed.action)

    def test_interrupt_preempts_shot_feedback_and_never_needs_a_damage_hit(self):
        for elapsed in (.11, .45, .9):
            pilot = Pilot()
            shot = combat()
            pilot.sent(shot, pilot.choose(shot, 1.), 1.05, .05)
            incoming = replace(shot, action=6)
            at = 1.05+elapsed
            self.assertEqual(pilot.choose(incoming, at).button, 6)
            kick = pilot.choose(incoming, at+.11)
            self.assertEqual(kick.button, 6)
            pilot.sent(incoming, kick, at+.16, .05)
            # Autoattacks cannot make a second interrupt eligible for the
            # same uninterrupted offer, even over the miss deadline.
            repeated = replace(incoming, hits=23)
            for delay in (.25, .65, 1.2, 2.):
                self.assertIsNone(pilot.choose(repeated, at+delay))
            self.assertEqual((pilot.missed, pilot.casts), (0, 2))
            self.assertEqual(pilot.choose(replace(repeated, action=1), at+2.2).button, 1)
            self.assertEqual(pilot.choose(repeated, at+3.).button, 6)

    def test_non_damaging_interrupt_does_not_trigger_a_false_miss_or_turn(self):
        pilot = Pilot()
        interrupt = combat(action=6)
        pilot.sent(interrupt, pilot.choose(interrupt, 1.), 1.05, .05)
        self.assertIsNone(pilot.choose(interrupt, 1.52))
        self.assertEqual(pilot.choose(combat(), 2.15).button, 2)
        self.assertEqual(pilot.missed, 0)
        for change in (dict(flags=0), dict(flags=3), dict(health=32), dict(target=0),
                       dict(target_health=0), dict(flags=5)):
            candidate = replace(interrupt, **change)
            self.assertFalse(permits(candidate, Click(6, "interrupt")))
            self.assertIsNone(Pilot().choose(candidate, 1.))

    def test_search_then_selected_target_then_actual_ready_slot(self):
        pilot = Pilot()
        first = search()
        select = pilot.choose(first, 1)
        self.assertEqual(select.button, 7)
        pilot.sent(first, select, 1.08, .05)
        self.assertIsNone(pilot.choose(first, 1.2))
        target = combat(flags=0, action=3)
        cast = pilot.choose(target, 1.6)
        self.assertEqual(cast.button, 3)
        pilot.sent(target, cast, 1.66, .05)
        self.assertIsNone(pilot.choose(target, 1.78))
        for flags in (1, 3, 131):
            self.assertIsNone(pilot.choose(combat(flags=flags, action=0), 2))
        ready = combat(action=6, hits=23)
        self.assertEqual(pilot.choose(ready, 2.25).button, 6)
        # The next spawn needs its own selection, even at the same place.
        self.assertEqual(pilot.choose(search(done=2, hits=23), 2.7).button, 7)

    def test_moving_into_range_and_recovering_an_unanswered_attack(self):
        pilot = Pilot()
        out = combat(destination=(67., -9., 3.), action=0)
        first = pilot.choose(out, 1.)
        self.assertEqual(first.key, "W")
        pilot.sent(out, first, 1.14, .14)
        moved = replace(out, position=(18.4, -9.25, 3.))
        self.assertIsNone(pilot.choose(moved, 1.2))
        self.assertEqual(pilot.choose(moved, 1.45).reason, "close distance")
        ready = combat(position=moved.position, destination=(8., -9., 3.))
        cast = pilot.choose(ready, 1.6)
        pilot.sent(ready, cast, 1.65, .05)
        turn = pilot.choose(ready, 2.7)
        self.assertIn(turn.key, ("A", "D"))
        self.assertEqual(pilot.missed, 1)
        self.assertEqual(pilot.choose(replace(ready, hits=23), 3.).button, 2)

    def test_wait_for_health_then_resume_without_blind_clicks(self):
        pilot = Pilot()
        for n, health in enumerate([41, 52, 68, 75]):
            self.assertIsNone(pilot.choose(search(health=health), n))
        self.assertEqual(pilot.choose(search(health=91), 4).button, 7)
        # No aggression against a new target while critically hurt.
        self.assertIsNone(pilot.choose(combat(health=32), 5))
        self.assertIsNone(pilot.choose(combat(action=0, health=42, flags=0), 6))
        self.assertIsNone(pilot.choose(combat(action=0, flags=0, hits=29), 7))

    def test_distant_in_range_cooldown_is_not_a_request_to_walk(self):
        # The last target was 34.45 away and the attack reached 35. The
        # projectile connected one frame before the combat flag appeared.
        pilot = Pilot()
        ready = combat(position=(0., 0., 0.), destination=(0., 0., 34.45),
                       flags=0, reach=35, hits=17, action=1)
        cast = pilot.choose(ready, 1.)
        pilot.sent(ready, cast, 1.05, .05)
        wait = replace(ready, action=0)
        self.assertIsNone(pilot.choose(wait, 1.65))
        landed = replace(wait, hits=20, target_health=72)
        self.assertIsNone(pilot.choose(landed, 2.15))
        self.assertIsNone(pilot.choose(replace(landed, flags=129), 2.35))
        self.assertEqual(pilot.choose(replace(landed, action=1), 2.55).button, 1)
        beyond = replace(landed, destination=(0., 0., 36.))
        self.assertIsInstance(pilot.choose(beyond, 3.), Move)

    def test_rejected_ranged_attack_retries_before_running_into_melee(self):
        pilot = Pilot()
        frame = combat(position=(0., 0., 0.), destination=(34., 0., 0.), flags=0)
        now = 1.
        # Occluded target with a clear heading. A rejected ability must
        # lead to a finite reposition, even if the target is still in sight.
        for _ in range(130):
            action = pilot.choose(frame, now)
            if action:
                duration = action.seconds if isinstance(action, Move) else .05
                now += duration
                pilot.sent(frame, action, now, duration)
                if isinstance(action, Move):
                    self.assertEqual(action.key, "W")
                    x = frame.position[0]+6*duration
                    frame = replace(frame, position=(x, 0., 0.))
                elif pilot.casts == 3:
                    break
            now += .11
        self.assertEqual(pilot.casts, 3)
        self.assertGreater(frame.position[0], 3.)
        self.assertLess(frame.position[0], 12.)
        self.assertEqual(pilot.missed, 2)

    def test_missed_selection_resumes_walking_without_spam(self):
        pilot = Pilot()
        marker = search()
        pilot.sent(marker, pilot.choose(marker, 1), 1.06, .05)
        self.assertIsInstance(pilot.choose(marker, 1.9), Move)
        self.assertIsNone(Pilot().choose(search(controls=0, reach=0), 2))
        no_location = search(source=Source.NONE, destination=None)
        pilot = Pilot()
        for n in range(12):
            action = pilot.choose(no_location, n)
            if action:
                pilot.sent(no_location, action, n+.06, .05)
        self.assertLessEqual(pilot.selections, 3)

    def test_hold_on_completion_or_unknown_goal_and_no_free_targeting(self):
        for kind in (Kind.CONFIRM, Kind.UNKNOWN, Kind.IDLE):
            self.assertIsNone(Pilot().choose(search(kind=kind), 1))
        for kind in (Kind.DEFEND, Kind.ESCORT):
            self.assertEqual(Pilot().choose(search(kind=kind, source=Source.NEARBY), 2).button, 7)
        interact = search(kind=Kind.INTERACT, controls=0)
        self.assertIsInstance(Pilot().choose(interact, 1), Move)
        close = replace(interact, destination=interact.position)
        self.assertIsNone(Pilot().choose(close, 1))
        for frame in (combat(flags=4), combat(flags=32), combat(flags=3), combat(quest=0),
                      combat(objective=0), combat(health=0), combat(done=6)):
            for action in (Click(2, "cast"), Move("W", .14, "test")):
                self.assertFalse(permits(frame, action))
        self.assertFalse(permits(combat(action=3), Click(2, "cast")))
        self.assertFalse(permits(search(), Click(1, "cast")))
        self.assertFalse(permits(combat(), Click(7, "search")))
        with self.assertRaises(ValueError):
            Click(11, "unknown")

    def test_matching_interaction_waits_for_server_credit_and_never_attacks(self):
        pilot = Pilot()
        candidate = search(source=Source.NEARBY, kind=Kind.INTERACT, reach=3)
        self.assertEqual(pilot.choose(candidate, 1).button, 7)
        far = combat(kind=Kind.INTERACT, source=Source.INTERACTION, action=0,
                     flags=0, reach=3)
        self.assertEqual(pilot.choose(far, 2).key, "W")
        near = replace(far, destination=(18., -9., 4.), action=8)
        use = pilot.choose(near, 3)
        self.assertEqual(use.button, 8)
        self.assertFalse(permits(replace(near, flags=1), use))
        self.assertFalse(permits(replace(near, action=1), Click(1, "attack")))
        self.assertFalse(permits(replace(near, destination=far.destination), use))
        pilot.sent(near, use, 3.1, .05)
        self.assertIsNone(pilot.choose(near, 4))
        self.assertIsNone(pilot.choose(near, 8))
        self.assertEqual(pilot.choose(replace(near, done=2, target=555), 10).button, 8)
        self.assertEqual((pilot.casts, pilot.interactions), (0, 1))

    def test_stay_with_guide_without_clicking_it_or_racing_to_the_end_marker(self):
        p = Pilot()
        guide = search(kind=Kind.ESCORT, source=Source.NEARBY, controls=37,
                       position=(0., 5., 0.), destination=(12., 5., 0.))
        self.assertIsInstance(p.choose(guide, 1.), Move)
        self.assertFalse(permits(guide, Click(7, "do not target the guide")))
        self.assertIsNone(p.choose(replace(guide, destination=(4., 5., 0.)), 1.2))
        lost = replace(guide, source=Source.MARKER, destination=(60., 5., 0.), controls=5)
        self.assertIsNone(p.choose(lost, 1.5))
        assist = replace(guide, controls=7)
        self.assertEqual(p.choose(assist, 1.7).button, 7)
        self.assertIsInstance(p.choose(guide, 2.), Move)
        self.assertIsInstance(p.choose(replace(lost, objective=777, kind=Kind.TRAVEL), 2.3), Move)
        self.assertIsNone(Pilot().choose(replace(guide, flags=128), 1.))

    def test_no_credit_or_response_has_a_deadline(self):
        pilot = Pilot()
        pilot.choose(search(), 1.)
        with self.assertRaises(Stop):
            pilot.choose(search(), 130.)

    def test_long_escort_requires_measured_progress_for_both_actors(self):
        def guide(player, npc):
            return search(kind=Kind.ESCORT, controls=37, source=Source.NEARBY,
                          position=(player, 8., 0.), destination=(npc, 8., 0.))
        p = Pilot()
        for i in range(15):
            self.assertIsNone(p.choose(guide(i*5., i*5.+4), 1.+10*i))
        # Losing ground, circling, stationary guides or an unrelated
        # player displacement cannot keep the adventure alive forever.
        for player, npc in ((0., 24.), (5., 4.), (2., 6.)):
            p = Pilot()
            p.choose(guide(0., 4.), 1.)
            p.choose(guide(player, npc), 85.)
            with self.assertRaises(Stop):
                p.choose(guide(0., 4.), 92.)

    def test_failed_heal_does_not_suppress_a_valid_defensive_cast(self):
        p = Pilot()
        hurt = combat(health=48, flags=129, controls=77, action=2, source=Source.ATTACKER)
        first = p.choose(hurt, 1.)
        self.assertEqual(first.button, 9)
        self.assertTrue(permits(hurt, first))
        p.sent(hurt, first, 1.05, .05)
        self.assertEqual(p.choose(hurt, 1.8).button, 2)
        retry = p.choose(hurt, 5.5)
        self.assertEqual(retry.button, 9)
        p.sent(hurt, retry, 5.6, .05)
        self.assertEqual(p.choose(hurt, 10.).button, 2)
        self.assertIsNone(p.choose(replace(hurt, health=30), 11.))
        self.assertEqual(p.heals, 2)

    def test_active_defense_during_a_non_combat_objective(self):
        for kind in (Kind.INTERACT, Kind.UNKNOWN):
            active = combat(kind=kind, flags=129, source=Source.ATTACKER)
            self.assertEqual(Pilot().choose(active, 1.).button, 2)
            for source in (Source.ASSIST, Source.OBJECTIVE):
                bystander = replace(active, source=source)
                self.assertIsNone(Pilot().choose(bystander, 1.))
                self.assertFalse(permits(bystander, Click(2, "attack")))
            self.assertFalse(permits(replace(active, flags=0), Click(2, "attack")))

    def test_self_heal_is_bounded_and_never_authorizes_an_attack(self):
        p = Pilot()
        hurt = search(action=9, health=30, controls=8, flags=129)
        heal = p.choose(hurt, 1.)
        self.assertEqual(heal.button, 9)
        for other in (dict(health=0), dict(health=55), dict(flags=3), dict(controls=0),
                      dict(flags=9), dict(quest=0), dict(action=1)):
            self.assertFalse(permits(replace(hurt, **other), heal))
        p.sent(hurt, heal, 1.05, .05)
        self.assertIsNone(p.choose(hurt, 1.9))
        again = p.choose(hurt, 6.)
        self.assertEqual(again.button, 9)
        p.sent(hurt, again, 6.05, .05)
        self.assertIsNone(p.choose(hurt, 11.))
        self.assertEqual((p.heals, p.casts), (2, 0))
        self.assertIsNone(p.choose(search(health=76), 12.))
        self.assertEqual(p.choose(search(health=81), 13.).button, 7)
        self.assertEqual(p.choose(hurt, 14.).button, 9)

    def test_travel_and_placement_require_distinct_points_and_wait_for_credit(self):
        travel = search(kind=Kind.TRAVEL, controls=0)
        self.assertIsInstance(Pilot().choose(travel, 1.), Move)
        self.assertIsNone(Pilot().choose(replace(travel, destination=travel.position), 1.))
        self.assertFalse(permits(travel, Click(7, "select")))
        tool = replace(travel, kind=Kind.TOOL, radius=0, controls=16)
        self.assertIsInstance(Pilot().choose(tool, 1.), Move)
        for bad in (dict(destination=(20., 0., 3.)), dict(target=41), dict(flags=1),
                    dict(controls=0), dict(radius=18), dict(health=50), dict(source=Source.NEARBY)):
            self.assertIsNone(Pilot().choose(replace(tool, **bad), 1.))
        p = Pilot()
        close = replace(tool, destination=tool.position, action=10)
        put = p.choose(close, 1.)
        self.assertEqual(put.button, 10)
        for bad in (dict(destination=tool.destination), dict(controls=0), dict(target=42),
                    dict(flags=128), dict(action=1), dict(flags=1), dict(health=50)):
            self.assertFalse(permits(replace(close, **bad), put))
        p.sent(close, put, 1.1, .04)
        self.assertIsNone(p.choose(close, 5.))
        self.assertIsNone(p.choose(replace(close, done=2, destination=(17., -9., 3.)), 7.))
        another = replace(close, done=2, position=(26., -9., 4.), destination=(26., -9., 3.))
        for count in (None, 0, 1):
            self.assertIsNone(p.choose(replace(another, done=count), 8.))
        self.assertEqual(p.choose(another, 9.).button, 10)
        self.assertEqual((p.placements, p.casts), (1, 0))
