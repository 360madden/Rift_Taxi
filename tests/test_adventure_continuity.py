"""Faults between observations of the offline patrol and signal quests.

Use independent bad journals and real controllers. The integration cases
alter only synthetic observations, never a decision or expected result.
Run python -B -m unittest tests.test_adventure_continuity.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

from rift_taxi import adventure_practice as patrol
from rift_taxi import adventure_pursuit as pursuit
from rift_taxi import adventure_signal as signal
from rift_taxi.pursuit_path import Ground
from rift_taxi.route_surface import RouteSurface


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        grid = dict(xMin=0,zMin=0,rows=65,cols=97,step=2,heights=[900.]*(65*97))
        self.surface = RouteSurface(dict(alternatingTriangles=True, terrain=[grid]))
        self.path = [[20+i*.30,900.,64] for i in range(501)]

    def controllers(self):
        for kind in ("trail","pursuit"):
            actor = (patrol.Participant(patrol.RULES,self.path) if kind=="trail"
                     else pursuit.Hunter(Ground(self.surface)))

            def tick(frame, released=True, actor=actor, kind=kind):
                feedback = dict(released=released, selected=None, ready=True)
                if kind=="trail":
                    return actor.step(frame,[],0,reachable=lambda m:True,**feedback)
                return actor.step(frame,[],hunting=True,**feedback)
            yield kind,tick

    def frame(self, tick, counts=(2,0,0), zone="west"):
        return patrol._frame(zone,self.path,0,tick,[50,100,500],counts,False)

    def test_missing_or_reused_buffer_never_crashes_or_erases_the_previous_pose(self):
        for kind,tick in self.controllers():
            with self.subTest(kind=kind):
                frame = self.frame(0)
                self.assertEqual(tick(frame)["objective"]["state"],"hunt")
                frame["time"] = .5
                self.assertEqual(tick(frame)["objective"]["state"],"hunt")
                self.assertEqual(tick(None, released=False)["action"],"release")
                self.assertEqual(tick(self.frame(2))["objective"]["state"],"hunt")
                frame = self.frame(3)
                tick(frame)
                frame.update(time=2, xyz=[100,900,64])
                self.assertEqual(tick(frame)["objective"]["reason"],"transition")

    def test_regression_never_reopens_the_scout_quota_even_after_missing_rows(self):
        for kind,tick in self.controllers():
            with self.subTest(kind=kind):
                tick(self.frame(0))
                tick(dict(self.frame(1),quest=None))
                for t in (2,3):
                    lost = tick(self.frame(t,[1,0,0]))
                    self.assertEqual(lost["objective"]["state"],"hold")
                    self.assertEqual(lost["action"],"wait")
                self.assertEqual(tick(self.frame(4))["objective"]["objectiveId"],"leader")

    def test_finished_requires_the_right_quest_zone_and_all_three_consistent_objectives(self):
        finished = self.frame(1,[2,1,1])
        wrong = deepcopy(finished)
        wrong["quest"]["id"] = "unrelated"
        partial = self.frame(1)
        partial["quest"]["complete"] = True
        wrong_total = deepcopy(finished)
        wrong_total["quest"]["objectives"][0].update(done=1,total=1)
        bad_order = deepcopy(finished)
        bad_order["quest"]["objectives"].reverse()
        for bad in (partial,wrong,wrong_total,bad_order,self.frame(1,[2,1,1],"other")):
            for kind,tick in self.controllers():
                with self.subTest(kind=kind,quest=bad["quest"]["id"]):
                    tick(self.frame(0))
                    for t in (.5,1.):
                        self.assertEqual(tick(dict(bad,time=t))["state"],"hold")
                    tick(self.frame(3))
                    self.assertEqual(tick(dict(finished,time=2))["state"],"complete")

    def test_stationary_pursuit_recovers_from_a_missing_journal_without_walking_blind(self):
        original = patrol._frame
        def interrupted(*args):
            frame = original(*args)
            if 2 <= frame["time"] <= 3:
                frame["quest"] = None
            return frame
        with patch.object(patrol,"_frame",interrupted):
            result = patrol.practice(self.path,"west","solo",lambda a,b:True)
        self.assertEqual(result["status"],"complete")
        gap = [e for e in result["events"] if 2 <= e["time"] <= 3]
        self.assertEqual([e["action"] for e in gap],["release","wait","wait"])
        self.assertEqual(len({e["index"] for e in gap}),1)

    def test_even_a_well_formed_end_journal_cannot_substitute_for_route_and_world_receipts(self):
        # A complete but unrelated prior run can have the exact same
        # quest, zone and task IDs. The world still has no such credits.
        original = patrol._frame
        def prior(zone, path, at, tick, markers, counts, combat):
            return original(zone,path,at,tick,markers,[2,1,1],combat)
        with patch.object(patrol,"_frame",prior):
            trail = patrol.practice(self.path,"west","solo",lambda a,b:True)
        with patch.object(pursuit,"_frame",prior):
            moving = pursuit.pursue(self.path,"west","pursuit",self.surface)
        observation = signal._observation
        def old_signal(zone, pos, now, counts, marker):
            return observation(zone,pos,now,[2,1],None)
        with patch.object(signal,"_observation",old_signal):
            chain = pursuit.pursue(self.path,"west","chain",self.surface)
        for result in (trail,moving,chain):
            with self.subTest(mode=result["mode"]):
                self.assertEqual(result["status"], "stopped")
                self.assertFalse(result["questComplete"])
                self.assertTrue(result["releasedAtEnd"])
                self.assertNotEqual(result["events"][-1]["state"],"complete")
                self.assertEqual(result["events"][-1]["reason"], "unconfirmed-finish")

    def test_signal_recovers_from_a_missing_journal_but_persistent_loss_stops_released(self):
        original = signal._observation
        for duration in (2,100):
            remaining = duration
            def interrupted(*args):
                nonlocal remaining
                frame = original(*args)
                if remaining and frame["quest"]["objectives"][0]["done"]==1:
                    remaining -= 1
                    frame["quest"] = None
                return frame
            with patch.object(signal,"_observation",interrupted):
                result = pursuit.pursue(self.path,"west","chain",self.surface)
            self.assertTrue(result["releasedAtEnd"])
            if duration==2:
                self.assertEqual(result["status"],"complete")
                self.assertEqual(result["interactions"],3)
            else:
                self.assertEqual(result["status"],"stopped")
                self.assertEqual(result["completedQuests"],["practice-patrol"])
                self.assertFalse(result["questComplete"])
                self.assertLessEqual(duration-remaining,12)
                self.assertEqual(result["interactions"],1)

    def test_chase_recovers_through_interleaved_journal_and_visibility_gaps(self):
        # This combination used to consume the entire selection budget on
        # the captain even though the CPU confirmed and followed the lock.
        visible, journal = pursuit._visible, pursuit._frame
        def sight(zone, areas, tick, *args):
            return [] if tick % 17 == 0 else visible(zone, areas, tick, *args)
        def observe(*args):
            frame = journal(*args)
            if args[3] % 29 == 0:
                frame["quest"] = None
            return frame
        with patch.object(pursuit,"_visible",sight), patch.object(pursuit,"_frame",observe):
            result = pursuit.pursue(self.path,"west","chain",self.surface)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["completedQuests"], ["practice-patrol","signal"])
        self.assertEqual(result["kills"], 3)
        for e in result["events"]:
            if e["action"]=="attack":
                self.assertIn(e["selected"],e["visible"])
                self.assertTrue(e["released"])
                self.assertEqual(e["target"],e["selected"])
