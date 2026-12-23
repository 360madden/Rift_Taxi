"""Offline synthetic tests of the qualified ground next to the deck."""
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface, _bounds
from scripts import pack_deck_approach as pack


def survey():
    poly = [[0,0],[8,0],[8,8],[0,8]]
    rows = [[j,4,22] for j in range(4,22)]
    return dict(
        adventureSha256="survey", approachSha256="local", waterReviewY=820,
        terrain=[dict(xMin=0,zMin=0,step=2,rows=5,cols=5,heights=[850]*25)],
        features=[dict(id="arch",name="Arch",kind="bridge",polygon=poly,outlineOnly=True),
                  dict(id="slab",name="Slab",kind="bound",ymin=819,ymax=870,polygon=poly)],
        deckApproach=dict(north=dict(rows=rows,dry=rows,proxies=["arch","slab"],walls=[])))


class ApproachTest(unittest.TestCase):
    a,b = (2,850,2),(2,850,2.6)

    def test_only_inside_whole_dry_area_on_matching_terrain(self):
        d = survey()
        s = RouteSurface(d)
        self.assertEqual(s.height_at(2,2),850)
        self.assertIsNone(s.height_at(1.4,2))
        s.validate_motion(self.a,self.b)
        d["approachSha256"] = "new"
        self.assertFalse(s.matches(d))
        d["terrain"][0]["heights"] = [820]*25
        self.assertIsNone(RouteSurface(d).height_at(2,2))
        d = survey()
        del d["deckApproach"]
        self.assertIsNone(RouteSurface(d).height_at(2,2))

    def test_expanded_box_wall_other_structures_and_tree_contact(self):
        d = survey()
        face = [[2.39,850,2],[2.39,851,2],[2.39,851,3]]
        d["deckApproach"]["north"]["walls"].append(face)
        with self.assertRaisesRegex(TraceError,"bridge obstruction"):
            RouteSurface(d).validate_motion(self.a,self.b)
        d = survey()
        d["features"].append(dict(d["features"][1],id="another"))
        with self.assertRaisesRegex(TraceError,"mapped obstacle Slab"):
            RouteSurface(d).validate_motion(self.a,self.b)
        d = survey()
        d["features"].append(dict(d["features"][0],id="another"))
        self.assertIsNone(RouteSurface(d).height_at(2,2))
        d = survey()
        d["treeMesh"] = dict(bodies=[dict(id="tree",vertices=[[2,850,2],[2,852,2],[2,852,3]],faces=[[0,1,2]])])
        with self.assertRaisesRegex(TraceError,"mapped obstacle tree"):
            RouteSurface(d).validate_motion(self.a,self.b)

    def test_diagonal_sweep_must_fit_even_when_both_endpoints_are_clear(self):
        d = survey()
        d["deckApproach"]["north"]["dry"][8-4] = [8,7,22]
        s = RouteSurface(d)
        a,b = (2,850,1.5),(2.4,850,2.2)
        self.assertEqual(s.height_at(2,1.5),850)
        self.assertEqual(s.height_at(2.4,2.2),850)
        with self.assertRaisesRegex(TraceError,"bridge-near|mapped obstacle|unsupported"):
            s.validate_motion(a,b)

    def test_measured_deck_has_priority_when_both_surveys_cover_landfall(self):
        # The same structural face is a floor only inside the measured
        # strip. The dry approach always tests it as a potential obstacle.
        d = survey()
        floor = [[0,850,0],[5,850,0],[0,850,5]]
        d["deckApproach"]["north"]["walls"].append(floor)
        with self.assertRaisesRegex(TraceError,"bridge obstruction"):
            RouteSurface(d).validate_motion(self.a,self.b)
        d["obsidian"] = dict(z=0,step=.25,rows=[[1,3] for _ in range(16)],
                             proxies=["arch","slab"],triangles=[floor],walls=[])
        RouteSurface(d).validate_motion(self.a,self.b)
        d["obsidian"]["walls"].append([[2,850,2],[2,851,2],[2,851,3]])
        with self.assertRaisesRegex(TraceError,"bridge obstruction"):
            RouteSurface(d).validate_motion(self.a,self.b)

    def test_clear_cells_must_be_connected_to_open_air(self):
        terrain = lambda x,z: 850.
        lid = [[0,870,0],[.26,870,0],[0,870,.26]]
        lookup = {(0,0):[(_bounds(lid),lid)]}
        isolated = {(0,0)}
        self.assertEqual(list(pack._exterior(isolated,terrain,lookup)),[])
        passage = isolated | {(1,0),(2,0)}
        self.assertEqual(set(pack._exterior(passage,terrain,lookup)),passage)
        wall = [[.3,849,0],[.3,851,0],[.3,851,.25]]
        lookup[0,0].append((_bounds(wall),wall))
        self.assertEqual(set(pack._exterior(passage,terrain,lookup)),{(2,0)})
        self.assertFalse(pack._eligible(1,0,lambda x,z: 820,[]))
        self.assertFalse(pack._eligible(1,0,lambda x,z: None if x==.375 else 850,[]))
