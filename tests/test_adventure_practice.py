"""End-to-end CPU practice on synthetic, local terrain. No game or map files."""
import json
import math
import unittest

from rift_taxi.adventure_practice import practice
from rift_taxi.contracts import TraceError
from scripts import prototype_run


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.path = [[0, 900, i*.3] for i in range(501)]

    def test_solo_acquires_targets_and_waits_for_credit_before_resuming(self):
        run = practice(self.path, "valley", "solo", lambda a,b: True)
        rows = run["events"]
        self.assertEqual(run["status"], "complete")
        self.assertTrue(run["releasedAtEnd"])
        self.assertEqual(rows[-1]["counts"], [2,1,1])
        self.assertEqual(rows[-2]["counts"], [2,1,0])
        self.assertEqual(rows[-2]["action"], "release")
        self.assertEqual(rows[-1]["update"], "regroup")
        self.assertEqual(rows[-1]["index"], len(self.path)-1)
        self.assertEqual(run["kills"], 3)
        self.assertEqual([e["target"] for e in rows if e["action"] == "select"],
                         ["first", "second", "boss"])
        self.assertTrue(any({"decoy","bystander"} <= set(e["visible"]) for e in rows))
        self.assertTrue(any(e["scan"] == "no-reachable-target" for e in rows))
        positions = {m["id"]:self.path[m["index"]] for m in run["mobs"]}
        attacks = [e for e in rows if e["action"] == "attack"]
        self.assertEqual(len(attacks), 7)
        for e in attacks:
            self.assertEqual(e["selected"], e["target"])
            self.assertTrue(e["released"])
            self.assertLessEqual(math.dist(self.path[e["index"]], positions[e["target"]]), 4)
        for a,b in zip(rows, rows[1:]):
            self.assertEqual(b["index"] > a["index"], a["action"] == "move")
            if a["combat"]:
                self.assertEqual(a["index"], b["index"])
        self.assertEqual(sum(e["state"] == "awaiting-progress" for e in rows), 3)

    def test_group_advances_during_combat_while_second_target_still_alive(self):
        run = practice(self.path, "valley", "group", lambda a,b: True)
        self.assertEqual((run["kills"], run["groupCredits"], run["strikes"]), (2,1,6))
        events = run["events"]
        i, = [i for i,e in enumerate(events) if e["update"] == "group"]
        self.assertEqual(events[i-1]["health"], 1)
        self.assertEqual(events[i]["task"], "leader")
        self.assertEqual(events[i]["action"], "clear")
        self.assertTrue(events[i]["combat"])
        self.assertTrue(all(e["target"] == "boss" for e in events[i:] if e["action"] == "attack"))
        self.assertEqual(events[-1]["state"], "complete")

    def test_denied_melee_connection_cannot_become_a_kill_or_skip_the_objective(self):
        run = practice(self.path, "valley", "solo", lambda a,b: False)
        self.assertEqual(run["status"], "stopped")
        self.assertEqual(run["strikes"], 0)
        self.assertLess(run["events"][-1]["index"], len(self.path)-1)
        self.assertTrue(run["releasedAtEnd"])

    def test_bend_blocks_the_nearest_swing_without_skipping_to_the_second_scout(self):
        # Both scouts are visible. The first one requires rounding a bend
        # before a hit is possible. Retain the original travel trajectory.
        run = practice(self.path, "valley", "group", lambda a,b: math.dist(a,b) <= 1.5)
        events = run["events"]
        self.assertTrue(any(e["scan"] == "blocked-swing" for e in events))
        self.assertEqual([e["target"] for e in events if e["action"]=="attack"],
                         ["first","first","second","boss","boss","boss"])
        self.assertEqual(run["status"], "complete")

    def test_worker_rehearses_travel_and_refuses_injected_outcomes_or_motion(self):
        data = dict(mapId="telara-world", mapSha256="a"*64, adventureSha256="b"*64,
                    places=[dict(zoneId="west",zone="Forest")], alternatingTriangles=True,
                    terrain=[dict(xMin=0,zMin=0,rows=32,cols=48,step=2,heights=[900.]*(32*48))])
        plan = dict(schema="taxi.route-plan/1", name="Forest road", zone="Forest",
                    mapId=data["mapId"], mapSha256=data["mapSha256"], axisOrder=["x","y","z"],
                    upAxis="y", requiresFreshQualification=True, executionEligible=False,
                    intent="travel", points=[dict(name=kind,xyz=[x,900,30],action="travel",
                        radius=None,kind=kind) for x,kind in ((5,"guide"),(85,"destination"))])
        def run(**changes):
            req = {"schema":"taxi.adventure-practice/1", "mode":"group", "plan":plan, **changes}
            return prototype_run.run(json.dumps(req).encode(),data)["model"]
        result = run()
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["adventureSha256"], data["adventureSha256"])
        self.assertFalse(result["gameInputSent"] or result["executionEligible"])
        for change in (dict(events=[]),dict(mode="live"),dict(plan=dict(plan,zone="Other")),
                       dict(plan=dict(plan,intent="travel_and_defend"))):
            with self.assertRaises(TraceError):
                run(**change)
        plan["points"][-1]["xyz"][1] += 10
        with self.assertRaises(TraceError):
            run()
