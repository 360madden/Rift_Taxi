"""Headless review-viewer regressions using invented pinned world packages."""
import json
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr
import io
import test_world_route_graph as fixtures
from rift_taxi.contracts import TraceError
from rift_taxi.world_route_viewer import review_scene, scene_svg, main, search_destinations, map_pick
from rift_taxi.world_route_graph import (save_review_plan, load_review_plan,
                                         plan_world_route, review_detours, review_exclusions)
from rift_taxi.world_route_viewer import validate_exclusion_restoration


class WorldViewerTests(unittest.TestCase):
    def setUp(self):
        # Reuse existing fixture producer without registering its tests twice.
        self.fixture = fixtures.WorldGraphTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.add("first", [[0,0,0],[4,1,0]])
        self.fixture.add("direct", [[4,1,0],[8,2,0]])
        self.fixture.add("detour", [[4,1,0],[6,3,3],[8,2,0]])
        self.world = self.fixture.load("first")

    def test_scene_reuses_planner_and_retains_elevation(self):
        scene = review_scene(self.world,start="first:0",destination="direct")
        self.assertEqual(scene["classification"],"OFFLINE_REVIEW_ONLY")
        self.assertEqual(scene["plan"]["edges"],["first:edge:0","direct:edge:0"])
        self.assertEqual([p["xyz"][1] for p in scene["profile"]],[0,1,2])
        self.assertAlmostEqual(scene["profile"][-1]["distance"],scene["plan"]["distance"])
        self.assertFalse(scene["plan"]["physicalQualification"])
        self.assertFalse(scene["plan"]["gameInputSent"])
        self.assertEqual({e["id"] for e in scene["edges"] if e["role"]=="route"},
                         set(scene["plan"]["edges"]))

    def test_detour_and_unreachable_state(self):
        a = review_scene(self.world,start="first:0",destination="direct")
        b = review_scene(self.world,start="first:0",destination="direct",
                         blocked_edges=["direct:edge:0"])
        self.assertGreater(b["plan"]["distance"],a["plan"]["distance"])
        self.assertEqual([n["screen"] for n in a["nodes"]],[n["screen"] for n in b["nodes"]])
        self.assertEqual([e["id"] for e in b["edges"] if e["role"]=="blocked"],["direct:edge:0"])
        c = review_scene(self.world,start="first:0",destination="direct",
                         blocked_edges=["first:edge:0"])
        self.assertEqual(c["plan"]["status"],"no-route")
        self.assertEqual(c["profile"],[])
        self.assertFalse(any(e["role"]=="route" for e in c["edges"]))

    def test_svg_has_no_active_content_and_escapes_labels(self):
        scene = review_scene(self.world,start="first:0",destination="direct")
        scene["plan"]["destinationLabel"] = '<script>alert("x")</script>'
        root = ET.fromstring(scene_svg(scene))
        self.assertEqual(root.tag,"{http://www.w3.org/2000/svg}svg")
        self.assertFalse(any(e.tag.endswith("script") for e in root.iter()))
        self.assertTrue(any("<script>" in (e.text or "") for e in root.iter()))
        self.assertIn("OFFLINE REVIEW ONLY",scene_svg(scene))

    def test_vertical_projection_keeps_3d_profile(self):
        self.fixture.rows.clear()
        self.fixture.add("vertical", [[1,0,1],[1,3,1]])
        world = self.fixture.load("vertical")
        scene = review_scene(world,start="vertical:0",destination="vertical")
        self.assertEqual(scene["edges"][0]["from"],scene["edges"][0]["to"])
        self.assertEqual(scene["plan"]["distance"],3.)
        self.assertNotEqual(scene["profile"][0]["screen"],scene["profile"][1]["screen"])

    def test_invalid_canvas_and_exclusive_export(self):
        for w in (0, True, float("nan"), 4001):
            with self.subTest(w=w), self.assertRaises(TraceError):
                review_scene(self.world,start="first:0",destination="direct",width=w)
        from hashlib import sha256
        catalog = self.fixture.catalog
        output = self.fixture.root/"review.svg"
        args=[str(catalog),"--catalog-sha256",sha256(catalog.read_bytes()).hexdigest(),
              "--anchor-route","first","svg","--start","first:0","--destination","direct",
              "--out",str(output)]
        self.assertEqual(main(args),0)
        before=output.read_bytes()
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as err:
            main(args)
        self.assertEqual(err.exception.code,2)
        self.assertEqual(output.read_bytes(),before)

    def test_destination_search_matches_route_and_label_without_rebinding(self):
        self.assertEqual(search_destinations(self.world),["detour","direct","first"])
        self.assertEqual(search_destinations(self.world,"  DIR  "),["direct"])
        self.assertEqual(search_destinations(self.world,"first FIRST"),["first"])
        self.assertEqual(search_destinations(self.world,"direct detour"),[])
        self.assertEqual(search_destinations(self.world,"nonexistent"),[])
        self.world.routes["direct"]["destinationId"]="Central bank"
        self.assertEqual(search_destinations(self.world,"CENTRAL bank"),["direct"])
        self.assertEqual(search_destinations(self.world,"central direct"),["direct"])
        for invalid in (None, 4, "x"*257):
            with self.assertRaises(TraceError):
                search_destinations(self.world,invalid)

    def test_map_pick_selects_exact_vertex_not_arbitrary_connector(self):
        scene = review_scene(self.world,start="first:0",destination="direct")
        node = next(n for n in scene["nodes"] if n["id"]=="first:0")
        x,y = node["screen"]
        self.assertEqual(map_pick(scene,x,y)["nodeId"],"first:0")
        self.assertEqual(map_pick(scene,x,y+8)["status"],"no-node")
        self.assertEqual(map_pick(scene,x,scene["mapBottom"]+1)["status"],"outside-map")
        for radius in (0,21,True,float("nan")):
            with self.assertRaises(TraceError):
                map_pick(scene,x,y,radius=radius)

    def test_map_pick_refuses_projected_overlaps_and_nearby_nodes(self):
        # Vertical source paths project distinct Y coordinates onto the same
        # XZ screen point; neither is a safe default selection.
        self.fixture.rows.clear()
        self.fixture.add("vertical",[[1,0,1],[1,3,1]])
        world = self.fixture.load("vertical")
        scene = review_scene(world,start="vertical:0",destination="vertical")
        x,y = scene["nodes"][0]["screen"]
        result = map_pick(scene,x,y)
        self.assertEqual(result["status"],"ambiguous")
        self.assertIsNone(result["nodeId"])
        self.assertEqual(result["candidates"],["vertical:0","vertical:1"])
        scene["nodes"][1]["screen"] = [x+5,y]
        self.assertEqual(map_pick(scene,x,y)["status"],"ambiguous")

    def test_saved_review_plan_round_trip_and_exclusive_output(self):
        path=self.fixture.root/"review.json"
        report=save_review_plan(self.world,path,start="first:0",destination="direct",
                                blocked_edges=["direct:edge:0"])
        self.assertEqual(report["edges"],["first:edge:0","detour:edge:0","detour:edge:1"])
        self.assertEqual(load_review_plan(self.world,path),report)
        original=path.read_bytes()
        with self.assertRaises(FileExistsError):
            save_review_plan(self.world,path,start="first:0",destination="first")
        self.assertEqual(path.read_bytes(),original)
        self.assertFalse(report["physicalQualification"])

    def test_saved_plan_refuses_modified_provenance_geometry_and_authority(self):
        path=self.fixture.root/"review.json"
        report=plan_world_route(self.world,start="first:0",destination="direct")
        for key,value in (("graphSHA256","0"*64),("physicalQualification",True),
                          ("productionInputAuthorized",1),("distance",0),
                          ("edges",[]),("requestedStartAlias","first:1"),
                          ("blockedEdges",["direct:edge:0"]),("scope",{}),
                          ("edgeSources",[]),("gameInputSent",0)):
            with self.subTest(key=key):
                path.write_text(json.dumps({**report,key:value}),encoding="utf-8")
                with self.assertRaises(TraceError):
                    load_review_plan(self.world,path)
        path.write_text('{"schema":"taxi.local-route-plan/1","schema":"duplicate"}',encoding="utf-8")
        with self.assertRaises(TraceError):
            load_review_plan(self.world,path)

    def test_saved_exact_xyz_and_no_route_cli_receipts(self):
        from rift_taxi.world_route_graph import main as world_main
        from contextlib import redirect_stdout
        from hashlib import sha256
        path=self.fixture.root/"unreachable.json"
        catalog=self.fixture.catalog
        prefix=[str(catalog),"--catalog-sha256",sha256(catalog.read_bytes()).hexdigest(),
                "--anchor-route","first"]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(world_main(prefix+["plan","--start-xyz","0","0","0",
                "--destination","direct","--blocked-edge","first:edge:0","--out",str(path)]),1)
            self.assertEqual(world_main(prefix+["verify-plan",str(path)]),1)
        verified=load_review_plan(self.world,path)
        self.assertEqual(verified["status"],"no-route")
        self.assertIsNone(verified["requestedStartAlias"])
        self.assertEqual(verified["startNode"],"first:0")

    def test_detour_ranks_distinct_routes_and_reports_coverage(self):
        r=review_detours(self.world,start="first:0",destination="direct")
        self.assertEqual(r["primary"]["edges"],["first:edge:0","direct:edge:0"])
        self.assertEqual(r["checked"],[
            {"excludedEdge":"first:edge:0","status":"no-route"},
            {"excludedEdge":"direct:edge:0","status":"route-found"}])
        self.assertTrue(r["allPrimaryEdgesChecked"])
        self.assertEqual(r["alternativeCount"],1)
        candidate=r["alternatives"][0]
        self.assertEqual(candidate["excludeEdge"],"direct:edge:0")
        self.assertEqual(candidate["plan"],plan_world_route(
            self.world,start="first:0",destination="direct",
            blocked_edges=["direct:edge:0"]))
        self.assertGreater(candidate["distanceIncrease"],0)
        self.assertFalse(candidate["plan"]["physicalQualification"])
        self.assertFalse(r["gameInputSent"])
        partial=review_detours(self.world,start="first:0",destination="direct",max_checks=1)
        self.assertEqual(partial["status"],"no-detour-in-checked-edges")
        self.assertFalse(partial["allPrimaryEdgesChecked"])
        self.assertEqual(partial["checkedCount"],1)

    def test_detour_deduplicates_paths_and_preserves_base_exclusions(self):
        self.fixture.rows.clear()
        self.fixture.add("main",[[0,0,0],[4,0,0],[8,0,0]])
        self.fixture.add("side",[[0,0,0],[4,0,3],[8,0,0]])
        self.fixture.add("long",[[0,0,0],[0,0,-5],[8,0,-5],[8,0,0]])
        world=self.fixture.load("main")
        r=review_detours(world,start="main:0",destination="main",
                         blocked_edges=["long:edge:0"])
        self.assertEqual(r["alternativeCount"],1)
        alt=r["alternatives"][0]
        self.assertEqual(alt["equivalentExclusions"],["main:edge:0","main:edge:1"])
        self.assertEqual(alt["plan"]["edges"],["side:edge:0","side:edge:1"])
        self.assertEqual(alt["plan"]["blockedEdges"],["long:edge:0","main:edge:0"])
        self.assertEqual(r,review_detours(world,start="main:0",destination="main",
                                         blocked_edges=["long:edge:0"]))
        # Already excluded direct edges never become eligible for a trial.
        r=review_detours(world,start="main:0",destination="main",
                         blocked_edges=["main:edge:0"])
        self.assertTrue(all("main:edge:0" in c["plan"]["blockedEdges"]
                            for c in r["alternatives"]))

    def test_detour_empty_states_and_invalid_bounds(self):
        for source,blocked,expected in (
                ("first:0",["first:edge:0"],"no-route"),
                ("direct:1",[],"already-at-destination")):
            r=review_detours(self.world,start=source,destination="direct",blocked_edges=blocked)
            self.assertEqual(r["status"],expected)
            self.assertEqual(r["checked"],[])
            self.assertEqual(r["alternatives"],[])
        for kwargs in ({"max_checks":True},{"max_checks":65},{"max_checks":0},
                       {"limit":0},{"limit":11},{"limit":1.5},
                       {"blocked_edges":["missing"]}):
            with self.subTest(kwargs=kwargs),self.assertRaises(TraceError):
                review_detours(self.world,start="first:0",destination="direct",**kwargs)

    def test_detour_cli_returns_partial_coverage_without_overwriting(self):
        from rift_taxi.world_route_graph import main as world_main
        from contextlib import redirect_stdout
        from hashlib import sha256
        catalog=self.fixture.catalog
        path=self.fixture.root/"detours.json"
        args=[str(catalog),"--catalog-sha256",sha256(catalog.read_bytes()).hexdigest(),
              "--anchor-route","first","detours","--start","first:0","--destination","direct",
              "--max-checks","1","--out",str(path)]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(world_main(args),1)
        original=path.read_bytes()
        result=json.loads(original)
        self.assertEqual(result["status"],"no-detour-in-checked-edges")
        self.assertFalse(result["allPrimaryEdgesChecked"])
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as err:
            world_main(args)
        self.assertEqual(err.exception.code,2)
        self.assertEqual(path.read_bytes(),original)

    def test_exclusion_restoration_revalidates_exact_selection(self):
        # Block both branches after the common entry. One removal restores
        # a route but must retain the other exclusion, even on an equal goal.
        blocked = ("detour:edge:0", "direct:edge:0")
        selection = ("first:0", "direct", blocked)
        report = review_exclusions(self.world, start=selection[0],
                                   destination=selection[1], blocked_edges=blocked)
        candidate = report["alternatives"][0]
        fresh = validate_exclusion_restoration(self.world, original=selection,
                                               current=selection, candidate=candidate)
        self.assertEqual(fresh, candidate["plan"])
        self.assertEqual(fresh["blockedEdges"], ["detour:edge:0"])
        self.assertFalse(fresh["gameInputSent"])
        self.assertEqual(selection[2], blocked)

        # Each query dimension can change independently while the dialog is
        # open. Refuse stale results instead of silently reverting the query.
        for newer in (("first:1", "direct", blocked),
                      ("first:0", "detour", blocked),
                      ("first:0", "direct", ("direct:edge:0",))):
            with self.subTest(newer=newer), self.assertRaisesRegex(TraceError, "selection changed"):
                validate_exclusion_restoration(self.world, original=selection,
                                               current=newer, candidate=candidate)

    def test_exclusion_restoration_refuses_invalid_or_changed_candidate(self):
        selection = ("first:0", "direct", ("first:edge:0",))
        report = review_exclusions(self.world, start=selection[0],
                                   destination=selection[1], blocked_edges=selection[2])
        candidate = report["alternatives"][0]
        for altered in (
                {**candidate, "removeExclusion": "direct:edge:0"},
                {**candidate, "plan": {**candidate["plan"], "distance": 0}},
                {**candidate, "plan": {**candidate["plan"], "physicalQualification": True}}):
            with self.subTest(altered=altered), self.assertRaises(TraceError):
                validate_exclusion_restoration(self.world, original=selection,
                                               current=selection, candidate=altered)
