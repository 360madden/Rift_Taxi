"""Offline build-1179 Havok owner-graph tests. Only bytearray fixtures are read.

The fixture extends the existing player/position selector graph with synthetic
addresses and a tilted rigid transform. Edits deliberately target one pointer,
class, array or identity at a time. No process discovery, Windows APIs or live
observations are used by this test module.
"""
from copy import deepcopy
import struct
import unittest

from test_native_candidate import MemoryFixture, NEW, OLD
from rift_taxi.native_candidate import NativeCandidateUnavailable, decode_current_build_candidate
from rift_taxi.owned_havok import verify_owned_havok


class OwnedFixture(MemoryFixture):
    def __init__(self):
        super().__init__()
        self.movement, self.character, self.proxy, self.phantom, self.world = (
            0x22000000, 0x22010000, 0x22020000, 0x22030000, 0x22040000)
        self.world_owner, self.array, self.listeners, self.properties = (
            0x22050000, 0x22060000, 0x22070000, 0x22080000)
        self.unrelated = 0x22090000
        self.after_read = None
        self.world_header_reads = 0
        self.put(self.base + 0x2f6a778, struct.pack("<i", 23))
        self.overwrite(self.entity + 0x18 + 23, bytes([8]))
        for address, ptr in (
            (self.components + 8*8, self.movement),
            (self.movement + 0x10, self.entity), (self.movement + 0x38, self.character),
            (self.character, self.base + 0x271e690), (self.character + 0xe0, self.proxy),
            (self.character + 0x108, self.entity), (self.character + 0x1c8, self.base + 0x271e660),
            (self.proxy, self.base + 0x27a0e28), (self.proxy + 0x40, self.phantom),
            (self.listeners, self.character + 0x1c8), (self.phantom, self.base + 0x2799948),
            (self.phantom + 0x10, self.world), (self.phantom + 0x30, self.phantom + 0xf0),
            (self.base + 0x3373c58, self.world_owner), (self.world_owner + 8, self.world),
            (self.world, self.base + 0x2799688),
        ):
            self.put(address, struct.pack("<Q", ptr))
        for address, array, count in ((self.phantom + 0xb0, self.properties, 1),
                                      (self.proxy + 0x98, self.listeners, 1),
                                      (self.world + 0x180, self.array, 2)):
            self.put(address, struct.pack("<QII", array, count, count | 0x80000000))
        self.put(self.properties, struct.pack("<i4xQ", 0x1300, self.proxy))
        self.put(self.array, struct.pack("<QQ", self.unrelated, self.phantom))
        self.put(self.phantom + 0xf0, struct.pack("<16f", 0,0,1,0, .8,-.6,0,0, .6,.8,0,0, 4,5,-2,0))

    def read_exact(self, address, size):
        raw = super().read_exact(address, size)
        if address == self.world + 0x180:
            self.world_header_reads += 1
        if self.after_read:
            self.after_read(address)
        return raw

    def run(self):
        return decode_current_build_candidate(self, include_owned_havok_candidate=True)


class OwnedHavokTests(unittest.TestCase):
    def test_resolves_owner_graph_and_preserves_transform_as_candidate(self):
        f = OwnedFixture()
        normal = decode_current_build_candidate(f)
        self.assertIsNone(normal.owned_havok_candidate)
        self.assertEqual(f.world_header_reads, 0)
        sample = f.run()
        self.assertFalse(sample.passive_position_freshness_qualified)
        candidate = sample.owned_havok_candidate
        self.assertEqual(candidate.xyz_candidate, (4., 5., -2.))
        self.assertNotEqual(candidate.xyz_candidate, sample.xyz_candidate)
        self.assertEqual(candidate.addresses, (f.entity, f.movement, f.character, f.proxy, f.phantom, f.world))
        self.assertEqual(f.world_header_reads, 4)
        report = candidate.to_report()
        self.assertEqual(verify_owned_havok(NEW, report), report)
        for key in ("passiveFreshnessVerified", "bodyHeadingVerified", "worldInstanceVerified", "navigationAuthorized"):
            self.assertIs(report[key], False)

    def test_rejects_old_build_before_access_and_non_boolean_option(self):
        f = MemoryFixture(OLD)
        with self.assertRaises(NativeCandidateUnavailable):
            decode_current_build_candidate(f, include_owned_havok_candidate=True)
        self.assertEqual(f.calls, 0)
        with self.assertRaises(ValueError):
            decode_current_build_candidate(f, include_owned_havok_candidate=1)

    def test_independent_owner_links_classes_and_array_corruption_refuse(self):
        f = OwnedFixture()
        cases = (
            (f.base + 0x2f6a778, struct.pack("<i", -1)),
            (f.entity + 0x18 + 23, b"\xff"),
            (f.movement + 0x10, struct.pack("<Q", f.unrelated)),
            (f.character, struct.pack("<Q", f.base)),
            (f.character + 0x108, struct.pack("<Q", f.unrelated)),
            (f.character + 0x1c8, struct.pack("<Q", f.base)),
            (f.proxy, struct.pack("<Q", f.base)),
            (f.proxy + 0x98, struct.pack("<QII", f.listeners, 2, 2)),
            (f.listeners, struct.pack("<Q", f.unrelated)),
            (f.phantom, struct.pack("<Q", f.base)),
            (f.properties, struct.pack("<i4xQ", 0x1300, f.unrelated)),
            (f.phantom + 0xb0, struct.pack("<QII", f.properties, 65, 65)),
            (f.phantom + 0x30, struct.pack("<Q", f.unrelated)),
            (f.phantom + 0x10, struct.pack("<Q", f.unrelated)),
            (f.world, struct.pack("<Q", f.base)),
            (f.world + 0x180, struct.pack("<QII", f.array, 129, 129)),
            (f.world + 0x180, struct.pack("<QII", f.array, 2, 1)),
            (f.array, struct.pack("<QQ", f.unrelated, f.unrelated+8)),
            (f.array, struct.pack("<QQ", f.phantom, f.phantom)),
            (f.array, struct.pack("<QQ", f.phantom, 3)),
        )
        for address, replacement in cases:
            with self.subTest(address=hex(address), replacement=replacement.hex()):
                stream = OwnedFixture()
                stream.overwrite(address, replacement)
                with self.assertRaises(NativeCandidateUnavailable):
                    stream.run()

    def test_refuses_duplicate_proxy_property_and_nonrigid_or_nonfinite_transforms(self):
        f = OwnedFixture()
        f.put(f.properties, struct.pack("<i4xQ", 0x1300, f.proxy) * 2)
        f.put(f.phantom + 0xb0, struct.pack("<QII", f.properties, 2, 2))
        with self.assertRaisesRegex(NativeCandidateUnavailable, "proxy property"):
            f.run()
        for location, value in ((8, -1.), (8, 5.), (12, float("nan")), (48, float("inf"))):
            with self.subTest(offset=location, value=value):
                f = OwnedFixture()
                f.overwrite(f.phantom + 0xf0 + location, struct.pack("<f", value))
                with self.assertRaises(NativeCandidateUnavailable):
                    f.run()

    def test_owner_pose_or_membership_changes_refuse_even_after_initial_join(self):
        for change in ("character-owner", "transform", "remove-phantom", "unstable-header"):
            with self.subTest(change=change):
                f = OwnedFixture()
                def mutate(address):
                    if change == "unstable-header" and address == f.array:
                        f.put(f.world + 0x180, struct.pack("<QII", f.array, 1, 2))
                    if address != f.phantom + 0xf0:
                        return
                    if change == "character-owner":
                        f.put(f.character + 0x108, struct.pack("<Q", f.unrelated))
                    elif change == "transform":
                        f.overwrite(address + 48, struct.pack("<f", 8.))
                    elif change == "remove-phantom":
                        f.put(f.array, struct.pack("<QQ", f.unrelated, f.unrelated + 8))
                f.after_read = mutate
                with self.assertRaises(NativeCandidateUnavailable):
                    f.run()

    def test_unrelated_world_list_churn_between_windows_does_not_invalidate_owner(self):
        f = OwnedFixture()
        def change_array(address):
            if address == f.phantom + 0xf0:
                new = f.array + 0x100
                f.put(new, struct.pack("<Q", f.phantom))
                f.put(f.world + 0x180, struct.pack("<QII", new, 1, 1))
        f.after_read = change_array
        self.assertEqual(f.run().owned_havok_candidate.xyz_candidate, (4., 5., -2.))

    def test_report_replay_rejects_authority_bad_words_and_wrong_epoch_labels(self):
        report = OwnedFixture().run().owned_havok_candidate.to_report()
        for edit in (
            lambda d: d.update(passiveFreshnessVerified=0),
            lambda d: d.update(navigationAuthorized=True),
            lambda d: d.update(xyzCandidate=[4., 5., 2.]),
            lambda d: d["binding"].update(world=d["binding"]["phantom"]),
            lambda d: d["transformRawBits"].__setitem__(0, False),
        ):
            changed = deepcopy(report)
            edit(changed)
            with self.subTest(report=changed), self.assertRaises(ValueError):
                verify_owned_havok(NEW, changed)
        with self.assertRaises(ValueError):
            verify_owned_havok(OLD, report)
