"""Offline regression cases for hazards at corridor and arrival boundaries.

Feed synthetic 50 ms observations directly to CorridorFollower.update. No
physical control, sensors or combat simulation is involved. Run from the
repository root with python -B -m unittest discover -s tests -p test_corridor_recovery.py.
"""
from dataclasses import replace
import unittest

from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.journey_safety import HealthSample


CLEAR = HealthSample(tick=0., identity="synthetic-journey", current=100, maximum=100,
                     combat=False, dead=False, target=False, released=True,
                     attacked=False, stop=False, fresh=True)


class CorridorRecoveryTests(unittest.TestCase):
    def straight(self, distance=10.):
        path = Corridor([(0., 0., 0.), (0., 0., distance)], .7)
        self.follower = CorridorFollower(path, CLEAR.identity)

    def observe(self, step, z, *, yaw=0., **changes):
        """Check every hold and terminal intent relinquishes both movement axes."""
        sample = replace(CLEAR, tick=step / 20, **changes)
        intent = self.follower.update((0., 0., z), yaw, sample)
        if intent.state in {"holding", "settling", "stopped", "blocked", "arrived"}:
            self.assertFalse(intent.forward)
            self.assertEqual(intent.turn_degrees, 0.)
            self.assertEqual(intent.forward_seconds, 0.)
        return intent

    def enter_destination(self):
        # The first in-tolerance position still belongs to the last forward step.
        self.straight(.5)
        self.assertTrue(self.observe(0, 0.).forward)
        self.assertEqual(self.observe(1, .30, released=False).state, "settling")

    def test_attack_cannot_discard_an_outstanding_arrival_release(self):
        self.enter_destination()
        failure = self.observe(2, .30, attacked=True, released=False)
        self.assertEqual(failure.state, "stopped")
        self.assertEqual(failure.reason, "arrival-release-failed")
        self.assertEqual(self.observe(3, .30), failure)

    def test_arrival_dwell_begins_at_first_confirmed_release(self):
        self.enter_destination()
        # The first release is at .10, so a .25 arrival would have only
        # .15 seconds of release observations instead of the full .20.
        for step in range(2, 6):
            self.assertEqual(self.observe(step, .30).state, "settling")
        for step in (6, 7):
            outcome = self.observe(step, .30)
        self.assertEqual(outcome.state, "arrived")

    def test_stop_at_quiet_boundary_precedes_displaced_resume(self):
        self.straight()
        self.observe(0, 0.)
        self.assertEqual(self.observe(1, .30, attacked=True, released=False).state, "holding")
        for step in range(2, 42):
            self.assertEqual(self.observe(step, .30).state, "holding")
        stop = self.observe(42, .43, stop=True)
        self.assertEqual((stop.state, stop.reason), ("stopped", "stop-requested"))
        self.assertEqual(self.observe(43, .30), stop)

    def test_last_quiet_observation_still_requires_a_stationary_actor(self):
        self.straight()
        self.observe(0, 0.)
        self.observe(1, .30, attacked=True, released=False)
        for step in range(2, 42):
            self.observe(step, .30)
        # A .13 displacement is well inside the straight corridor and below
        # its one-step jump bound. It still invalidates the stationary hold.
        blocked = self.observe(42, .43)
        self.assertEqual((blocked.state, blocked.reason), ("blocked", "displaced-during-hold"))
        self.assertEqual(self.observe(43, .30), blocked)

    def test_hold_on_a_crossing_keeps_the_original_branch(self):
        # The final destination lies on the first leg. Recovery here must
        # still follow the untraveled loop before accepting that destination.
        path = Corridor([(0., 0., 0.), (0., 0., 3.), (4., 0., 3.),
                         (4., 0., 1.5), (0., 0., 1.5)], .7)
        self.follower = CorridorFollower(path, CLEAR.identity)
        for step in range(5):
            self.assertTrue(self.observe(step, step * .30, released=step == 0).forward)
        self.assertEqual(self.observe(5, 1.5, released=False, attacked=True).state, "holding")
        held_at = self.follower.progress
        for step in range(6, 46):
            self.assertEqual(self.observe(step, 1.5).state, "holding")
            self.assertEqual(self.follower.progress, held_at)
        # A new alignment is legitimate at this early bend. Apply only
        # those turns until the controller first requests forward motion.
        yaw = 0.
        for step in range(46, 55):
            intent = self.observe(step, 1.5, yaw=yaw, released=step == 46)
            if intent.state != "aligning":
                break
            yaw += intent.turn_degrees
        self.assertTrue(intent.forward)
        self.assertAlmostEqual(self.follower.progress, 1.5)

    def test_rotated_during_hold_realigns_before_restarting_forward(self):
        # A 90-degree offset on this narrow straight used to trigger forward
        # motion at 72.8 degrees and then immediately hit the corridor veto.
        self.straight()
        for step in range(5):
            self.observe(step, step * .30, released=step == 0)
        self.observe(5, 1.5, released=False, attacked=True)
        for step in range(6, 46):
            yaw = min(90., (step - 5) * 9.)
            self.assertEqual(self.observe(step, 1.5, yaw=yaw).state, "holding")
        for step in range(46, 66):
            intent = self.observe(step, 1.5, yaw=yaw, released=step == 46)
            if intent.state != "aligning":
                break
            yaw += intent.turn_degrees
        self.assertTrue(intent.forward)
        self.assertLessEqual(abs(yaw), 12.)

    def test_unresponsive_heading_cannot_request_turns_indefinitely(self):
        self.straight()
        self.assertEqual(self.observe(0, 0., yaw=180.).state, "aligning")
        # Fresh observations keep returning the same heading despite turn
        # requests. Five seconds allows several complete nominal reversals.
        for step in range(1, 101):
            intent = self.observe(step, 0., yaw=180.)
            if intent.state != "aligning":
                break
        self.assertIn(intent.state, {"blocked", "stopped"})
        self.assertEqual(self.observe(step + 1, 0.), intent)

    def test_short_last_leg_cannot_bypass_the_destination_stop_plane(self):
        # The last two points are <.1 apart. An actor still on the prior
        # leg enters the endpoint disk from the forbidden side of its plane.
        path = Corridor([(0., 0., 0.), (0., 0., 1.70), (-.08, 0., 1.65)], .7)
        self.follower = CorridorFollower(path, CLEAR.identity)
        for step in range(5):
            self.assertTrue(self.observe(step, step * .30, released=step == 0).forward)
        self.assertLess(path.end_room((0., 0., 1.50)), 0.)
        blocked = self.observe(5, 1.50, released=False)
        self.assertEqual((blocked.state, blocked.reason), ("blocked", "past-stop-plane"))
        self.assertEqual(self.observe(6, 1.50), blocked)
