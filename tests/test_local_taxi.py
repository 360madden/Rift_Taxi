"""Product-level local routing and modeled execution; no live RIFT dependency."""
import hashlib
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import tempfile
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.local_taxi import demo_graph, decode_graph, plan_route, run_local_journey, locate_start, bind_edge_start, main, SCHEMA


class LocalTaxiTests(unittest.TestCase):
    def test_shortest_path_and_blocked_edge_detour(self):
        graph = demo_graph()
        route = plan_route(graph, "entrance", "bank")
        self.assertEqual(route["nodes"], ["entrance", "main-west", "main-east", "junction", "bank"])
        self.assertEqual(route["distance"], 16.)
        detour = plan_route(graph, "entrance", "bank", blocked_edges=["main-west-to-main-east"])
        self.assertEqual(detour["nodes"], ["entrance", "north-west", "north-east", "junction", "bank"])
        self.assertGreater(detour["distance"], route["distance"])
        self.assertNotIn("main-west-to-main-east", detour["edges"])
        self.assertEqual(detour["points"][-2]["kind"], "hard_stop")

    def test_disconnected_and_already_there_are_distinct(self):
        graph = demo_graph()
        blocked = ["entrance-to-main-west", "entrance-to-north-west"]
        self.assertEqual(plan_route(graph, "entrance", "bank", blocked_edges=blocked)["status"], "no-route")
        self.assertEqual(run_local_journey(graph, "bank", "bank")["status"], "already-at-destination")
        self.assertIsNone(run_local_journey(graph, "entrance", "bank", blocked_edges=blocked)["journey"])

    def test_planned_route_flows_into_existing_controller(self):
        graph = demo_graph()
        result = run_local_journey(graph, "entrance", "bank")
        self.assertEqual(result["status"], "model-arrived")
        self.assertEqual(result["journey"]["completedLegs"], 2)
        self.assertTrue(result["journey"]["allObligationsObserved"])
        self.assertFalse(result["physicalQualification"])
        self.assertFalse(result["gameInputSent"])
        # Exercise the alternate path through the actual existing controller.
        detour = run_local_journey(graph, "entrance", "bank",
                                   blocked_edges=["main-west-to-main-east"], delay_steps=2)
        self.assertEqual(detour["status"], "model-arrived")
        self.assertEqual(detour["journey"]["completedLegs"], 2)
        self.assertNotIn("main-west-to-main-east", detour["plan"]["edges"])

    def test_directed_edges_no_implicit_reverse_and_mandatory_region(self):
        graph_doc = {"schema": SCHEMA, "classification": "SYNTHETIC_MODEL_ONLY", "mapId": "one-way",
                     "nodes": [{"id": "a", "xyz": [0,0,0], "kind": "guide"},
                               {"id": "b", "xyz": [4,0,0], "kind": "mandatory_passage",
                                "region": {"minXYZ": [3,-.1,-1], "maxXYZ": [5,.1,1]}},
                               {"id": "c", "xyz": [8,0,0], "kind": "guide"}],
                     "edges": [{"id": "ab", "from": "a", "to": "b"}, {"id": "bc", "from": "b", "to": "c"}],
                     "destinations": [{"id": "end", "label": "End", "node": "c"},
                                      {"id": "start", "label": "Start", "node": "a"}]}
        graph = decode_graph(json.dumps(graph_doc).encode())
        self.assertEqual(plan_route(graph, "c", "start")["status"], "no-route")
        self.assertEqual(plan_route(graph, "a", "end")["points"][1]["kind"], "mandatory_passage")
        result = run_local_journey(graph, "a", "end")
        self.assertEqual(result["status"], "model-arrived")
        self.assertEqual(result["journey"]["obligations"][0]["kind"], "mandatory_passage")
        graph_doc["edges"][0]["to"] = "missing"
        with self.assertRaises(TraceError):
            decode_graph(json.dumps(graph_doc).encode())

    def test_bad_inputs_and_unknown_edge_fail_closed(self):
        graph = demo_graph()
        for start, destination, blocked in (("unknown","bank",[]), ("entrance","unknown",[]),
                                             ("entrance","bank",["not-an-edge"])):
            with self.subTest(start=start,destination=destination), self.assertRaises(TraceError):
                plan_route(graph,start,destination,blocked_edges=blocked)
        for raw in (b'{"schema":1,"schema":2}', b'[]', b'{"schema":"wrong"}'):
            with self.assertRaises(TraceError):
                decode_graph(raw)

    def test_cli_reports_and_preserves_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/"plan.json"
            args = ["plan","--start","entrance","--destination","bank","--out",str(out)]
            with redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(args),0)
            self.assertEqual(json.loads(stdout.getvalue())["status"],"route-found")
            before = out.read_bytes()
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                main(args)
            self.assertEqual(error.exception.code,2)
            self.assertEqual(out.read_bytes(),before)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["plan","--start","entrance","--destination","bank",
                                       "--blocked-edge","entrance-to-main-west","--blocked-edge",
                                       "entrance-to-north-west"]),1)

    def test_location_exact_binding_and_ranked_nonbinding_suggestions(self):
        graph = demo_graph()
        exact = locate_start(graph, [4, 0, 0], limit=2)
        self.assertEqual(exact["startNode"], "main-west")
        self.assertEqual(exact["graphSHA256"], graph.sha256)
        self.assertEqual(exact["candidates"][0]["distance3D"], 0.)
        self.assertTrue(exact["candidates"][0]["exactMatch"])
        self.assertEqual(len(exact["candidates"]), 2)
        # The midpoint tie is stable by authored node ID. Even a point on
        # an existing edge is not silently snapped or made a new connector.
        midpoint = locate_start(graph, [2, 0, 0], limit=2)
        self.assertIsNone(midpoint["startNode"])
        self.assertEqual([c["node"] for c in midpoint["candidates"]],
                         ["entrance", "main-west"])
        self.assertFalse(midpoint["connectorVerified"])
        self.assertFalse(midpoint["productionInputAuthorized"])
        wrong_floor = locate_start(graph, [4, 1, 0], limit=1)
        self.assertIsNone(wrong_floor["startNode"])
        self.assertEqual(wrong_floor["candidates"][0]["distanceXZ"], 0.)
        self.assertEqual(wrong_floor["candidates"][0]["distanceY"], 1.)

    def test_locator_rejects_invalid_positions_and_limits(self):
        graph = demo_graph()
        for position in ([1, 2], [True, 0, 0], [float("nan"), 0, 0], [1e7, 0, 0]):
            with self.subTest(position=position), self.assertRaises(TraceError):
                locate_start(graph, position)
        for limit in (0, 21, True, 2.5):
            with self.subTest(limit=limit), self.assertRaises(TraceError):
                locate_start(graph, [0, 0, 0], limit=limit)

    def test_coordinate_cli_keeps_exact_origin_and_refuses_off_node(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "coordinate-plan.json"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["plan", "--start-xyz", "4", "0", "0",
                                       "--destination", "bank", "--out", str(path)]), 0)
            receipt = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(receipt["startNode"], "main-west")
            self.assertEqual(receipt["points"][0]["xyz"], [4, 0, 0])
            self.assertEqual(receipt["startSelection"]["queryXYZ"], [4, 0, 0])
            self.assertEqual(receipt["distance"], 12.)
            # Off-node input must not produce a route or output file.
            rejected = Path(temp) / "rejected.json"
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                main(["plan", "--start-xyz", "4.001", "0", "0",
                      "--destination", "bank", "--out", str(rejected)])
            self.assertEqual(error.exception.code, 2)
            self.assertFalse(rejected.exists())
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["locate", "--xyz", "4.001", "0", "0"]), 1)
            self.assertEqual(json.loads(output.getvalue())["status"], "no-exact-node")

    def test_coordinate_journey_uses_existing_model(self):
        with redirect_stdout(io.StringIO()) as output:
            code = main(["journey", "--start-xyz", "0", "0", "0",
                         "--destination", "bank", "--delay-steps", "2"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "model-arrived")
        # The CLI must never allow two competing start authorities.
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            main(["plan", "--start", "entrance", "--start-xyz", "4", "0", "0",
                  "--destination", "bank"])
        self.assertEqual(error.exception.code, 2)

    def test_directed_interior_start_preserves_graph_and_route_identity(self):
        graph = demo_graph()
        derived, start, selection = bind_edge_start(graph, "main-west-to-main-east", .5)
        self.assertEqual(selection["startXYZ"], [6., 0., 0.])
        self.assertEqual(selection["remainingDistance"], 2.)
        self.assertEqual(selection["sourceGraphSHA256"], graph.sha256)
        self.assertEqual(selection["derivedGraphSHA256"], derived.sha256)
        self.assertNotEqual(derived.sha256, graph.sha256)
        self.assertNotIn(start, graph.nodes)
        self.assertEqual(len(derived.edges), len(graph.edges)+1)
        plan = plan_route(derived, start, "bank")
        self.assertEqual(plan["distance"], 10.)
        self.assertEqual(plan["nodes"], [start, "main-east", "junction", "bank"])
        self.assertEqual(plan["edges"][0], selection["suffixEdgeId"])
        self.assertEqual(plan["points"][-2]["kind"], "hard_stop")
        again, _, _ = bind_edge_start(graph, "main-west-to-main-east", .5)
        self.assertEqual(again.sha256, derived.sha256)
        reverse, reverse_start, rev_selection = bind_edge_start(graph, "main-east-to-main-west", .5)
        self.assertNotEqual(reverse.sha256, derived.sha256)
        self.assertEqual(rev_selection["startXYZ"], selection["startXYZ"])
        self.assertEqual(plan_route(reverse, reverse_start, "entrance")["nodes"][1], "main-west")
        self.assertFalse(selection["physicalQualification"])

    def test_edge_binding_rejects_invalid_fraction_and_blocked_source(self):
        graph = demo_graph()
        for t in (0., 1., -.1, 1.1, True, float("nan"), float("inf"), 1e-15):
            with self.subTest(fraction=t), self.assertRaises(TraceError):
                bind_edge_start(graph, "main-west-to-main-east", t)
        for blocked in (["main-west-to-main-east"], ["missing"]):
            with self.subTest(blocked=blocked), self.assertRaises(TraceError):
                bind_edge_start(graph, "main-west-to-main-east", .5, blocked_edges=blocked)
        with self.assertRaises(TraceError):
            bind_edge_start(graph, "missing", .5)

    def test_edge_start_cannot_join_crossing_or_alias_authored_node(self):
        # Two crossing edges do not create a junction. A start on one edge
        # exposes only its directed suffix; proximity cannot switch routes.
        doc = {"schema": SCHEMA, "classification": "SYNTHETIC_MODEL_ONLY", "mapId": "crossing",
               "nodes": [{"id": n, "xyz": p, "kind": "guide"}
                         for n, p in (("a",[0,0,2]),("b",[4,0,2]),
                                      ("c",[2,0,0]),("d",[2,0,4]))],
               "edges": [{"id":"ab","from":"a","to":"b"},{"id":"cd","from":"c","to":"d"}],
               "destinations": [{"id":"b","label":"B","node":"b"},
                                {"id":"d","label":"D","node":"d"}]}
        graph = decode_graph(json.dumps(doc).encode())
        derived, start, _ = bind_edge_start(graph, "ab", .5)
        self.assertEqual(plan_route(derived, start, "d")["status"], "no-route")
        self.assertEqual(plan_route(derived, start, "b")["distance"], 2.)
        doc["nodes"].append({"id":"crossing","xyz":[2,0,2],"kind":"guide"})
        with self.assertRaisesRegex(TraceError, "coincides"):
            bind_edge_start(decode_graph(json.dumps(doc).encode()), "ab", .5)

    def test_edge_cli_receipt_and_model_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "edge-plan.json"
            args = ["--start-edge","main-west-to-main-east","--edge-fraction",".5",
                    "--destination","bank"]
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["plan", *args, "--out",str(path)]),0)
            self.assertEqual(json.loads(output.getvalue())["startSelection"]["startXYZ"], [6,0,0])
            receipt = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(receipt["graphSHA256"],receipt["startSelection"]["derivedGraphSHA256"])
            self.assertEqual(receipt["distance"],10.)
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["journey", *args]),0)
            self.assertEqual(json.loads(output.getvalue())["status"],"model-arrived")
            for invalid in (["--start-edge","main-west-to-main-east"],
                            ["--start","entrance","--edge-fraction",".5"]):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                    main(["plan", *invalid, "--destination","bank"])
                self.assertEqual(error.exception.code,2)

    @staticmethod
    def _course(xz, *, stops=(), gates=()):
        nodes = []
        for i, (x, z) in enumerate(xz):
            row = {"id": f"n{i}", "xyz": [x, 0, z],
                   "kind": "hard_stop" if i in stops else "guide"}
            if i in gates:
                row.update(kind="mandatory_passage",
                           region={"minXYZ": [x-.15, -.1, z-.15],
                                   "maxXYZ": [x+.15, .1, z+.15]})
            nodes.append(row)
        return decode_graph(json.dumps({
            "schema": SCHEMA, "mapId": "guides", "classification": "SYNTHETIC_MODEL_ONLY",
            "nodes": nodes,
            "edges": [{"id": f"e{i}", "from": f"n{i}", "to": f"n{i+1}"}
                      for i in range(len(nodes)-1)],
            "destinations": [{"id": "goal", "node": nodes[-1]["id"], "label": "Goal"}],
        }).encode())

    def test_default_yaw_matches_plant_on_all_axes_and_preserves_manual_heading(self):
        for endpoint in ((5,0), (0,5), (-5,0), (0,-5)):
            with self.subTest(endpoint=endpoint):
                graph = self._course([(0,0), endpoint])
                result = run_local_journey(graph, "n0", "goal")
                first = result["journey"]["legs"][0]["journey"]["approach"]["frames"][0]
                self.assertAlmostEqual(first["headingErrorDegrees"], 0.)
                self.assertGreater(first["speed"], 0.)
                self.assertEqual(result["status"], "model-arrived")
        explicit = run_local_journey(graph, "n0", "goal", initial_yaw=17.)
        self.assertEqual(explicit["journey"]["legs"][0]["initialYawDegrees"], 17.)

    def test_hold_heading_through_alternating_guides_without_hidden_corrections(self):
        # Tiny offsets on an otherwise open run used to induce 28 reversals.
        # Check actual commands, including sub-degree turns ignored by metrics.
        path = [(0,0),(1,0)] + [(i,.10*(-1)**i) for i in range(2,32)] + [(34,0)]
        for delay in (0,1,2):
            with self.subTest(delay=delay):
                result = run_local_journey(self._course(path), "n0", "goal", delay_steps=delay)
                self.assertEqual(result["status"], "model-arrived")
                selected = result["steering"]["selected"]
                self.assertTrue(selected["steadyHeading"])
                self.assertEqual(selected["turnDegrees"], 0.)
                frames = result["journey"]["legs"][0]["journey"]["approach"]["frames"]
                self.assertTrue(all(f["yawRateDegreesPerSecond"] == 0. for f in frames))
                self.assertTrue(all(f.get("requestedYawRateDegreesPerSecond", 0.) == 0. for f in frames))
                self.assertGreater(frames[-1]["progress"], 33.)

    def test_delayed_heading_correction_settles_on_straight_run(self):
        # Pending corrections already in flight must count when deciding
        # whether to issue the next turn. Mirror the starting error.
        for yaw in (-7., 7.):
            result = run_local_journey(self._course([(0,0),(16,0)]), "n0", "goal",
                                       initial_yaw=yaw, delay_steps=2)
            self.assertEqual(result["status"], "model-arrived")
            choice = result["steering"]["selected"]
            self.assertEqual(choice["turnReversals"], 0)
            self.assertLess(choice["turnDegrees"], 12.)
            self.assertLessEqual(choice["maxApproachErrorXZ"], .3)

    def test_heading_hold_releases_for_real_bend(self):
        path = [(0,0),(4,0),(8,0),(12,2),(16,4),(20,6)]
        result = run_local_journey(self._course(path), "n0", "goal", delay_steps=2)
        self.assertEqual(result["status"], "model-arrived")
        choice = result["steering"]["selected"]
        self.assertGreater(choice["turnDegrees"], 20.)
        self.assertLess(choice["turnDegrees"], 45.)
        self.assertEqual(choice["turnReversals"], 0)
        self.assertLessEqual(choice["maxApproachErrorXZ"], .3)

    def test_delayed_restart_aligns_at_the_required_stop_before_moving(self):
        # The short final leg turns north after a required eastbound stop.
        # Accelerating through the turn used to make it swing across the path.
        result = run_local_journey(demo_graph(), "entrance", "inn", delay_steps=2)
        self.assertEqual(result["status"], "model-arrived")
        self.assertEqual(result["journey"]["completedLegs"], 2)
        choice = result["steering"]["selected"]
        self.assertEqual(choice["turnReversals"], 0)
        self.assertLessEqual(choice["maxApproachErrorXZ"], .3)
        leg = result["journey"]["legs"][1]
        frames = leg["journey"]["approach"]["frames"]
        first_move = next(i for i, frame in enumerate(frames) if frame["speed"] > 0.)
        self.assertTrue(any(abs(f["yawRateDegreesPerSecond"]) > 0. for f in frames[:first_move]))
        self.assertGreater(frames[first_move]["yawDegrees"], 79.)

    def test_straight_leg_requires_ordered_projection_and_lateral_clearance(self):
        # A folded or bowed path can have the same start and end as a
        # straight one. Neither is eligible to aim at the end immediately.
        from rift_taxi.simulation import _straight_leg
        for midpoints, eligible in [([(1,.1),(2,-.1)], True),
                                    ([(1,.23),(2,0)], False),
                                    ([(2,.1),(1,-.1)], False),
                                    ([(1,0),(1,.1)], False)]:
            graph = self._course([(0,0),*midpoints,(4,0)])
            points = [graph.nodes[f"n{i}"] for i in range(4)]
            self.assertEqual(_straight_leg(points,.3), eligible)

    def test_dense_guides_reduce_turning_without_costing_arrival_or_time(self):
        graph = self._course([(0,0),(2,0),(3,.18),(4,-.18),(5,.18),(6,-.18),(7,0),(11,0)])
        for delay in (0,2):
            with self.subTest(delay=delay):
                result = run_local_journey(graph, "n0", "goal", delay_steps=delay)
                self.assertEqual(result["status"], "model-arrived")
                selection = result["steering"]
                base, chosen = selection["baseline"], selection["selected"]
                self.assertGreater(chosen["lookahead"], base["lookahead"])
                self.assertLess(chosen["turnDegrees"], .7 * base["turnDegrees"])
                self.assertLessEqual(chosen["turnReversals"], base["turnReversals"])
                self.assertLessEqual(chosen["seconds"], base["seconds"] + 1e-9)
                self.assertLessEqual(chosen["maxApproachErrorXZ"], .3)
                self.assertEqual(chosen["lookahead"], result["journey"]["model"]["lookahead"])
                self.assertEqual(result["plan"]["nodes"], [f"n{i}" for i in range(8)])
                self.assertEqual(result["journey"]["completedLegs"], 1)
                # The first guide is at X=2. Look through it without
                # dropping its edges or advancing the observed route arc.
                first = result["journey"]["legs"][0]["journey"]["approach"]["frames"][0]
                self.assertGreater(first["lookaheadXYZ"][0], 2.)
                self.assertEqual(first["progress"], 0.)
                self.assertFalse(result["journey"]["corridorClearanceVerified"])

    def test_hairpin_tracks_mirrored_and_fractional_approaches(self):
        # A reversal followed by a square exit needs one change in turn
        # direction. Mirror the course and offset the first corner from
        # a whole number of strides to expose rounding and delay errors.
        for x, sign, delay in ((6., 1, 0), (6., -1, 2), (6.23, 1, 2), (6.23, -1, 3)):
            with self.subTest(x=x, sign=sign, delay=delay):
                graph = self._course([(0,0),(x,0),(1,sign),(1,5*sign)])
                result = run_local_journey(graph, "n0", "goal", delay_steps=delay)
                chosen = result["steering"]["selected"]
                self.assertEqual(result["status"], "model-arrived")
                self.assertTrue(chosen["cornering"])
                self.assertEqual(chosen["turnReversals"], 1)
                self.assertLess(chosen["turnDegrees"], 275.)
                self.assertLessEqual(chosen["maxApproachErrorXZ"], .3)
                self.assertLessEqual(chosen["stationaryApproachSeconds"], .8 + delay*.1)
                self.assertFalse(result["gameInputSent"])
                self.assertFalse(result["journey"]["corridorClearanceVerified"])

    def test_zero_turn_failure_still_tries_delayed_double_hairpin(self):
        # The baseline drifts out of bounds with its first turn still in
        # flight. Zero applied turn by itself must not end the search.
        graph = self._course([(0,0),(5,0),(4,.2),(7,1)])
        for delay in (7, 10):
            with self.subTest(delay=delay):
                result = run_local_journey(graph, "n0", "goal", delay_steps=delay)
                baseline = result["steering"]["baseline"]
                self.assertFalse(baseline["settledWithObligations"])
                self.assertEqual(baseline["turnDegrees"], 0.)
                self.assertTrue(result["steering"]["selected"]["cornering"])
                self.assertEqual(result["status"], "model-arrived")
                approach = result["journey"]["legs"][0]["journey"]["approach"]
                passages = approach["syntheticRecovery"]["orderedSharpCornerPassages"]
                self.assertEqual([p["vertexIndex"] for p in passages], [1, 2])
                self.assertLess(passages[0]["t"], passages[1]["t"])
                self.assertLessEqual(approach["metrics"]["maxCrossTrackErrorXZ"], .3)

    def test_queued_turn_does_not_earn_corner_passage(self):
        # The predicted pose already reaches the turn when the actual
        # pose is still two frames away. Check the state and commands on
        # both sides of the independent observation, not just arrival.
        graph = self._course([(0,0),(6,0),(1,1),(1,5)])
        result = run_local_journey(graph, "n0", "goal", delay_steps=2)
        approach = result["journey"]["legs"][0]["journey"]["approach"]
        recovery = approach["syntheticRecovery"]
        witness, = recovery["orderedSharpCornerPassages"]
        self.assertEqual(witness["vertexIndex"], 1)
        frames = approach["frames"]
        previews = [f for f in frames if f.get("targetMode") == "corner-preview"]
        self.assertEqual(len(previews), 2)
        for frame in previews:
            self.assertLess(frame["t"], witness["t"])
            self.assertLess(frame["progress"], 6.)
            self.assertEqual(frame["orderedSharpCornersPassed"], 0)
            self.assertEqual(frame["requestedSpeed"], 0.)
            self.assertGreater(frame["requestedYawRateDegreesPerSecond"], 0.)
        observed = next(f for f in frames if f["t"] == witness["t"])
        self.assertEqual(observed["orderedSharpCornersPassed"], 1)
        self.assertEqual(observed["xyz"], witness["xyz"])
        self.assertLessEqual(abs(observed["xyz"][0]-6.), recovery["orderedSharpCornerRadius"])

    def test_wider_lookahead_must_not_cut_a_tight_bend(self):
        graph = self._course([(0,0),(5,0),(5,5),(10,5)])
        result = run_local_journey(graph, "n0", "goal")
        self.assertEqual(result["status"], "model-arrived")
        self.assertEqual(result["steering"]["selected"]["lookahead"], 1.5)

    def test_destination_cannot_override_missed_region_or_required_stop(self):
        graph = self._course([(0,0),(5,0),(5,5),(10,5)], gates=(1,), stops=(2,))
        result = run_local_journey(graph, "n0", "goal")
        self.assertEqual(result["status"], "model-blocked")
        self.assertFalse(result["journey"]["allObligationsObserved"])
        self.assertEqual(len(result["journey"]["legs"]), 1)
        self.assertEqual(result["journey"]["obligations"][-1]["status"], "not-attempted")

    def test_equal_distances_prefer_less_turning_without_skipping_obligations(self):
        # Both paths have length 12. The first route reaches its last bend
        # earlier, so first-parent A* would keep the 180-degree zigzag.
        for kind in ("guide", "hard_stop", "mandatory_passage"):
            with self.subTest(kind=kind):
                via = {"id":"a", "xyz":[1,0,0], "kind":kind}
                if kind == "mandatory_passage":
                    via["region"] = {"minXYZ":[.8,-1,-.2], "maxXYZ":[1.2,1,.2]}
                nodes = [via] + [{"id":name,"xyz":[x,0,z],"kind":"guide"}
                                 for name,x,z in (("s",0,0), ("b",1,4), ("c",8,0), ("g",8,4))]
                graph = decode_graph(json.dumps({
                    "schema": SCHEMA, "classification":"SYNTHETIC_MODEL_ONLY", "mapId":"tie",
                    "nodes": nodes, "edges":[{"id":a+b,"from":a,"to":b}
                                             for a,b in ("sa","ab","bg","sc","cg")],
                    "destinations":[{"id":"goal","node":"g","label":"Goal"}],
                }).encode())
                plan = plan_route(graph, "s", "goal")
                self.assertEqual(plan["distance"], 12.)
                zig = ["s", "a", "b", "g"]
                self.assertEqual(plan["nodes"], ["s","c","g"] if kind=="guide" else zig)
                blocked = plan_route(graph, "s", "goal", blocked_edges=["sc"])
                self.assertEqual(blocked["nodes"], zig)

    def test_tight_reversals_recover_only_after_baseline_fails(self):
        graph = self._course([(0,0),(2,0),(2.4,-1.16),(2.8,.64),(3.2,-.84),(3.6,1.19),
                              (4,-1.27),(4.4,1.03),(4.8,-.34),(5.2,.95),(8.2,0)])
        result = run_local_journey(graph, "n0", "goal", delay_steps=1)
        base = result["steering"]["baseline"]
        selected = result["steering"]["selected"]
        self.assertFalse(base["settledWithObligations"])
        self.assertTrue(selected["settledWithObligations"])
        self.assertLess(selected["lookahead"], base["lookahead"])
        self.assertLessEqual(selected["maxApproachErrorXZ"], .3)
        self.assertEqual(result["journey"]["model"]["delaySteps"], 1)
        self.assertEqual(result["journey"]["obligations"][-1]["kind"], "destination")
        self.assertFalse(result["gameInputSent"])
        self.assertFalse(result["physicalQualification"])

    def test_cli_reports_selected_steering_and_same_model_as_saved_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "trip.json"
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["journey", "--start", "entrance", "--destination",
                                       "bank", "--out", str(receipt)]), 0)
            saved = json.loads(receipt.read_text())
            self.assertEqual(json.loads(output.getvalue())["steering"], saved["steering"])
            self.assertEqual(saved["steering"]["selected"]["turnDegrees"], 0.)
            self.assertEqual(saved["journey"]["completedLegs"], 2)
