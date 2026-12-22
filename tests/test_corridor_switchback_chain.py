"""Adversarial straight and skewed chains on a synthetic sloped surface."""
from dataclasses import replace
import json
import math
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.corridor_follow import Corridor, CorridorFollower
from rift_taxi.corridor_rejoin import RejoinPolicy
from rift_taxi.journey_safety import HealthSample
from rift_taxi.plan_rehearsal import _blocked_sweep, rehearse_bytes


def height(x,z):
    return .025*x-.04*z


def point(x,z):
    return (x, height(x,z), z)


def road(n, skew=1.3):
    points = [point(0.,0.)]
    for i in range(n):
        z = 12. if i%2 else 28.
        x = 7.*i + skew*(i%2)
        points.extend((point(x,z), point(x+7.,z+skew)))
    points.append(point(x+7., z+(20. if n%2 == 0 else -20.)))
    return Corridor(points, 1.)


def clipped(shapes, *, narrow=False, inflected=False):
    points = [point(0.,0.)]
    for i,bends in enumerate(shapes):
        z,sign = (12.,1.) if i%2 else (28.,-1.)
        x = 7.*i
        trim = {2:0., 3:3.5, 4:1.5}[bends]
        points.append(point(x,z+sign*trim))
        if bends >= 3:
            points.append(point(x+trim, z))
        if bends == 4:
            if inflected and i == 2:
                points.append(point(x+3.5,z-sign))
            points.append(point(x+7.-trim,z))
        points.append(point(x+7.,z+sign*trim))
    points.append(point(x+7., z+sign*20.))
    if narrow:  # A half-unit transverse face between two 45-degree clips.
        points[3],points[4] = point(2.,28.),point(3.5,26.5)
        points[5],points[6] = point(3.5,13.5),point(5.,12.)
    return Corridor(points,1.)


def obstacles(path, split=None):
    gap = path.stations[split]+8. if split else -100.
    return [(*path.at(i)[::2], .70) for i in range(22, math.ceil(path.stations[-2]+6.)+1)
            if abs(gap-i) > 1.7]


def densify(points, spacing, terrain=height):
    out = []
    for a,b in zip(points, points[1:]):
        count = math.ceil(math.dist(a[::2], b[::2])/spacing)
        for i in range(count):
            x,z = (a[k]+(b[k]-a[k])*i/count for k in (0,2))
            out.append((x,terrain(x,z),z))
    return [*out,points[-1]]


def uneven_guides(source, offset):
    points = []
    for i,(a,b) in enumerate(zip(source.guides, source.guides[1:])):
        points.append(a)
        dx,dz = b[0]-a[0], b[2]-a[2]
        length = math.hypot(dx,dz)
        if length < 9. or i == 0 or i == len(source.guides)-2:
            continue
        fractions = (.21,.49,.73) if i%3 else (.28,.62,.81)
        for j,t in enumerate(fractions):
            side = offset*(-1)**(i//2+j)
            points.append(point(a[0]+t*dx-side*dz/length, a[2]+t*dz+side*dx/length))
    return Corridor([*points, source.guides[-1]],1.)


def run_chain(n, *, split=None, skew=1.3, **settings):
    return rehearse(road(n, skew), split=2*split if split else None, **settings)


def rehearse(path, *, split=None, bridges=(), support=height, stop=None, spacing=None, barriers=None):
    points = []
    source = densify(path.guides, spacing) if spacing else path.guides
    for i,p in enumerate(source):
        kind = "destination" if i == len(source)-1 else "hard_stop" if i == stop else "guide"
        points.append(dict(name=str(i), kind=kind, action="travel", radius=None, xyz=p))
    raw = json.dumps(dict(schema="taxi.route-plan/1", name="Chain", zone="Synthetic",
                          mapId="test", mapSha256=None, intent="travel_and_defend",
                          axisOrder=["x","y","z"], upAxis="y", requiresFreshQualification=True,
                          executionEligible=False, points=points)).encode()
    return rehearse_bytes(raw, scenario="recovered", attack_at=[6.,16.,26.], height_at=support,
                          surface_profile=list, validate_sweep=lambda a,b: None,
                          blockers=obstacles(path, split) if barriers is None else barriers,
                          bridge_bounds=bridges)


class ChainTests(unittest.TestCase):
    def test_skewed_long_chain_only_counts_observed_exit_vertices(self):
        for n,skew in ((3,.75), (6,1.3), (8,1.9)):
            with self.subTest(switchbacks=n):
                report = run_chain(n, skew=skew)
                self.assertEqual(report["status"], "arrived", report["reason"])
                self.assertEqual(report["settledStops"], [2*n+1])
                correction, = report["rejoins"]
                self.assertEqual(correction["switchbacks"], n)
                self.assertEqual(correction["bends"], 2*n)
                self.assertLessEqual(correction["advanceXZ"], 28*n)
                self.assertLessEqual(correction["missXZ"], .05)
                exits = correction["turnExits"]
                self.assertEqual(len(exits), n)
                self.assertEqual(exits, sorted(set(exits)))
                self.assertEqual(len(correction["passedTurns"]), n)
                trace = iter(report["samples"])
                for index in exits:
                    target = correction["guides"][index]
                    self.assertTrue(any(math.dist(row["xyz"],target) <= .01 for row in trace))
                self.assertGreaterEqual(len(report["holds"]), 2)
                for a,b in zip(report["samples"], report["samples"][1:]):
                    if a["combat"] or a["state"] == "holding":
                        self.assertFalse(a["movement"])
                    self.assertAlmostEqual(math.dist(a["xyz"][::2],b["xyz"][::2]), 6*a["forwardSeconds"])

    def test_ordinary_guides_preserve_measured_turns_then_settle_at_actual_stop(self):
        base, = run_chain(8)["rejoins"]
        for spacing in (2., .55):
            report = run_chain(8, spacing=spacing)
            self.assertEqual(report["status"], "arrived", report["reason"])
            self.assertEqual(report["settledStops"], [len(densify(road(8).guides, spacing))-1])
            correction, = report["rejoins"]
            self.assertEqual(correction["passedTurns"], base["passedTurns"])
            self.assertEqual(correction["turnExits"], base["turnExits"])
            self.assertEqual((correction["switchbacks"],correction["bends"]), (8,16))
            self.assertAlmostEqual(correction["advanceXZ"], base["advanceXZ"])
        split = run_chain(8, spacing=2., split=4)
        self.assertEqual(split["status"], "arrived", split["reason"])
        self.assertEqual([j["switchbacks"] for j in split["rejoins"]], [4,4])

    def test_collinear_guides_retain_authored_nonplanar_height_and_sweep_knots(self):
        def terrain(x,z):
            return height(x,z)+.04*math.sin(x+z)

        source = road(6)
        dense = densify(source.guides, 1.7, terrain)
        path = Corridor(dense, 1.)
        profiles, swept = [], []
        def profile(guides):
            profiles.append(guides.copy())
            return guides
        def sweep(a,b):
            swept.append(b)
        policy = RejoinPolicy(profile, terrain, _blocked_sweep(sweep, obstacles(source)))
        start = path.at(21.2)
        detour = policy.follower(path, 21.2, start, start, "actor", forward_from=21.2,
                                 obstacle="mapped obstacle rehearsal barrier")
        knots = [p for p,s in zip(dense,path.stations) if 21.2 < s < 21.2+detour.rejoin_advance]
        self.assertEqual(profiles[0][1:-1], knots)
        self.assertEqual(path.guides, tuple(dense))
        self.assertTrue(all(any(math.dist(p,q) <= 1e-9 for q in swept) for p in knots))
        self.assertEqual(detour.rejoin_switchbacks, 6)

    def test_dense_arm_preserves_hard_stop_bridge_floor_and_new_bend_vetoes(self):
        for settings in (dict(stop=35), dict(bridges=[((35,37),(13,14))]),
                         dict(support=lambda x,z: None if 36. < x < 37. else height(x,z))):
            report = run_chain(8, spacing=2., **settings)
            self.assertEqual(report["status"], "blocked")
            self.assertFalse(report["rejoins"])
            self.assertTrue(report["releasedAtEnd"])
        source = road(8)
        # Beyond the chord allowance, an abrupt short kink, or a reversal.
        for moved in (point(.151,24.), point(.15,22.1), point(0.,21.)):
            dense = densify(source.guides, 2.)
            dense[12] = moved
            path = Corridor(dense,1.)
            policy = RejoinPolicy(list, height, _blocked_sweep(lambda a,b: None, obstacles(source)))
            with self.assertRaises(TraceError):
                policy.follower(path, 21.2, path.at(21.2), path.at(21.2), "actor",
                                forward_from=21.2, obstacle="mapped obstacle rehearsal barrier")

    def test_minor_drawing_noise_uses_original_surveys_and_measured_exits(self):
        for source,offset,turns in ((road(6,0.),.02,6), (road(8),.10,8),
                                    (clipped((4,)*8),.15,8)):
            # Keep the same obstruction as the sparse route.
            path = uneven_guides(source,offset)
            report = rehearse(path, barriers=obstacles(source))
            self.assertEqual(report["status"], "arrived", report["reason"])
            correction, = report["rejoins"]
            self.assertEqual(correction["bends"],len(source.guides)-2)
            self.assertEqual(correction["switchbacks"],turns)
            self.assertEqual(len(correction["passedTurns"]), correction["switchbacks"])
            self.assertEqual(report["settledStops"],[len(path.guides)-1])
            self.assertLessEqual(correction["missXZ"],.05)
        # A single excursion counts even if its neighbors look straight.
        g = road(6,0.).guides
        for dx in (1e-7,.15,.151):
            path = Corridor([*g[:3], point(7.+dx,20.), *g[3:]],1.)
            self.assertEqual(rehearse(path)["status"], "blocked" if dx > .15 else "arrived")
        def missing(x,z):
            return None if math.hypot(x-7.1,z-20.) < .001 else height(x,z)
        path = Corridor([*g[:3], point(7.1,20.), *g[3:]],1.)
        self.assertEqual(rehearse(path,support=missing)["status"], "blocked")
        self.assertEqual(rehearse(path,stop=3)["status"], "blocked")
        crossing = Corridor([*path.guides, point(14.,13.)],1.)
        self.assertEqual(rehearse(crossing,barriers=obstacles(path))["status"], "blocked")
        self.assertEqual(rehearse(path,bridges=[((7.,7.1),(19.,20.))])["status"], "blocked")

    def test_noise_cannot_hide_reduced_arm_clearance_or_accumulate_into_a_curve(self):
        g = [point(x*2.9/7.,z) for x,_,z in road(6,0.).guides]
        for delta in (.049,.051):
            # Two nominally 2.9-unit arms need 2*(1+.40) units in reality.
            path = Corridor([*g[:3], point(2.9+delta,20.), *g[3:5],
                             point(5.8-delta,20.), *g[5:]],1.)
            r = rehearse(path)
            self.assertEqual(r["status"], "arrived" if delta < .05 else "blocked")
        g = road(6,0.).guides
        bowed = [point(7.+.20*math.sin(i*math.pi/8.),28.-2*i) for i in range(1,8)]
        path = Corridor([*g[:3], *bowed, *g[3:]],1.)
        self.assertEqual(rehearse(path)["status"], "blocked")

    def test_clipped_exits_follow_every_authored_corner_in_order_through_combat(self):
        for shapes in ((4,)*8, (3,)*8, (3,4,2,3,4,2,3,4)):
            with self.subTest(shapes=shapes):
                path = clipped(shapes)
                report = rehearse(path, spacing=2.)
                self.assertEqual(report["status"], "arrived", report["reason"])
                j, = report["rejoins"]
                self.assertEqual((j["switchbacks"],j["bends"]), (8,sum(shapes)))
                self.assertEqual(len(j["turnExits"]), 8)
                self.assertEqual(len(j["passedTurns"]), 8)
                rows = {s["time"]:s for s in report["samples"]}
                for turn,(idx,tick) in enumerate(zip(j["turnExits"],j["passedTurns"]),1):
                    p = j["guides"][idx]
                    self.assertLessEqual(math.dist(rows[tick]["xyz"], p), .01)
                    q = path.guides[sum(shapes[:turn])]
                    self.assertLess(math.dist(p[::2],q[::2]), 1.5)
                    self.assertAlmostEqual(p[0], j["guides"][idx+1][0])
                trace = iter(rows.values())
                for p in j["guides"][1:-1]:
                    self.assertTrue(any(math.dist(p,row["xyz"]) <= .01 for row in trace))
                self.assertGreaterEqual(len(report["holds"]), 2)
                self.assertLessEqual(j["missXZ"], .05)

    def test_clipped_gap_still_requires_two_separate_settlements(self):
        r = rehearse(clipped((4,)*8), split=16)
        self.assertEqual(r["status"], "arrived", r["reason"])
        self.assertEqual([j["switchbacks"] for j in r["rejoins"]], [4,4])
        first,second = r["rejoins"]
        self.assertLess(first["settledAt"],second["time"])

    def test_clipped_shoulder_cannot_bypass_unsafe_chain_or_mandatory_stop(self):
        shapes = (4,)*8
        original = clipped(shapes)
        cross = Corridor([*original.guides, point(30.,13.)],1.)
        for path,options in ((original,dict(stop=12)), (original,dict(bridges=[((22,23),(20,21))])),
                             (original,dict(support=lambda x,z: None if 33. < x < 34. else height(x,z))),
                             (cross,{}), (clipped(shapes,narrow=True),{}),
                             (clipped(shapes,inflected=True),{}), (clipped((4,)*9),{})):
            r = rehearse(path, **options)
            self.assertEqual(r["status"], "blocked", r["reason"])
            self.assertFalse(r["rejoins"])
            self.assertTrue(r["releasedAtEnd"])

    def test_real_gaps_settle_first_even_inside_the_chain_bounding_box(self):
        for split in (3,4,6):
            with self.subTest(split=split):
                r = run_chain(8, split=split)
                self.assertEqual(r["status"], "arrived", r["reason"])
                self.assertEqual([j["switchbacks"] for j in r["rejoins"]], [split,8-split])
                a,b = r["rejoins"]
                self.assertLess(a["settledAt"], b["time"])
                self.assertTrue(next(s["released"] for s in r["samples"] if s["time"] == a["settledAt"]))

    def test_combat_and_turn_frames_cannot_walk_the_chain_without_forward_intents(self):
        for attack in (False, True):
            path = road(8)
            policy = RejoinPolicy(list, height, _blocked_sweep(lambda a,b: None, obstacles(path)))
            f = CorridorFollower(path, "actor", rejoin=policy)
            f.progress = 21.2
            xyz = path.at(f.progress)
            clear = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
            self.assertTrue(f.update(xyz, 0., clear).forward)
            f.bypass("mapped obstacle rehearsal barrier")
            self.assertEqual(f.rejoin_switchbacks, 8)
            self.assertEqual(len(f.active.rejoin_turn_exits), 8)
            step = f.update(xyz, 0., replace(clear, tick=.05, attacked=attack))
            self.assertFalse(step.forward)
            self.assertEqual(step.state, "holding" if attack else "aligning")
            sign = math.copysign(1., f.active.path.guides[1][0])
            for i in (1,2):
                pose = point(i*.015*sign, xyz[2])
                step = f.update(pose, 0., replace(clear, tick=(i+1)*.05, attacked=attack))
            self.assertEqual(step.reason, "uncommanded-switchback-motion")
            self.assertFalse(step.forward or step.turn_degrees)
            self.assertEqual(f.progress, 21.2)

    def test_unrelated_fold_crossing_either_center_or_offset_is_rejected(self):
        chain = road(8)
        path = Corridor([*chain.guides, point(30.,13.)], 1.)
        policy = RejoinPolicy(list, height, _blocked_sweep(lambda a,b: None, obstacles(chain)))
        f = CorridorFollower(path, "actor", rejoin=policy)
        f.progress = 21.2
        clear = HealthSample(0., "actor", 100, 100, False, False, False, True, False, False, True)
        self.assertTrue(f.update(path.at(f.progress), 0., clear).forward)
        with self.assertRaises(TraceError):
            f.bypass("mapped obstacle rehearsal barrier")
        self.assertFalse(f.intent.forward)
        self.assertIsNone(f.rejoin_anchor)

    def test_no_motion_for_ninth_turn_missing_floor_bridge_or_stop_in_barrier(self):
        for n,settings in ((9,{}), (8,dict(stop=9)),
                           (8,dict(support=lambda x,z: None if 36. < x < 37. else height(x,z))),
                           (8,dict(bridges=[((35,37),(13,14))]))):
            r = run_chain(n, **settings)
            self.assertEqual(r["status"], "blocked")
            self.assertFalse(r["rejoins"])
            self.assertTrue(r["releasedAtEnd"])
