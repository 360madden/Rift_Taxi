"""A private profile must remain data, including through a real local install."""
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rift_taxi.ia import installation, installer, map_profile
from rift_taxi.ia.catalog import Origin
from rift_taxi.ia.discovery import Stage


def example():
    key = Stage("z0000000000000011", "q0000000000000022", 3, "Kill the scouts 0/5", 5)
    origin = Origin("map", "1185", "a"*64, "local only")
    lead = dict(point=[-34, None, 0], origin=asdict(origin))
    areas = [dict(marker=[-35, 54, 0, 10], leads=[lead]), dict(marker=[30, None, 0, 10], leads=[])]
    return dict(schema="taxi.ia-map/1", build=map_profile.BUILD, manifest=map_profile.MANIFEST,
                stages=[dict(stage=asdict(key), areas=areas)],
                ground={key.zone: [[-9, 0, 9, 11], [0, 0, 9, 11], [7, 0, 35, 37]]})


def encode(doc):
    return json.dumps(doc, allow_nan=False, ensure_ascii=False).encode("utf-8")


class ProfileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.addon = self.root/"AddOns"/"RiftTaxi"
        self.addon.parent.mkdir()
        self.data = self.root/"ia-map.json"
        self.start = patch.object(installation, "run_directory", return_value=self.root/"ia-runs")
        self.start.start()
        self.addCleanup(self.start.stop)

    def test_optional_departures_are_distinct_bounded_points_with_exact_zones(self):
        doc = example()
        old = map_profile.compile_profile(encode(doc))
        hub = dict(zone="z0000000000000099", point=[50, 10, -50])
        doc["departures"] = [hub, dict(hub, point=[350, 11, -50])]
        compiled = map_profile.compile_profile(encode(doc))
        self.assertNotEqual(compiled, old)
        doc["departures"].reverse()
        self.assertEqual(map_profile.compile_profile(encode(doc)), compiled)
        for wrong in ([hub, hub], [dict(hub, point=[i, 10, -50]) for i in range(9)], [], hub):
            with self.assertRaises(ValueError):
                map_profile.compile_profile(encode(dict(doc, departures=wrong)))
        for change in (dict(zone="Sanctum"), dict(point=[50, None, -50]), dict(point=[50, 10, True]),
                       dict(point=[0, 0, 1000001]), dict(id="actor"), dict(radius=300)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                map_profile.compile_profile(encode(dict(doc, departures=[{**hub, **change}])))

    def test_optional_data_is_verified_by_both_local_install_and_launch(self):
        installer.install(self.addon)
        staged = self.addon/"mapdata.lua"
        blank = staged.read_bytes()
        self.assertEqual(blank, installation.manifest().with_name(staged.name).read_bytes())
        self.data.write_bytes(encode(example()))
        self.assertFalse(installation.addon_matches(self.addon))
        with self.assertRaisesRegex(ValueError, "update"):
            installer.install(self.addon)
        result = installer.install(self.addon, update=True)
        self.assertEqual(result["filesChanged"], 1)
        self.assertEqual((Path(result["backup"])/staged.name).read_bytes(), blank)
        generated = staged.read_bytes()
        self.assertNotEqual(generated, blank)
        self.assertNotIn(b"local only", generated)
        self.assertTrue(installation.addon_matches(self.addon))
        staged.write_bytes(generated[:-2]+b"!!")
        self.assertFalse(installation.addon_matches(self.addon))
        self.data.unlink()
        self.assertEqual(installer.install(self.addon, update=True)["filesChanged"], 1)
        self.assertEqual(staged.read_bytes(), blank)

    def test_invalid_profile_fails_before_any_publish(self):
        for raw in (b'{"schema":1,"schema":2}', b'{}', b'{"x":NaN}', b" "*(2**20+1)):
            with self.subTest(length=len(raw)):
                self.data.write_bytes(raw)
                with self.assertRaises(ValueError):
                    installer.install(self.addon)
                self.assertFalse(self.addon.exists())

    def test_fail_closed_on_conflicts_bad_coordinates_and_untrusted_lead_types(self):
        from rift_taxi.ia.map_profile import compile_profile
        for name, change in (
            ("old build", lambda d: d.update(build="1179")),
            ("other ground", lambda d: d.update(manifest="a"*64)),
            ("ambiguous", lambda d: d["stages"].append(d["stages"][0])),
            ("same shape", lambda d: d["stages"][0]["areas"].append(d["stages"][0]["areas"][0])),
            ("point", lambda d: d["stages"][0]["areas"][0]["marker"].__setitem__(3, 2)),
            ("radius cap", lambda d: d["stages"][0]["areas"][0]["marker"].__setitem__(3, 255)),
            ("bool", lambda d: d["stages"][0]["stage"].update(slot=True)),
            ("untyped", lambda d: d["stages"][0]["stage"].update(slot=1.5)),
            ("bounds", lambda d: d["stages"][0]["stage"].update(slot=2**53)),
            ("zone", lambda d: d["stages"][0]["stage"].update(zone="z0000000000000033")),
            ("area", lambda d: d["stages"][0]["areas"][0]["leads"][0].update(point=[1, 2, 3])),
            ("role", lambda d: d["stages"][0]["areas"][0]["leads"][0].update(role="giver")),
            ("no Y", lambda d: d["stages"][0]["areas"][0]["leads"][0]["origin"].update(source="journal")),
            ("old lead", lambda d: d["stages"][0]["areas"][0]["leads"][0]["origin"].update(build="1179")),
            ("typo", lambda d: d.update(action=True)),
            ("duplicate", lambda d: next(iter(d["ground"].values())).append([0, 0, 1, 2])),
            ("overflow", lambda d: next(iter(d["ground"].values())).append([0, 524288, 1, 2])),
            ("inverted", lambda d: next(iter(d["ground"].values())).append([1, 2, 8, 4])),
        ):
            with self.subTest(name=name):
                doc = example()
                change(doc)
                with self.assertRaises(ValueError):
                    compile_profile(encode(doc))

    def test_typed_stage_keys_and_escaped_strings_recompile_identically(self):
        from rift_taxi.ia.map_profile import compile_profile
        doc = example()
        second = deepcopy(doc["stages"][0])
        second["stage"].update(slot="3", label='Épreuve "}; error("injection") -- 1/5')
        doc["stages"].append(second)
        raw = compile_profile(encode(doc))
        self.assertNotIn(b"error(", raw)
        self.assertNotIn(b"\xc3", raw)
        doc["stages"].reverse()
        next(iter(doc["ground"].values())).reverse()
        self.assertEqual(raw, compile_profile(encode(doc)))

    def test_ground_intervals_are_conservatively_packed_under_lua_exact_integer_limit(self):
        from rift_taxi.ia.map_profile import _zones
        doc = example()
        zone = next(iter(doc["ground"]))
        doc["ground"][zone] = [[-250000, -1, -1e6, -1e6], [1, 2, 1e6, 1e6], [4, 2, -5.08, 3.02]]
        packed = _zones(doc)[zone]["ground"]
        for i, j, low, high in doc["ground"][zone]:
            entry = packed[i*524288+j]
            self.assertIs(type(entry), int)
            self.assertLess(entry, 2**53)
            a, b = divmod(entry, 2**25)
            self.assertTrue(low-.1 <= (a-10**7)/10 <= low)
            self.assertTrue(high <= (b-10**7)/10 <= high+.1)
