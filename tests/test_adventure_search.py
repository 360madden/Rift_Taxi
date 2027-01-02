"""Synthetic XYZ snapshots and rehearsed path samples for offline search.

Run with unittest. The reachability predicates are stand-ins for a route
check, and no client, map files or input devices are used.
"""
import unittest

from rift_taxi.adventure_search import search_points, select
from rift_taxi.contracts import TraceError


HUNT = dict(state="hunt", questId="quest", objectiveId="wolves", species=("wolf", "alpha"),
            marker=[0, 0, 0], done=1, total=3, reason="active")


def mob(token="a", x=2, **changes):
    row = dict(id=token, name="Wolf", species="wolf", zoneId="forest", xyz=[x, 0, 0],
               alive=True, hostile=True, attackable=True, visible=True, health=50)
    return {**row, **changes}


def observe(*rows, locked=None, xyz=(0, 0, 0), reachable=lambda row: True):
    return select(HUNT, xyz, rows, zone_id="forest", locked=locked, reachable=reachable)


class SearchTests(unittest.TestCase):
    def test_demand_selection_before_attack_and_measure_current_xyz(self):
        # Crossing the boundary in Y alone matters even at identical XZ.
        row = mob(xyz=[0, 4, 0])
        choice = observe(row)
        self.assertEqual(set(choice), {"state", "targetId", "xyz", "reason"})
        self.assertEqual((choice["state"], choice["targetId"], choice["xyz"]),
                         ("select", "a", [0, 4, 0]))
        self.assertEqual(observe(row, locked="a")["state"], "attack")
        row["xyz"][1] += .01
        new = observe(row, locked="a")
        self.assertEqual((new["state"], new["xyz"]), ("approach", row["xyz"]))
        self.assertEqual(choice["xyz"], [0, 4, 0])

    def test_nearest_then_id_unless_valid_lock(self):
        a, b, far = mob(), mob("b", -2), mob("c", 10, species="alpha")
        for rows in ((a, b, far), (far, b, a)):
            self.assertEqual(observe(*rows)["targetId"], "a")
            choice = observe(*rows, locked="c")
            self.assertEqual((choice["targetId"], choice["state"]), ("c", "approach"))
            self.assertEqual(observe(*rows, locked="gone")["state"], "select")

    def test_lookalikes_and_invalid_locks_never_reach_geometry_check(self):
        # All these rows have the same display name. Neither that name
        # nor a prior lock substitutes for current eligibility.
        for change in (dict(species="Wolf"), dict(species="wolf-pup"), dict(zoneId="Forest"),
                       dict(alive=False), dict(hostile=False), dict(visible=False),
                       dict(attackable=False), dict(visible=1), dict(health=0),
                       dict(health=True), dict(xyz=[0, None, 0]), dict(xyz=[0, float("nan"), 0])):
            with self.subTest(change=change):
                seen = []
                choice = observe(mob(**change), mob("b", 4), locked="a",
                                 reachable=lambda row: seen.append(row["id"]) is None)
                self.assertEqual(seen, ["b"])
                self.assertEqual((choice["state"], choice["targetId"]), ("select", "b"))

    def test_blocked_lock_requires_fresh_selection_or_search(self):
        def clear(row):
            return row["id"] != "a"
        choice = observe(mob(), mob("b", 6), locked="a", reachable=clear)
        self.assertEqual((choice["state"], choice["targetId"]), ("select", "b"))
        for choice in (observe(), observe(mob(), reachable=clear, locked="a")):
            self.assertEqual(choice["state"], "search")
            self.assertIsNone(choice["targetId"])
            self.assertIsNone(choice["xyz"])
            self.assertTrue(choice["reason"])

    def test_sight_and_leash_are_independent_and_inclusive(self):
        self.assertEqual(observe(mob(x=40), xyz=[20, 0, 0])["state"], "select")
        self.assertEqual(observe(mob(x=40.1), xyz=[40, 0, 0])["state"], "search")
        self.assertEqual(observe(mob(x=20.1))["state"], "search")
        self.assertEqual(observe(mob(x=40), xyz=[40.1, 0, 0])["state"], "hold")

    def test_missing_or_contradictory_evidence_holds(self):
        def unavailable(row):
            raise TraceError("missing terrain")

        # A duplicate token can't confirm which individual was selected.
        for choice in (observe(mob(), mob(alive=False), locked="a"),
                       observe(mob(), reachable=unavailable),
                       observe(*(mob(str(i)) for i in range(513))),
                       observe(mob(), xyz=[True, 0, 0]),
                       observe(mob(), reachable=lambda row: 1),
                       select(HUNT, [0, 0, 0], [mob()], zone_id="forest"),
                       select(HUNT, [0, 0, 0], [], zone_id="", reachable=bool)):
            self.assertEqual(choice["state"], "hold")
            self.assertIsNone(choice["targetId"])
            self.assertIsNone(choice["xyz"])

    def test_finished_or_unbound_objective_has_no_search_or_target(self):
        for change in (dict(state="travel"), dict(done=3), dict(done=False), dict(total=-1),
                       dict(marker=[0, None, 0]), dict(species="wolf"), dict(objectiveId="")):
            objective = {**HUNT, **change}
            choice = select(objective, [0, 0, 0], [mob()], zone_id="forest", reachable=bool)
            self.assertEqual(choice["state"], "hold")
            self.assertEqual(search_points(objective, [[0, 0, 0]]), [])

    def test_uncounted_hunt_waits_for_explicit_completion(self):
        # The resolver considers a zero total uncounted, even if group
        # progress arrives. Only the quest update can close this task.
        objective = {**HUNT, "total": 0}
        choice = select(objective, [0, 0, 0], [mob()], zone_id="forest", reachable=bool)
        self.assertEqual(choice["state"], "select")

    def test_cover_a_dense_route_in_order_without_inventing_positions(self):
        path = [[0, 0, z] for z in range(-50, 51)]
        indices = search_points(HUNT, path)
        self.assertEqual(indices, sorted(set(indices)))
        self.assertLessEqual(len(indices), 8)
        self.assertEqual((indices[0], indices[-1]), (10, 90))
        self.assertIn(50, indices)
        self.assertTrue(all(b-a <= 20 for a, b in zip(indices, indices[1:])))

    def test_never_bridge_a_leash_exit_to_search_a_second_pass(self):
        # The nearest point is on the second pass. Walking the first
        # pass as well would require leaving the marker neighborhood.
        path = [[x, 0, 0] for x in (3, 12, 45, 22, 0, -20, -41)]
        self.assertEqual(search_points(HUNT, path), [3, 4, 5])

    def test_bound_walk_on_a_winding_route_inside_the_leash(self):
        # Each side of the marker uses exactly sixty units through
        # its first two turns. Continuing to either end exceeds budget.
        path = [[x, 0, 0] for x in (35, -20, 20, 0, -20, 20, -35)]
        self.assertEqual(search_points(HUNT, path), [1, 3, 5])

    def test_missing_routes_and_stationary_samples(self):
        for path in ([], [[0, 41, 0]], [[0, 0, 0], [0, None, 0]]):
            self.assertEqual(search_points(HUNT, path), [])
        self.assertEqual(search_points(HUNT, [[2, 0, 0]] * 100), [0])
        self.assertEqual(search_points(HUNT, [[2, 0, 0]] * 8001), [])
