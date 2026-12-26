"""Independent fixtures for the opt-in RIFT Taxi UI link.

Build the same 52 by 4 RGB cells a RIFT frame displays, including its
checksum. No native calls, screenshots, local files or active game needed.
"""
from __future__ import annotations

import unittest

from rift_taxi.ia.link import Frame, InvalidFrame, Kind, Source, checksum, fingerprint, read_grid


def example(*, action=2):
    """A fresh kill quest, player at a known coordinate facing one selected NPC."""
    packet = bytearray(b"\xe4\x2f\x98")
    packet.append(1)
    for value, size in [(51, 2), (84416, 3), (fingerprint("Demo@World"), 4),
                        (72, 4), (111, 4), (222, 4), (333, 4), (444, 4), (0, 4)]:
        packet.extend(value.to_bytes(size, "big"))
    for value in [17.5, -9.25, 3, 25, -9.25, 14]:
        packet.extend(round(value * 64).to_bytes(3, "big", signed=True))
    packet.extend([92, 89, 1, 3, action, 2, 35])
    for value in (1, 6, 22, 17):
        packet.extend(value.to_bytes(2, "big"))
    packet.extend([0, 40, 5, 4, 5, 6])
    return bytes(packet) + checksum(packet)


def cells(data):
    bits = "".join(f"{byte:08b}" for byte in data)
    return [tuple(215 if digit == "1" else 5 for digit in bits[i:i+3])
            for i in range(0, len(bits), 3)]


class LinkTests(unittest.TestCase):
    def test_decimal_coordinates_and_eligibility(self):
        data = example()
        self.assertEqual(len(data), 78)
        frame = Frame.decode(data)
        self.assertEqual(frame.quest, 222)
        self.assertEqual(frame.kind, Kind.KILL)
        self.assertEqual(frame.source, Source.OBJECTIVE)
        self.assertEqual(frame.position, (17.5, -9.25, 3))
        self.assertEqual(frame.destination, (25, -9.25, 14))
        self.assertTrue(frame.combat and frame.bound)
        self.assertEqual((frame.done, frame.total, frame.hits, frame.named_hits), (1, 6, 22, 17))
        self.assertEqual((frame.hover, frame.action, frame.epoch), (2, 2, 0x040506))

    def test_another_objective_does_not_change_the_current_kind_or_action(self):
        # A fresh check needs to know about other journal rows, while a
        # driver already in the field must still be able to finish them.
        data = bytearray(example()[:-2])
        data[62:64] = bytes(2)
        self.assertIs(Frame.decode(data+checksum(data)).other_objectives_clear, True)
        data[57] |= 128
        seen = read_grid(cells(data+checksum(data)))
        self.assertIs(seen.other_objectives_clear, False)
        self.assertEqual((seen.kind, seen.done, seen.action), (Kind.KILL, 0, 2))
        # Old grids lack this observation. Never interpret previously
        # invalid legacy kind values as valid modern packets.
        data[2] = 151
        with self.assertRaises(InvalidFrame):
            Frame.decode(data+checksum(data))
        data[57] = 1
        self.assertIsNone(Frame.decode(data+checksum(data)).other_objectives_clear)

    def test_each_corrupt_byte_and_unsupported_command_refused(self):
        data = example()
        for i in range(len(data)):
            corrupt = bytearray(data)
            corrupt[i] ^= 0x40
            with self.assertRaises(InvalidFrame, msg=str(i)):
                Frame.decode(corrupt)
        for action in [5, 7, 8, 200]:
            with self.assertRaises(InvalidFrame):
                Frame.decode(example(action=action))

    def test_reach_edges_are_never_buttons_or_arbitrary_range_overrides(self):
        # Unrounded coordinates determine which side of the spell range
        # we are on. Neither alternate observation may authorize a cast.
        from rift_taxi.ia.navigation import Move
        from rift_taxi.ia.policy import Pilot

        def edge(code, dx, source=3, controls=5):
            data = bytearray(example(action=code)[:-2])
            data[3], data[58], data[61], data[72] = 0, source, 6, controls
            for offset, value in zip((46, 49, 52), (17.5+dx, -9.25, 3)):
                data[offset:offset+3] = round(value*64).to_bytes(3, "big", signed=True)
            return Frame.decode(data+checksum(data))

        short = edge(64, 6.)
        waiting = edge(128, 6.+1/64)
        self.assertEqual((short.action, waiting.action, short.reach, waiting.reach), (0, 0, 6, 6))
        self.assertIsInstance(Pilot().choose(short, 1.), Move)
        self.assertIsNone(Pilot().choose(waiting, 1.))
        for args in ((64, 5.9), (64, 6.2), (128, 5.99), (128, 7.5), (65, 6.),
                     (64, 6., 1), (64, 6., 3, 0)):
            with self.subTest(args=args), self.assertRaises(InvalidFrame):
                edge(*args)

    def test_interact_is_distinct_from_hostile_and_never_reinterprets_old_layout(self):
        data = bytearray(example(action=8)[:-2])
        data[3], data[57], data[58], data[60], data[61] = 0, 3, 6, 8, 3
        self.assertEqual(Frame.decode(data + checksum(data)).source, Source.INTERACTION)
        for index, value in [(2, 149), (3, 1), (57, 1), (58, 4), (59, 1)]:
            bad = data.copy()
            bad[index] = value
            with self.assertRaises(InvalidFrame, msg=str(index)):
                Frame.decode(bad + checksum(bad))

    def test_named_interaction_flag_is_not_inferred_from_weapon_range(self):
        data = bytearray(example(action=0)[:-2])
        data[3], data[57], data[58], data[61], data[72] = 0, 3, 1, 3, 133
        self.assertTrue(Frame.decode(data + checksum(data)).named_interaction)
        for position, value in ((57, 1), (61, 35), (58, 3), (58, 4), (58, 5)):
            bad = data.copy()
            bad[position] = value
            with self.assertRaises(InvalidFrame):
                Frame.decode(bad + checksum(bad))
        data[72] = 5
        self.assertFalse(Frame.decode(data + checksum(data)).named_interaction)

    def test_grid_order_and_uncertain_colors(self):
        data = example()
        grid = cells(data)
        self.assertEqual(read_grid(grid), Frame.decode(data))
        grid[29] = (102, 0, 20)
        with self.assertRaises(InvalidFrame):
            read_grid(grid)
        with self.assertRaises(InvalidFrame):
            read_grid(grid[:-1])

    def test_moving_guide_requires_explicit_escort_without_target_control(self):
        data = bytearray(example(action=0)[:-2])
        data[3], data[57], data[58], data[72] = 0, 4, 2, 37
        self.assertTrue(Frame.decode(data + checksum(data)).following)
        for offset, value in ((57, 2), (58, 1), (58, 4), (72, 39), (72, 64), (3, 1)):
            bad = data.copy()
            bad[offset] = value
            with self.assertRaises(InvalidFrame):
                Frame.decode(bad + checksum(bad))

    def test_new_controls_require_distinct_evidence_even_with_a_valid_checksum(self):
        heal = bytearray(example(action=9)[:-2])
        heal[55], heal[60], heal[72] = 30, 9, 13
        self.assertTrue(Frame.decode(heal + checksum(heal)).recovery_ready)
        # A second readiness bit may coexist only with a ready attack
        # while an injured player remains able to defend in combat.
        both = bytearray(example()[:-2])
        both[55], both[72] = 44, 77
        self.assertTrue(Frame.decode(both + checksum(both)).recovery_ready)
        for index, value in [(3, 0), (3, 3), (55, 33), (55, 65), (59, 0), (59, 9), (72, 69)]:
            bad = both.copy()
            bad[index] = value
            with self.assertRaises(InvalidFrame):
                Frame.decode(bad + checksum(bad))
        tool = bytearray(example(action=10)[:-2])
        tool[3], tool[56], tool[57], tool[58], tool[60], tool[71], tool[72] = 0, 0, 8, 1, 10, 0, 16
        tool[29:33] = bytes(4)
        tool[46:55] = tool[37:46]
        self.assertTrue(Frame.decode(tool + checksum(tool)).placement_ready)
        for packet, bad in [(heal, [(55, 55), (55, 0), (72, 5), (3, 3), (2, 150)]),
                            (tool, [(29, 1), (3, 1), (3, 128), (57, 3), (72, 0), (71, 9),
                                    (55, 40), (58, 0), (47, 11), (2, 150)])]:
            for i, value in bad:
                changed = packet.copy()
                changed[i] = value
                with self.assertRaises(InvalidFrame, msg=str(i)):
                    Frame.decode(changed + checksum(changed))
