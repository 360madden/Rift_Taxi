"""Synthetic, offline checks for the place packer. No installed addon required."""
from pathlib import Path
import tempfile
import unittest

from scripts import pack_planner_places as packer


# These are invented zones and markers. The harbor pin is shared, and
# another map reuses its coordinates. None of the Lua text may execute.
REGION = "z0000000000000001"
CITY = "z0000000000000002"
SAMPLE = """
['z0000000000000001']={EN='Valley', type='world', map='world1'}
['z0000000000000002']={EN='Harbor', type='world', map='world1'}
['z0000000000000003']={EN='Elsewhere', type='world', map='world2'}
z0000000000000002 = { ["z0000000000000002poi1"] = {coordX=4, coordZ=30, EN="Harbor", type="POI.QUESTHUB"},
    ["z0000000000000002poi2"] = {coordX=5, coordZ=32, EN="Harbor", type="POI.PORTAL"} },
z0000000000000001 = { ["z0000000000000001poi1"] = {coordX=4, coordZ=30, EN="Harbor", type="POI.QUESTHUB"},
    ["z0000000000000001poi2"] = {coordX=10, coordZ=9, EN="Fox's Den", type="POI.CAVE"},
    ["z0000000000000001poi3"] = {coordX=20, coordZ=10, EN="", type="POI.OTHER"} },
z0000000000000003 = { ["z0000000000000003poi1"] = {coordX=4, coordZ=30, EN="Other", type="POI.OTHER"} }
error("not executable")
"""


class PlannerPlacesTests(unittest.TestCase):
    def test_same_map_shared_city_marker_and_distinct_portal(self):
        pins = packer.markers(SAMPLE)
        self.assertEqual(len(pins), 4)
        rows = packer.places(pins, pins)
        self.assertEqual(len(rows), 5)
        by_kind = {row["kind"]: row for row in rows}
        self.assertEqual(by_kind["questhub"], dict(name="Harbor", x=4, z=30,
                                                  zone="Harbor", zoneId=CITY, kind="questhub"))
        self.assertEqual(by_kind["portal"]["x"], 5)
        self.assertEqual(by_kind["cave"]["name"], "Fox's Den")
        # A shared pin contributes to both approximate centers before deduplication.
        self.assertEqual([p for p in rows if p.get("approximate")], [
            dict(name="Harbor", x=4.5, z=31, zone="Harbor", zoneId=CITY, kind="zone", approximate=True),
            dict(name="Valley", x=7, z=19.5, zone="Valley", zoneId=REGION, kind="zone", approximate=True),
        ])

    def test_disagreeing_sources_or_reused_marker_refused(self):
        with self.assertRaisesRegex(ValueError, "disagree"):
            packer.places(packer.markers(SAMPLE), packer.markers(SAMPLE.replace("coordZ=9", "coordZ=8")))
        for bad_id in [REGION + "poi1", CITY + "poi3"]:
            with self.subTest(bad_id=bad_id), self.assertRaisesRegex(ValueError, "identity"):
                packer.markers(SAMPLE.replace(REGION + "poi2", bad_id))

    def test_unreviewed_file_is_refused_before_parsing(self):
        # Even valid-looking text is ineligible if its original bytes changed.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / next(iter(packer.SOURCES)) / "Libs/EnKai/map/zone.lua"
            path.parent.mkdir(parents=True)
            path.write_text(SAMPLE, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                packer.pack(root)
