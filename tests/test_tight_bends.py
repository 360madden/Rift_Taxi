"""Offline saved-route steering on a narrow, sloped corner.

Run python -B -m unittest discover -s tests -p test_tight_bends.py.
Synthetic ground, memory keys and in-memory route JSON only. A grade
outside the path makes ordinary corner cutting exceed the height band.
"""
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.plan_rehearsal import rehearse_bytes
from rift_taxi.route_plan import dumps_plan, loads_plan


def _route(side=1, fight=False, turn_z=6.01):
    """A supported 45 degree bend with a non-integral number of full steps."""
    points = [
        dict(name="Start", xyz=[0,10,0], kind="guide", action="travel", radius=None),
        dict(name="Corner", xyz=[0,10,turn_z], kind="guide", action="travel", radius=None),
        dict(name="End", xyz=[6*side,10,turn_z+6], kind="destination", action="travel", radius=None),
    ]
    if fight:
        points.insert(2, dict(name="Fight", xyz=[4*side,10,turn_z+4],
                              kind="hard_stop", action="fight", radius=3))
    return dumps_plan(dict(schema="taxi.route-plan/1", name="Hillside", zone="Test",
                           mapId="test", mapSha256=None, axisOrder=["x","y","z"], upAxis="y",
                           intent="travel_and_defend", points=points,
                           requiresFreshQualification=True, executionEligible=False)).encode()


def _slope(x, z, side=1, turn_z=6.01):
    """Both guide legs have constant elevation. Departures climb a bank."""
    return 10+min(abs(x),abs(z-turn_z-side*x)/math.sqrt(2))


def _run(**options):
    return rehearse_bytes(options.pop("raw", _route()), **(
        dict(surface_profile=list, height_at=_slope, validate_sweep=lambda a,b: True)
        | options))


class TightBendTests(unittest.TestCase):
    def test_supported_bend_in_both_directions_and_measured_arrival(self):
        for side in (-1,1):
            with self.subTest(side=side):
                ground = lambda x,z: _slope(x,z,side)
                case = dict(raw=_route(side), height_at=ground)
                nominal = _run(**case)
                self.assertEqual(nominal["reason"], "outside-ground-support")
                self.assertEqual(nominal, _run(**case, tight_bends=False))
                self.assertNotIn("tightBends", nominal)
                swept = []
                model = _run(**case, tight_bends=True, validate_sweep=lambda a,b: swept.append((a,b)))
                self.assertEqual(model["status"], "arrived")
                self.assertEqual(model["tightBends"], [1])
                self.assertEqual(model["settledStops"], [2])
                self.assertTrue(model["releasedAtEnd"] and model["lastObservedRelease"])
                self.assertFalse(model["gameInputSent"] or model["executionEligible"])
                # A straight final 0.01-unit remainder must not become an
                # isolated 1.67 ms command. Every actual movement was swept.
                samples = model["samples"]
                actual = [(tuple(a["xyz"]),tuple(b["xyz"])) for a,b in zip(samples,samples[1:])
                          if a["forwardSeconds"]]
                self.assertEqual(swept, actual)
                for s in samples:
                    for duration in (s["turnSeconds"],s["forwardSeconds"]):
                        if duration:
                            self.assertGreaterEqual(duration, .010)
                            self.assertLessEqual(duration, .05000001)
                self.assertTrue(any(s["state"] == "aligning" and
                                    math.dist(s["xyz"], (0,10,6.01)) < .001 for s in samples))

    def test_explicit_terrain_and_sweep_required(self):
        for bad in (0, 1, None, "yes"):
            with self.assertRaises(TraceError):
                _run(tight_bends=bad)
        for key in ("surface_profile", "height_at", "validate_sweep"):
            with self.assertRaises(TraceError):
                _run(tight_bends=True, **{key:None})

    def test_flat_short_sharp_bridge_and_unknown_probes_do_not_enroll(self):
        short = dict(raw=_route(turn_z=1), height_at=lambda x,z: _slope(x,z,turn_z=1))
        sharp = loads_plan(_route())
        sharp["points"][-1]["xyz"] = [6,10,4.01]
        reversal = dict(raw=dumps_plan(sharp).encode(),
                        height_at=lambda x,z: 10+min(abs(x),abs(z-6.01+x/3)))
        for case in (dict(height_at=lambda x,z: 10.), short, reversal,
                     dict(bridge_bounds=(((-1.,1.),(4.,7.)),)),
                     dict(height_at=lambda x,z: None if _slope(x,z) > 10.20 else _slope(x,z))):
            with self.subTest(case=case):
                expected = _run(**case)
                actual = _run(**case, tight_bends=True)
                self.assertEqual(actual.pop("tightBends"), [])
                self.assertEqual(actual, expected)

    def test_distant_bridge_between_arms_does_not_suppress_a_supported_hillside_turn(self):
        # The bridge lies in the empty southeast corner of the enclosing
        # rectangle. Neither arm, the corner cut nor a displaced return can
        # reach it. The tightened sweep still checks every movement.
        for side in (-1, 1):
            plan = loads_plan(_route(side, turn_z=40))
            plan["points"][-1]["xyz"] = [40*side, 10, 80]
            lo, hi = sorted((24*side, 26*side))
            for reverse in (False, True):
                if reverse:
                    start, end = plan["points"][0], plan["points"][-1]
                    start["xyz"], end["xyz"] = end["xyz"], start["xyz"]
                case = dict(raw=dumps_plan(plan).encode(), tight_bends=True,
                            height_at=lambda x,z: _slope(x,z,side=side,turn_z=40))
                clear = _run(**case)
                with self.subTest(side=side, reverse=reverse):
                    checked = _run(**case, bridge_bounds=(((lo, hi), (8., 10.)),))
                    self.assertEqual(checked, clear)
                    self.assertEqual(checked["tightBends"], [1])
                    self.assertEqual(checked["status"], "arrived")
                    self.assertTrue(checked["lastObservedRelease"])

    def test_bridge_veto_includes_corner_cuts_displacement_and_closed_arm_limits(self):
        # At default width 1, displacement 3, observation and body margin
        # .40 and two .30 steps the protected radius is five. Contact with
        # any edge protects the full span, even with a previous turn hint.
        plan = loads_plan(_route(turn_z=40))
        plan["points"][-1]["xyz"] = [40, 10, 80]
        bridges = (
            ((.1, .4), (39.5, 39.8)),       # Inside the corner shortcut.
            ((4.39, 4.6), (2., 3.)),        # Displacement from an off-line anchor.
            ((5., 5.), (18., 19.)),         # Exact touch on first arm.
            ((22., 24.), (34., 35.)),       # Exact touch on second arm.
            ((40., 45.), (85., 86.)),       # Endpoint of the final arm.
            ((30., 31.), (45., 46.)),       # Conservative diagonal rectangle.
        )
        for reverse in (False, True):
            if reverse:
                start, end = plan["points"][0], plan["points"][-1]
                start["xyz"], end["xyz"] = end["xyz"], start["xyz"]
            case = dict(raw=dumps_plan(plan).encode(), height_at=lambda x,z: _slope(x,z,turn_z=40))
            expected = _run(**case)
            self.assertEqual(expected["reason"], "outside-ground-support")
            for box in bridges:
                with self.subTest(reverse=reverse, bridge=box):
                    held = _run(**case, tight_bends=True, turn_hint=(2, (0,10,40)),
                                bridge_bounds=(((26.,28.), (7.,8.)), box))
                    self.assertEqual(held.pop("tightBends"), [])
                    self.assertEqual(held, expected)

    def test_compact_bank_and_shallower_cross_slope_get_independent_checks(self):
        # The first turn has less than one lookahead on its approach.
        # The second bank rises by less than 0.10 in a single step but
        # by more than 0.10 within two steps of the authored line.
        for length, grade in ((1.5, 1.), (6., .21)):
            def ground(x, z):
                return 10 + grade * (_slope(x,z,turn_z=length)-10)
            with self.subTest(length=length, grade=grade):
                result = _run(raw=_route(turn_z=length), height_at=ground, tight_bends=True)
                self.assertEqual(result["tightBends"], [1])
                self.assertEqual(result["status"], "arrived")
                self.assertTrue(result["releasedAtEnd"])

    def test_bridge_margin_preserves_a_real_detour_after_displacement(self):
        # Knock the actor onto a flat patch and block the direct return.
        # Only steering at the later bank can differ. The detoured rejoin
        # and all of its collision checks must stay intact.
        plan = loads_plan(_route(turn_z=40))
        plan["points"][-1]["xyz"] = [40, 10, 80]

        def obstacle(a, b):
            x, z = (a[0]+b[0])/2, (a[2]+b[2])/2
            if .35 <= x <= 1.15 and 2.16 < z < 2.64:
                raise TraceError("mapped obstacle rock")

        case = dict(raw=dumps_plan(plan).encode(), scenario="recovered", attack_at=(.4,),
                    displacements=((.4,1.5,0),), validate_sweep=obstacle,
                    height_at=lambda x,z: 10 if z < 9 else _slope(x,z,turn_z=40))
        near = (((4.39,4.5), (2.,3.)),)
        original = _run(**case, bridge_bounds=near)
        self.assertTrue(original["rejoins"][0]["detour"])
        self.assertEqual(original["reason"], "outside-ground-support")
        held = _run(**case, tight_bends=True, bridge_bounds=near)
        self.assertEqual(held.pop("tightBends"), [])
        self.assertEqual(held, original)
        far = _run(**case, tight_bends=True, bridge_bounds=(((24.,26.), (8.,10.)),))
        self.assertEqual(far["status"], "arrived")
        self.assertEqual(far["rejoins"], original["rejoins"])
        self.assertEqual(far["simulatedActions"], original["simulatedActions"])

    def test_neighboring_reversals_finish_the_first_turn_before_the_next(self):
        # A full 0.30 step from 4.50 would leave only 0.058 units.
        # That would be less than 10 ms forward at the modeled speed.
        plan = loads_plan(_route(turn_z=4.858))
        points = plan["points"]
        points.insert(2, dict(points[1], name="Second", xyz=[1,10,4.158]))
        points[-1]["xyz"] = [1,10,9.858]
        result = _run(raw=dumps_plan(plan).encode(), height_at=lambda x,z: 10.)
        self.assertEqual(result["status"], "arrived")
        samples = result["samples"]
        for i in (1,2):
            self.assertTrue(any(math.dist(s["xyz"], points[i]["xyz"]) < .001 for s in samples))
        for sample in samples:
            if sample["forwardSeconds"]:
                self.assertGreaterEqual(sample["forwardSeconds"], .010)
                self.assertLessEqual(sample["forwardSeconds"], .05000001)

    def test_turn_hint_must_belong_to_a_mandatory_span_and_has_no_other_effect(self):
        flat = dict(height_at=lambda x,z: 10., tight_bends=True)
        for hint in ((True,(0,10,6)), (1,(0,10,6)), (2,(0,None,6)), (2,)):
            with self.subTest(hint=hint), self.assertRaises(TraceError):
                _run(turn_hint=hint, **flat)
        with self.assertRaises(TraceError):
            _run(turn_hint=(2,(0,10,6)))
        baseline = _run(**flat)
        self.assertEqual(_run(turn_hint=(2,(40,10,6)), **flat), baseline)
        near = (2,(0,10,6))
        self.assertEqual(_run(turn_hint=near, **flat)["tightBends"], [1])
        bridge = (((-1.,1.),(4.,7.)),)
        self.assertEqual(_run(turn_hint=near, bridge_bounds=bridge, **flat), baseline)
        # A fight earlier in the plan has its own span. A hint for the
        # final span must leave the first corner alone even at identical XZ.
        example = _route(fight=True)
        self.assertEqual(_run(raw=example, turn_hint=(3,(0,10,6)), **flat),
                         _run(raw=example, **flat))

    def test_bend_after_a_stop_uses_original_plan_indices(self):
        plan = loads_plan(_route())
        plan["points"].insert(1, dict(plan["points"][0], kind="hard_stop",
                                      name="Vista", xyz=[0,10,2.9]))
        result = _run(raw=dumps_plan(plan).encode(), tight_bends=True)
        self.assertEqual(result["status"], "arrived")
        self.assertEqual(result["tightBends"], [2])
        self.assertEqual(result["settledStops"], [1,3])

        # A malformed saved height must block before the bend is selected.
        plan["points"][2]["xyz"][1] += .2
        refused = _run(raw=dumps_plan(plan).encode(), tight_bends=True)
        self.assertEqual(refused["reason"], "outside-ground-support")
        self.assertEqual(refused["tightBends"], [])
        self.assertEqual(refused["settledStops"], [1])

    def test_tighter_turn_does_not_override_sweep_or_missing_support(self):
        def forbidden(a, b):
            if b[2] >= 5:
                raise TraceError("excessive-sweep-grade")
        for reason, case in (("excessive-sweep-grade", dict(validate_sweep=forbidden)),
                             ("missing-ground", dict(height_at=lambda x,z:
                                 None if 4.65 < z < 5.5 else _slope(x,z)))):
            result = _run(tight_bends=True, **case)
            self.assertEqual(result["tightBends"], [1])
            self.assertEqual((result["status"], result["reason"]), ("blocked",reason))
            self.assertFalse(result["samples"][-1]["movement"] or result["settledStops"])
            self.assertTrue(result["releasedAtEnd"])

    def test_ambush_and_planned_combat_still_require_quiet_recovery(self):
        case = dict(raw=_route(fight=True), attack_at=(.8,), hostiles=2, tight_bends=True)
        result = _run(**case, scenario="recovered")
        self.assertEqual(result["status"], "arrived")
        self.assertEqual(result["tightBends"], [1])
        self.assertEqual(result["settledStops"], [2,3])
        self.assertEqual(len(result["simulatedActions"]), 2)
        self.assertTrue(all(not s["combat"] and s["health"]==100
                            for s in result["samples"] if s["movement"]))
        held = _run(**case, scenario="persistent")
        self.assertNotEqual(held["status"], "arrived")
        self.assertFalse(held["settledStops"])
        self.assertTrue(held["releasedAtEnd"])

    def test_identical_return_to_interrupted_route_before_a_tight_bend(self):
        # Keep the interruption and its return on a flat patch. The two
        # approaches may diverge only after the recovery has completed.
        case = dict(raw=_route(turn_z=9), scenario="recovered", attack_at=(.4,),
                    displacements=((.4,.5,0),),
                    height_at=lambda x,z: 10 if z < 4 else _slope(x,z,turn_z=9))
        nominal = _run(**case)
        tighter = _run(**case, tight_bends=True)
        self.assertEqual(nominal["reason"], "outside-ground-support")
        self.assertEqual(tighter["status"], "arrived")
        self.assertEqual(len(nominal["rejoins"]), 1)
        self.assertEqual(tighter["rejoins"], nominal["rejoins"])
        self.assertEqual(tighter["simulatedActions"], nominal["simulatedActions"])
        end = nominal["rejoins"][0]["settledAt"]
        self.assertEqual([s for s in tighter["samples"] if s["time"] <= end],
                         [s for s in nominal["samples"] if s["time"] <= end])
