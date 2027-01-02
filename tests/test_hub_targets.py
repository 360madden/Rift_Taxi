"""Check marker ownership and explicit unsupported margins using invented pins.

Run python -B -m unittest tests.test_hub_targets. The tests isolate previous
place tables so no game assets, source files or external processes are used.
"""
import unittest
from unittest.mock import patch

from scripts import hub_targets as targets


def pin(name, x, z, zone="Coast", key="z1"):
    return dict(name=name, x=x, z=z, kind="questhub", zone=zone, zoneId=key)


class HubTargetTests(unittest.TestCase):
    def test_keep_exact_rows_and_do_not_connect_distant_names(self):
        a = pin("Abbey", 300, 310)
        b = pin("Beach", 340, 330)
        c = pin("Dale", 1300, 390)
        old = pin("City", 610, 305)
        # Two new markers share a tile. Neither that tile nor the old
        # one may appear twice, and no line is drawn to the remote hub.
        data = [c, old, a, b, dict(a, approximate=True), dict(c, kind="portal")]
        with patch.object(targets, "_prior", return_value={(512, 256)}):
            self.assertEqual(targets.all_hubs(data), {"Coast": [c, old, a, b]})
            self.assertEqual(targets.hubs(data), {"Coast": [c, a, b]})
            self.assertIs(targets.hubs(data)["Coast"][0], c)
            self.assertEqual(targets.tiles(data, margin=0), [(256, 256), (1280, 256)])
            self.assertEqual(targets.tiles(data), [(256, 256), (1024, 256), (1280, 256)])

    def test_prior_watch_and_other_surveys_are_not_new_origins(self):
        # Include all eight original tiles, even north of the city markers.
        with (patch.object(targets.adventure_targets, "tiles", return_value=[(0, 256)]),
              patch.object(targets.region_targets, "tiles", return_value=[(0, 512)]),
              patch.object(targets.link_targets, "tiles", return_value=[(256, 0)])):
            self.assertEqual(targets._prior([]), {(6912, 2816), (6912, 3072), (7168, 2560),
                                                  (7168, 2816), (7168, 3072), (7424, 2560),
                                                  (7424, 2816), (7424, 3072),
                                                  (0, 256), (0, 512), (256, 0)})

    def test_lower_edge_uses_current_owner_and_upper_edge_uses_next(self):
        with patch.object(targets, "_prior", return_value=set()):
            self.assertEqual(targets.tiles([pin("West", 280, 280)]), [(256, 256)])
            self.assertEqual(targets.tiles([pin("East", 488, 488)]),
                             [(256, 256), (256, 512), (512, 256), (512, 512)])
            self.assertEqual(targets.tiles([pin("Limit", 0, 16383)]), [(0, 16128)])
            for bad in (False, -1, 129, 24.0):
                with self.subTest(margin=bad), self.assertRaises(ValueError):
                    targets.tiles([], margin=bad)

    def test_rejected_margin_stays_requested_but_never_supplies_terrain(self):
        # Pin in the tile immediately south of the known rejection.
        with patch.object(targets, "_prior", return_value=set()):
            rows = [pin("House", 2940, 2055)]
            self.assertEqual(targets.requested_tiles(rows), [(2816, 1792), (2816, 2048)])
            self.assertEqual(targets.tiles(rows), [(2816, 2048)])
            self.assertIn("failed validation", targets.OMITTED[2816, 1792])

    def test_reject_wrong_map_identity_ambiguous_zone_or_bad_coordinates(self):
        p = pin("View", 500, 500)
        town = pin("Town", 550, 580)
        for invalid in (None, dict(p), dict(town, zoneId="other"),
                        dict(town, zone="Other"), dict(town, name=""), dict(town, zoneId=None),
                        dict(town, mapId="elsewhere"), dict(town, x=False),
                        dict(town, x=16384), dict(town, z=float("nan"))):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                targets.all_hubs([p, invalid])
        # Valid duplicate names across different zones remain independent.
        q = pin("View", 510, 515, zone="Hill", key="z2")
        self.assertEqual(targets.all_hubs([p, q]), {"Coast": [p], "Hill": [q]})
