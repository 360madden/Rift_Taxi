"""Offline per-objective arbitration, independent of the simulator.

A marker, a static placement and a historical name are search hints. The
bounded candidate list below represents *current*, slot-specific evidence
after discovery. It deliberately has no way to select from a zone roster.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from .credit import Binding
from .hammerknell import resolve
from .link import Kind, Point


@dataclass(frozen=True)
class Board:
    """Current assignment plus separately verified inventory and authority."""
    binding: Binding
    title: str
    slot: int
    label: str
    done: int | None = None
    total: int | None = None
    defeated: tuple[str, ...] = ()
    item: str = ""
    grant: bool = False
    corpse: int | None = None
    in_instance: bool = True
    passive: bool = False
    wave: tuple[int, ...] = ()
    mode: str = "Intrepid"


@dataclass(frozen=True)
class Candidate:
    """An occurrence-local token can refer to a unit or a verified prop.

    Eligibility includes current objective association and room. The model
    can supply a hover-only token for a non-unit. Such a token cannot be
    turned into an optical-link unit ID.
    """
    binding: Binding
    slot: int
    token: int
    name: str
    kind: Kind
    point: Point
    hostile: bool = False
    alive: bool = True
    player: bool = False
    eligible: bool = True
    fresh: bool = True
    hover: bool = False
    lootable: bool = False
    tooltip: tuple[str, str] | None = None

    def current(self, board: Board) -> bool:
        return (self.binding == board.binding and self.slot == board.slot and self.fresh and self.eligible
                and not self.player and type(self.token) is int and self.token > 0
                and len(self.point) == 3 and all(math.isfinite(n) for n in self.point))


def decide(board: Board, ranked: tuple[Candidate, ...]) -> Candidate | None:
    """Take the first qualified candidate in local route order, or abstain.

    Resolve compound tasks on every observed phase change. Inventory,
    tool grants, dead targets and loot ownership come from observations,
    never from an attempt to interact. Missing or ambiguous data stops
    the action while still allowing a separate passive completion event.
    """
    if (board.passive is not False or board.in_instance is not True or board.mode != "Intrepid"
            or board.binding.zone not in ("Hammerknell Fortress", "z3EF52F80EB92ABA8")
            or not 1 <= len(ranked) <= 32
            or len({c.token for c in ranked}) != len(ranked)):
        return None
    if board.done is not None or board.total is not None:
        if type(board.done) is not int or type(board.total) is not int or not 0 <= board.done < board.total:
            return None
    line = resolve(board.title, board.slot, board.label)
    # No selectable token represents a landing on a nest. Keep unknown
    # mechanisms away from both the hover and unit paths.
    if not line or line.landing or line.kind in (Kind.UNKNOWN, Kind.TRAVEL):
        return None
    # Historical #/# and a live tracker with stale counts can be recognized
    # in a report. Neither is current authority for an action.
    label = " ".join(board.label.split())
    if label != line.instruction and label != f"{line.instruction} {board.done}/{board.total}":
        return None
    kind, names = line.kind, line.names
    if kind == Kind.USE and (not board.grant or (line.item and line.item != board.item)):
        return None
    if kind == Kind.COLLECT and board.item:
        if line.item != board.item or line.item != "Lost Weapon":
            return None
        kind, names = Kind.DELIVER, ("Runeguard staging area",)
    if kind == Kind.DEFEND and board.title == "Abyssal Assault: The Halls of Ingenuity":
        # Names seen alongside the Wardstone. A nearby foe or an unrelated
        # secondary event tracker is insufficient without wave membership.
        names = (*names, "Crocodilian Assailant", "Abyssal Spellblade", "Abyssal Spellweaver")
    if board.corpse is not None:
        if kind != Kind.KILL or not line.item:
            return None
        kind = Kind.LOOT
    for c in ranked:
        if not c.current(board) or c.name in board.defeated:
            continue
        expected = line.instruction if board.done is None else f"{line.instruction} {board.done}/{board.total}"
        if c.tooltip is not None and c.tooltip != (board.title, expected):
            continue
        # A differently named Warblade was observed with both the exact
        # Cultists objective and live progress. Never widen the Minions
        # variant or treat an old tooltip as permission to attack.
        if (board.title == "Abyssal Darktide Cultists" and line.instruction == "Kill Abyssal Darktide Cultists"
                and board.done is not None and c.tooltip is not None and c.name == "Darktide Warblade"
                and c.kind == Kind.KILL and c.alive and c.hostile and not c.hover):
            return c
        if (kind == Kind.COLLECT and line.item == "Explosive Barrel" and c.kind == Kind.PROP
                and c.hover and c.alive and not c.hostile and c.name in ("Explosive Barrel", "Explosive Barrels")):
            return c
        if c.kind != kind or c.name not in names or (kind == Kind.DEFEND and c.token not in board.wave):
            continue
        if kind == Kind.LOOT:
            if c.token == board.corpse and c.lootable and not (c.alive or c.hostile or c.hover):
                return c
        elif kind in (Kind.KILL, Kind.DEFEND):
            if c.alive and c.hostile and not c.hover:
                return c
        elif c.alive and not c.hostile and (kind == Kind.PROP) == c.hover:
            return c
    return None


def verify_prop(board: Board, previous: Candidate | None, now: Candidate, feet: Point, elapsed: float) -> bool:
    """Two distinct fresh, matching tooltip samples. No click or unit selection."""
    return (now.kind == Kind.PROP and now.hover and previous == now and 0 < elapsed < .35
            and math.dist(now.point, feet) <= 3. and abs(now.point[1]-feet[1]) <= 1.25
            and decide(board, (now,)) is not None)


@dataclass(frozen=True)
class Cast:
    """Only an observed interruptible cast on a current enemy can be urgent."""
    binding: Binding
    token: int
    name: str
    interruptible: bool
    remaining: float

    def urgent(self, target: Candidate, *, distance: float, reach: float) -> bool:
        return (self.binding == target.binding and self.token == target.token and self.interruptible
                and target.kind == Kind.KILL and target.alive and target.hostile and not target.player
                and target.eligible and target.fresh and math.isfinite(reach) and 0 <= distance <= reach
                and math.isfinite(self.remaining) and self.remaining > 0
                and (target.name, self.name) == ("Akylios", "Devour"))
