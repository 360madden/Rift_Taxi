"""Stable IA journal identity for private, offline discovery evidence.

Keep the full keys from a local journal. Use the small visible tags only
to check agreement with a particular link frame. No game access, database
installation or participation in the controller's input decisions.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .link import Frame, fingerprint


@dataclass(frozen=True)
class Stage:
    """One objective within one quest variant. Progress is not a new stage.

    Mirror the Lua grid's fraction normalization, leaving case, punctuation,
    spaces and the required total intact. Preserve sparse keys as supplied.
    Two variants can have an identical title, noun, total and location.
    """

    zone: str
    quest: str
    slot: int | str
    label: str
    total: int | None

    def __post_init__(self):
        if (not isinstance(self.zone, str) or not re.fullmatch(r"z[\da-fA-F]{16}", self.zone, re.ASCII)
                or not isinstance(self.quest, str) or not re.fullmatch(r"q[\da-fA-F]{16}", self.quest, re.ASCII)
                or not (type(self.slot) is int or isinstance(self.slot, str) and 0 < len(self.slot) <= 64)
                or not isinstance(self.label, str) or not self.label.strip() or len(self.label) > 1024
                or self.total is not None and (type(self.total) is not int or not 0 < self.total < 65535)):
            raise ValueError("invalid IA stage")
        normalized = re.sub(r"\d+\s*/\s*\d+", "#/#", self.label, flags=re.ASCII)
        object.__setattr__(self, "label", normalized)

    def fits(self, frame: Frame) -> bool:
        """Check all live tags. This correlation is neither unique nor an action grant."""
        return (frame.zone == fingerprint(self.zone) and frame.quest == fingerprint(self.quest)
                and frame.total == self.total
                and frame.objective == fingerprint(f"{self.slot}/{self.label}"))

    @property
    def public_id(self) -> int:
        """Signed prefix for cross-checking public catalogs, never a primary key."""
        return int.from_bytes(bytes.fromhex(self.quest[1:9]), "big", signed=True)
