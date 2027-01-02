"""Offline Instant Adventure decisions on one already resolved hunt.

select ranks one simulated observation. search_points returns indices into
the caller's rehearsed path. Both use Taxi's bounded source XYZ validation
(Y up) and have no game, clock or input access. The caller supplies current
zone and reachability evidence, and owns all movement and confirmations.
"""
import math

from .adventure_objectives import _text
from .contracts import TraceError
from .corridor_follow import _xyz


# Synthetic source-unit limits, not estimates of live player capabilities.
# Keep melee reach consistent with offline_group. Leash both ends so a
# series of short approaches cannot drag the hunt away from its marker.
ATTACK_RANGE = 4
SIGHT_RANGE = 20
LEASH = 40
MAX_SCANS = 8
MAX_MOBS = 512
MAX_PATH_SAMPLES = 8000  # Same trajectory budget as adventure_practice.


def _marker(objective):
    """A zero total denotes an uncounted objective pending quest updates."""
    if type(objective) is not dict or objective.get("state") != "hunt":
        return None
    done, total = objective.get("done"), objective.get("total")
    species = objective.get("species")
    if (not _text(objective.get("questId")) or not _text(objective.get("objectiveId"))
            or type(done) is not int or type(total) is not int
            or not (0 <= done <= 1e6 and 0 <= total <= 1e6) or (total and done >= total)
            or type(species) is not tuple or not species or not all(map(_text, species))
            or len(set(species)) != len(species)):
        return None
    try:
        return _xyz(objective.get("marker"))
    except TraceError:
        return None


def _decision(state, reason, token=None, xyz=None):
    return dict(state=state, reason=reason, targetId=token,
                xyz=None if xyz is None else list(xyz))


def select(objective, xyz, mobs, *, zone_id, locked=None, reachable=None):
    """Return one advisory decision, never an inferred hit or quest credit.

    Only a confirmed, currently eligible lock may approach or attack. Run
    the supplied pure geometry predicate in rank order, even for a target
    in melee range. False rules out that individual. Missing or ambiguous
    evidence holds the frame rather than granting an unchecked approach.
    """
    marker = _marker(objective)
    if marker is None:
        return _decision("hold", "no-active-hunt")
    if (not _text(zone_id) or not callable(reachable)
            or type(mobs) not in (tuple, list) or len(mobs) > MAX_MOBS
            or locked is not None and not _text(locked)):
        return _decision("hold", "invalid-hunt-frame")
    try:
        player = _xyz(xyz)
    except TraceError:
        return _decision("hold", "invalid-player-position")
    if math.dist(player, marker) > LEASH:
        return _decision("hold", "outside-marker-leash")

    seen = set()
    candidates = []
    for row in mobs:
        if type(row) is not dict or row.get("zoneId") != zone_id:
            continue
        token = row.get("id")
        if not _text(token):
            continue
        # Check identity before health. Two rows claiming the same token
        # could otherwise report contradictory life or species evidence.
        if token in seen:
            return _decision("hold", "ambiguous-mob-id")
        seen.add(token)
        if (row.get("species") not in objective["species"]
                or type(row.get("health")) is not int or row["health"] <= 0
                or any(row.get(flag) is not True
                       for flag in ("alive", "hostile", "visible", "attackable"))):
            continue
        try:
            position = _xyz(row.get("xyz"))
        except TraceError:
            continue
        distance = math.dist(player, position)
        if distance <= SIGHT_RANGE and math.dist(position, marker) <= LEASH:
            # IDs are unique, so deterministic ties never compare rows.
            candidates.append((token != locked, distance, token, position, row))

    for needs_lock, distance, token, position, row in sorted(candidates):
        try:
            clear = reachable(row)
        except TraceError:
            return _decision("hold", "reachability-unavailable")
        if type(clear) is not bool:
            return _decision("hold", "invalid-reachability")
        if not clear:
            continue
        if needs_lock:
            return _decision("select", "confirm-target", token, position)
        if distance > ATTACK_RANGE:
            return _decision("approach", "outside-attack-range", token, position)
        return _decision("attack", "confirmed-in-range", token, position)
    return _decision("search", "no-reachable-target")


def search_points(objective, path):
    """Choose at most eight scan indices on a single pass near the marker.

    Stay on the original path in ascending order. A leash exit ends that
    pass, even if a later bend returns. Also cap walking distance to 60
    source units on either side of the closest sample to bound loops.
    Missing geometry or an inactive hunt yields no search.
    """
    marker = _marker(objective)
    if marker is None or type(path) not in (tuple, list) or not 1 <= len(path) <= MAX_PATH_SAMPLES:
        return []
    try:
        points = [_xyz(point) for point in path]
    except TraceError:
        return []
    distances = [math.dist(point, marker) for point in points]
    center = min(range(len(points)), key=distances.__getitem__)
    if distances[center] > LEASH:
        return []

    def edge(step):
        i, walked = center, 0.
        while 0 <= i+step < len(points) and distances[i+step] <= LEASH:
            walked += math.dist(points[i], points[i+step])
            if walked > LEASH + SIGHT_RANGE:
                break
            i += step
        return i

    first, last = edge(-1), edge(1)
    # Reserve the nearest sample and both ends, omitting repeated places.
    # Fill the largest spatial gaps first, independent of sample density.
    # Half a sight radius leaves room to see mobs beside the route.
    chosen = {center}
    for i in (first, last):
        if all(points[i] != points[j] for j in chosen):
            chosen.add(i)

    def gap(i):
        return min(math.dist(points[i], points[j]) for j in chosen)

    while len(chosen) < MAX_SCANS:
        index = max(range(first, last+1), key=gap)
        if gap(index) <= SIGHT_RANGE / 2:
            break
        chosen.add(index)
    return sorted(chosen)
