"""Read and replay the build-1179 local player's owned Havok transform candidate.

The native decoder supplies a newly resolved self entity, its component table,
and bounded read/anchor callbacks on its existing read-only process handle.
No process discovery, inputs, executable calls, sibling imports or stored
session addresses are used. Each emitted XYZ is local research evidence.

The selector path comes from Taxi's 2026-12-06 position-writer-order resolve.py
(SHA-256 cf2625af58750addccb0fbb611807762b6692c7f3e5bca647e6db31260b904dc).
Proxy/listener, phantom/world membership and transform checks selectively adapt
the independently captured RiftWorld inspect_live_player_collision.py and
p0_player_phantom_pose.py layouts. The exact-build constructor/updater static
receipt SHA-256 is b59cdb30f2638e3e901e8baca777d544be558a8bc919675c39e5487b485a6a21.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import struct

from .ability_facing import is_proper_rotation

HAVOK_BUILD = "df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01"
_MOVEMENT_SELECTOR_RVA = 0x2F6A778
_WORLD_OWNER_RVA = 0x3373C58
_BINDING_FIELDS = ("entity", "movementComponent", "character", "proxy", "phantom", "world")


def _require(condition, error):
    if not condition:
        raise ValueError(error)


def _valid_address(value):
    return type(value) is int and 0x10000 <= value <= 0x00007fff_ffff_ffff and value % 8 == 0


@dataclass(frozen=True)
class OwnedHavokCandidate:
    """One same-owner hkTransform read, with epoch-local addresses for comparisons.

    Sixteen little-endian float32 bit patterns preserve three basis columns of
    four floats each followed by XYZ and padding. No axis implies body heading.
    """
    entity: int
    movement_component: int
    character: int
    proxy: int
    phantom: int
    world: int
    transform_raw_bits: tuple[int, ...]

    def __post_init__(self):
        addresses = self.addresses
        _require(all(map(_valid_address, addresses)) and len(set(addresses)) == len(addresses),
                 "invalid or aliased owned Havok binding")
        words = self.transform_raw_bits
        _require(isinstance(words, tuple) and len(words) == 16 and
                 all(type(word) is int and 0 <= word <= 0xffffffff for word in words),
                 "owned Havok transform requires 16 unsigned float32 words")
        values = self.transform
        _require(all(map(math.isfinite, values)), "nonfinite owned Havok transform")
        # Rotation must remain proper even where coordinates are finite. Padding
        # lanes are retained and checked for finiteness, but have no imposed value.
        basis = values[:3] + values[4:7] + values[8:11]
        _require(is_proper_rotation(basis), "owned Havok basis is not a rigid rotation")

    @property
    def addresses(self):
        return (self.entity, self.movement_component, self.character, self.proxy, self.phantom, self.world)

    @property
    def transform(self):
        return struct.unpack("<16f", struct.pack("<16I", *self.transform_raw_bits))

    @property
    def xyz_candidate(self):
        return self.transform[12:15]

    def to_report(self):
        """Serialize session-local pointers as hex and preserve all source words."""
        return {
            "binding": dict(zip(_BINDING_FIELDS, map(hex, self.addresses))),
            "transformRawBits": list(self.transform_raw_bits), "xyzCandidate": list(self.xyz_candidate),
            "ownerAndWorldMembershipRechecked": True, "passiveFreshnessVerified": False,
            "worldInstanceVerified": False, "bodyHeadingVerified": False, "navigationAuthorized": False,
        }


def verify_owned_havok(build_sha256, payload):
    """Replay stored geometry and exact authority flags without accessing a process."""
    _require(isinstance(build_sha256, str) and build_sha256.lower() == HAVOK_BUILD,
             "owned Havok layout requires exact build 1179")
    _require(isinstance(payload, dict), "missing owned Havok candidate")
    binding = payload.get("binding")
    words = payload.get("transformRawBits")
    _require(isinstance(binding, dict) and set(binding) == set(_BINDING_FIELDS)
             and isinstance(words, list), "invalid owned Havok receipt layout")
    addresses = []
    for field in _BINDING_FIELDS:
        text = binding[field]
        _require(isinstance(text, str) and 3 <= len(text) <= 16 and text.startswith("0x"),
                 "invalid owned Havok receipt address")
        addresses.append(int(text, 16))
    expected = OwnedHavokCandidate(*addresses, tuple(words)).to_report()
    _require(json.dumps(payload, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True),
             "owned Havok receipt contradicts source words, binding or qualification")
    return expected


def _array_header(raw, limit, pointer):
    """Validate Havok hkArray length, pointer and capacity excluding storage flags."""
    array, count, capacity_flags = struct.unpack("<QII", raw)
    _require(1 <= count <= limit and count <= capacity_flags & 0x3fffffff, "invalid Havok array bounds")
    return pointer(array), count


def check_membership(read, pointer, world, phantom):
    """Read a bounded current array bracketed by matching headers.

    Separate calls may see different unrelated phantoms. Presence of the selected
    player phantom must hold on both checks. Other entities never supply a fallback.
    """
    header = read(world + 0x180, 16, anchor=False)
    address, count = _array_header(header, 128, pointer)
    values = struct.unpack(f"<{count}Q", read(pointer(address, count * 8), count * 8, anchor=False))
    _require(read(world + 0x180, 16, anchor=False) == header, "world phantom array changed during read")
    _require(all(map(_valid_address, values)) and len(set(values)) == count and phantom in values,
             "invalid world phantom list or missing player phantom")


def read_owned_havok(source, entity, entity_bytes, table, read, get_ptr, pointer):
    """Resolve the player character from the entity slot and prove both proxy joins.

    Stable roots, links, vtables and the exact pose are automatically rechecked by
    the parent decoder's anchor pass. The membership array gets a distinct final
    check because unrelated entities may enter/leave between reads.
    """
    base = source.module.base
    _require(source.pin.executable_sha256.lower() == HAVOK_BUILD and
             source.module.size >= _WORLD_OWNER_RVA + 8, "owned Havok layout requires exact build 1179")
    selector = struct.unpack("<i", read(base + _MOVEMENT_SELECTOR_RVA, 4))[0]
    _require(0 <= selector < 0x60, "invalid movement selector")
    slot = entity_bytes[0x18 + selector]
    _require(slot != 0xff, "player movement component unavailable")
    movement = get_ptr(table + slot * 8, length=0x40)
    _require(get_ptr(movement + 0x10) == entity, "movement component owner changed")
    character = get_ptr(movement + 0x38, length=0x1d0)
    _require(get_ptr(character) == base + 0x271e690 and get_ptr(character + 0x108) == entity,
             "character class or entity backlink changed")
    _require(get_ptr(character + 0x1c8) == base + 0x271e660, "inline player listener class changed")
    proxy = get_ptr(character + 0xe0, length=0xa8)
    _require(get_ptr(proxy) == base + 0x27a0e28, "character proxy class changed")
    listeners, _ = _array_header(read(proxy + 0x98, 16), 1, pointer)
    _require(get_ptr(listeners) == character + 0x1c8, "proxy listener belongs to a different character")
    phantom = get_ptr(proxy + 0x40, length=0x130)
    _require(get_ptr(phantom) == base + 0x2799948, "owned phantom class changed")
    # A unique 0x1300 user property identifies the owning proxy from the phantom
    # side as well. Other property keys do not contribute to the identity join.
    props, count = _array_header(read(phantom + 0xb0, 16), 64, pointer)
    properties = read(pointer(props, count * 16), count * 16)
    matches = [value for key, value in struct.iter_unpack("<i4xQ", properties) if key == 0x1300]
    _require(matches == [proxy], "phantom proxy property missing, ambiguous or contradictory")
    owner = get_ptr(base + _WORLD_OWNER_RVA, length=16)
    world = get_ptr(owner + 8, length=0x190)
    _require(get_ptr(world) == base + 0x2799688 and get_ptr(phantom + 0x10) == world,
             "active world class or phantom world backlink changed")
    _require(get_ptr(phantom + 0x30) == phantom + 0xf0, "phantom inline transform link changed")
    check_membership(read, pointer, world, phantom)
    words = struct.unpack("<16I", read(phantom + 0xf0, 64))
    return OwnedHavokCandidate(entity, movement, character, proxy, phantom, world, words)
