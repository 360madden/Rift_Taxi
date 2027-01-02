"""Offline variant joins. No real character, quest, zone or database needed.

The tests protect against conflating same-titled quests, stages and target
sources. The only Lua input is a non-executable SavedVariables literal.
"""
from dataclasses import replace
import unittest

from rift_taxi.ia.link import Frame, Source, fingerprint
from scripts.ia_field import variants
from test_ia_link import example


Q = "qFFFFFFFE00000002"
Z = "z0000000800000003"
RAW = b'''RiftTaxiJournal = {version=2, player={id="u1",name="Example",shard="Home"},
 changes={{domain="instant", id="qFFFFFFFE00000002", zone="z0000000800000003",
   quest="Shared name", index=3, label="Disable devices 2/6", done=2, total=6,
   hits=2, objectiveHits=0, at=10.25, x=1, y=2, z=3, reason="attacker", target="Hound",
   marker={x=20.005,y=4,z=5,radius=10}}}, completions={}}'''


def scene():
    """The selected attacker is at a different point than the journal marker."""
    selected = replace(Frame.decode(example()), clock=1025, quest=fingerprint(Q),
                       zone=fingerprint(Z), objective=fingerprint("3/Disable devices #/#"),
                       character=fingerprint("Example@Home"), actor=fingerprint("u1"),
                       total=6, done=2, radius=10, hits=2, named_hits=0, position=(1, 2, 3),
                       source=Source.ATTACKER, destination=(2, 2, 4))
    marker = replace(selected, source=Source.MARKER, target=0, action=0,
                     destination=(20, 4, 5), done=3, clock=1101)
    return selected, marker


class VariantTests(unittest.TestCase):
    def test_journal_matches_normalized_stage_and_independent_marker(self):
        result = variants.compare(scene(), [RAW])
        self.assertEqual(result["status"], "journal")
        self.assertEqual(result["public_id"], -2)
        self.assertEqual(result["slot"], 3)
        self.assertEqual(result["matches"], {"attacker": 1})
        self.assertEqual(result["names"], {"attacker": ["Hound"]})
        self.assertEqual(result["marker_frames"], 1)
        self.assertNotIn("Example", str(result))

    def test_full_keys_slot_counter_denominator_and_marker_are_independent(self):
        for a, b in [(b"00000002", b"00000001"), (b"index=3", b"index=2"),
                     (b"total=6", b"total=7"), (b"devices", b"levers"),
                     (b"radius=10", b"radius=20"), (b"x=20.005", b"x=20.02"),
                     (b"z00000008", b"z00000009"), (b'="u1"', b'="u2"')]:
            with self.subTest(change=b):
                result = variants.compare(scene(), [RAW.replace(a, b)])
                self.assertNotEqual(result["status"], "journal")
                self.assertFalse(result.get("matches"))

    def test_wrong_hit_clock_position_or_source_never_identifies_the_attacker(self):
        target, marker = scene()
        for changed in (dict(hits=3), dict(clock=1026), dict(position=(2, 2, 3)),
                        dict(named_hits=2), dict(source=Source.OBJECTIVE), dict(done=1)):
            with self.subTest(changed=changed):
                result = variants.compare((replace(target, **changed), marker), [RAW])
                self.assertEqual(result["status"], "journal")
                self.assertEqual(result["matches"], {})

    def test_duplicate_backups_do_not_multiply_names_and_conflicts_are_withheld(self):
        self.assertEqual(variants.compare(scene(), [RAW, RAW])["matches"], {"attacker": 1})
        conflict = RAW.replace(b'Hound', b'Wolf')
        self.assertEqual(variants.compare(scene(), [RAW, conflict])["matches"], {})

    def test_history_can_propose_a_variant_but_cannot_prove_a_stage_or_marker(self):
        history = b'''RiftTaxiJournal={version=2,changes={},completions={{
            name="Shared name",id="qFFFFFFFE00000002",zone="z0000000800000003"}}}'''
        result = variants.compare(scene(), [history])
        self.assertEqual(result["status"], "history")
        self.assertNotIn("slot", result)
        self.assertNotIn("matches", result)
        # A public label must be checked under a known full key. This is
        # an independent tag match, never a substitute for a local row.
        hypothesis = variants.Stage(Z, Q, 3, "Disable devices #/#", 6)
        self.assertTrue(hypothesis.fits(scene()[0]))
        self.assertFalse(replace(hypothesis, slot=2).fits(scene()[0]))
        self.assertFalse(replace(hypothesis, label="Again #/#").fits(scene()[0]))

    def test_missing_or_changing_area_cannot_be_replaced_by_selected_position(self):
        target, marker = scene()
        self.assertNotEqual(variants.compare([target], [RAW])["status"], "journal")
        moved = replace(marker, destination=(21, 4, 5))
        self.assertNotEqual(variants.compare([target, marker, moved], [RAW])["status"], "journal")
        with self.assertRaisesRegex(ValueError, "session"):
            variants.compare((target, replace(marker, epoch=marker.epoch+1)), [RAW])

    def test_reject_code_and_invalid_variants(self):
        with self.assertRaises(ValueError):
            variants.compare(scene(), [RAW + b' print("side effect")'])
        for fields in ((Z, "qBad", 1, "Visit", 1), (Z, Q, True, "Visit", 1),
                       (Z, Q, 1, "", 1), (Z, Q, 1, "Visit", -1)):
            with self.assertRaises(ValueError):
                variants.Stage(*fields)

    def test_target_ranges_count_distinct_tags_and_exclude_all_markers(self):
        target, marker = scene()
        # On a slope a target at 120 horizontal is over 120 in 3D.
        far = replace(target, destination=(121, 3, 3))
        data = variants.exposure([target, marker, far])
        self.assertEqual(set(data), {"attacker"})
        self.assertEqual(data["attacker"]["tags"], 1)
        self.assertEqual(data["attacker"]["samples"], 2)
        self.assertEqual(data["attacker"]["max_xz"], 120)
        self.assertEqual(data["attacker"]["over_xz"], 0)
        self.assertEqual(data["attacker"]["over_3d"], 1)
        self.assertGreater(data["attacker"]["max_3d"], 120)
        with self.assertRaisesRegex(ValueError, "session"):
            variants.exposure([target, replace(target, epoch=5)])
