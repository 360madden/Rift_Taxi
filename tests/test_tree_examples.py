"""Portable tree exercises on synthetic ground with a two-sided trunk."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi import route_plan
from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface
from scripts import tree_examples as examples


class ExerciseTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = directory / "recipes.json"
        self.enterContext(patch.object(examples, "SOURCE", self.path))
        grid = dict(xMin=-6, zMin=-2, rows=18, cols=13, step=1, heights=[10.]*234)
        vertices = [[x,y,z] for z in (5.7,6.3) for y in (9.,14.) for x in (-.7,.7)]
        tree = dict(id="pine-id", name="Synthetic pine", vertices=vertices,
                    faces=[[0,1,2],[1,2,3],[4,5,6],[5,6,7]])
        self.maps = {k: "1"*64 for k in examples._MAPS}
        self.data = dict(mapId="telara-world", terrain=[grid], alternatingTriangles=True,
                         treeMesh=dict(bodies=[tree]), **self.maps)
        self.surface = RouteSurface(self.data)
        self.row = dict(name="Mock detour", zone="Mock forest", bodyId=tree["id"],
                        path=[[0,10,0], [2,10,6], [0,10,12]], contactSteps=4)

    def install(self, **edits):
        doc = dict(schema=examples._SCHEMA, maps=self.maps, rows=[self.row], **examples._OFFLINE)
        doc.update(edits)
        raw = json.dumps(doc).encode()
        self.path.write_bytes(raw)
        self.enterContext(patch.object(examples, "SHA256", sha256(raw).hexdigest()))

    def load(self):
        return examples.examples(self.data, self.surface)

    def test_both_directions_rehearsed_and_return_only_editable_travel_plans(self):
        self.install()
        with patch.object(examples.adventure_links, "_passed",
                          wraps=examples.adventure_links._passed) as run:
            (forward, reverse), = self.load()
            self.assertEqual(run.call_count, 2)
            self.assertTrue(all(call.kwargs["footprints"] for call in run.call_args_list))
        for plan, path in ((forward, self.row["path"]), (reverse, self.row["path"][::-1])):
            self.assertEqual(route_plan.loads_plan(route_plan.dumps_plan(plan)), plan)
            self.assertEqual([p["xyz"] for p in plan["points"]], path)
            self.assertEqual([p["name"] for p in plan["points"]],
                             ["Approach", "Tree guide 1", "Clear of tree"])
            self.assertTrue(all(p["action"] == "travel" for p in plan["points"]))
            self.assertNotIn(self.row["bodyId"], route_plan.dumps_plan(plan))
            self.assertFalse(plan["executionEligible"])
            self.assertTrue(plan["requiresFreshQualification"])
        self.assertNotEqual(forward["name"], reverse["name"])

    def test_missing_changed_or_wrong_layer_is_withheld(self):
        self.assertEqual(self.load(), [])
        self.install()
        self.path.write_bytes(self.path.read_bytes()+b" ")
        self.assertEqual(self.load(), [])
        for key in examples._MAPS:
            self.install(maps={**self.maps, key: "2"*64})
            self.assertEqual(self.load(), [])
        for key in examples._OFFLINE:
            self.install(**{key: True})
            self.assertEqual(self.load(), [])
        self.install()
        self.assertEqual(examples.examples(self.data, RouteSurface(deepcopy(self.data))), [])

    def test_pinned_crossing_replayed_on_newer_surface_without_original_guides(self):
        from scripts import replay_tree_crossings

        self.install()
        self.data["eastSha256"] = "2"*64
        self.surface = RouteSurface(self.data)
        self.assertEqual(len(self.load()), 1)
        case = dict(self.row, endpoints=self.row["path"][::2],
                    direct=dict(forward="blocked", reverse="automatic bypass"))
        result = replay_tree_crossings.replay(self.data, self.surface, {"forest": [case]})
        self.assertEqual(result["failures"], [])
        self.assertEqual((result["directions"], result["recovered"], result["preserved"]), (2, 1, 1))
        self.assertLessEqual(result["worstMissXZ"], .30)

    def test_contact_and_both_directions_required_no_implicit_extra_bypass(self):
        for change in (dict(bodyId="other"), dict(contactSteps=3),
                       dict(path=[[0,10,0], [0,10,3], [0,10,12]])):
            self.install(rows=[dict(self.row, **change)])
            self.assertEqual(self.load(), [])
        self.install()
        with patch.object(examples.adventure_links, "_passed", side_effect=[True, False]):
            self.assertEqual(self.load(), [])
        # A terrain corner lies in the swept actor's width at the bend.
        self.data["terrain"][0]["invalidCells"] = [7*12+8]
        self.surface = RouteSurface(self.data)
        self.assertEqual(self.load(), [])

    def test_named_pine_requires_verified_nearby_hub_and_body(self):
        pin = dict(kind="questhub", name="Seersage Camp", zone="Moonshade Highlands", x=2, z=6)
        self.data["places"] = [pin]
        case = dict(bodyId=self.row["bodyId"], exposedSide=True, nearestPinXZ=2,
                    direct={"forward": "blocked"}, contactSteps=4,
                    endpoints=self.row["path"][::2], guides=self.row["path"][1:2])
        report = dict(examples={"Tile 0 0": [case]})
        result = examples._pine(self.data, self.surface, report)
        self.assertEqual(result["name"], "Tree detour near Seersage Camp")
        self.assertEqual(result["zone"], pin["zone"])
        pin["x"] = 50
        with self.assertRaisesRegex(TraceError, "unconfirmed pine"):
            examples._pine(self.data, self.surface, report)
