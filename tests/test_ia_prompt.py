"""Synthetic English IA questions. No desktop, OCR engine or real inputs."""

import unittest
from dataclasses import replace

from rift_taxi.ia.prompt import Word, recognize
from rift_taxi.ia.screen import Layout


def words(title="Teleport to your Instant Adventure?", left="Teleport", right="Ignore"):
    # Coordinates are relative to the cropped client, before Windows DPI offsets.
    row = [Word(left, 146, 135, 56, 15), Word(right, 325, 134, 43, 15)]
    x = 260-len(title)*3
    for s in title.split():
        row.append(Word(s, x, 85, len(s)*6, 15))
        x += (len(s)+1)*6
    return row


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.layout = Layout(-1910, 23, 1910, 1060)

    def test_requires_a_positive_and_negative_control_on_the_same_row(self):
        left, top, w, h = self.layout.question
        self.assertEqual((left, top, w, h), (-1215, 433, 520, 240))
        offer = recognize(self.layout, list(reversed(words())))
        self.assertEqual(offer.point, (left+174, top+142))
        self.assertIsNone(recognize(self.layout, words()[:-1]))
        self.assertIsNone(recognize(self.layout, words()[1:]))
        self.assertIsNone(recognize(self.layout, words()+words()[:1]))
        self.assertIsNone(recognize(self.layout, words(right="Confirm")))
        self.assertIsNone(recognize(self.layout, words(left="Ignore", right="Teleport")))
        for changed in (dict(x=95), dict(x=250), dict(w=0), dict(y=107), dict(y=163)):
            row = words()
            row[0] = replace(row[0], **changed)
            self.assertIsNone(recognize(self.layout, row))

    def test_rejects_other_teleports_and_text_around_a_valid_question(self):
        for title in ("Return to Sanctum?", "Teleport?", "Teleport to guild rally?",
                      "Teleport to your Instant Adventure for 12 credits?",
                      "Cancel teleport to your Instant Adventure?", "Accept a summon?",
                      "Teleport to your Instant Adventure? Spend credits?"):
            self.assertIsNone(recognize(self.layout, words(title)), title)
        self.assertIsNone(recognize(self.layout, words()+[Word("Cost", 196, 64, 38, 12)]))

    def test_tracks_physical_ui_scale_and_rejects_unknown_words(self):
        layout = Layout(330, -1411, 1920, 1210, 1.5)
        left, top, w, h = layout.question
        self.assertEqual((w, h), (780, 360))
        scaled = [Word(row.word, *(round(n*1.5) for n in (row.x, row.y, row.w, row.h)))
                  for row in words("Would you like to teleport to the adventure?")]
        self.assertEqual(recognize(layout, scaled).point, (left+261, top+213))
        self.assertIsNone(recognize(self.layout, []))
        self.assertIsNone(recognize(self.layout, [*words(), Word("?", -1, 15, 10, 10)]))

    def test_after_recognition_the_title_and_both_labels_must_still_match(self):
        offer = recognize(self.layout, words())
        # Synthetic ink, several light/dark runs inside each word's bounding box.
        original = bytearray(520*240)
        for word in words():
            for row in range(word.y, word.y+word.h):
                start = row*520 + word.x
                original[start:start+word.w:2] = bytes([235])*((word.w+1)//2)
        self.assertTrue(offer.still_visible(original, original))
        blank = bytes(len(original))
        self.assertFalse(offer.still_visible(blank, blank))
        for word in words():
            changed = original.copy()
            for row in range(word.y, word.y+word.h):
                start = row*520+word.x
                changed[start:start+word.w] = bytes(word.w)
            self.assertFalse(offer.still_visible(original, changed))
        self.assertFalse(offer.still_visible(original, original[:-1]))
