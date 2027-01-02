"""English Hammerknell Intrepid assignments for offline practice and journal review.

These are recognition rules for labels seen in the field, including secondary
lines checked against the corresponding public quest pages. They have no
positions, fixed counts, pointers or input authority. Never consult this table
every frame. Resolve on assignment/slot change, then bind a fresh occurrence,
unit or prop independently. See docs/IA_HAMMERKNELL.md for scope and sources.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .link import Kind


@dataclass(frozen=True)
class Line:
    """One tracker slot. Multiple names in a slot are conjunctive.

    For an unnamed wave the name is a role, requiring a separate wave
    association. A supply, rescue or destroy verb alone cannot tell us
    whether there is a targetable unit, quest action, or world object.
    Kind describes the objective when known. Tracker-only lines have
    no names, even when the instruction clearly identifies a hunt.
    """
    instruction: str
    names: tuple[str, ...]
    room: str
    kind: Kind
    item: str = ""
    boss: bool = False
    landing: bool = False


@dataclass(frozen=True)
class Case:
    """A room or instruction variant, independent of occurrence and order."""
    title: str
    room: str
    lines: tuple[Line, ...]


_HALL = "Great Hall"
_THRONE = "Throne of the Rune King"
_HARBOR = "Stoneborn Harbor"
_MASON = "Mason's Corridor"
_MAUSOLEUM = "Mausoleum"
_LIBRARY = "Library of the Runemasters"
_KNOWLEDGE = "Halls of Knowledge"
_SHAPING = "Halls of Shaping"
_INGENUITY = "Halls of Ingenuity"
_QUARRY = "Boundless Quarry"
_FOUNDRY = "Construct Foundry"


def _boss(title: str, room: str, *, verb="Kill", prep="in", partner="") -> Case:
    names = (title, partner) if partner else (title,)
    label = f"{verb} {' and '.join(names)} {prep} the {room}"
    return Case(title, room, (Line(label, names, room, Kind.KILL, boss=True),))


def _hunt(title: str, *groups: str) -> Case:
    # Plural labels and singular candidates are intentionally separate.
    # Never stem named bosses or silently use the quest title as a target.
    def line(group: str):
        name, _, suffix = group.partition("|")
        plural = suffix or name+"s"
        return Line("Kill "+plural, (name,), "", Kind.KILL)
    return Case(title, "", tuple(line(n) for n in groups))


def _one(title: str, room: str, verb: str, name: str, kind=Kind.PROP, item="") -> Case:
    return Case(title, room, (Line(verb.format(room=room), (name,), room, kind, item),))


def _wave(prefix: str, room: str) -> Case:
    return _one(prefix+": The "+room, room, "Defend the {room} from the Planar Invaders",
                "Planar Invader", Kind.DEFEND)


_HEART = "Corrupted Heart of the Mountain|Corrupted Hearts of the Mountain"
_BARREL = "Explosive Barrel"
CASES = (
    _boss("Murdantix", _HALL),
    _boss("Valeri Prime", _HALL),
    _boss("Soulrender Zilas", _MASON),
    _boss("Matron Zamira", _KNOWLEDGE),
    # Single named encounter without a numeric counter. Retain the article
    # in the tracker, never in the candidate name. The model's boss flag
    # makes this a single defeat, and says nothing about reward eligibility.
    Case("Painstalker Broodmother", _KNOWLEDGE, (
        Line("Kill the Painstalker Broodmother in the Halls of Knowledge",
             ("Painstalker Broodmother",), _KNOWLEDGE, Kind.KILL, boss=True),
    )),
    _boss("Sicaron", _MAUSOLEUM),
    _boss("Estrode", "Chamber of Runebinding"),
    _boss("Grugonim", _QUARRY),
    _boss("Rune King Molinar", _THRONE, partner="Prince Dollin"),
    _boss("Inwar Darktide", "Ramparts", prep="on"),
    _boss("Akylios", _HARBOR, verb="Defeat"),
    Case("Inquisitor Garau", _FOUNDRY, (
        Line("Kill the Infused Crawlers in the Construct Foundry", ("Infused Crawler",), _FOUNDRY, Kind.KILL),
        Line("Kill the Awakened Constructs", ("Awakened Construct",), _FOUNDRY, Kind.KILL),
        Line("Kill Inquisitor Garau", ("Inquisitor Garau",), _FOUNDRY, Kind.KILL, boss=True),
    )),
    _hunt("Abyssal Darktide Cultists", "Abyssal Darktide Minion", "Cruel Cephalord"),
    # One completed quest's firstStage supplies this separate variant.
    # Its title is identical to the version that actually requests Minions.
    _hunt("Abyssal Darktide Cultists", "Abyssal Darktide Cultist", "Cruel Cephalord"),
    _hunt("Abyssal Darktide Minions", "Abyssal Darktide Minion", "Cruel Cephalord"),
    _hunt("Acidic Oozes", "Acidic Ooze", "Flowing Corruption"),
    _hunt("Beguiling Shards", "Beguiling Shard", _HEART),
    _hunt("Corpse Harvester", "Corpse Harvester", "Bone Weaver"),
    _hunt("Cursed Dwarves of Hammerknell", "Cursed Dwarf of Hammerknell|Cursed Dwarves of Hammerknell",
          "Corrupted Hammerlord"),
    _hunt("Deep Mistwalkers", "Deep Mistwalker", "Sulfuric Mistwalker"),
    _hunt("Deepstruck Umbrals", "Deepstruck Umbral"),
    _hunt("Fleshknit Abominations", "Fleshknit Abomination", "Hulking Abomination"),
    _hunt("Living Quarry Embers", "Living Quarry Ember", _HEART),
    _hunt("Risen Minions of Death in Hammerknell", "Risen Minion of Death|Risen Minions of Death in Hammerknell",
          "Runebone Commander"),
    _hunt("Runebroken Golems", "Runebroken Golem", "Shadebound Golem"),
    _hunt("Runeburst Shades", "Runeburst Shade", "Dominating Ghoul"),
    _hunt("Runeburst Umbrals", "Runeburst Umbral", "Deepstruck Umbral"),
    _hunt("Runevoid Constructs", "Runevoid Construct", "Runevoid Tormentor"),
    _hunt("Runevoid Tormentors", "Runevoid Tormentor"),
    _hunt("Shadebound Golems", "Shadebound Golem"),
    _hunt("Tomb Scavengers", "Tomb Scavenger", "Crypt Overseer"),
    _hunt("Tormented Runekeepers", "Tormented Runekeeper"),
    _wave("Abyssal Assault", _INGENUITY),
    _wave("Onslaught of Death", _HALL),
    _wave("Onslaught of Death", _SHAPING),
    _one("A Light to Read By", _LIBRARY, "Light Dwarven Lanterns in the {room}", "Dwarven Lantern"),
    # The visible instruction establishes the egg objective. Treat the
    # singular prop as a practice fixture pending a verified interaction.
    _one("An End to the Pain", _KNOWLEDGE, "Destroy Painstalker Drake eggs in the {room}",
         "Painstalker Drake Egg"),
    _one("Barrel Bashers", _INGENUITY, "Smash open the Tainted Kegs of Hammerknell Ale in the {room}",
         "Tainted Keg of Hammerknell Ale"),
    _one("Cleansing the Halls of Hammerknell", _HALL, "Cleanse the Taint of Evil from the {room}",
         "Taint of Evil", Kind.USE),
    _one("Corrupted Rune Vessels", _MASON, "Smash Corrupted Rune Vessels in the {room}", "Corrupted Rune Vessel"),
    *(_one("Countering the Countermeasures", room, "Disable the Defensive Weaponry Controls in the {room}",
           "Defensive Weaponry Controls", Kind.OPERATE) for room in (_HALL, _THRONE)),
    Case("Dark Idolatry", _MAUSOLEUM, (
        Line("Collect an Explosive Barrel", (_BARREL,), _MAUSOLEUM, Kind.COLLECT, _BARREL),
        Line("Use Explosive Barrels to blowup Death Icons in the Mausoleum", ("Death Icon",),
             _MAUSOLEUM, Kind.USE, _BARREL),
    )),
    _one("Echolocation Mining", _QUARRY, "Collect Deep Ore Samples from Enraged Quarry Embers in the {room}",
         "Enraged Quarry Ember", Kind.KILL, "Deep Ore Sample"),
    _one("Herbicidal Tendencies", _INGENUITY, "Burn away the overgrowth in the {room}", "Overgrowth", Kind.USE),
    *(_one("Lost Treasures of Hammerknell", room, "Collect Lost Treasure in the {room}", "Lost Treasure")
      for room in (_HALL, _THRONE)),
    _one("Not Entirely Stable", _QUARRY, "Repair the Runic Stabilizers in the {room}",
         "Runic Stabilizer", Kind.OPERATE),
    *(_one("Reclamation of Lost Souls", room, "Recover Lost Souls of the dwarves in the {room}",
           "Lost Soul", Kind.USE) for room in (_MAUSOLEUM, _SHAPING)),
    _one("Rescuing the Runeguard", _HALL, "Revive and rescue members of the Runeguard in the {room}",
         "Runeguard", Kind.USE),
    _one("Restored Glory", "", "Restore the Desecrated Monuments of Hammerknell to their former glory",
         "Desecrated Monument", Kind.OPERATE),
    _one("Revoking the Abyssal Claim", _HARBOR, "Destroy the Abyssal Totems defiling the {room}", "Abyssal Totem"),
    _one("Some Disassembly Required", _INGENUITY, "Sabotage deactivated Golems in the {room}",
         "Deactivated Golem", Kind.OPERATE),
    _one("They Don't Make Them Like This Anymore!", _THRONE,
         "Recover Lost Weapons and deliver them to the Runeguard staging area in the {room}",
         "Lost Weapon", Kind.COLLECT, "Lost Weapon"),
    _one("Tome Raider", _LIBRARY, "Recover Tomes of Lost Knowledge in the {room}", "Tome of Lost Knowledge"),
    _one("Unholy Growths", _SHAPING, "Destroy Death Spines in the {room}", "Death Spine"),
    _one("Unholy Growths", _LIBRARY, "Destroy Death Spines in the {room}", "Death Spine"),
    # Append the new Intrepid cases so earlier synthetic practice keys
    # keep their indices. Evidence for these comes from the tracker and
    # the matching quest slots, not the raid's list of encounters.
    _boss("Vladmal Prime", _QUARRY, verb="Defeat"),
    Case("Burning Cognizance", _KNOWLEDGE, (
        Line("Defeat the Burning Cognizance in the Halls of Knowledge",
             ("Burning Cognizance",), _KNOWLEDGE, Kind.KILL, boss=True),
    )),
    _hunt("Ebon Runewings", "Ebon Runewing"),
    # The live label does not say how the ore is exposed. Rehearse only
    # the case where a matching ore prop was positively identified.
    _one("More Than Mere Rocks", _QUARRY, "Recover Rich Ore in the {room}", "Rich Ore"),
    _one("Barrel Bashers", _MASON, "Smash open the Tainted Kegs of Hammerknell Ale in the {room}",
         "Tainted Keg of Hammerknell Ale"),
    _one("Some Disassembly Required", _MASON, "Sabotage deactivated Golems in the {room}",
         "Deactivated Golem", Kind.OPERATE),
    _one("Abyssal Assault: Stoneborn Harbor", _HARBOR, "Defend {room} from the Planar Invaders",
         "Planar Invader", Kind.DEFEND),
    _wave("Onslaught of Death", _LIBRARY),
    Case("You Don't Want to Know What's in the Box", _HARBOR, (
        Line("Collect an Explosive Barrel", (_BARREL,), _HARBOR, Kind.COLLECT, _BARREL),
        Line("Use Explosive Barrels to blowup otherworldly supply crates in the Stoneborn Harbor",
             ("Otherworldly Supply Crate",), _HARBOR, Kind.USE, _BARREL),
    )),
    # Jumping has no equivalent action on the live link. It needs a
    # separate model of a landing over an identified nest, never a click.
    Case("Bug Stompers", _MAUSOLEUM, (
        Line("Crush all the Creep Eggs by jumping on the nests in the Mausoleum",
             ("Creep Egg Nest",), _MAUSOLEUM, Kind.TRAVEL, landing=True),
    )),
    _one("Corrupted Rune Vessels", _THRONE, "Smash Corrupted Rune Vessels in the {room}", "Corrupted Rune Vessel"),
)

# The January 2 town journals establish these instructions without
# identifying selectable targets. Keep them in the recognition index
# only. CASES drives the simulator and supplies stable synthetic keys.
_TRACKER_ONLY = (
    # A visible action icon gives no target name or verified tool behavior.
    Case("Bonfire of Forbidden Works", _KNOWLEDGE, (
        Line("Burn piles of books in the Halls of Knowledge", (), _KNOWLEDGE, Kind.UNKNOWN),
    )),
    # The counter advanced from 0/8 to 7/8 in town. Do not inherit
    # Murdantix's boss flag or room, or stem the plural into a unit name.
    Case("Spawns of Murdantix", "", (
        Line("Kill Spawns of Murdantix", (), "", Kind.KILL),
    )),
)


def _index():
    # Two variants can share a secondary slot. They must agree on its
    # semantics, or the recognizer cannot resolve it from this evidence.
    result = {}
    for case in CASES + _TRACKER_ONLY:
        for i, line in enumerate(case.lines, 1):
            if result.setdefault((case.title, i, line.instruction), line) != line:
                raise ValueError("ambiguous Hammerknell objective")
    return result


_LABELS = _index()
_COUNT = re.compile(r" (?:#/#|([0-9]{1,5})/([0-9]{1,5}))$")


def resolve(title: str, slot: int, label: str) -> Line | None:
    """Recognize a line, including archived #/# with unknown progress.

    Empty names mean recognition only, even for Kind.KILL. A match
    never supplies a missing count or authorizes a transition. Use the
    original slot and full quest key when comparing separate observations.
    """
    if (type(title) is not str or type(slot) is not int or slot < 1 or type(label) is not str
            or not 0 < len(label) <= 256 or not 0 < len(title) <= 256):
        return None
    label = " ".join(label.split())
    if counter := _COUNT.search(label):
        if counter[1] is not None and (int(counter[2]) == 0 or int(counter[1]) > int(counter[2])):
            return None
        label = label[:counter.start()]
    return _LABELS.get((title, slot, label))
