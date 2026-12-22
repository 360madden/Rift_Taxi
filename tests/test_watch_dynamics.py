"""Watch dynamics, transport, and recovery checks on a fictional flat deck.

No game, Windows APIs, private inputs, browser or user settings. Keep the
course independent of the reviewed private package. The tests exercise the
actual steering, surface and experiment clock, including intentional faults.
"""
from dataclasses import replace
import math
import unittest

from test_watch_sim import fixture, floor
from rift_taxi.watch_cases import PROFILES, SAFE_REASONS, TRIPS, passed
from rift_taxi.watch_drive import Course, Scenario, run
from rift_taxi.watch_driver import Driver, Policy, TUNED
from rift_taxi.watch_dynamics import (
    DT, IDLE, MAX_AGE, KeyChannel, Link, Motion, Observation, Response, Timing, integrate,
)
from rift_taxi.watch_traffic import Actor, Box, Bypass, visible
from rift_taxi.watch_verify import check


ORIGIN = Motion((0., 0., 0.), 0.)


class MotionTests(unittest.TestCase):
    def test_forward_ramp_to_cruise_and_coast_are_integrated(self):
        # v = 6 after 100 ms. The triangular start and stop each travel
        # exactly .3, even when one long integration straddles saturation.
        p = Response(6., 180., 100, 100, 100)
        first = integrate(ORIGIN, "W", p)
        self.assertAlmostEqual(first.speed, 1.2)
        self.assertAlmostEqual(first.xyz[0], .012)
        cruise = integrate(first, "W", p, .18)
        self.assertAlmostEqual(cruise.xyz[0], .9)
        self.assertEqual(cruise.speed, 6.)
        released = integrate(cruise, IDLE, p)
        self.assertGreater(released.xyz[0], cruise.xyz[0])
        self.assertAlmostEqual(released.speed, 4.8)
        stopped = integrate(released, IDLE, p, .12)
        self.assertTrue(stopped.still)
        self.assertAlmostEqual(stopped.xyz[0], 1.2)
        self.assertEqual(integrate(stopped, IDLE, p), stopped)

    def test_partial_tap_and_yaw_inertia(self):
        p = Response(6., 180., 100, 100, 100)
        tap = integrate(ORIGIN, "WA", p)
        coast = integrate(tap, IDLE, p, .2)
        self.assertAlmostEqual(tap.omega, -36)
        self.assertAlmostEqual(tap.yaw, 359.64)
        self.assertAlmostEqual(coast.yaw, 359.28)
        self.assertAlmostEqual(math.hypot(*coast.xyz[::2]), .024)
        self.assertTrue(coast.still)
        # A reversal takes two full ramp durations from +max to -max.
        spin = integrate(ORIGIN, "D", p, .1)
        self.assertAlmostEqual(integrate(spin, "A", p, .1).omega, 0.)

    def test_steering_has_vector_inertia_and_is_bounded(self):
        # Velocity initially points east while the body faces south. A
        # bounded vector change cannot rotate the full gait instantly.
        p = Response(accel_ms=300)
        old = Motion(ORIGIN.xyz, 90, p.speed)
        v = integrate(old, "WD", p)
        self.assertGreater(v.vx, v.vz)
        self.assertGreater(v.vz, 0.)
        self.assertLessEqual(math.hypot(v.vx-old.vx, v.vz), p.speed*DT/.300+1e-12)
        for _ in range(200):
            v = integrate(v, "WD", p)
            self.assertLessEqual(v.speed, p.speed+1e-10)

    def test_invalid_settings_fail_early(self):
        for build in (lambda: Response(speed=math.nan), lambda: Response(spin_ms=0),
                      lambda: Timing(read_ms=39), lambda: Timing(key_ms=True),
                      lambda: Timing(sample_jitter_ms=60), lambda: Timing(loss_pct=101),
                      lambda: Scenario(seed=-1), lambda: Scenario(offset=math.inf),
                      lambda: Scenario(scene="anything"), lambda: Policy(lag=9.5),
                      lambda: Policy(near=3, far=2), lambda: Policy(adaptive=1),
                      lambda: integrate(ORIGIN, "WAD", Response())):
            with self.assertRaises(ValueError):
                build()


class TransportTests(unittest.TestCase):
    def test_ordered_edges_cannot_overtake_or_collapse(self):
        q = KeyChannel()
        keys = [q.step(0, "WD", 4), q.step(1, "W", 0), q.step(2, IDLE, 0)]
        keys += [q.step(i, IDLE, 0) for i in range(3, 7)]
        self.assertEqual(keys, [IDLE]*4+["WD", "W", IDLE])
        self.assertEqual([e["due"] for e in q.edges], [4, 5, 6])

    def test_emergency_stop_cancels_delayed_restart(self):
        q = KeyChannel()
        self.assertEqual(q.step(0, "W", 0), "W")
        q.step(1, "WA", 8)
        q.step(2, "W", 1)
        q.stop()
        q.stop()
        self.assertEqual(q.cancelled, 2)
        self.assertEqual(q.applied, IDLE)
        self.assertFalse(q.queue)
        self.assertTrue(all(q.step(i, "D", 0) == IDLE for i in range(3, 30)))

    def test_no_future_read_and_late_pose_discarded(self):
        link = Link(Timing(sample_ms=20, read_ms=80, read_jitter_ms=0), 11)
        link.capture(0, ORIGIN)
        self.assertIsNone(link.receive(3))
        self.assertEqual(link.receive(4).tick, 0)
        # Arrival order can differ from capture order. A late sample
        # cannot make a stalled position appear to advance.
        link.pending = [(5, 3, Observation(3, ORIGIN.xyz, 30)),
                        (6, 2, Observation(2, ORIGIN.xyz, 20))]
        self.assertEqual(link.receive(5).yaw, 30)
        self.assertIsNone(link.receive(6))
        self.assertEqual(link.newest.tick, 3)
        self.assertEqual(link.discarded, 1)

    def test_jitter_cadence_out_of_order_drops_and_paired_streams(self):
        t = Timing(80, 60, 80, 80, 40, loss_pct=4, spike_pct=5, sample_jitter_ms=20)
        a, b = Link(t, 987), Link(t, 987)
        keys = []
        for i in range(1000):
            a.capture(i, ORIGIN)
            b.capture(i, ORIGIN, blackout=i < 120)
            a.receive(i)
            b.receive(i)
            keys.append(a.delay())
            self.assertEqual(keys[-1], b.delay())
        self.assertGreater(len(set(keys)), 3)
        self.assertGreater(a.discarded, 0)
        self.assertGreater(a.dropped, 0)
        self.assertLess(a.dropped, b.dropped)
        self.assertEqual({y[0]-x[0] for x, y in zip(a.packets, a.packets[1:])}, {1, 2, 3})
        self.assertEqual(a.packets[-100:], b.packets[-100:])
        self.assertEqual(a.captured, a.delivered+a.discarded+a.dropped+len(a.pending))

    def test_sensor_contains_no_future_schedule(self):
        box = Box("cart", (1., 0., -1.), (2., 2., 1.))
        actor = Actor(box, 3, 60, 2., sight=2.)
        self.assertFalse(visible([actor], 2, ORIGIN.xyz))
        self.assertFalse(visible([actor], 3, (-10, 0, 0)))
        sample, = visible([actor], 3, ORIGIN.xyz)
        self.assertEqual(sample, box)
        self.assertFalse(hasattr(sample, "end"))
        self.assertFalse(hasattr(sample, "lateral_speed"))
        self.assertNotEqual(visible([actor], 15, ORIGIN.xyz)[0], sample)
        self.assertFalse(visible([actor], 60, ORIGIN.xyz))
        self.assertEqual(box.clearance((1, -2, 0)), math.inf)


class TripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.course = Course(fixture())
        cls.trips = {k: run(cls.course, Scenario(k)) for k in (*TRIPS, *SAFE_REASONS)}

    def test_all_recovery_scenes_cross_real_controller_and_audit(self):
        for name, r in self.trips.items():
            with self.subTest(scene=name):
                self.assertTrue(passed(r), r["reason"])
                self.assertEqual(check(self.course, r)["outcome"], r["status"])
                self.assertFalse(any(r[k] for k in ("gameInputSent", "physicalQualification",
                                                     "productionInputAuthorized", "corridorClearanceVerified")))
                if name in TRIPS:
                    self.assertEqual(r["status"], "model-arrived")
                    self.assertFalse(r["contacts"])
                    self.assertGreaterEqual(r["metrics"]["quietSeconds"], .30)
                    self.assertTrue(r["settled"] and r["stopped"])
                    self.assertEqual(r["events"][-1]["kind"], "confirmed")
                else:
                    self.assertEqual(r["reason"], SAFE_REASONS[name])

    def test_default_drives_with_incomplete_reads_and_delayed_keys(self):
        r = self.trips["combined"]
        samples = r["samples"]
        self.assertTrue(any(f["request"] != f["keys"] for f in samples))
        self.assertTrue(any(f["keys"] == IDLE and f["speed"] > 0 for f in samples))
        self.assertGreater(r["metrics"]["maxReadDifference"], .1)
        self.assertGreater(r["metrics"]["runningTurnSeconds"], 0)
        self.assertGreater(r["metrics"]["minTrafficClearance"], 0)
        self.assertTrue(any(f["observed"] and f["observed"] != f["forecast"] for f in samples))
        self.assertGreater(len({f["estimatedLagMs"] for f in samples}), 1)
        self.assertTrue(all(s["keys"] == IDLE and not s["speed"] for s in samples[-16:]))
        # Never count the duplicate release as a 20 ms driving interval.
        self.assertEqual(len(samples), samples[-1]["tick"]+2)
        self.assertEqual(samples[-1]["tick"], samples[-2]["tick"])

    def test_recovery_is_causal_and_losing_it_hits_the_same_cargo(self):
        r = self.trips["combined"]
        other = run(self.course, recovery=False)
        self.assertEqual(other["reason"], "no-progress")
        self.assertEqual([c["name"] for c in other["contacts"]], ["A"])
        self.assertFalse(passed(other))
        check(self.course, other)
        detected, detour, rejoin, crossing, approach, wait, resume = r["events"][:7]
        self.assertEqual([e["kind"] for e in r["events"][:7]],
                         ["detected", "bypass", "rejoin", "detected", "approach", "yield", "resume"])
        self.assertEqual(r["packets"][:len(other["packets"])], other["packets"])
        self.assertEqual(r["samples"][:detected["tick"]], other["samples"][:detected["tick"]])
        self.assertGreaterEqual(detected["tick"], detected["captured"])
        self.assertGreater(detour["tick"], detected["tick"])
        self.assertGreater(rejoin["tick"], detour["tick"])
        self.assertGreater(resume["tick"], wait["tick"])
        self.assertEqual(r["samples"][wait["tick"]+1]["request"], IDLE)

    def test_moving_load_invalidates_old_detour_without_future_knowledge(self):
        r = self.trips["shift"]
        events = [e["kind"] for e in r["events"]]
        self.assertEqual(events[:5], ["detected", "bypass", "invalidate", "yield", "resume"])
        self.assertNotIn("rejoin", events)
        self.assertEqual(r["events"][2]["tick"], r["events"][3]["tick"])
        start, end = (e["tick"]+1 for e in r["events"][3:5])
        self.assertTrue(all(s["request"] == IDLE for s in r["samples"][start:end]))
        self.assertGreater(len({s["observedTick"] for s in r["samples"][start:end]}), 2)

    def test_detour_recheck_requires_a_fresh_safe_heading(self):
        # The target was reported and a bypass is underway. Delayed yaw
        # changes can still send the extrapolated path into the obstacle.
        d = Driver(self.course.surface, self.course.points, TUNED)
        box = Box("parcel", (7222., -1., -.5), (7223., 2., .5))
        d.bypass = Bypass((), 0., 20., box.name, 1.)
        d.last_box[box.name] = box
        pos = (7220., 0., 0.)
        d.latest = Observation(11, pos, 0., (box,))
        self.assertFalse(d._closing(box, pos, 90))
        self.assertTrue(d._realign(14, pos, 0.))
        self.assertEqual(d.mode, "realigning")
        self.assertTrue(d._realign(17, pos, 90.))  # Forecast alone cannot resume W.
        d.latest = Observation(21, pos, 0., (box,))
        self.assertTrue(d._realign(22, pos, 90.))  # Still facing into the box.
        d.latest = Observation(31, pos, 90., (box,))
        self.assertFalse(d._realign(33, pos, 90.))
        self.assertEqual([e["kind"] for e in d.events], ["realign", "continue"])
        self.assertTrue(d._realign(40, pos, 0.))
        self.assertTrue(d._realign(140, pos, 0.))
        self.assertEqual(d.reason, "alignment-budget")

    def test_no_confirmation_if_telemetry_or_required_support_is_missing(self):
        lost = run(self.course, Scenario(timing=Timing(loss_pct=100)))
        self.assertEqual(lost["reason"], "stale-reading")
        self.assertFalse(lost["edges"])
        check(self.course, lost)
        c = fixture()
        c["meshes"]["ordinary"] = c["meshes"].pop("p0384-body02")
        missing = run(Course(c))
        self.assertEqual(missing["reason"], "missing-deck-witness")

    def test_clearing_one_cart_rechecks_the_same_capture_before_resuming(self):
        d = Driver(self.course.surface, self.course.points, TUNED)
        d._yield_to(0, "first")
        box = Box("second", (7214., -1., -.5), (7215., 2., .5))
        for i in range(2):
            reading = Observation(i, self.course.start, 0., (box,))
            self.assertEqual(d.step(i, reading), IDLE)
        self.assertEqual(d.waiting, ("second", 1, False))
        self.assertEqual([(e["kind"], e["name"]) for e in d.events[-2:]],
                         [("cleared", "first"), ("yield", "second")])
        self.assertEqual(d.step(2, Observation(2, self.course.start, 0.)), IDLE)
        self.assertEqual(d.step(3, None), IDLE)
        self.assertEqual(d.step(4, Observation(4, self.course.start, 0.)), "W")

    def test_two_carts_cross_without_a_spurious_forward_command_between_them(self):
        report = run(self.course, Scenario("convoy"))
        self.assertTrue(passed(report))
        self.assertEqual(check(self.course, report)["outcome"], "model-arrived")
        waits = [e for e in report["events"] if e["kind"] in ("yield", "cleared", "resume")]
        self.assertEqual([(e["name"], e["kind"]) for e in waits],
                         [("B", "yield"), ("B", "cleared"), ("F", "yield"), ("F", "resume")])
        self.assertEqual(waits[1]["tick"], waits[2]["tick"])
        self.assertTrue(all(s["request"] == IDLE for s in
                            report["samples"][waits[0]["tick"]+1:waits[-1]["tick"]+1]))
        waits[2]["tick"] += 1
        self.assertFalse(passed(report))

    def test_watchdogs_latch_and_keep_residual_motion(self):
        r = self.trips["blackout"]
        stop = r["events"][-1]
        self.assertEqual(stop["kind"], "stop")
        after = r["samples"][stop["tick"]+1:]
        self.assertTrue(all(f["keys"] == f["request"] == IDLE for f in after))
        self.assertGreater(after[0]["speed"], 0)
        self.assertEqual(after[-1]["speed"], 0)
        sealed = self.trips["sealed"]
        self.assertAlmostEqual(sealed["metrics"]["waitSeconds"], 4.)
        self.assertEqual(self.trips["blind"]["metrics"]["contactEpisodes"], 1)

    def test_no_bypass_through_static_gap(self):
        c = fixture()
        c["meshes"]["p0384-body02"] = floor(7201, 7250)+floor(7251, 7359)
        course = Course(c)
        r = run(course, Scenario("clear"))
        self.assertEqual(r["reason"], "surface:no-support")
        self.assertLess(r["samples"][-1]["xyz"][0], 7250)
        self.assertTrue(r["stopped"])
        check(course, r)

    def test_compact_and_full_output_have_identical_physics(self):
        response, timing = PROFILES["bridge"]
        case = Scenario("double", 91, response, timing, -70)
        a = run(self.course, case)
        b = run(self.course, case, detail=False)
        self.assertNotIn("samples", b)
        self.assertEqual(b, {k: a[k] for k in b})
        self.assertTrue(passed(b))
        self.assertTrue(any(f["mode"] == "aligning" for f in a["samples"]))
        self.assertLessEqual(b["metrics"]["maxCaptureGapMs"], 100)
        self.assertEqual(Scenario.from_dict(a["scenario"]), case)
        self.assertNotEqual(run(self.course, replace(case, seed=92))["packets"], a["packets"])

    def test_driver_requires_fresh_plausible_measurements_before_moving(self):
        for bad, reason in ((Observation(3, self.course.start, 0.), "invalid-reading"),
                            (Observation(1, (7400, 0, 0), 0.), "inconsistent-reading"),
                            (Observation(1, (7210, 0, 0), math.nan), "invalid-reading")):
            driver = Driver(self.course.surface, self.course.points, TUNED)
            driver.step(0, Observation(0, self.course.start, 0))
            self.assertEqual(driver.step(1, bad), IDLE)
            self.assertEqual(driver.reason, reason)
            self.assertEqual(driver.step(2, Observation(2, self.course.start, 0)), IDLE)
        driver = Driver(self.course.surface, self.course.points, TUNED)
        for t in range(MAX_AGE+2):
            driver.step(t, Observation(0, self.course.start, 0))
        self.assertEqual(driver.reason, "stale-reading")

    def test_settled_crossing_does_not_repeat_an_oversized_pulse(self):
        # A short pulse overshot by almost as much as its initial gap.
        # No actuator feedback is available. The sign of the two measured
        # offsets and the previous request are sufficient to back off.
        for enabled, expected in ((False, (2, None)), (True, (1, 2))):
            d = Driver(self.course.surface, self.course.points, replace(TUNED, trim_guard=enabled))
            x, y, z = d.goal
            d.prior_pulse = ((x-.30, y, z), 2)
            d.latest = Observation(300, (x+.29, y, z), 180.)
            self.assertEqual(d._trim_ticks(.29), expected)
            # On the same side or with a much longer gap, an earlier
            # shortened tap is no reason to force another short pulse.
            d.latest = Observation(300, (x-.29, y, z), 0.)
            self.assertEqual(d._trim_ticks(.29), (2, None))
            d.latest = Observation(300, (x+.60, y, z), 180.)
            self.assertGreater(d._trim_ticks(.60)[0], 2)
            # A four-tick tap whose jittered release doubled its travel
            # does not justify undershooting a gap well beyond one tick.
            d.prior_pulse = ((x-.62, y, z), 4)
            d.pulse_gain = 1.1125
            self.assertEqual(d._trim_ticks(.60), (4, None))


if __name__ == "__main__":
    unittest.main()
