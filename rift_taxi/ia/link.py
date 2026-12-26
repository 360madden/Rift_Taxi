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
import math
from typing import Iterable

# 0.7.8 also reports whether any sibling objective contradicts a
# fresh start. Retain 0.6.0 through 0.7.7 for previews and ordinary runs.
_LEGACY = b"\xe4\x2f\x97"
MAGIC = b"\xe4\x2f\x98"
_OTHER_UNCONFIRMED = 128  # High bit of the kind byte, never a control.
COLS, ROWS = 52, 4
LENGTH = 78
Point = tuple[float, float, float]

# The action byte normally holds zero or a ready button. These
# mutually exclusive observations replace zero only. Older
# readers reject them as unknown, never as a usable control.
_BEYOND = 64
_WITHIN = 128
_REFUSED = 192  # 0.7.6, explicit outOfRange despite sufficient nominal reach.
_GRID_ERROR = math.sqrt(3)/64  # two endpoints, half a grid step per axis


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
    TRAVEL = 7
    TOOL = 8
    # 0.7 adds explicit interaction phases. A kill-for-drops instruction
    # becomes LOOT only when the client observes an eligible corpse.
    COLLECT = 9
    DELIVER = 10
    LOOT = 11
    OPERATE = 12
    USE = 13
    UNVERIFIED_BAG = 14
    NEED_TOOL = 15
    NEED_ITEMS = 16
    NEED_LOOT = 17
    PROP = 18


_TASKS = (Kind.COLLECT, Kind.DELIVER, Kind.LOOT, Kind.OPERATE, Kind.USE, Kind.PROP)
_WAIT = {
    Kind.UNVERIFIED_BAG: "Cannot verify the quest bag contents.",
    Kind.NEED_TOOL: "No matching newly granted quest ability.",
    Kind.NEED_ITEMS: "Missing the required items for delivery.",
    Kind.NEED_LOOT: "Waiting for loot rights on a matching corpse.",
}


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
    range_edge: int = 0  # Older recordings have no precise edge observation.
    other_objectives_clear: bool | None = None  # Unknown on legacy grids.

    @property
    def range_refused(self) -> bool:
        """Client refused a ranged builder. This never indicates a ready slot."""
        return self.range_edge == _REFUSED

    @property
    def outside_reach(self) -> bool:
        """Only for a selected unit without a ready action. Never infers readiness."""
        if self.range_edge:
            return self.range_edge == _BEYOND
        return bool(self.destination and math.dist(self.position, self.destination) > self.reach > 0)

    def _valid_edge(self) -> bool:
        """Check the two rounding corrections and the separate refusal signal.

        Each coordinate is quantized at 1/64. The published maximum
        reach is a whole byte rounded down, so only an inside observation
        can also account for a fractional unit of learned range.
        """
        if not self.range_edge:
            return True
        if (self.action or not self.bound or not self.target or not self.target_health
                or not self.destination or not self.reach or not self.objective
                or not Source.OBJECTIVE <= self.source <= Source.ASSIST):
            return False
        gap = math.dist(self.position, self.destination)-self.reach
        if self.range_refused:
            return (self.source == Source.OBJECTIVE and self.kind == Kind.KILL
                    and not self.flags and self.health >= 55 and self.reach >= 12
                    and not (self.total and self.done is not None and self.done >= self.total)
                    and -.4*self.reach < gap <= 0.)
        return ((self.range_edge == _BEYOND and -_GRID_ERROR <= gap <= 0)
                or (self.range_edge == _WITHIN and 0 < gap <= 1.+_GRID_ERROR))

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

    @property
    def waiting_for(self) -> str | None:
        """Transient missing observations can clear on a later client sample."""
        return _WAIT.get(self.kind)

    @property
    def interaction_goal(self) -> bool:
        """An identified interaction may still lack a selectable unit."""
        return self.kind == Kind.INTERACT or self.kind in _TASKS

    @property
    def named_interaction(self) -> bool:
        """The journal names an interactable subject, not proof one is present."""
        return self.interaction_goal and self.reach == 3 and bool(self.controls & 128)

    @property
    def zero_health_interaction(self) -> bool:
        """LOOT requires zero health. PROP is a marked unit with no HP fields.

        The wire has a single zero value for both. The add-on must check
        distinct evidence before it publishes either kind.
        """
        return self.kind in (Kind.LOOT, Kind.PROP)

    @property
    def interaction_ready(self) -> bool:
        """Only LOOT may act on a corpse. USE requires the bound Quest button.

        The producer checks the actual loot owner or ability ID. Recheck
        the serialized source, geometry and mutually exclusive states here.
        Legacy rescue frames can lack the later named-interaction flag.
        """
        return (self.source == Source.INTERACTION and self.reach == 3 and self.bound
                and (self.kind == Kind.INTERACT or self.named_interaction)
                and bool(self.target and self.quest and self.objective)
                and not (self.combat or self.secure or self.casting or self.blocked)
                and (self.target_health == 0 if self.zero_health_interaction else self.target_health > 0)
                and (self.action == 10 and self.health >= 55 if self.kind == Kind.USE
                     else self.action == 8 and self.health >= 35)
                and self.destination is not None and math.dist(self.position, self.destination) <= 3.)

    @property
    def following(self) -> bool:
        """A distinct, verified friendly NPC position. Never a target request."""
        return bool(self.controls & 32)

    @property
    def recovery_ready(self) -> bool:
        """The add-on has matched a learned, available heal to its caster."""
        alternative = (self.controls & 64 and self.action in (1, 2, 3, 4, 6)
                       and self.combat and self.health >= 35)
        return (bool(self.action == 9 or alternative) and bool(self.controls & 8) and 0 < self.health < 55
                and not self.casting and bool(self.quest and self.objective))

    @property
    def placement_site(self) -> bool:
        """A point marker for the specific newly granted ability, never an area."""
        return (self.kind == Kind.TOOL and bool(self.controls & 16) and not self.target
                and self.source == Source.MARKER and self.destination is not None
                and self.destination[1] != 0 and self.radius <= 3 and self.health >= 55
                and not (self.combat or self.casting or self.secure))

    @property
    def placement_ready(self) -> bool:
        return (self.action == 10 and self.placement_site
                and math.dist(self.position, self.destination) <= 3.)

    @classmethod
    def decode(cls, data: bytes) -> Frame:
        """Reject even a correctly checksummed but contradictory action."""
        if len(data) != LENGTH or data[:3] not in (MAGIC, _LEGACY) or checksum(data[:-2]) != data[-2:]:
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

        raw_kind = data[57]
        clear = None
        if data[:3] == MAGIC:
            clear = not (raw_kind & _OTHER_UNCONFIRMED)
            raw_kind &= ~_OTHER_UNCONFIRMED
        try:
            kind, source = Kind(raw_kind), Source(data[58])
        except ValueError as exc:
            raise InvalidFrame("unknown quest or destination type") from exc
        edge = data[59] if data[59] in (_BEYOND, _WITHIN, _REFUSED) else 0
        result = cls(
            data[3], integer(4, 2), integer(6, 3),
            *(integer(i) for i in range(9, 37, 4)), point(37), point(46) if source else None,
            data[55], data[56], kind, source, 0 if edge else data[59], data[60], data[61],
            count(62), count(64), integer(66, 2), integer(68, 2),
            data[70], data[71], data[72], integer(73, 3), edge, clear,
        )
        return result.validated()

    def validated(self) -> Frame:
        """Apply the same action consistency checks to live and recorded frames."""
        kind, source = self.kind, self.source
        if (not all((self.actor, self.character, self.zone, self.epoch))
                or (self.other_objectives_clear is not None and type(self.other_objectives_clear) is not bool)
                or (self.other_objectives_clear is False and not self.objective)
                or self.health > 100 or self.target_health > 100
                or self.hover > 10 or self.action not in (0, 1, 2, 3, 4, 6, 8, 9, 10)
                or self.named_hits > self.hits
                or (self.controls & 128 and (not self.named_interaction or not self.objective
                    or source not in (Source.NONE, Source.MARKER, Source.NEARBY, Source.INTERACTION)
                    or self.action not in (0, 8, 9, 10)))
                or (kind in _TASKS and (not self.named_interaction
                    or (self.action in (8, 10) and not self.interaction_ready)
                    or (source == Source.INTERACTION and
                        self.zero_health_interaction != (self.target_health == 0))))
                or (kind in _WAIT and (not self.objective or source not in (Source.NONE, Source.MARKER)
                    or self.can_target or self.action not in (0, 9)))
                or (self.controls & 64 and (self.action == 9 or not self.recovery_ready))
                or (self.following and (kind != Kind.ESCORT or source != Source.NEARBY
                    or self.can_target or self.combat or self.action not in (0, 9)))
                or bool(self.controls & 16) != (kind == Kind.TOOL)
                or (self.controls & 24 and not self.objective)
                or (self.action == 9 and not self.recovery_ready)
                or (self.action == 10 and not (self.placement_ready or self.interaction_ready))
                or (self.done is not None and self.total and self.done > self.total)
                or bool(self.quest) != (kind != Kind.IDLE)
                or (0 < self.action < 9 and (not self.bound or not self.quest or not self.objective
                    or not self.target or source < Source.OBJECTIVE
                    or (not self.target_health and not self.zero_health_interaction)))
                or (source >= Source.OBJECTIVE and (not self.target or not self.quest))
                or (source == Source.INTERACTION and (not self.interaction_goal
                    or self.combat or self.reach != 3 or self.action not in (0, 8, 9, 10)))
                or (self.action == 8 and source != Source.INTERACTION)
                or not self._valid_edge()
                or (source and not self.objective)):
            raise InvalidFrame("contradictory Taxi status")
        return self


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
