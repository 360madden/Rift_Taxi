"""No RIFT or private files. Exercise the Watch model on a fictional deck.

Private evidence is tested separately through the installed command on
LEGION. None of these tests needs an installed game, UI or input sender.
"""
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rift_taxi import watch_import, watch_sim as sim, watch_surface
from rift_taxi.watch_surface import Blocked, Surface


def floor(x0, x1, y=0., z0=-5., z1=5.):
    a, b, c, d = (x0,y,z0), (x0,y,z1), (x1,y,z1), (x1,y,z0)
    return [[a,b,c], [a,c,d]]


def fixture():
    # Only gate X coordinates have operational meaning. The flat deck
    # bears no physical resemblance to the source geometry.
    return dict(sourceBuild=0, bounds=[[7200,-5,-10],[7360,10,10]],
                route=dict(heights=[0,0,0,0], waypoints=[
                    ["Start",7210,0], ["Guide",7224,0],
                    ["Another",7310,0], ["End",7350,0]]),
                meshes={sim.DECK:floor(7201,7359)}, boxes={})


class WatchTests(unittest.TestCase):
    def test_spatial_index_skips_wall_cluster_across_the_next_walkable_strip(self):
        c = fixture()
        c["meshes"]["wall"] = [[(7211.65, 0, -.2), (7211.65, 3, 0),
                                 (7211.65, 0, .2)]] * 40
        surface = Surface(c)
        cell = (math.floor(7210.1/watch_surface.CELL), 0)
        self.assertEqual(surface.stand(7210.1, 0, 0)[1], sim.DECK)
        self.assertEqual({row[2] for row in surface.cells[cell]}, {sim.DECK})
        # A footprint crossing a bucket seam must still find the wall.
        with self.assertRaisesRegex(Blocked, "wall"):
            surface.stand(7212.02, 0, 0)

    def test_index_matches_unfiltered_queries_at_seams_and_floor_edges(self):
        c = fixture()
        c["meshes"]["upper"] = floor(7211, 7215, 3., -2., 2.)
        c["meshes"]["wall"] = [[(7212.2, 0, -1.), (7212.2, 2., 0.), (7212.2, 0, 1.)]]
        c["boxes"]["pole"] = [[7213.4, 0, -.1], [7213.6, 5, .1]]

        def results(surface):
            for x in (7210.6, 7211., 7211.4, 7211.8, 7212., 7212.6, 7213., 7214., 7214.6):
                for u in (math.nextafter(x, -math.inf), x, math.nextafter(x, math.inf)):
                    for z in (-2., -1.6, -.4, 0., .5, 1., 1.6, 2.):
                        for y in (0., 3.):
                            try:
                                yield surface.stand(u, y, z)
                            except Blocked as exc:
                                yield str(exc)
        # All test faces cross z=0 in this fixture. One oversized bucket
        # on either side therefore supplies every face to every query.
        with patch.object(watch_surface, "CELL", 10000.):
            expected = list(results(Surface(c)))
        self.assertEqual(list(results(Surface(c))), expected)

    def test_pinned_inputs_and_refusal_before_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"bad.json"
            path.write_text("{}")
            with self.assertRaises(ValueError):
                watch_import.pinned(path, "0"*64)
            with self.assertRaises(ValueError):
                sim.rehearse(path, sim.Model(), path.parent/"result")
            self.assertFalse((path.parent/"result").exists())

    def test_import_preserves_crossing_face(self):
        # All vertices may lie outside the corridor even when it is covered.
        obj = b"v 7000 871 3000\nv 7000 871 3200\nv 7800 871 3000\nf 1 2 3"
        self.assertEqual(len(list(watch_import.faces(obj))), 1)

    def test_full_route_delay_and_release(self):
        r = sim.simulate(fixture(), sim.Model(delay_ms=200, heading_offset=25))
        self.assertEqual(r["status"], "model-arrived")
        self.assertFalse(any(r[k] for k in ("gameInputSent","physicalQualification",
                                          "productionInputAuthorized","corridorClearanceVerified")))
        self.assertEqual([w["section"] for w in r["witnesses"]], ["ramp","crown","landing"])
        frames = r["samples"]
        self.assertEqual([s["keys"] for s in frames[1:11]], ["-"]*10)
        self.assertEqual([s["request"] for s in frames[1:-11]], [s["keys"] for s in frames[11:-1]])
        self.assertGreater(r["metrics"]["forwardDuty"], .95)
        self.assertGreater(r["metrics"]["runningTurnSeconds"], 0.)
        self.assertLessEqual(r["metrics"]["finalXZ"], .30)
        self.assertTrue(all(s["keys"] == "-" for s in frames[-16:]))
        self.assertTrue(all(s["keys"] in ("-", "W", "WA", "WD", "A", "D") for s in frames))

    def test_unwitnessed_crossing_cannot_arrive(self):
        c = fixture()
        c["meshes"]["terrain"] = c["meshes"].pop(sim.DECK)
        self.assertEqual(sim.simulate(c)["reason"], "missing-deck-witness")

    def test_gap_and_vertical_wall_stop_motion_even_with_queue(self):
        c = fixture()
        c["meshes"][sim.DECK] = floor(7201,7250)+floor(7251,7359)
        r = sim.simulate(c)
        self.assertEqual(r["reason"], "no-support")
        self.assertLess(r["samples"][-1]["xyz"][0], 7250)
        c = fixture()
        c["meshes"]["wall"] = [[(7250,0,-4), (7250,3,0), (7250,0,4)]]
        r = sim.simulate(c)
        self.assertEqual(r["reason"], "wall")
        self.assertEqual(r["samples"][-1]["keys"], "-")

    def test_low_ceiling_and_stacked_floor(self):
        c = fixture()
        c["meshes"]["upper"] = floor(7210,7220,3.)
        self.assertEqual(Surface(c).stand(7211,0,0)[0], 0)
        self.assertEqual(Surface(c).stand(7211,3,0)[0], 3)
        c["meshes"]["ceiling"] = floor(7210,7220,1.4)
        with self.assertRaisesRegex(Blocked, "ceiling"):
            Surface(c).stand(7211,0,0)

    def test_box_triggers_bypass_and_original_line_stops(self):
        c = fixture()
        c["boxes"]["pole"] = [[7216.8,0,-.3],[7217.2,3,.3]]
        self.assertEqual(sim.simulate(c, bypass=False)["reason"], "pole")
        result = sim.simulate(c)
        self.assertEqual(result["detours"][0]["body"], "pole")
        self.assertEqual(result["status"], "model-arrived")
        self.assertEqual(len(c["route"]["waypoints"]), 4)

    def test_key_arcs_and_model_limits(self):
        for bad in (dict(delay_ms=25), dict(turn=math.nan), dict(speed=math.inf),
                    dict(heading_offset=181), dict(delay_ms=-20)):
            with self.assertRaises(ValueError):
                sim.Model(**bad)
        a, left = sim.advance((0,1,0),0,"WA",sim.Model())
        d, right = sim.advance((0,1,0),0,"WD",sim.Model())
        self.assertAlmostEqual(left,360-right)
        self.assertAlmostEqual(a[2],-d[2])
        self.assertGreater(d[2],0)
        self.assertEqual(sim.advance(a,0,"D",sim.Model())[0],a)

    def test_private_replay_template_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sim, "load_course", return_value=fixture()):
            path = Path(tmp)/"new"
            sim.rehearse(None,sim.Model(),path)
            html = (path/"replay.html").read_text(encoding="utf-8")
            self.assertNotIn("__WATCH_DATA__",html)
            self.assertIn("model-arrived",html)
            with self.assertRaises(FileExistsError):
                sim.rehearse(None,sim.Model(),path)
