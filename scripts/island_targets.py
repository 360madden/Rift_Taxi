"""Select the Ember Isle route extensions in the existing Telara world.

These are existing quest hubs. A survey pair never certifies a path or
identifies a live adventure. In particular the isolated bridge exercise
does not establish a through route from Ember Watch to Atia.
"""
from scripts.adventure_targets import SIZE
from scripts.hub_targets import all_hubs


ZONE = "Ember Isle"
# The original five pins keep their earlier terrain owners. Requiring the
# expected tile as well as a unique name rejects another area's namesake.
_OWNERS = {
    "Talos Landing": (12288, 2816),
    "Ember Watch": (12800, 3328),
    "Farhall": (13312, 2560),
    "Fort Zarnost": (12288, 3840),
    "Atia": (13312, 4096),
}
_NORTH = {(13056, 2816), (13056, 3072), (13312, 2816), (13312, 3072)}
_SOUTH = {(12544, 3840), (12800, 3840)}
# A burned tree placed on the east tile reaches back across the boundary
# into the bridge tile. Keep its source objects and terrain together.
_BRIDGE_NEIGHBOR = (13312, 3328)


def _sites(places):
    sites = {p["name"]: p for p in all_hubs(places).get(ZONE, ())}
    for name, tile in _OWNERS.items():
        p = sites.get(name)
        if p is None or tuple(int(p[k] // SIZE) * SIZE for k in ("x", "z")) != tile:
            raise ValueError(f"missing or displaced Ember Isle quest hub {name}")
    return sites


def hubs(places):
    """Keep original place rows in survey order for the terrain receipt."""
    sites = _sites(places)
    return {ZONE: [sites[name] for name in _OWNERS]}


def pairs(places):
    """Add only the two new legs. The first Talos leg already exists."""
    sites = _sites(places)
    return [(sites["Ember Watch"], sites["Farhall"]),
            (sites["Fort Zarnost"], sites["Atia"])]


def groups(places):
    """Propose one three-stop exercise for independent whole-trip checks."""
    sites = _sites(places)
    return [(sites["Talos Landing"], sites["Ember Watch"], sites["Farhall"])]


def tiles(places, margin=24):
    """Expose only the reviewed new origins in the shared packer order."""
    if type(margin) is not int or margin != 24:
        raise ValueError("island survey requires the reviewed 24-unit margin")
    _sites(places)
    return sorted(_NORTH | _SOUTH | {_BRIDGE_NEIGHBOR})
