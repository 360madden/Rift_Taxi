"""Offline region target tests with invented coordinates and zone identifiers.

Run python -B -m unittest tests.test_region_targets from Taxi. No assets,
network or writes. The real tile selection is pinned by the source packer.
"""
import unittest

from scripts import region_targets as regions


def places():
    """Create deliberately unordered city pins and a compact row per region."""
    data = []
    for i, (zone, names) in enumerate(regions.REGIONS.items()):
        for n, name in enumerate(names):
            data.append(dict(zone=zone, zoneId=f"region{i}", name=name, kind="questhub",
                             x=1100 + 512*i + 35*n, z=1100))
    for city, x in (("Meridian", 3250), ("Sanctum", 225)):
        # Sanctum crosses X=256 and lies near Z=256, requiring both bands.
        for kind, offset in (("zone", 5), ("portalworld", 25), ("portal", 75), ("questhub", 0)):
            data.append(dict(zone=city, zoneId=city, name=city, kind=kind, x=x+offset, z=242))
    return data


class RegionSelectionTests(unittest.TestCase):
    def test_preserves_each_exact_row_and_uses_portal_only_for_the_second_city_pin(self):
        data = places()[::-1]
        sites = regions.hubs(data)
        self.assertEqual(list(sites), ["Iron Pine Peak", "Droughtlands", "Scarlet Gorge",
                                      "Moonshade Highlands", "Meridian", "Sanctum"])
        for zone, names in regions.REGIONS.items():
            self.assertEqual([p["name"] for p in sites[zone]], list(names))
            self.assertEqual(len(set(names)), 3)
        for city in ("Meridian", "Sanctum"):
            self.assertEqual([p["kind"] for p in sites[city]], ["questhub", "portal"])
            self.assertTrue(all(any(p is original for original in data) for p in sites[city]))

    def test_reuses_existing_sanctum_terrain_and_keeps_meridian_in_new_survey(self):
        data = places()
        watch = regions.city_tiles(data)
        self.assertEqual(watch, [(0, 0), (256, 0), (0, 256), (256, 256)])
        new = regions.tiles(data)
        self.assertFalse(set(watch).intersection(new))
        self.assertIn((3072, 0), new)
        self.assertIn((3072, 256), new)
        self.assertNotIn((3072, 256), regions.tiles(data, margin=0))
        # No long diagonal connecting a distant region to the capital.
        self.assertTrue(all(z in (0, 256, 1024) for _, z in new))

    def test_missing_ambiguous_or_approximate_portal_never_uses_zone_center(self):
        data = places()
        portal = data.pop(-2)
        for invalid in ([], [dict(portal, approximate=True)], [portal, portal],
                        [dict(portal, x=data[-1]["x"])], [dict(portal, zoneId="region0")]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                regions.tiles(data + invalid)

    def test_different_zone_names_cannot_share_an_identity(self):
        data = places()
        for p in data:
            if p["zone"] == "Sanctum":
                p["zoneId"] = "Meridian"
        with self.assertRaisesRegex(ValueError, "ambiguous region identity"):
            regions.hubs(data)
