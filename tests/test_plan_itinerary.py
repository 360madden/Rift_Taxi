"""Offline itinerary checks using a rectangular path with varying elevations.

Run python -B -m unittest discover -s tests -p test_plan_itinerary.py.
No map, observation or movement backend is involved.
"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rift_taxi.plan_itinerary import itinerary, main
from rift_taxi.route_plan import save_plan


class ItineraryTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "walk.json"
        self.plan = dict(schema="taxi.route-plan/1", name="Loop", zone="Test", intent="travel",
                         axisOrder=["x", "y", "z"], upAxis="y", mapId="test-grid", mapSha256=None,
                         requiresFreshQualification=True, executionEligible=False, points=[
            dict(name="Start", kind="guide", action="travel", radius=None, xyz=[0, 10, 0]),
            dict(name="Pass", kind="guide", action="travel", radius=None, xyz=[0, 50, 3]),
            dict(name="Fight", kind="hard_stop", action="fight", radius=5, xyz=[-4, None, 3]),
            dict(name="Wait", kind="hard_stop", action="travel", radius=None, xyz=[-4, 10, 0]),
            dict(name="Return", kind="destination", action="travel", radius=None, xyz=[0, 10, 0]),
        ])

    def test_ordered_stops_actions_unknown_y_and_corridor_bearings(self):
        save_plan(self.path, self.plan)
        report = itinerary(self.path)
        legs = report["legs"]
        self.assertEqual(report["walkingXZ"], 14)
        self.assertEqual([leg["cumulativeXZ"] for leg in legs], [3, 7, 10, 14])
        self.assertEqual([leg["headingDegrees"] for leg in legs], [0, 90, 180, -90])
        self.assertEqual(report["requiredStopLegs"], [2, 3, 4])
        self.assertEqual([leg["stopRequired"] for leg in legs], [False, True, True, True])
        self.assertEqual((legs[1]["fromName"], legs[1]["toName"]), ("Pass", "Fight"))
        self.assertEqual((legs[1]["action"], legs[1]["radius"]), ("fight", 5))
        self.assertEqual(legs[1]["toXYZ"], [-4, None, 3])
        self.assertEqual(report["missingHeight"], 1)

    def test_cli_outputs_a_read_only_report_without_granting_execution(self):
        self.plan["points"] = [self.plan["points"][0], dict(self.plan["points"][-1], xyz=[3, None, 4])]
        save_plan(self.path, self.plan)
        before = self.path.read_bytes()
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main([str(self.path)]), 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["walkingXZ"], 5)
        self.assertAlmostEqual(result["legs"][0]["headingDegrees"], -36.86989765)
        self.assertTrue(result["requiresFreshQualification"])
        for key in ("executionEligible", "navigationQualified", "worldCollisionVerified"):
            self.assertIs(result[key], False)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_cli_refuses_a_forged_authorization_without_partial_output(self):
        self.path.write_text(json.dumps(dict(self.plan, executionEligible=True)))
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
            main([str(self.path)])
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual(out.getvalue(), "")
