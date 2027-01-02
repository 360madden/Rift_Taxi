"""Check the Ember Watch to Atia approach in both directions, including the deck.

The installed private layer owns the guide coordinates. The two banks
are shared with the original bridge crossing. A travel stop settles a
turn or a landing without requesting a fight or changing the surface.
"""
from itertools import pairwise
import math

from rift_taxi import adventure_layers as atlas
from rift_taxi.contracts import TraceError
from scripts import adventure_links, adventure_trails


def _check_chords(surface, points):
    """Check the guide itself as well as the separate steered rehearsals."""
    for a, b in pairwise(surface.profile([p["xyz"] for p in points])):
        n = max(1, math.ceil(math.dist(a[::2], b[::2]) / .25))
        previous = a
        for i in range(1, n + 1):
            current = b if i == n else tuple(x + (y - x) * i / n for x, y in zip(a, b))
            surface.validate_motion(previous, current)
            previous = current


def plans(data, surface):
    """Return the complete pair or no documents on maps lacking the supplement."""
    if not data.get("deckApproach"):
        return []
    if (not surface.matches(data) or data.get("approachSha256") != atlas.APPROACH_SHA256
            or data.get("obsidianSha256") != atlas.DECK_SHA256 or not surface.strip
            or not data.get("obsidian") or not data.get("alternatingTriangles")):
        raise TraceError("mismatched obsidian approaches")
    north = data["deckApproach"]["north"]["guide"]
    south = data["deckApproach"]["south"]["guide"]
    deck = data["obsidian"]["guide"]
    if ((len(north), len(deck), len(south)) != (28, 14, 43)
            or north[-1] != deck[0] or south[0] != deck[-1]):
        raise TraceError("disconnected obsidian approaches")

    rows = adventure_trails._targets(data)["Ember Isle"]
    path = north[:-1] + deck + south[1:]
    documents = list(adventure_trails._documents(data, surface, rows, 1, 2, path, wide=True))
    _check_chords(surface, documents[0]["points"])

    # Index the pinned guides in the forward order. Both directions stop
    # at the two banks. The steep turns need different stops on descent.
    first = len(north) - 1
    last = first + len(deck) - 1
    common = {first - 2, first, last}
    turns = (common | {last + 21, last + 23}, common | {last + 3, last + 9, last + 21, last + 22})
    for doc, direction, stops in zip(documents, (1, -1), turns, strict=True):
        doc["name"] += " via Obsidian Bridge"
        for i, point in enumerate(doc["points"][::direction]):
            if i in stops:
                point["kind"] = "hard_stop"
            if i in (first, last):
                point["name"] = "North bank" if i == first else "South bank"
            elif first < i < last:
                point["name"] = f"Deck {i - first}"
        if not adventure_links._passed(data, surface, doc):
            raise TraceError("obsidian approach rehearsal failed")
    return documents
