"""Synthetic English IA questions. No desktop, OCR engine or real inputs."""

import unittest
from dataclasses import replace

from rift_taxi.ia.prompt import Word, recognize, _pixels
from rift_taxi.ia.screen import Layout


def words(title="Teleport to your Instant Adventure?", left="Teleport", right="Ignore"):
    # Coordinates are relative to the cropped client, before Windows DPI offsets.
    row = [Word(left, 146, 135, 56, 15), Word(right, 325, 134, 43, 15)]
    x = 260-len(title)*3
    for s in title.split():
        row.append(Word(s, x, 85, len(s)*6, 15))
        x += (len(s)+1)*6
    return row


def highlight():
    """Synthetic two-state dialog. No client images or Windows OCR needed.

    RIFT enlarges the positive lettering into its bright bevel on hover.
    Make the two artificial glyph patterns deliberately incompatible so
    that the static comparison can never explain a passing travel test.
    """
    regular = words()
    active = [Word("Teleport", 144, 135, 60, 16), *regular[1:]]
    before = bytearray(520*240)
    for word in regular:
        for row in range(word.y, word.y+word.h):
            start = row*520+word.x
            before[start:start+word.w:2] = bytes([205])*((word.w+1)//2)
    hover = before.copy()
    for row in range(134, 153):
        start = row*520+144
        hover[start:start+60] = bytes([240 if row in (134, 152) else 165])*60
        if 135 <= row < 151:
            hover[start+1:start+60:2] = bytes([251])*30
    return bytes(before), bytes(hover), active


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.layout = Layout(-1910, 23, 1910, 1060)

    def test_live_english_offer_and_return_are_distinct(self):
        # Both actual questions used exactly the same two small gold
        # labels. Neither a destination nor those labels alone suffice.
        for zone in ("Iron Pine Peak", "Cape Jule", "The Dendrome", "Scarwood Reach", "Kingsward"):
            row = words(f"Your Adventure in {zone} awaits!")
            row[:2] = [Word("Teleport", 156, 137, 49, 12), Word("Ignore", 333, 137, 36, 12)]
            offer = recognize(self.layout, row)
            self.assertIsNotNone(offer, zone)
            x, y, _, _ = self.layout.question
            # Stay inside the recognized word. The game's software pointer
            # grows down and right from the hotspot, across any text there.
            self.assertTrue(196 <= offer.point[0]-x < 205 and 145 <= offer.point[1]-y < 149)
        for text in ("Return to Sanctum?", "Your Adventure in Iron Pine Peak costs 5!",
                     "Your Adventure in Kingsward awaitsl",
                     "Your Adventure in a guild hall awaits!", "Your Adventure tn Iron Pine Peak awaits!",
                     "Your Adventure in Iron Pine Peak awaits! OK", "Your Adventure in awaits!"):
            self.assertIsNone(recognize(self.layout, words(text)), text)

    def test_gold_text_over_teal_and_thin_white_text_need_different_contrast(self):
        # Synthetic brightness values sampled from the two types of text.
        # Use the same enlargement path as the Windows reader on all hosts.
        data = bytearray([255])*(520*240)
        for row in (90, 141):
            data[row*520:row*520+4] = bytes([2, 91, 142, 205])
        # Consecutive rows down the Kingsward exclamation mark. The faint
        # gap must stay distinct from the stem or OCR reads a trailing "l".
        for row, value in enumerate((204, 104, 56, 250), 94):
            data[row*520] = value
        scale, image = _pixels(self.layout, data)
        def level(row, column):
            return image[8+(row*520*scale+column)*scale]
        self.assertEqual(level(38, 10), 255)  # Player name above the dialog.
        self.assertEqual(level(90, 0), 255)
        self.assertLess(level(90, 1), 90)
        self.assertLess(level(95, 0), 45)
        self.assertGreater(level(96, 0), 192)
        self.assertEqual(level(97, 0), 0)
        self.assertGreater(level(141, 2), 215)
        self.assertLess(level(141, 3), 15)
        with self.assertRaises(ValueError):
            _pixels(self.layout, data[:-1])

    def test_cross_shard_offer_wraps_without_losing_destination_identity(self):
        """Replay the two centered title lines in the Iron Pine queue.

        These synthetic word boxes are local to the prompt, in UI units.
        An enlarged button must preserve both lines, including the shard.
        A second valid destination cannot substitute for the first one.
        """
        def wrapped(shard):
            first = words("Your Adventure in Iron Pine Peak on")
            second = words(f"{shard} awaits!")
            return first + [replace(word, y=105) for word in second[2:]]

        row = wrapped("Wolfsbane")
        offer = recognize(self.layout, list(reversed(row)))
        self.assertIsNotNone(offer)
        self.assertEqual(offer.words[-4].word, "Wolfsbane")
        self.assertEqual(offer.point, recognize(self.layout, words()).point)
        for shard in ("Wolfsbane", "Deepwood"):
            lit = wrapped(shard)
            lit[0] = Word("Teleport", 144, 135, 60, 16)
            candidate = recognize(self.layout, lit)
            self.assertIsNotNone(candidate)
            self.assertEqual(offer.confirm_hover(candidate) is not None, shard == "Wolfsbane")

    def test_shard_suffix_is_one_named_world_on_a_complete_ia_offer(self):
        """Do not generalize the observed separator to arbitrary trailing words."""
        for title in ("Your Adventure in Iron Pine Peak on awaits!",
                      "Your Adventure in Iron Pine Peak on wolfsbane awaits!",
                      "Your Adventure in Iron Pine Peak on Wolfsbane on Deepwood awaits!",
                      "Your Adventure in Iron Pine Peak on Wolfsbane costs 5!",
                      "Your Adventure in on Wolfsbane awaits!",
                      "Return to Sanctum on Deepwood?",
                      "Your Adventure in Iron Pine Peak on Wolfsbane awaits! Return"):
            with self.subTest(title=title):
                self.assertIsNone(recognize(self.layout, words(title)))

    def test_requires_a_positive_and_negative_control_on_the_same_row(self):
        left, top, w, h = self.layout.question
        self.assertEqual((left, top, w, h), (-1215, 433, 520, 240))
        offer = recognize(self.layout, list(reversed(words())))
        self.assertEqual(offer.point, (left+200, top+147))
        self.assertIsNone(recognize(self.layout, words()[:-1]))
        self.assertIsNone(recognize(self.layout, words()[1:]))
        self.assertIsNone(recognize(self.layout, words()+words()[:1]))
        self.assertIsNone(recognize(self.layout, words(right="Confirm")))
        self.assertIsNone(recognize(self.layout, words(left="Ignore", right="Teleport")))
        # A failed reading must never be repaired by guessing which word
        # was split or by accepting a lookalike in the right position.
        row = words("Your Adventure in Iron Pine Peak awaits!")
        row[:1] = [Word("Tele", 156, 134, 23, 10), Word("polt", 181, 136, 24, 10)]
        self.assertIsNone(recognize(self.layout, row))
        self.assertIsNone(recognize(self.layout, words(left="Telepart")))
        for changed in (dict(x=95), dict(x=250), dict(w=0), dict(y=107), dict(y=163)):
            row = words()
            row[0] = replace(row[0], **changed)
            self.assertIsNone(recognize(self.layout, row))

    def test_gold_ink_separates_from_button_glare_at_both_observed_heights(self):
        # The same lettering appeared three pixels higher on another
        # outbound offer. At that height OCR split the word on a noisy edge.
        _, _, width, height = self.layout.question
        for y in (134, 137):
            with self.subTest(y=y):
                patch = bytearray(width*height)
                start = width*y+156
                patch[start:start+6] = bytes([110, 149, 154, 168, 183, 206])
                scale, image = _pixels(self.layout, patch)
                first = 8+(width*y*scale+156)*scale
                values = image[first:first+6*scale:scale]
                self.assertEqual(values[:3], b"\xff"*3)  # Suppress the bevel.
                self.assertTrue(80 <= values[3] <= 170)  # Retain antialiasing.
                self.assertEqual(values[4:], b"\x00"*2)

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
        self.assertEqual(recognize(layout, scaled).point, (left+300, top+220))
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

    def test_hover_filters_the_lit_bevel_only_at_the_original_positive_label(self):
        before, hover, _ = highlight()
        offer = recognize(self.layout, words())
        self.assertFalse(offer.still_visible(before, hover))
        scale, image = _pixels(self.layout, hover, hover=offer.words[-2])
        _, baseline = _pixels(self.layout, hover)
        def pixel(x, y):
            return image[8+(y*520*scale+x)*scale]
        self.assertEqual(pixel(148, 134), 255)  # Upper bevel.
        self.assertEqual(pixel(148, 152), 255)  # Lower bevel.
        self.assertEqual(pixel(148, 140), 255)  # Teal background.
        self.assertEqual(pixel(149, 140), 0)    # Bright text.
        self.assertEqual(pixel(145, 135), 0)    # Enlarged to the left.
        self.assertEqual(pixel(201, 150), 0)    # Descender.
        self.assertEqual(image[:8+120*scale*520*scale], baseline[:8+120*scale*520*scale])
        for row in range(120*scale, 174*scale):
            start = 8+row*520*scale+260*scale
            self.assertEqual(image[start:start+260*scale], baseline[start:start+260*scale])

    def test_pulsing_side_bevel_is_outside_every_possible_highlight(self):
        # In the observed 49-pixel label, an unrelated 19x3 streak began
        # 24 pixels left of Teleport. At some phases OCR read it as an
        # extra word. Preserve all possible enlarged lettering, including
        # a two-unit center shift, without teaching OCR to skip extra words.
        for ratio in (1., 1.5, 2.):
            with self.subTest(scale=ratio):
                layout = replace(self.layout, scale=ratio)
                _, _, width, height = layout.question
                word = Word("Teleport", *(round(n*ratio) for n in (156, 137, 49, 12)))
                data = bytearray(width*height)
                start = word.y*width
                data[start:start+width//2] = bytes([251])*(width//2)
                scale, image = _pixels(layout, data, hover=word)
                first = 8+start*scale*scale
                row = image[first:first+width*scale//2:scale]
                # 49 -> at most 59 pixels. Rounding odd/even widths
                # must not crop either end of a valid text bounding box.
                cap = -(-word.w*6//5)
                dx = round(2*ratio)
                left = word.center[0]-dx-cap//2
                right = word.center[0]+dx+(cap+1)//2
                self.assertEqual(row[:left], bytes([255])*left)
                self.assertEqual(row[left:right], bytes(right-left))
                self.assertEqual(row[right:], bytes([255])*(len(row)-right))

        for streak in ("=", "e"):
            extra = Word(streak, 126, 135, 16, 3)
            self.assertIsNone(recognize(self.layout, words()+[extra]))

    def test_glow_changes_do_not_replace_the_white_glyph_mask(self):
        # Preserve the letter cores while a band of weaker glare pulses
        # in the same box. It must neither invalidate the real letters
        # nor be enough for a missing or severely clipped label to pass.
        _, lit, active = highlight()
        original = recognize(self.layout, words())
        offer = original.confirm_hover(recognize(self.layout, active))
        button = offer.words[-2]
        glare = bytearray(lit)
        missing = bytearray(lit)
        for y in range(button.y, button.y+button.h):
            start = y*520+button.x
            if y < button.y+4:
                glare[start:start+button.w:2] = bytes([225])*(button.w//2)
            missing[start:start+button.w] = bytes([165])*button.w
        self.assertTrue(offer.still_visible(lit, glare))
        self.assertTrue(offer.still_visible(glare, lit))
        self.assertFalse(offer.still_visible(glare, missing))
        # A handful of stray bright points must not qualify as letters.
        missing[start:start+5] = bytes([251])*5
        self.assertFalse(offer.still_visible(missing, missing))
        scale, img = _pixels(self.layout, glare, hover=original.words[-2])
        first = 8+(button.y*520*scale+button.x)*scale
        self.assertEqual(img[first:first+2*scale:scale], bytes([255, 0]))

    def test_hover_can_only_confirm_the_original_hotspot(self):
        before, hover, active = highlight()
        original = recognize(self.layout, words())
        resolved = original.confirm_hover(recognize(self.layout, active))
        self.assertEqual(resolved.point, original.point)
        self.assertTrue(resolved.still_visible(hover, hover))
        self.assertFalse(resolved.still_visible(hover, before))
        # Even a valid *different* IA, a shifted control or a new layout
        # must not create a fresh click point under the original offer.
        for other in (words("Your Adventure in Morban awaits!"), words(left="Return"),
                      [replace(active[0], x=135), *active[1:]],
                      [replace(active[0], w=54), *active[1:]],
                      [active[0], replace(active[1], x=328), *active[2:]]):
            self.assertIsNone(original.confirm_hover(recognize(self.layout, other)))
        self.assertIsNone(original.confirm_hover(recognize(replace(self.layout, x=1), active)))
