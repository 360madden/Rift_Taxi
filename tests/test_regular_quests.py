"""Exercise regular kill quests through the offline desktop worker.

Run python -B -m unittest tests.test_regular_quests. The valley is generated
in memory. No game, user plans, captures or installed surveys are needed.
"""
import json
import unittest
from itertools import pairwise

from rift_taxi.contracts import TraceError
from scripts.prototype_run import run


class RegularQuestTests(unittest.TestCase):
    def setUp(self):
        self.grid = dict(xMin=0,zMin=0,rows=65,cols=97,step=2,heights=[900.]*(65*97))
        self.data = dict(mapId="telara-world",mapSha256="a"*64,adventureSha256="b"*64,
                         alternatingTriangles=True,terrain=[self.grid],
                         places=[dict(zoneId="west",zone="Valley")])
        self.plan = dict(schema="taxi.route-plan/1",name="Valley",zone="Valley",
                         mapId=self.data["mapId"],mapSha256=self.data["mapSha256"],intent="travel",
                         axisOrder=["x","y","z"],upAxis="y",requiresFreshQualification=True,
                         executionEligible=False,points=[dict(name=kind,xyz=[x,900,64],action="travel",
                         radius=None,kind=kind) for x,kind in ((20,"guide"),(170,"destination"))])

    def practice(self, mode="wolves", credited=0, **changes):
        request = {"schema":"taxi.quest-practice/1","mode":mode,"credited":credited,
                   "plan":self.plan,**changes}
        return run(json.dumps(request).encode(),self.data)["model"]

    def test_two_kill_objectives_then_resume_trail_after_confirmed_credit(self):
        for mode,total,first,last in (("wolves",3,"pack","alpha"),("raiders",2,"band","chief")):
            with self.subTest(mode=mode):
                result = self.practice(mode)
                self.assertEqual((result["status"],result["kills"],result["strikes"]),
                                 ("complete",total+1,total*2+3))
                self.assertTrue(result["releasedAtEnd"] and result["questComplete"])
                self.assertFalse(result["gameInputSent"] or result["executionEligible"])
                self.assertEqual([o["id"] for o in result["quest"]["objectives"]],[first,last])
                events = result["events"]
                self.assertEqual(events[0]["counts"],[0,0])
                self.assertEqual(events[-1]["counts"],[total,1])
                self.assertEqual([e["counts"] for e in events if e["update"]=="kill"],
                                 [[i,0] for i in range(1,total+1)]+[[total,1]])
                self.assertTrue(any(e["detour"] and e["phase"]=="chase" for e in events))
                self.assertFalse(any(e["target"] in ("decoy","bystander") for e in events))
                for a,b in pairwise(events):
                    self.assertEqual(a["counts"]!=b["counts"],b["update"]=="kill")
                    if a["action"]=="attack":
                        self.assertEqual(a["target"],a["selected"])
                        self.assertEqual(a["task"],last if a["target"]=="boss" else first)
                        self.assertTrue(a["released"])
                        # Even a fatal strike cannot directly change a counter.
                        self.assertEqual(a["counts"],b["counts"])
                    if a["phase"]!="trail":
                        self.assertEqual(a["routeIndex"],b["routeIndex"])
                    if a["phase"]=="rejoin" and b["phase"]=="trail":
                        self.assertEqual(result["path"][b["index"]],result["route"][b["routeIndex"]])
                after = [e for e in events if e["counts"]==[total,1]]
                self.assertTrue(any(e["action"]=="move" for e in after))
                self.assertFalse(any(e["action"] in ("select","attack") for e in after))
                self.assertEqual(result["path"][-1],result["route"][-1])

    def test_partial_quest_skips_old_kills_and_finishes_pending_goals(self):
        for mode,total in (("wolves",3),("raiders",2)):
            for done in range(1,total+1):
                with self.subTest(mode=mode,done=done):
                    result = self.practice(mode,done)
                    events = result["events"]
                    self.assertEqual(events[0]["counts"],[done,0])
                    self.assertEqual(events[-1]["counts"],[total,1])
                    self.assertEqual(result["kills"],total+1-done)
                    self.assertEqual(result["status"],"complete")
                    self.assertFalse(any("first" in e["visible"] for e in events))
                    if done == total:
                        self.assertEqual({e["target"] for e in events if e["target"]},{"boss"})

    def test_finished_quest_needs_only_the_trail_even_without_off_route_coverage(self):
        self.grid.update(zMin=60,rows=5,heights=[900.]*(5*97))
        for mode,total in (("wolves",3),("raiders",2)):
            result = self.practice(mode,total+1)
            self.assertEqual(result["path"],result["route"])
            self.assertTrue(result["questComplete"])
            self.assertEqual((result["status"],result["kills"],result["strikes"]),("complete",0,0))
            self.assertTrue(all(e["counts"]==[total,1] and e["target"] is None for e in result["events"]))

    def test_request_cannot_inject_progress_events_or_change_domain(self):
        for changes in (dict(mode="group"),dict(credited=True),dict(credited=-1),dict(credited=1.0),
                        dict(credited=5),dict(mode="raiders",credited=4),dict(credited="1"),
                        dict(events=[]),dict(schema="taxi.adventure-practice/1"),dict(mode=[])):
            with self.subTest(changes=changes),self.assertRaises(TraceError):
                self.practice(**changes)
