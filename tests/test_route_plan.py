"""Offline editor contract checks with invented points and temporary files.

Run python -B -m unittest discover -s tests -p test_route_plan.py. No maps,
game data, input or route execution are involved.
"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError
from rift_taxi.route_plan import MAX_BYTES, dumps_plan, load_plan, loads_plan, save_plan, validate_plan


def draft():
    """A defensive journey with an explicit fight stop and an unsurveyed return."""
    return dict(schema="taxi.route-plan/1", name="Evening walk", zone="Sanctum Watch",
                mapId="telara-world", mapSha256=None, intent="travel_and_defend",
                axisOrder=["x", "y", "z"], upAxis="y",
                requiresFreshQualification=True, executionEligible=False, points=[
                    dict(name="Entrée", kind="guide", xyz=[-0., 10., 3.], action="travel", radius=None),
                    dict(name="Stop", kind="hard_stop", xyz=[5., None, 4.5], action="fight", radius=12.5),
                    dict(name="Home", kind="destination", xyz=[0, None, 3], action="travel", radius=None),
                ])


class RoutePlanTests(unittest.TestCase):
    def test_round_trip_unknown_heights_and_normalized_numbers_without_aliasing(self):
        source = draft()
        saved = dumps_plan(source)
        self.assertNotIn("-0.0", saved)
        self.assertIn("Entrée", saved)
        result = loads_plan(saved.encode("utf-8"))
        self.assertEqual(result, source)
        self.assertIsNone(result["points"][1]["xyz"][1])
        self.assertEqual(dumps_plan(result), saved)
        result = validate_plan(source)
        result["points"][0]["xyz"][0] = 7
        result["axisOrder"].reverse()
        self.assertEqual(source, draft())

    def test_defense_preference_and_authored_fights_are_independent(self):
        for intent in ("travel", "travel_and_defend"):
            for radius in (1, 50):
                plan = dict(draft(), intent=intent, mapSha256="ab" * 32)
                plan["points"][1].update(action="travel", radius=None)
                plan["points"][-1].update(action="fight", radius=radius)
                self.assertEqual(loads_plan(dumps_plan(plan)), plan)

    def test_import_cannot_confer_authority_or_change_the_coordinate_frame(self):
        for changes in (dict(schema="taxi.local-route-plan/1"), dict(executionEligible=True),
                        dict(executionEligible=0), dict(requiresFreshQualification=1),
                        dict(requiresFreshQualification=False), dict(inputSent=False), dict(online=True),
                        dict(upAxis="z"), dict(axisOrder=["x", "z", "y"]), dict(intent="engage"),
                        dict(zone=""), dict(name="  padded"), dict(name="line\nbreak"), dict(zone="a"*101),
                        dict(mapId="../local"), dict(mapId=""), dict(mapSha256="A"*64), dict(mapSha256="f"*63)):
            with self.subTest(changes=changes), self.assertRaises(TraceError):
                validate_plan(dict(draft(), **changes))
        for key in draft():
            plan = draft()
            del plan[key]
            with self.subTest(missing=key), self.assertRaises(TraceError):
                validate_plan(plan)

    def test_invalid_actions_radius_and_obligations_are_never_downgraded(self):
        for i, changes in ((0, dict(kind="hard_stop")), (0, dict(action="fight", radius=5)),
                           (0, dict(radius=2)), (1, dict(kind="guide")), (1, dict(kind="destination")),
                           (1, dict(action="auto")), (1, dict(action="travel")), (1, dict(radius=None)),
                           (1, dict(radius=True)), (1, dict(radius=.99)), (1, dict(radius=50.1)),
                           (1, dict(radius=float("nan"))), (1, dict(name="")), (1, dict(skip=True)),
                           (2, dict(kind="guide")), (2, dict(kind="optional"))):
            plan = draft()
            plan["points"][i].update(changes)
            with self.subTest(index=i, changes=changes), self.assertRaises(TraceError):
                validate_plan(plan)

    def test_coordinates_spacing_and_capacity(self):
        for xyz in ([None, 1, 2], [1, 2, None], [0, True, 3], [1, 2], [1, 2, 3, 4],
                    [0, -1_000_001, 3], [float("inf"), 2, 3], [0, 20, 3], [.000001, None, 3]):
            plan = draft()
            plan["points"][1]["xyz"] = xyz
            with self.subTest(xyz=xyz), self.assertRaises(TraceError):
                validate_plan(plan)
        point = draft()["points"][0]
        points = [dict(point, xyz=[i, None, -1_000_000]) for i in range(500)]
        points[-1]["kind"] = "destination"
        plan = dict(draft(), points=points)
        self.assertEqual(loads_plan(dumps_plan(plan)), plan)
        for bad in ([], points[-1:], [point] + points):
            with self.assertRaises(TraceError):
                validate_plan(dict(plan, points=bad))

    def test_malformed_or_ambiguous_json_is_rejected(self):
        text = json.dumps(draft())
        for raw in (text.replace('"radius": 12.5', '"radius": 5, "radius": 6'),
                    text.replace("12.5", "1e999"), text.replace("12.5", "NaN"),
                    text[:-1], b"\xff", " " * MAX_BYTES + text, None):
            with self.assertRaises(TraceError):
                loads_plan(raw)

    def test_invalid_or_failed_edit_preserves_the_original(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"
            original = draft()
            save_plan(path, original)
            saved = path.read_bytes()
            edited = deepcopy(original)
            edited["name"] = "New route"
            with self.assertRaises(TraceError):
                save_plan(path, edited)
            with self.assertRaises(TraceError):
                save_plan(path, dict(edited, executionEligible=True), overwrite=True)
            with patch.object(Path, "replace", side_effect=OSError("busy")), self.assertRaises(TraceError):
                save_plan(path, edited, overwrite=True)
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(path.read_bytes(), saved)
            save_plan(path, edited, overwrite=True)
            self.assertEqual(load_plan(path), edited)
            path.write_bytes(b" " * MAX_BYTES + saved)
            with self.assertRaises(TraceError):
                load_plan(path)
