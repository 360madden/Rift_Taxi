"""Offline tests of the IA object reader and the terminal's two query modes.

All catalogues, geometry and observations here are synthetic. Only the
temporary file digest is added to the allowlist for each positive test.
No game, map installation, private capture, backend or remote access.
Run python -B -m unittest discover -s tests -p test_ia_objects.py.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from test_console import invoke
from test_ia_research import BASE, CHANGE, Z
from rift_taxi.ia import installation, objects

OTHER = "z0000000100000003"
ORIGIN = "--zone", Z, "--xyz", "4", "0", "12"


def catalogue(path, outdoor=False):
    """A long floor, a high floor, a point and a misleading corner.

    Both worlds have an identical XYZ point. Outward R-tree rounding also
    puts a distant origin infinitesimally inside the search rectangle.
    """
    area = "world2" if outdoor else Z
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE meta(field text primary key,value text);
            CREATE TABLE placements(id integer primary key,zone text,tile text,ordinal integer,
                label text,x real,y real,z real,template int,source text,physics text,types text,
                faces integer,loX real,hiX real,loY real,hiY real,loZ real,hiZ real);
            CREATE VIRTUAL TABLE origins USING rtree(id,loX,hiX,loY,hiY,loZ,hiZ);
            CREATE VIRTUAL TABLE bounds USING rtree(id,loX,hiX,loY,hiY,loZ,hiZ);
        """)
        if outdoor:
            db.execute("CREATE TABLE stages(zone text,world text)")
            db.executemany("INSERT INTO stages VALUES(?,?)", [(Z, area), (Z, area), (OTHER, "world")])
        db.executemany("INSERT INTO meta VALUES(?,?)", [
            ("version", "1" if outdoor else "2"), ("executionEligible", "false"),
            ("livePropIdentity", "false"), ("worldCollisionVerified", "false")])
        for i, zone, label, (x, y, z), box in (
            (1, area, "Lower floor", (76, -4, 1), (0, 80, -2, 0, 0, 15)),
            (2, area, "Upper floor", (4, 9, 12), (0, 80, 8, 9, 0, 15)),
            (3, area, "Post", (7, 2, 16), (6, 8, 2, 6, 16, 17)),
            (4, area, "Corner", (9, 0, 17), (9, 12, -3, 3, 17, 19)),
            (5, area, "Effect", (8, 0, 12), None),
            (6, "world" if outdoor else OTHER, "Other", (4, 0, 12), None),
            (7, area, "Boundary", (9.00000001, 0, 12), (9.00000001, 11, 0, 1, 12, 14)),
            (8, area, "Remote", (400, 35, 500), None),
            (9, area, "Vertical", (4, 2.00000001, 12), (0, 6, 2.00000001, 3, 11, 12)),
        ):
            db.execute("INSERT INTO placements VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (i, zone, "tile", i+10, label, x, y, z, 5, "initial", None, "{}",
                        12 if box else 0, *(box or (None,)*6)))
            db.execute("INSERT INTO origins VALUES(?,?,?,?,?,?,?)", (i, x, x, y, y, z, z))
            if box:
                db.execute("INSERT INTO bounds VALUES(?,?,?,?,?,?,?)", (i, *box))
        db.commit()
    return sha256(path.read_bytes()).hexdigest()


class ObjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.pack = self.root/"demo.sqlite"
        self.digest = catalogue(self.pack)
        self.enterContext(patch.dict(objects.PACKS, {self.digest: "2"}))
        self.enterContext(patch.object(installation, "run_directory", return_value=self.root/"ia-runs"))
        self.enterContext(patch("rift_taxi.ia.trial.inspect_desktop", side_effect=AssertionError))
        self.enterContext(patch("rift_taxi.ia.trial.WindowsControls", side_effect=AssertionError))

    def cli(self, *args, error=False, path=None):
        code, out, err = invoke("ia", "objects", "--catalog", str(path or self.pack), *args, "--json")
        self.assertEqual((code, err), (2 if error else 0, ""), out[:310])
        self.assertNotIn(str(self.root), out)
        data = json.loads(out)
        self.assertEqual(data["schema"], "taxi.error/1" if error else "taxi.objects/1")
        return data

    def test_exact_cylinder_after_broad_phase_and_no_cross_zone_results(self):
        info = self.cli(*ORIGIN, "--radius", "5")
        self.assertEqual(info["catalogSHA256"], self.digest)
        self.assertEqual(info["zone"], Z)
        self.assertEqual(info["namespace"], Z)
        self.assertFalse(info["executionEligible"] or info["livePropIdentity"] or info["worldCollisionVerified"])
        query, = info["searches"]
        self.assertEqual(query["kind"], "position")
        self.assertEqual(query["total"], 3)
        self.assertFalse(query["truncated"])
        rows = query["objects"]
        self.assertEqual([(r["id"], r["matched"], r["horizontal"]) for r in rows],
                         [(1, "bounds", 0.), (5, "origin", 4.), (3, "both", 20**.5)])
        self.assertEqual(rows[0]["origin"], [76, -4, 1])
        self.assertEqual(rows[0]["bounds"], [[0, -2, 0], [80, 0, 15]])
        self.assertIsNone(rows[1]["bounds"])
        self.assertEqual(rows[0]["faces"], 12)
        self.assertEqual(rows[0]["ordinal"], 11)
        self.assertEqual(sha256(self.pack.read_bytes()).hexdigest(), self.digest)
        self.assertEqual(list(self.root.iterdir()), [self.pack])

    def test_world_lookup_keeps_the_actual_zone_and_detects_missing_namespaces(self):
        path = self.root/"outdoor.sqlite"
        digest = catalogue(path, True)
        with patch.dict(objects.PACKS, {digest: "1"}):
            info = self.cli(*ORIGIN, "--radius", "5", path=path)
            self.assertEqual((info["zone"], info["namespace"]), (Z, "world2"))
            self.assertEqual(info["searches"][0]["total"], 3)
            for name in ("world2", Z[:-1], Z+"0", "z0000000100000004"):
                self.cli("--zone", name, *ORIGIN[2:], error=True, path=path)

    def test_limits_are_after_matching_and_partial_coverage_is_explicit(self):
        q = self.cli(*ORIGIN, "--radius", "5", "--limit", "1")["searches"][0]
        self.assertEqual((q["total"], q["truncated"], q["objects"][0]["id"]), (3, True, 1))
        q = self.cli(*ORIGIN, "--match", "FlooR", "--vertical", "8")["searches"][0]
        self.assertEqual([r["id"] for r in q["objects"]], [1, 2])
        q = self.cli(*ORIGIN, "--match", "%")["searches"][0]
        self.assertEqual(q["total"], 0)
        self.assertFalse(q["truncated"])
        self.assertFalse(self.cli(*ORIGIN)["completeCoverage"])

    def test_missing_changed_wrong_version_oversize_and_invalid_queries(self):
        for extra in (("--radius", "nan"), ("--radius", "-1"), ("--vertical", "inf"),
                      ("--limit", "0"), ("--limit", "129"), ("--point", "2"), ("--stage", "1"),
                      ("--vertical", "-1"), ("--radius", "1001"), ("--match", "x"*129)):
            self.cli(*ORIGIN, *extra, error=True)
        for args in ((), ORIGIN[:2], ORIGIN[2:], ("--zone", Z, "--xyz", "inf", "3", "1"),
                     ("--stage", "1"), ("--point", "1"), ("--stage", "1", "--point", "0")):
            self.cli(*args, error=True)
        with patch.dict(objects.PACKS, {self.digest: "1"}):
            self.cli(*ORIGIN, error=True)
        # Never open unknown content as a SQLite database.
        with patch.object(sqlite3, "connect", side_effect=AssertionError):
            self.pack.write_bytes(self.pack.read_bytes()+b"!")
            self.cli(*ORIGIN, error=True)
            self.pack.unlink()
            self.cli(*ORIGIN, error=True)
            self.assertFalse(self.pack.exists())
            with self.pack.open("wb") as stream:
                stream.truncate(9*1024**2)
            self.cli(*ORIGIN, error=True)

    def history(self, text):
        file = self.root/"private.lua"
        file.write_text(BASE.replace("changes={}", "changes={"+text+"}"), encoding="utf8")
        code, out, err = invoke("ia", "research", "--journal", str(file), "--json")
        self.assertEqual((code, err), (0, ""), out[:320])

    def test_saved_sample_and_unselected_highlights_use_independent_height_bands(self):
        # The chosen circle has Y. The second circle deliberately omits it.
        # Neither may borrow the observer's narrow elevation filter.
        area = "{x=10,y=5,z=20,radius=60}"
        other = "{x=400,z=500,radius=20}"
        self.history(CHANGE[:-1]+",areaCount=2,areaChoice=1,areaEdge=0,areaGround=\"unknown\","
                     "areas={"+area+","+other+"}}")
        history = self.root/"ia-research.sqlite3"
        before = sha256(history.read_bytes()).hexdigest()
        info = self.cli("--stage", "1", "--point", "1", "--radius", "5")
        self.assertEqual((info["stage"], info["point"]), (1, 1))
        self.assertNotIn("secretID", json.dumps(info))
        obs, chosen, other = info["searches"]
        self.assertEqual([q["kind"] for q in info["searches"]], ["observer", "circle", "circle"])
        self.assertEqual(obs["total"], 3)
        self.assertEqual(chosen["radius"], 60)
        self.assertIsNone(chosen["vertical"])
        self.assertIn(2, [r["id"] for r in chosen["objects"]])
        self.assertEqual(other["center"], [400, None, 500])
        self.assertEqual([r["id"] for r in other["objects"]], [8])
        for args in (("1", "2"), ("2", "1"), ("-1", "1"), ("1", "9223372036854775807")):
            self.cli("--stage", args[0], "--point", args[1], error=True)
        self.assertEqual(sha256(history.read_bytes()).hexdigest(), before)

    def test_shared_marker_is_withheld_and_point_never_becomes_circle(self):
        point = CHANGE.replace("x=10,y=5,z=20,radius=60", "x=400,z=500")
        self.history(",".join([CHANGE, CHANGE.replace(Z, OTHER), point]))
        one = self.cli("--stage", "1", "--point", "1")
        self.assertEqual(one["sharedMarkersWithheld"], 1)
        self.assertEqual(len(one["searches"]), 1)
        self.cli("--stage", "1", "--point", "2", error=True)
        info = self.cli("--stage", "1", "--point", "3")
        self.assertEqual(info["sharedMarkersWithheld"], 0)
        _, marker = info["searches"]
        self.assertEqual(marker["kind"], "point")
        self.assertEqual(marker["center"], [400, None, 500])
        self.assertEqual(marker["radius"], 12)
        self.assertEqual(marker["objects"][0]["id"], 8)

    def test_catalog_pages_have_no_duplicates_and_never_lend_height(self):
        first, second = [self.cli(*ORIGIN, "--limit", "3", "--offset", offset)["searches"][0]
                         for offset in ("0", "3")]
        self.assertEqual(first["nextOffset"], 3)
        self.assertIsNone(second["nextOffset"])
        ids = [r["id"] for q in (first, second) for r in q["objects"]]
        self.assertEqual(ids, [1, 5, 3, 7, 4])
        self.cli(*ORIGIN, "--offset", "-1", error=True)
        # An origin near the feet and a footprint overhead may never
        # manufacture a zero-distance hit by borrowing each other's XYZ.
        with closing(sqlite3.connect(self.pack)) as db:
            db.execute("UPDATE placements SET x=7,y=0,z=12 WHERE id=2")
            db.execute("UPDATE origins SET loX=7,hiX=7,loY=0,hiY=0 WHERE id=2")
            db.commit()
        with patch.dict(objects.PACKS, {sha256(self.pack.read_bytes()).hexdigest(): "2"}):
            info = self.cli(*ORIGIN, "--radius", "4", "--match", "Upper")
            hit, = info["searches"][0]["objects"]
            self.assertEqual((hit["horizontal"], hit["matched"]), (3., "origin"))
            self.assertEqual(self.cli(*ORIGIN, "--radius", "2", "--match", "Upper")["searches"][0]["total"], 0)

    def test_alternate_saved_archive_is_read_only_and_keeps_point_provenance(self):
        self.history(CHANGE)
        alt = self.root/"saved.sqlite"
        (self.root/"ia-research.sqlite3").rename(alt)
        before = sha256(alt.read_bytes()).hexdigest()
        record = self.cli("--stage", "1", "--point", "1", "--archive", str(alt))
        self.assertEqual(record["sourceSHA256"], sha256((self.root/"private.lua").read_bytes()).hexdigest())
        self.assertEqual(record["copies"], 1)
        self.assertEqual(sha256(alt.read_bytes()).hexdigest(), before)
        self.assertFalse((self.root/"ia-research.sqlite3").exists())
        self.cli("--stage", "1", "--point", "1", "--archive", str(self.root/"missing"), error=True)
        self.assertFalse((self.root/"missing").exists())

    def test_readable_output_explains_static_results_without_json(self):
        code, out, err = invoke("ia", "objects", "--catalog", str(self.pack), *ORIGIN, "--radius", "5")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Lower floor", out)
        self.assertIn("bounds", out)
        self.assertIn("Static", out)
        self.assertIn("metres", out)
        self.assertIn("Position", out)
        self.assertIn("origin (76, -4, 1)", out)
        self.assertIn("Y from -2 to 0", " ".join(out.split()))
        self.assertIn("within 2 m", out)
        self.assertNotIn("Observer", out)
        self.assertNotIn(str(self.root), out)
