"""Offline three-hub regression tests for scripts.adventure_links.

Run with unittest discovery. These invented pins and flat grids involve
no installation or private inputs. Use the actual desktop follower for
all valid combinations, including the optional stationary combat stop.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError

from rift_taxi.route_surface import RouteSurface
from scripts import adventure_links, adventure_targets, adventure_trails, island_targets, link_targets, passage_targets


class AdventureLinkTests(unittest.TestCase):
    def setUp(self):
        # The two legs deliberately have different guide counts. Reversing
        # must relocate the middle hard stop by identity, not by old index.
        names = ["West", "Camp", "East"]
        areas = patch.object(adventure_targets, "areas", return_value={"Meadow": names})
        areas.start()
        self.addCleanup(areas.stop)
        self.rows = [dict(name=name, kind="questhub", zoneId="M", zone="Meadow", x=x, z=32)
                     for x, name in zip((10, 60, 112), names)]
        self.data = dict(mapId="telara-world", mapSha256="a"*64, adventureSha256="b"*64,
                         alternatingTriangles=True, places=self.rows, features=[],
                         terrain=[dict(xMin=0, zMin=0, rows=33, cols=65, step=2,
                                       heights=[900.]*(33*65))])
        self.surface = RouteSurface(self.data)
        self.trails = self._trails()

    def _trails(self, second_start=62):
        paths = [[(10, 32), (36, 38), (62, 32)], [(second_start, 32), (112, 32)]]
        return [doc for i, path in enumerate(paths)
                for doc in adventure_trails._documents(self.data, self.surface, self.rows, i, i+1, path)]

    def test_two_detached_variants_per_direction_keep_exact_approach(self):
        source = deepcopy(self.trails)
        result = adventure_links.links(self.data, self.surface, self.trails[::-1])
        self.assertEqual(len(result), 2)
        for (travel, combat), stop in zip(result, (2, 1)):
            self.assertIn("via Camp approach (2.0 away)", travel["name"])
            self.assertEqual(travel["zone"], combat["zone"])
            self.assertEqual(travel["intent"], "travel")
            self.assertEqual(combat["intent"], "travel_and_defend")
            self.assertEqual([p["xyz"] for p in travel["points"]], [p["xyz"] for p in combat["points"]])
            self.assertEqual([p["kind"] for p in travel["points"]], ["guide"]*3+["destination"])
            self.assertEqual([p["action"] for p in combat["points"]].count("fight"), 1)
            self.assertEqual(combat["points"][stop],
                             dict(travel["points"][stop], action="fight", radius=4, kind="hard_stop"))
            self.assertFalse(combat["executionEligible"])
        self.assertEqual([p["xyz"] for p in result[0][0]["points"]],
                         [p["xyz"] for p in reversed(result[1][0]["points"])])
        result[0][0]["points"][0]["xyz"][0] = -1
        self.assertEqual(result[0][1]["points"][0]["xyz"][0], 10)
        self.assertEqual(self.trails, source)

    def test_different_approaches_or_missing_reverse_cannot_form_a_link(self):
        # Two nearby approaches can straddle a wall. Even on this flat
        # fixture the unspecified connecting chord may not be invented.
        changed = deepcopy(self.trails)
        changed[2]["points"][0]["xyz"][1] += .01
        wrong = deepcopy(self.trails)
        wrong[0]["mapSha256"] = "f"*64
        for trails in (self._trails(63), self.trails[:-1], changed, wrong, self.trails*2):
            with patch.object(adventure_links.prototype_run, "run", side_effect=AssertionError):
                self.assertEqual(adventure_links.links(self.data, self.surface, trails), [])
        self.rows[1]["kind"] = "portal"
        self.assertEqual(adventure_links.links(self.data, self.surface, self.trails), [])

    def test_bridge_join_keeps_landing_stops_separate_from_one_optional_fight(self):
        with patch.object(adventure_trails, "_targets", return_value={"Ember Isle": self.rows}):
            def join(crossing):
                return adventure_links.bridge_links(self.data, self.surface, self.trails[:2], crossing)
            crossing = deepcopy(self.trails[2:])
            for doc in crossing:
                doc["points"].insert(1, dict(doc["points"][0], xyz=[84,900.,32],
                                            name="Landing", kind="hard_stop"))
            self.assertEqual(join(crossing[:1]), [])
            pairs = join(crossing)
            self.assertEqual(len(pairs), 2)
            for travel, fight in pairs:
                for doc in (travel, fight):
                    self.assertEqual(sum(p["kind"] == "hard_stop" for p in doc["points"]), 2)
                    self.assertEqual([p["name"] for p in doc["points"] if p["action"] == "fight"],
                                     [] if doc is travel else ["Camp approach (2.0 away)"])
            crossing[1]["points"][1]["xyz"][0] += 1
            self.assertEqual(join(crossing), [])
            self.assertEqual(join(self._trails(63)[2:]), [])

    def test_island_continuation_needs_the_source_pair_and_exact_checked_join(self):
        west, camp = self.rows[:2]
        # Keep this leg outside the independent short-neighbor survey.
        harbor = dict(camp, name="Harbor", x=410, z=60)
        self.data["terrain"][0].update(cols=225, heights=[900.]*(33*225))
        self.data.update(hubSha256="c"*64, islandSha256="d"*64, places=[*self.rows, harbor])
        surface = RouteSurface(self.data)
        with patch.object(island_targets, "groups", return_value=[(west, camp, harbor)]), \
                patch.object(island_targets, "pairs", return_value=[(camp, harbor)]):
            def links(x):
                addition = list(adventure_trails._documents(
                    self.data, surface, [camp, harbor], 0, 1, [(x, 32), (410, 60)]))
                return adventure_links.links(self.data, surface, self.trails[:2]+addition)

            choices = links(62)
            self.assertEqual(len(choices), 2)
            for travel, fight in choices:
                self.assertIn("Harbor", travel["name"])
                self.assertIn("via Camp approach (2.0 away)", travel["name"])
                self.assertEqual(sum(p["action"] == "fight" for p in fight["points"]), 1)
            self.assertEqual(links(63), [])
            with patch.object(island_targets, "pairs", return_value=[]):
                self.assertEqual(links(62), [])
            with patch.object(surface, "validate_footprint", side_effect=TraceError("possible-water")):
                self.assertEqual(links(62), [])
            # A failed optional selector does not consume or replace the
            # original three-stop choice from the same zone.
            with patch.object(island_targets, "groups", side_effect=ValueError("missing island")):
                self.assertEqual(len(adventure_links.links(self.data, surface, self.trails)), 2)

    def test_distinct_alternative_may_continue_at_only_one_shared_approach(self):
        # An exact middle pin is useful on the short trip but cannot
        # displace the approach that actually joins these two legs.
        closer = self._trails(60)[2:]
        one = adventure_links.links(self.data, self.surface, self.trails)
        self.assertEqual(adventure_links.links(self.data, self.surface, closer+self.trails), one)
        unconnected = closer+self.trails[:2]
        self.assertEqual(adventure_links.links(self.data, self.surface, unconnected), [])
        # A second complete chain is ambiguous, regardless of ordering.
        another = list(adventure_trails._documents(
            self.data, self.surface, self.rows, 0, 1, [(10, 32), (60, 32)]))
        both = another+closer+self.trails
        self.assertEqual(adventure_links.links(self.data, self.surface, both), [])
        self.assertEqual(adventure_links.links(self.data, self.surface, both[::-1]), [])

    def test_long_names_keep_endpoints_and_offsets_distinct_in_both_directions(self):
        west, east = "Western Promontory", "Eastern Promontory"
        a, b, c, d = deepcopy(self.trails)
        a["points"][0]["name"] = b["points"][-1]["name"] = f"{west} nearby trail (55.5 away)"
        c["points"][-1]["name"] = d["points"][0]["name"] = f"{east} nearby trail (44.4 away)"
        for start, end, beginning in ((a, c, west), (d, b, east)):
            for doc in adventure_links._variants(start, end):
                self.assertTrue(doc["name"].startswith(beginning))
                for detail in ("55.5 away", "44.4 away", "via Camp", "2.0 away"):
                    self.assertIn(detail, doc["name"])
                self.assertIn("nearby trail", doc["points"][0]["name"])

    def test_failed_reverse_combat_or_unobserved_action_withholds_entire_chain(self):
        original = adventure_links.prototype_run.run

        def lose_last_action(*args, **kwargs):
            report = original(*args, **kwargs)
            if run.call_count == 4:
                report["model"]["simulatedActions"] = []
            return report

        with patch.object(adventure_links.prototype_run, "run", side_effect=lose_last_action) as run:
            self.assertEqual(adventure_links.links(self.data, self.surface, self.trails), [])
            self.assertEqual(run.call_count, 4)

    def test_a_changed_map_requires_fresh_individual_legs(self):
        self.data["adventureSha256"] = "c"*64
        self.assertEqual(adventure_links.links(self.data, self.surface, self.trails), [])

    def test_joined_trip_rechecks_the_footprint_after_replaying_source_legs(self):
        self.assertEqual(len(adventure_links.links(
            self.data, self.surface, self.trails, footprints=True)), 2)
        with patch.object(self.surface, "validate_footprint", side_effect=TraceError("unsafe edge")):
            self.assertEqual(adventure_links.links(self.data, self.surface, self.trails, footprints=True), [])

    def test_another_chain_in_the_same_zone_keeps_both_directions_distinct(self):
        # The new legs share an endpoint with the first survey but lead
        # through another camp. The common zone text cannot select a join.
        self.data.update(linkSha256="e"*64)
        extra = [self.rows[1], dict(self.rows[1], name="Hill", z=60),
                 dict(self.rows[2], name="Orchard", z=60)]
        self.data["places"] = [*self.rows, *extra[1:]]
        surface = RouteSurface(self.data)
        names = [row["name"] for row in extra]
        with patch.object(link_targets, "LINKS", {"Meadow": names}):
            addition = [doc for i in range(2)
                        for doc in adventure_trails._documents(
                            self.data, surface, extra, i, i+1,
                            [adventure_trails._pin(p) for p in extra[i:i+2]])]
            both = adventure_links.links(self.data, surface, self.trails+addition)
            self.assertEqual(len(both), 4)
            self.assertEqual(len({doc["name"] for doc, fight in both}), 4)
            self.assertIn("via Hill", both[2][0]["name"])
            self.assertIn("via Camp", both[0][0]["name"])
            self.assertEqual(adventure_links.links(
                self.data, surface, self.trails+addition[:-1]), both[:2])

    def test_last_leg_and_a_survey_continuation_must_share_the_same_pin(self):
        # The second survey continues beyond the original third hub. Test
        # the two possible triples separately, including all four outcomes.
        extra = [self.rows[-1], dict(self.rows[-1], name="Ferry", z=60)]
        self.data.update(linkSha256="e"*64, places=[*self.rows, extra[-1]])
        surface = RouteSurface(self.data)
        with patch.object(link_targets, "LINKS", {"Meadow": ["East", "Ferry"]}):
            addition = list(adventure_trails._documents(
                self.data, surface, extra, 0, 1, [(112,32), (112,60)]))
            both = adventure_links.links(self.data, surface, self.trails+addition, footprints=True)
            self.assertEqual(len(both), 4)
            self.assertIn("via East", both[2][0]["name"])
            gap = list(adventure_trails._documents(
                self.data, surface, extra, 0, 1, [(112,34), (112,60)]))
            self.assertEqual(adventure_links.links(
                self.data, surface, self.trails+gap, footprints=True), both[:2])

    def test_passage_can_continue_a_checked_leg_across_a_zone_boundary(self):
        # A reverse-oriented passage still needs both exact documents.
        # Share the approach, not a nearby marker or inferred connector.
        camp = self.rows[1]
        valley = dict(camp, zone="Valley", zoneId="V", name="Lodge", x=62, z=60)
        self.data.update(hubSha256="c"*64, passageSha256="d"*64, places=[*self.rows, valley])
        request = (("Valley", "Lodge"), ("Meadow", "Camp"))
        surface = RouteSurface(self.data)
        with patch.object(passage_targets, "PASSAGES", (request,)):
            def new_leg(x):
                return list(adventure_trails._documents(
                    self.data, surface, [valley, camp], 0, 1, [(62, 60), (x, 32)]))

            first = self.trails[:2]
            addition = new_leg(62)
            both = adventure_links.links(
                self.data, surface, first+addition, footprints=True)
            self.assertEqual(len(both), 2)
            self.assertEqual({doc["zone"] for doc, fight in both}, {"Meadow → Valley", "Valley → Meadow"})
            for travel, fight in both:
                self.assertEqual(travel["zone"], fight["zone"])
                self.assertIn("via Camp approach (2.0 away)", fight["name"])
                self.assertEqual([p["xyz"] for p in fight["points"] if p["action"] == "fight"],
                                 [[62, 900., 32]])
            for absent in (addition[:-1], addition+addition[-1:], new_leg(63)):
                self.assertEqual(adventure_links.links(self.data, surface, first+absent), [])
            with patch.dict(self.data, passageSha256=None):
                self.assertEqual(adventure_links.links(
                    self.data, RouteSurface(self.data), first+addition), [])

    def test_duplicate_survey_edge_and_new_hub_continuation_are_counted_once(self):
        # A passage may also appear in the original survey. The third arm
        # is a same-zone, independently selected hub connection.
        east = self.rows[2]
        hill = dict(east, name="Hill", z=60)
        request = (("Meadow", "Camp"), ("Meadow", "East"))
        self.data.update(hubSha256="c"*64, passageSha256="d"*64, places=[*self.rows, hill])
        surface = RouteSurface(self.data)
        addition = list(adventure_trails._documents(
            self.data, surface, [hill, east], 0, 1, [(112, 60), (112, 32)]))
        with patch.object(passage_targets, "PASSAGES", (request,)):
            result = adventure_links.links(self.data, surface, self.trails+addition, footprints=True)
            self.assertEqual(len(result), 4)
            self.assertEqual(len({travel["name"] for travel, _ in result}), 4)
            self.assertIn("via Camp", result[0][0]["name"])
            self.assertIn("via East", result[2][0]["name"])
            # A missing reverse cannot be replaced by another copy of
            # the forward document even when the first two legs pass.
            self.assertEqual(adventure_links.links(
                self.data, surface, self.trails+addition[:1]*2), result[:2])
