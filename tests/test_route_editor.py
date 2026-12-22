"""Build the offline editor without game data and check local packaging.

These tests create only disposable synthetic layers and output. The map
and all imported text must remain data, even when opening via file URLs.
"""
from contextlib import redirect_stderr, redirect_stdout
import base64
import io
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
import zlib

from rift_taxi.contracts import TraceError
from rift_taxi import adventure_layers
from rift_taxi.route_editor import _pack_display, build, main


def unpack(page):
    """Extract only the builder's inert, unexecuted JSON element."""
    return json.loads(re.search(r'id="local-data">(.*?)</script>', page, re.S)[1])


class EditorBuildTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def layer(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def test_no_data_or_network_required(self):
        html = build()
        self.assertEqual(unpack(html)["tiles"], [])
        self.assertEqual(unpack(html)["places"], [])
        self.assertIsNone(unpack(html)["mapSha256"])
        self.assertIn("connect-src 'none'", html)
        self.assertNotRegex(html, r'<(?:script|img|link)\b[^>]+\b(?:href|src)=')
        for needed in ("globalThis.TaxiPlan", "globalThis.routeReview", "function createAtlas",
                       "function waypoints", "textContent", "function sampleElevations", "function change"):
            self.assertIn(needed, html)
        for token in ("__CSS__", "__JS__", "__LOCAL_MAP__"):
            self.assertNotIn(token, html)

    def test_tree_parts_cannot_be_supplied_by_an_unverified_map(self):
        self.layer("tree-mesh.json",dict(schema="taxi.tree-mesh/1", bodies=[], footprints=[]))
        with self.assertRaisesRegex(TraceError,"tree overlay"):
            build(layers=self.root)

    def test_only_large_reviewed_surveys_use_the_lossless_display_pack(self):
        grid = dict(heights=[None,1.2345,-2.3456,8.5]*32000, invalidCells=[1,5])
        features = [dict(kind="trunk",polygon=[[2.,3.],[4.,5.],[6.,7.]],
                         name="</script> & test")]*20000
        data = dict(terrain=[grid], features=features, mapSha256="original")
        self.assertIs(_pack_display(data),data)
        data["adventureSha256"] = adventure_layers.INDEX_SHA256
        packed = _pack_display(data)
        self.assertEqual(packed["mapSha256"],"original")
        self.assertNotIn("features",packed)
        self.assertNotIn("terrain",packed)
        chunk = packed["packedSurvey"]
        self.assertEqual(chunk["format"],"deflate")
        self.assertNotIn("<",chunk["payload"])
        raw = zlib.decompress(base64.b64decode(chunk["payload"],validate=True))
        self.assertEqual(len(raw),chunk["size"])
        self.assertEqual(json.loads(raw),[data["terrain"],data["features"]])
        self.assertLess(len(chunk["payload"]),len(raw)//2)

    def test_seam_boxes_cannot_be_supplied_by_an_unverified_map(self):
        self.layer("east-bounds.json", dict(schema="taxi.planner-bounds/1", features=[]))
        with self.assertRaisesRegex(TraceError, "object bounds"):
            build(layers=self.root)

    def test_identified_static_props_only(self):
        from rift_taxi.route_editor import _static_props
        # Each static part retains its source height. A similarly named
        # decorative body or a moving cart must keep its original class.
        features = [dict(kind="other", name=name, ymin=4, ymax=6) for name in
                    ("Silverwood Lamp Post 01", "Iron Fence 01", "Sawbench Med 01",
                     "Lamp Wood 02", "Cart Crates 01", "Underwater Plant 04")]
        out = _static_props(features)
        self.assertEqual([f["kind"] for f in out], ["bound"]*3 + ["other"]*3)
        self.assertTrue(all(f["kind"] == "other" for f in features))
        self.assertEqual(out[0], dict(features[0], kind="bound"))

    def test_untrusted_layer_name_cannot_escape_json(self):
        name = "</script><img src=x onerror=alert(1)>"
        self.layer("places.json", [dict(name=name, x=1, z=2, kind="questhub", zone="Zone")])
        layer = dict(xMin=0, zMin=0, rows=2, cols=2, step=1,
                     heights=[1., 2., 3., None], invalidCells=[0])
        self.layer("geometry.json", dict(schema="taxi.planner-geometry/1", terrain=[layer]))
        html = build(layers=self.root)
        self.assertNotIn(name, html)
        data = unpack(html)
        self.assertEqual(data["places"][0]["name"], name)
        self.assertIsNone(data["terrain"][0]["heights"][-1])
        self.assertEqual(data["terrain"][0]["invalidCells"], [0])
        self.assertEqual(len(data["mapSha256"]), 64)
        self.assertEqual(html, build(layers=self.root))

    def test_world_pack_is_selected_once_including_overview(self):
        # PNG signature is sufficient for this transport-only test.
        tile = dict(xMin=0, xMax=2, zMin=0, zMax=2, top="minZ", src="data:image/png;base64,iVBORw0KGgo=")
        self.layer("tiles.json", dict(schema="unrelated"))
        self.layer("tiles-world.json", dict(schema="taxi.planner-tiles/1", tiles=[tile], overview=tile))
        data = unpack(build(layers=self.root))
        self.assertEqual(data["tiles"], [tile])
        self.assertEqual(data["overview"], tile)
        for src in ("https://example.invalid", "data:image/svg+xml;base64,AAAA", "data:image/png;base64,AA=="):
            with self.subTest(src=src), self.assertRaises(TraceError):
                self.layer("tiles-world.json", dict(schema="taxi.planner-tiles/1", tiles=[tile],
                                                     overview=dict(tile, src=src)))
                build(layers=self.root)

    def test_new_geometry_cannot_assume_the_verified_triangle_or_deck_layout(self):
        self.layer("geometry.json", dict(schema="taxi.planner-geometry/1", provenance={"source": "RiftWorld"}))
        self.assertFalse(unpack(build(layers=self.root))["alternatingTriangles"])
        self.layer("deck.json", dict(schema="taxi.planner-deck/1", triangles=[], center=[]))
        with self.assertRaisesRegex(TraceError, "bridge overlay"):
            build(layers=self.root)

    def test_untrusted_structural_pack_cannot_enable_crossing(self):
        self.layer("bridge-mesh.json", dict(schema="taxi.bridge-mesh/1", bodies=[]))
        with self.assertRaisesRegex(TraceError, "bridge mesh"):
            build(layers=self.root)

    def test_refuse_malformed_grid_masks_and_heights(self):
        base = dict(rows=2, cols=2, xMin=12., zMin=-3., step=1, heights=[1, 2, 3, 4])
        for invalid in (dict(invalidCells=[1]), dict(invalidCells=[True]), dict(step=0), dict(rows=1),
                        dict(heights=[1, 2, False, None]), dict(heights=[1, 2, 3])):
            self.layer("geometry.json", dict(schema="taxi.planner-geometry/1", terrain=[dict(base, **invalid)]))
            with self.subTest(invalid=invalid), self.assertRaises(TraceError):
                build(layers=self.root)

    def test_only_html_can_be_created_and_no_implicit_overwrite(self):
        html = self.root / "route.html"
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["--out", str(html)]), 0)
            html.write_text("original", encoding="utf-8")
            with self.assertRaises(SystemExit):
                main(["--out", str(html)])
            self.assertEqual(html.read_text(encoding="utf-8"), "original")
            with self.assertRaises(SystemExit):
                main(["--out", str(self.root / "input.json"), "--replace"])
            self.assertEqual(main(["--out", str(html), "--replace"]), 0)
        self.assertEqual(html.read_text(encoding="utf-8"), build())
        self.assertEqual(list(self.root.iterdir()), [html])

    def test_model_replays_the_same_saved_plan_and_stops_on_missing_height(self):
        def point(x, kind, action="travel"):
            return dict(name=f"At {x}", kind=kind, xyz=[x, 10, 100], action=action,
                        radius=5 if action == "fight" else None)

        source = dict(schema="taxi.route-plan/1", name="View", zone="Practice",
                      mapId="telara-world", mapSha256=None, axisOrder=["x", "y", "z"], upAxis="y",
                      intent="travel_and_defend", requiresFreshQualification=True, executionEligible=False,
                      points=[point(0, "guide"), point(8, "hard_stop", "fight"), point(20, "destination")])
        route = self.root / "test.route.json"
        self.layer(route.name, source)
        for scenario, status, stops in (("pause", "paused", [1]), ("recovered", "arrived", [1, 2]),
                                        ("persistent", "stopped", [1])):
            replay = unpack(build(plan=route, scenario=scenario))
            self.assertEqual(replay["initial"], source)
            model = replay["model"]
            self.assertEqual(model["planSha256"], hashlib.sha256(route.read_bytes()).hexdigest())
            self.assertEqual(model["status"], status)
            self.assertEqual(model["settledStops"], stops)
            self.assertFalse(model["gameInputSent"])
            self.assertFalse(model["executionEligible"])
        source["points"][1]["xyz"][1] = None
        self.layer(route.name, source)
        self.assertEqual(unpack(build(plan=route))["model"]["reason"], "unknown-height")
        self.layer(route.name, dict(source, mapId="different-world"))
        with self.assertRaises(TraceError):
            build(plan=route)


if __name__ == "__main__":
    unittest.main()
