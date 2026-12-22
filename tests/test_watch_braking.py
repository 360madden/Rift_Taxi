"""Read-only delayed feedback on a fictional deck. No private course data."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from test_watch_sim import fixture
from rift_taxi import watch_driver as steering
from rift_taxi import watch_reports as reports
from rift_taxi import watch_braking as braking
from rift_taxi.watch_verify import check, identifier
from rift_taxi.watch_drive import Course, Scenario, run
from rift_taxi.watch_dynamics import IDLE, Observation, Response, Timing
from rift_taxi.watch_traffic import Box


def pose(tick, x):
    return Observation(tick, (x, 0., 0.), 0.)


class BrakeTests(unittest.TestCase):
    def test_equal_overshoots_with_a_minimum_tap_use_one_checked_angled_step(self):
        # Choose cruise speed so the first stop is half the minimum
        # possible tap beyond the center. With 20/150 ms ramps, a
        # one-tick pulse travels 85 ms at cruise. Both ends are outside
        # the measured circle, even with perfect observations.
        speed = 140/(1044*.02+.0225)
        case = Scenario("clear", 1179, Response(speed, 180., 20, 150, 40),
                        Timing(80, 0, 40, 0, 40, noise=0))
        course = Course(fixture())
        old = run(course, case, replace(steering.TUNED, retry_feedback=False, retry_limit=14,
                                        aim_inside=False))
        self.assertEqual(old["reason"], "arrival-miss")
        self.assertAlmostEqual(old["metrics"]["finalXZ"], speed*.0425, places=4)
        new = run(course, case, replace(steering.TUNED, retry_feedback=True))
        self.assertEqual(check(course, new)["outcome"], "model-arrived")
        taps = [e for e in new["events"] if e["kind"] == "trim"]
        self.assertEqual([e["ticks"] for e in taps], [1, 1, 1])
        self.assertAlmostEqual(taps[1]["gap"], speed*.0425, places=4)
        self.assertEqual([abs(e.get("offsetDegrees", 0)) for e in taps], [0, 60, 0])
        self.assertLess(new["metrics"]["finalXZ"], .14)
        self.assertLess(new["metrics"]["turnDegrees"], old["metrics"]["turnDegrees"])
        self.assertEqual(abs(reports.pulse_rows(new)[1]["offsetDegrees"]), 60)
        # The driver has only two positions quantized to four decimals.
        x = course.points[-1].xyz[0]
        measured = round(x+speed*.0425, 4) - round(x-speed*.0425, 4)
        self.assertEqual(reports.pulse_rows(new)[1]["priorTravel"], measured)

    def test_angled_step_needs_a_checked_way_out_and_back_and_an_attempt_to_spare(self):
        course = Course(fixture())
        d = steering.Driver(course.surface, course.points,
                            replace(steering.TUNED, retry_feedback=True))
        d.retry_model = braking.PulseResponse(.134, ((1., 1., 7.5),))
        d.last_travel, d.correct_since, d.corrections = .57, 0, 1
        origin = (7349.715, 0., 0.)
        position = (7350.285, 0., 0.)
        left = Box("left", (7349., -1., .85), (7351., 2., 2.))
        right = Box("right", (7349., -1., -2.), (7351., 2., -.85))
        d.latest = Observation(60, position, 0., (left, right))
        self.assertIsNone(d._angled_step(60, origin, 1, .285))
        d.latest = Observation(60, position, 0., (left,))
        self.assertIsNone(d._angled_step(60, origin, 2, .285))
        self.assertIsNone(d._angled_step(190, origin, 1, .285))
        d.corrections = 3
        self.assertIsNone(d._angled_step(60, origin, 1, .285))
        d.corrections = 1
        target, _ = d._angled_step(60, origin, 1, .285)
        self.assertLess(target[2], 0.)
        self.assertIsNone(d._angled_step(60, origin, 1, .285))

    def test_refit_distinguishes_the_short_move_of_a_slow_start_from_a_coasting_tap(self):
        # At 6 units/s a single 20 ms push travels .024 units under
        # matching 100 ms ramps, or .54 with a 20 ms start and 160 ms brake.
        model = braking.PulseResponse(.12, ((1., 1., 8.), (.9, 5., 5.)))
        slow = model.refit(1, .024)
        self.assertAlmostEqual(slow.travel(1), .024)
        self.assertAlmostEqual(model.travel(1), .54)
        # An implausible jump must leave at least one finite candidate.
        self.assertGreater(slow.refit(2, 3.).travel(1), 0.)

    def test_prior_pulse_must_be_corroborated_before_extending_a_retry(self):
        course = Course(fixture())
        d = steering.Driver(course.surface, course.points,
                            replace(steering.TUNED, retry_feedback=True))
        d.pulse_model = braking.PulseResponse(.12, ((1., 1., 8.), (.9, 5., 5.)))
        d.latest = Observation(100, (7349.62, 0., 0.), 0.)
        d.prior_pulse = ((7349.596, 0., 0.), 1)
        d._record_pulse(1, .024)
        self.assertEqual(d._trim_ticks(.38)[0], 1)
        d._record_pulse(1, .024)
        self.assertGreater(d._trim_ticks(.38)[0], 1)
        # Same hold would now reach the circle. Keep its duration.
        self.assertEqual(d._trim_ticks(.295)[0], 1)

    def test_accept_a_shorter_tap_only_when_close_and_supported_by_the_fit(self):
        course = Course(fixture())
        d = steering.Driver(course.surface, course.points, steering.TUNED)
        # One tick moves .12. At .33 that lands safely inside the
        # measured circle. A longer tap leaves less room for key jitter.
        d.pulse_model = braking.PulseResponse(.12, ((1., 1., 1.),))
        self.assertEqual(d._trim_ticks(.33), (1, None))
        self.assertEqual(d._trim_ticks(.43), (3, None))
        d.policy = replace(d.policy, aim_inside=False)
        self.assertEqual(d._trim_ticks(.33), (2, None))

    def test_first_tap_can_grow_a_tick_when_both_ramps_then_reach_the_circle(self):
        course = Course(fixture())
        d = steering.Driver(course.surface, course.points, steering.TUNED)
        # Models predict .024 or .42 on one tick, .096 or .54 on two.
        # Only the second choice succeeds on both from a .312 gap.
        d.pulse_model = braking.PulseResponse(.12, ((.7, 5., 5.), (.3, 1., 6.)))
        self.assertEqual(d.pulse_model.duration(.312-d.policy.trim_bias), 1)
        self.assertEqual(d._trim_ticks(.312), (2, None))
        d.measured_taps = 1
        self.assertEqual(d._trim_ticks(.312), (1, None))

    def test_short_applied_holds_do_not_extend_a_cruise_length_request(self):
        # Two shortened holds can look like a slow start. Keep the
        # original 60 ms request if that is already the best estimate
        # based on full runs, even when tap feedback suggests 100 ms.
        course = Course(fixture())
        d = steering.Driver(course.surface, course.points, steering.TUNED)
        d.pulse_model = braking.PulseResponse(.12, ((1., 1., 1.),))
        d.retry_model = braking.PulseResponse(.12, ((1., 8., 8.),))
        d.measured_taps, d.last_travel = 2, .025
        d.prior_pulse = ((7349.55, 0., 0.), 4)
        d.latest = Observation(100, (7349.58, 0., 0.), 0.)
        self.assertEqual(d._trim_ticks(.42), (3, None))
        self.assertIs(d.prediction, d.pulse_model)
        d.policy = replace(d.policy, retry_limit=14)
        self.assertEqual(d._trim_ticks(.42), (5, None))
        self.assertIs(d.prediction, d.retry_model)

    def test_do_not_tap_from_a_newly_observed_position_inside_the_goal(self):
        course = Course(fixture())
        d = steering.Driver(course.surface, course.points,
                            replace(steering.TUNED, learn_pulses=True))
        d.started, d.corrections, d.correct_since = True, 1, 0
        d.progress = d.total
        x, y, z = d.goal
        # After a turn, a new reading puts the body inside the circle.
        # No forward command, and no immediate acceptance without rest.
        for tick in range(25):
            obs = Observation(tick, (x-.276, y, z), 0.)
            self.assertEqual(d.step(tick, obs), IDLE)
            self.assertEqual(d.done, tick == 24)
        self.assertNotIn("trim", [e["kind"] for e in d.events])

    def test_conflicting_rest_readings_get_one_fresh_check_before_another_turn(self):
        course = Course(fixture())
        for last, next_gap in ((.281, .277), (.279, .282)):
            d = steering.Driver(course.surface, course.points,
                                replace(steering.TUNED, learn_pulses=True))
            d.finishing = 0
            x, y, z = d.goal
            sample = lambda t, gap: Observation(t, (x-gap, y, z), 0.)
            readings = {6: .279, 12: .281, 18: .277, 25: last}
            for t in range(26):
                self.assertEqual(d.step(t, sample(t, readings[t]) if t in readings else None), IDLE)
            self.assertFalse(d.done)
            self.assertEqual(d.corrections, 0)
            for t in (26, 27):
                self.assertEqual(d.step(t, sample(25, last)), IDLE)
                self.assertFalse(d.done)
                self.assertEqual(d.corrections, 0)
            self.assertEqual(d.step(28, sample(27, next_gap)), IDLE)
            self.assertEqual(d.done, next_gap <= .28)
            self.assertEqual(d.corrections, int(next_gap > .28))

    def test_borderline_recheck_cannot_bypass_read_expiry(self):
        course = Course(fixture())
        d = steering.Driver(course.surface, course.points,
                            replace(steering.TUNED, learn_pulses=True))
        d.finishing = 0
        x, y, z = d.goal
        readings = {6: .282, 15: .277, 25: .279}
        for t in range(42):
            obs = Observation(t, (x-readings[t], y, z), 0.) if t in readings else None
            self.assertEqual(d.step(t, obs), IDLE)
        self.assertEqual(d.reason, "stale-reading")
        self.assertFalse(d.done)

    def test_ambiguous_coasting_prefers_a_pulse_safe_across_plausible_responses(self):
        # Both candidates start in 20 ms. A long brake adds .4 u.
        # A four-tick tap centers the most likely curve but overshoots
        # by .4 on the other. Two ticks leaves only .2 in either case.
        model = braking.PulseResponse(.10, ((.55, 1., 1.), (.45, 1., 9.)))
        self.assertEqual(model.duration(.40), 2)
        self.assertAlmostEqual(model.travel(2), .2)
        low, high = model.bounds(2)
        self.assertAlmostEqual(low, .2)
        self.assertAlmostEqual(high, .6)

    def test_pulse_report_distinguishes_requested_from_actual_travel(self):
        # The first W correction in this draw was requested for four
        # ticks, applied for six. The 20 ms start and 150 ms brake add
        # 65 ms of effective cruise, so 6.4 * .185 = 1.184 units.
        case = Scenario("clear", 7, Response(6.4, 180., 20, 150, 40),
                        Timing(100, 40, 60, 20, 40, noise=0))
        old = steering.PREVIOUS
        r = run(Course(fixture()), case, old)
        first = reports.pulse_rows(r)[0]
        self.assertEqual(first["requestedMs"], 80)
        self.assertEqual(first["appliedMs"], 120)
        self.assertAlmostEqual(first["travel"], 1.184, places=4)
        self.assertAlmostEqual(first["gap"], .576, places=4)
        self.assertIsNone(first["predicted"])
        self.assertIsNone(first["bounds"])

    def test_replay_compares_steering_under_the_same_inputs_and_audits_every_run(self):
        course = Course(fixture())
        case = Scenario("clear", 1179, Response(6.4, 180., 20, 190, 40),
                        Timing(100, 0, 60, 0, 40, noise=0))
        old = steering.PREVIOUS
        new = replace(old, learn_pulses=True)
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)/"review"
            selected, control, prior = reports.replay(course, case, new, out, against=old)
            self.assertEqual(prior, run(course, case, old))
            self.assertEqual(selected["scenario"], prior["scenario"])
            self.assertEqual(selected["status"], "model-arrived")
            self.assertFalse(control["recovery"])
            self.assertEqual(prior["reason"], "correction-budget")
            audits = json.loads((out/"audit.json").read_bytes())
            self.assertEqual(len(audits), 3)
            for i, file in enumerate(("journey", "control", "comparison")):
                saved = json.loads((out/(file+".json")).read_bytes())
                self.assertEqual(check(course, saved), audits[i])
                self.assertEqual(identifier((selected, control, prior)[i]), audits[i]["reportId"])
            pulse = reports.pulse_rows(selected)[0]
            self.assertAlmostEqual(pulse["predicted"], .672, places=4)
            low, high = pulse["bounds"]
            self.assertLessEqual(low, pulse["predicted"])
            self.assertGreaterEqual(high, pulse["predicted"])
            self.assertAlmostEqual(pulse["endXZ"], .096, places=4)

    def test_off_axis_release_by_goal_waits_for_rest_before_restarting(self):
        # A late steering release can take us almost perpendicular to
        # the last leg. The usual sharp-turn gate drops W here. That
        # release must start the stop, even before the goal plane.
        course = Course(fixture())
        d = steering.Driver(course.surface, course.points,
                            replace(steering.TUNED, learn_braking=True))
        d.started, d.previous = True, "W"
        d.progress = d.total-1.5
        for _ in range(30):
            d.forecast.commit("W")
        off = Observation(30, (7349.48, 0., -.22), 272.)
        self.assertEqual(d.step(30, off), IDLE)
        self.assertEqual(d.mode, "settling")
        self.assertEqual(d.events[-1]["kind"], "brake")
        for tick in range(31, 39):
            self.assertEqual(d.step(tick, None), IDLE)
        self.assertFalse(d.done)

    def test_delayed_positions_distinguish_a_short_ramp_from_a_long_coast(self):
        # Cruise at 5 units/s. A 40 ms lag and a 40 ms acceleration
        # ramp give the first .025 units of travel at tick 3.
        brakes = steering.BrakeHistory()
        brakes.launch(0, pose(0, 0.))
        for tick, x in ((2, 0.), (3, .025), (4, .1), (10, .7), (26, 2.3)):
            brakes.observe(pose(tick, x), 5.)
        # The same lag and a 160 ms brake add .6 units. Halfway
        # through deceleration the remaining distance is .1.
        brakes.release(100, pose(100, 9.7))
        for tick, x in ((102, 9.9), (106, 10.2), (110, 10.3), (120, 10.3)):
            brakes.observe(pose(tick, x), 5.)
        # One 20 ms tap reaches half speed, then coasts for 80 ms.
        # Two ticks reach cruise. Three ticks add .1 u of full speed.
        model = brakes.response(5., 2)
        self.assertAlmostEqual(model.travel(1), .125, delta=.025)
        self.assertAlmostEqual(model.travel(2), .50, delta=.035)
        self.assertAlmostEqual(model.travel(3), .60, delta=.035)

    def test_no_earlier_traffic_can_still_learn_from_the_final_release(self):
        # A short launch and long coast. A single 20 ms tap travels
        # .672 units, enough to close the .576 gap. Repeated long taps
        # overshoot, force near-180 degree reversals and exhaust the clock.
        course = Course(fixture())
        case = Scenario("clear", 1179, Response(6.4, 180., 20, 190, 40),
                        Timing(100, 0, 60, 0, 40, noise=0))
        before = run(course, case, replace(steering.PREVIOUS, learn_braking=True))
        after = run(course, case, replace(steering.TUNED, learn_pulses=True))
        self.assertEqual(before["reason"], "correction-budget")
        self.assertEqual(after["status"], "model-arrived")
        self.assertEqual([e["ticks"] for e in after["events"] if e["kind"] == "trim"], [1])
        self.assertAlmostEqual(after["metrics"]["finalXZ"], .096, places=4)
        self.assertLess(after["metrics"]["turnDegrees"], before["metrics"]["turnDegrees"])

    def test_turning_after_acceleration_does_not_change_learned_ramp(self):
        # The first 0.4 units were eastward, then the driver turned
        # and travelled north. A chord through the corner would falsely
        # suggest a slow launch and command an unnecessarily long tap.
        def response(turn):
            h = steering.BrakeHistory()
            h.launch(0, pose(0, 0.))
            for tick, x in ((2, 0.), (3, .025), (4, .1), (7, .4)):
                h.observe(pose(tick, x), 5.)
            for tick in (11, 15, 19, 24):
                travelled = (tick-7)*.1
                point = (.4, 0., travelled) if turn else (.4+travelled, 0., 0.)
                h.observe(Observation(tick, point, 0.), 5.)
            h.release(100, pose(100, 9.7))
            for tick, x in ((102, 9.9), (106, 10.2), (110, 10.3), (120, 10.3)):
                h.observe(pose(tick, x), 5.)
            return h.response(5., 2)

        straight, turning = response(False), response(True)
        self.assertAlmostEqual(straight.travel(2), .50, delta=.035)
        self.assertAlmostEqual(turning.travel(2), straight.travel(2), delta=.04)

    def test_a_sparse_later_stop_does_not_erase_the_first_braking_curve(self):
        h = steering.BrakeHistory()
        h.launch(0, pose(0, 0.))
        for t in range(1, 26):
            x = .025 if t == 3 else max(0., (t-3)*.1)
            h.observe(pose(t, x), 5.)
        # A 160 ms brake, measured while stopping for a cart. The
        # final stop has no mid-ramp samples. A lag-only fit would
        # explain it equally well with an 80 ms brake and later release.
        h.release(100, pose(100, 9.7))
        for tick, x in ((102, 9.9), (104, 10.075), (106, 10.2),
                        (108, 10.275), (110, 10.3), (120, 10.3)):
            h.observe(pose(tick, x), 5.)
        h.release(200, pose(200, 19.7))
        for tick in (211, 217, 223):
            h.observe(pose(tick, 20.3), 5.)
        self.assertAlmostEqual(h.response(5., 4).travel(2), .50, delta=.045)

    def test_stop_estimate_subtracts_travel_before_the_requested_release(self):
        # At 5 u/s the body advanced 0.4 u between the last captured
        # position and the release. It travelled another 0.8 u during
        # actuation and braking. A late capture narrows the initial gap.
        stops = steering.BrakeHistory()
        stops.release(100, pose(90, 4.0))
        for obs in (pose(96, 4.6), pose(104, 5.4), pose(112, 5.8), pose(120, 5.8)):
            stops.observe(obs, 5.)
        self.assertAlmostEqual(stops.travel_seconds, .160)
        # Repeated captures after settling must not count as new stops.
        stops.observe(pose(140, 6.), 5.)
        self.assertAlmostEqual(stops.travel_seconds, .160)

    def test_moving_or_repeated_capture_cannot_teach_a_stop(self):
        stops = steering.BrakeHistory()
        stops.release(100, pose(96, 4.6))
        stops.observe(pose(119, 5.85), 5.)
        stops.observe(pose(124, 5.95), 5.)
        for _ in range(40):
            stops.observe(pose(124, 5.95), 5.)
        self.assertIsNone(stops.travel_seconds)
        stops.restart()
        stops.observe(pose(145, 5.95), 5.)
        self.assertIsNone(stops.travel_seconds)

    def test_driver_uses_a_measured_yield_to_brake_before_a_long_coast(self):
        # 6 u/s, 40 ms actuation and 260 ms braking. The constant
        # forecast stops late on a flat approach. This cart yields
        # an earlier measurement of the same response.
        course = Course(fixture())
        scenario = Scenario("crossing", 1179, Response(6., 180., 20, 260, 40),
                            Timing(40, 0, 40, 0, 40, noise=0))
        old = run(course, scenario, replace(steering.TUNED, learn_braking=False))
        new = run(course, scenario, replace(steering.TUNED, learn_braking=True))
        brake = lambda r: next(e for e in r["events"] if e["kind"] == "brake")
        self.assertGreater(old["metrics"]["corrections"], 0)
        self.assertLess(brake(new)["tick"], brake(old)["tick"])
        self.assertEqual(new["metrics"]["corrections"], 0)
        self.assertEqual(new["status"], "model-arrived")
        self.assertLessEqual(new["metrics"]["finalXZ"], .30)
        self.assertTrue(new["settled"] and new["stopped"])
        self.assertEqual(new["samples"][-1]["keys"], IDLE)
        self.assertFalse(new["contacts"])
