"""Decode the visible RIFT Taxi add-on's 52 x 4 status grid.

The link is one-way. It exposes facts observed through public add-on APIs,
never key codes, OS coordinates, macro text or commands from another process.
A valid frame still needs independent OS identity, freshness and action checks.
The RGB thresholds deliberately leave a gap for overlays and color distortion.
No game, native libraries, screen capture or input in this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Iterable

# 0.5.1 moved the Target button to make room for Interact. Reject older
# grids outright, even if they have a valid checksum and the same length.
MAGIC = b"\xe4\x2f\x96"
COLS, ROWS = 52, 4
LENGTH = 78
Point = tuple[float, float, float]


class InvalidFrame(ValueError):
    """Absence, ambiguity or corruption cannot grant any authority to act."""


class Kind(IntEnum):
    IDLE = 0
    KILL = 1
    DEFEND = 2
    INTERACT = 3
    ESCORT = 4
    UNKNOWN = 5
    CONFIRM = 6


class Source(IntEnum):
    NONE = 0
    MARKER = 1
    NEARBY = 2
    OBJECTIVE = 3
    ATTACKER = 4
    ASSIST = 5
    INTERACTION = 6


def fingerprint(text: str) -> int:
    """Non-secret tag matching Lua's bounded, exactly representable arithmetic.

    Used for correlating player, zone, quest and NPC identifiers in one
    visible session. This is neither authentication nor an OS identity.
    """
    value = 17
    for byte in text.encode("utf-8"):
        value = (value * 257 + byte) % 4_294_967_291
    return value or 1


def checksum(data: bytes | bytearray) -> bytes:
    """Two running sums reject torn display updates and accidental bit errors."""
    first = second = 0
    for byte in data:
        first = (first + byte) % 255
        second = (second + first) % 255
    return bytes((first, second))


@dataclass(frozen=True)
class Frame:
    """One live add-on observation, RIFT X/Y/Z with vertical Y and 1/64 units."""

    flags: int
    sequence: int
    clock: int  # Client centiseconds modulo 2^24, unrelated to Python's monotonic epoch.
    character: int
    actor: int
    zone: int
    quest: int
    objective: int
    target: int
    completed: int
    position: Point
    destination: Point | None
    health: int
    target_health: int
    kind: Kind
    source: Source
    action: int
    hover: int
    reach: int
    done: int | None
    total: int | None
    hits: int
    named_hits: int
    finished: int
    radius: int
    controls: int
    epoch: int

    @property
    def combat(self) -> bool:
        return bool(self.flags & 1)

    @property
    def casting(self) -> bool:
        return bool(self.flags & 2)

    @property
    def blocked(self) -> bool:
        # AFK, PvP, ambiguous IA, service interaction or invalid health.
        return bool(self.flags & 0x7C)

    @property
    def secure(self) -> bool:
        return bool(self.flags & 128)

    @property
    def bound(self) -> bool:
        return bool(self.controls & 1)

    @property
    def can_target(self) -> bool:
        return bool(self.controls & 2)

    @property
    def can_stop(self) -> bool:
        return bool(self.controls & 4)

    @classmethod
    def decode(cls, data: bytes) -> Frame:
        """Reject even a correctly checksummed but contradictory action."""
        if len(data) != LENGTH or data[:3] != MAGIC or checksum(data[:-2]) != data[-2:]:
            raise InvalidFrame("missing or torn Taxi status grid")

        def integer(offset: int, size: int = 4) -> int:
            return int.from_bytes(data[offset:offset+size], "big")

        def point(start: int) -> Point:
            def coordinate(offset: int) -> float:
                return int.from_bytes(data[offset:offset+3], "big", signed=True) / 64
            return coordinate(start), coordinate(start+3), coordinate(start+6)

        def count(offset: int) -> int | None:
            number = integer(offset, 2)
            return None if number == 65535 else number

        try:
            kind, source = Kind(data[57]), Source(data[58])
        except ValueError as exc:
            raise InvalidFrame("unknown quest or destination type") from exc
        result = cls(
            data[3], integer(4, 2), integer(6, 3),
            *(integer(i) for i in range(9, 37, 4)), point(37), point(46) if source else None,
            data[55], data[56], kind, source, data[59], data[60], data[61],
            count(62), count(64), integer(66, 2), integer(68, 2),
            data[70], data[71], data[72], integer(73, 3),
        )
        if (not all((result.actor, result.character, result.zone, result.epoch))
                or result.health > 100 or result.target_health > 100
                or result.hover > 8 or result.action not in (0, 1, 2, 3, 4, 6, 8)
                or result.named_hits > result.hits or result.controls & ~7
                or (result.done is not None and result.total and result.done > result.total)
                or bool(result.quest) != (kind != Kind.IDLE)
                or (result.action and (not result.bound or not result.quest or not result.objective
                    or not result.target or source < Source.OBJECTIVE or not result.target_health))
                or (source >= Source.OBJECTIVE and (not result.target or not result.quest))
                or (source == Source.INTERACTION and (kind != Kind.INTERACT
                    or result.combat or result.reach != 3 or result.action not in (0, 8)))
                or (result.action == 8 and source != Source.INTERACTION)
                or (source and not result.objective)):
            raise InvalidFrame("contradictory Taxi status")
        return result


def read_grid(colors: Iterable[tuple[int, int, int]]) -> Frame:
    """Read one bit per RGB channel, left to right then top to bottom."""
    data = bytearray()
    word = bit_count = 0
    for rgb in colors:
        if len(rgb) != 3 or len(data) >= LENGTH:
            raise InvalidFrame("bad grid dimensions")
        for value in rgb:
            if not 0 <= value <= 255 or 65 < value < 155:
                raise InvalidFrame("ambiguous grid color")
            word = (word << 1) | int(value >= 155)
            bit_count += 1
            if bit_count == 8:
                data.append(word)
                word = bit_count = 0
    if bit_count:
        raise InvalidFrame("partial grid")
    return Frame.decode(bytes(data))
