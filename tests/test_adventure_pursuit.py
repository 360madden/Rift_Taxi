"""Offline pursuit integration tests on a synthetic surveyed valley.

Exercise fresh target positions, wall clearance, group turnover and exact
return without using installed files or the live game. Run with unittest.
"""
import json
import math
import unittest
from itertools import pairwise

from rift_taxi.adventure_practice import _frame
from rift_taxi.adventure_pursuit import Hunter, pursue
from rift_taxi.contracts import TraceError
from rift_taxi.pursuit_path import Ground
from rift_taxi.route_surface import RouteSurface
from scripts.prototype_run import run


class PursuitTests(unittest.TestCase):
    def setUp(self):
        self.grid = dict(xMin=0,zMin=0,rows=65,cols=97,step=2,heights=[900.]*(65*97))
        self.data = dict(mapId="telara-world",mapSha256="a"*64,adventureSha256="b"*64,
                         alternatingTriangles=True,terrain=[self.grid],
                         places=[dict(zoneId="west",zone="Valley")])
        self.route = [[20+i*.30,900.,64] for i in range(501)]
        self.surface = RouteSurface(self.data)

    def test_all_three_pursuits_use_current_visible_targets_and_return_without_skipping(self):
        report = pursue(self.route,"west","pursuit",self.surface)
        self.assertEqual((report["status"],report["kills"],report["strikes"]), ("complete",3,7))
        self.assertTrue(report["releasedAtEnd"])
        path,events = report["path"],report["events"]
        self.assertEqual(path[-1],self.route[-1])
        self.assertGreater(max(abs(p[2]-64) for p in path), 16)
        self.assertTrue(any(e["phase"]=="scan" and e["action"]=="move" for e in events))
        self.assertTrue(any(e["phase"]=="chase" and e["detour"] for e in events))
        self.assertTrue(any(e["phase"]=="chase" and e["combat"] and e["action"]=="move" for e in events))
        # Independent closest-distance test against each training disk.
        for a,b in pairwise(path):
            self.surface.validate_motion(a,b)
            dx,dz = b[0]-a[0], b[2]-a[2]
            self.assertLessEqual(math.hypot(dx,dz), .300001)
            for x,z,r in report["blockers"]:
                f = ((x-a[0])*dx+(z-a[2])*dz)/(dx*dx+dz*dz or 1)
                f = max(0,min(1,f))
                self.assertGreater(math.hypot(x-a[0]-f*dx,z-a[2]-f*dz), r+.35)
        # Every original sample is retained. Each excursion first searches,
        # then chases observations and returns to its departure sample.
        returns = []
        for a,b in pairwise(events):
            i,j = a["index"],b["index"]
            start,end = a["routeIndex"],b["routeIndex"]
            if a["phase"]=="trail":
                self.assertEqual(path[i:j+1],self.route[start:end+1])
            else:
                self.assertEqual(start,end)
            if a["phase"]=="rejoin" and b["phase"]=="trail":
                returns.append(end)
                self.assertEqual(path[j],self.route[end])
            if a["action"]=="attack":
                self.assertTrue(a["released"])
                self.assertEqual(a["target"],a["selected"])
                self.assertLessEqual(math.dist(path[i],a["positions"][a["target"]]),4)
                self.assertEqual(i,j)
        self.assertEqual(len(set(returns)),3)
        for token in ("first","second","boss"):
            tracked = {tuple(e["positions"][token]) for e in events
                       if e["phase"]=="chase" and e["target"]==token and token in e["positions"]}
            self.assertGreater(len(tracked),2)
        self.assertFalse(any(e["target"] in ("bystander","decoy") for e in events))

    def test_regroup_waits_for_release_after_arrival(self):
        # Arrival alone must leave regroup pending until the world observes
        # a stationary actor. Only a later journal row may close the quest.
        events = pursue(self.route, "west", "pursuit", self.surface)["events"]
        arrival = next(e for e in events if e["routeIndex"] == len(self.route)-1)
        self.assertEqual((arrival["counts"], arrival["action"]), ([2,1,0], "release"))
        self.assertEqual(events[-1]["update"], "regroup")
        self.assertTrue(events[-1]["released"])

    def test_group_change_interrupts_moving_chase_before_next_strike(self):
        report = pursue(self.route,"west","pursuit-group",self.surface)
        events = report["events"]
        i, = [i for i,e in enumerate(events) if e["update"]=="group"]
        before,changed,clear = events[i-1:i+2]
        self.assertEqual((before["phase"],before["action"]),("chase","move"))
        self.assertEqual((changed["task"],changed["action"],changed["selected"]),
                         ("leader","release","second"))
        self.assertIn("second",changed["positions"])
        self.assertEqual(clear["action"],"clear")
        self.assertEqual(changed["index"],events[i+2]["index"])
        self.assertTrue(all(e["target"]!="second" for e in events[i:]))
        self.assertEqual([e["target"] for e in events if e["action"]=="attack"],
                         ["first"]*2+["boss"]*3)
        self.assertEqual(events[-1]["counts"],[2,1,1])
        self.assertEqual(report["status"],"complete")

    def test_kill_objective_uses_quest_credit_even_when_another_mob_is_in_reach(self):
        # An unrelated mission accepts two species. Never guess from a name,
        # treat a disappearance as a kill, or spend a strike after group credit.
        rules = {("ridge","pack"): ("wolf","hound"), ("ridge","return"): ()}
        hunter = Hunter(Ground(self.surface),rules=rules)
        here,marker = [30,900,60],[40,900,60]
        wolf = dict(id="one",species="wolf",zoneId="west",xyz=[32,900,60],
                    alive=True,hostile=True,visible=True,attackable=True,health=1)
        hound = dict(wolf,id="two",species="hound",xyz=[33,900,60])
        decoy = dict(wolf,id="other",name="Wolf",species="scout",xyz=[31,900,60])

        def observe(tick, done, selected=None):
            frame = _frame("west",[here,marker],0,tick,[1,1,1],[done,0,0],False)
            frame["quest"]["id"] = "ridge"
            for task,key in zip(frame["quest"]["objectives"],("pack","return")):
                task.update(id=key,name="Patrol")
            mobs = [hound,decoy] + ([wolf] if tick < 2 else [])
            return hunter.step(frame,mobs,hunting=True,selected=selected,released=True,ready=True)

        self.assertEqual(observe(0,0)["targetId"], "one")
        self.assertEqual(observe(1,0,"one")["action"], "attack")
        self.assertEqual(observe(2,0)["state"], "awaiting-progress")
        self.assertEqual(observe(3,1)["targetId"], "two")
        last = observe(4,2,"two")
        self.assertEqual((last["objective"]["state"],last["action"],last["move"]),
                         ("travel","clear",[]))

    def test_unknown_or_unseen_mob_cannot_supply_a_chase_position(self):
        hunter = Hunter(Ground(self.surface))
        here,marker = [30,900,60],[40,900,60]
        args = dict(hunting=True,selected=None,released=True,ready=True)
        frame = _frame("west",[here,marker],0,0,[1,1,1],[0,0,0],False)
        initial = hunter.step(frame,[],**args)
        self.assertEqual(initial["waypoint"],marker)
        # After reaching an empty marker, search the surrounding ground.
        follow = hunter.step(dict(frame,time=.5,xyz=marker),[],**args)
        self.assertNotEqual(follow["waypoint"],marker)
        self.assertTrue(follow["move"])
        self.assertFalse(hunter.step(dict(frame,time=1,alive=False),[],**args)["move"])

    def test_worker_rehearses_the_original_route_and_rejects_unmeasured_departures(self):
        plan = dict(schema="taxi.route-plan/1",name="Through the valley",zone="Valley",
                    mapId=self.data["mapId"],mapSha256=self.data["mapSha256"],intent="travel",
                    axisOrder=["x","y","z"],upAxis="y",requiresFreshQualification=True,
                    executionEligible=False,points=[dict(name=kind,xyz=[x,900,64],action="travel",
                        radius=None,kind=kind) for x,kind in ((20,"guide"),(170,"destination"))])
        raw = json.dumps(dict(schema="taxi.adventure-practice/1",mode="pursuit-group",plan=plan)).encode()
        model = run(raw,self.data)["model"]
        self.assertTrue(model["releasedAtEnd"])
        self.assertEqual(model["status"],"complete")
        self.assertFalse(model["gameInputSent"] or model["executionEligible"])
        # The route itself still fits, but there is no safe off-trail patrol.
        self.grid.update(zMin=60,rows=5,heights=[900.]*(5*97))
        with self.assertRaisesRegex(TraceError,"no supported off-route"):
            run(raw,self.data)
