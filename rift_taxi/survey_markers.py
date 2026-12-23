"""Inert review pins for one offline object survey, never collision geometry.

An anchor is the placement origin. It can lie outside its source tile or
well above ground. Empty collision slots prove neither contact nor clearance.
"""
import math
import re


_UNKNOWN = {"placement-unresolved", "template-or-resource-unresolved", "opaque-field",
            "unsupported-body", "empty-7318", "no-7318"}
_GENERIC = {"tree": "Unverified tree", "water": "Possible water", "lava": "Possible lava",
            "rock": "Unverified rock"}


def is_tree_name(name):
    """Use the same natural-object names in the exporter and map review.

    Some compound names end in 'tree' without a delimiter. Pine alone can
    describe an entire zone, and a tree bridge remains a crossing.
    """
    label = name.lower()
    if not label.startswith("n_") or "bridge" in label:
        return False
    words = set(label.split("_"))
    return ("tree" in label or "stump" in label or "fallenlog" in label
            or "bare_pine" in label or "pine_clump" in label
            or bool(words & {"palm", "log", "fallen", "branch", "root", "rootcrawl", "rootground",
                             "sapling", "canopy", "stunted", "chopped", "poderosa", "willow", "alder"}))


def _label(kind, row):
    name = row.get("name")
    if (not isinstance(name, str) or len(name) > 256
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?: #[0-9]+)?", name)):
        return None
    label = name.lower()
    if kind == "tree":
        status = row.get("status")
        if not isinstance(status, str) or status not in _UNKNOWN or not is_tree_name(label):
            return None
        for token, word in (("stump", "stump"), ("vine", "vines"), ("root", "roots"),
                            ("canopy", "canopy"), ("log", "log"), ("branch", "branch")):
            if token in label:
                return "Unverified " + word
    elif kind == "rock":
        # A lost pose is useful for route review. Empty collision slots,
        # zone volumes and tree bridges do not supply a rock placement.
        status = row.get("status")
        if (not isinstance(status, str) or status not in _UNKNOWN or status in ("empty-7318","no-7318")
                or not label.startswith("n_") or is_tree_name(label) or "bridge" in label):
            return None
        words = set(label.split("_"))
        if "cliff" in words:
            return "Unverified cliff"
        if not words.intersection({"rock","rocks","boulder","granite","outcrop"}):
            return None
    elif kind == "lava":
        if not label.startswith("n_w_") or "lava" not in label:
            return None
        if "lava_plate" in label:
            return "Possible lava plate"
    else:
        # The atlas already checks the ocean and Great Lake cutoffs. Do
        # not draw their chunk origins as extra local water observations.
        if (not label.startswith(("n_w_", "n_l_iron_pine_frozen_lake_"))
                or any(word in label for word in ("water_chunk_test", "ocean", "great_lake", "lava"))):
            return None
        if "frozen_lake" in label:
            return "Possible lake ice"
        if "_ice" in label:
            return "Possible ice"
        for word in ("pool", "pond", "lake"):
            if word in label:
                return "Possible " + word
    return _GENERIC[kind]


def review_markers(provenance):
    """Return only sorted map labels and finite main-world XYZ coordinates.

    No body identifiers, receipts, placement details or input strings are
    copied. Different components of a local pool can share one origin.
    """
    if not isinstance(provenance, dict):
        return []
    found = {}
    for kind, group in (("tree", "unknowns"), ("rock", "unknowns"),
                        ("water", "waterReferences"), ("lava", "lavaReferences")):
        rows = provenance.get(group)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            xyz = row.get("xyz")
            if (not isinstance(xyz, (list, tuple)) or len(xyz) != 3
                    or not all(type(v) in (int, float) and abs(v) <= 1e6 and math.isfinite(v)
                               for v in xyz)
                    or not (0 <= xyz[0] < 16384 and 0 <= xyz[2] < 16384)):
                continue
            label = _label(kind, row)
            if label:
                key = kind, tuple(float(v) if v else 0.0 for v in xyz)
                if found.setdefault(key, label) != label:
                    found[key] = _GENERIC[kind]
    return [dict(kind=k, xyz=list(point), name=label) for (k, point), label in sorted(found.items())]
