"""Finish an offline Instant Adventure with supplies and a signal beacon.

continue_chain extends a released patrol along the unused part of its
checked route. The simulated world owns the objects and journal. The
participant sees a current frame and at most one observed object. It can
ask to interact once per quota step, never directly grant itself credit.
There is no game, external I/O, clock, or input backend.
"""
from bisect import bisect_left
from itertools import accumulate, pairwise
from math import dist

from .adventure_objectives import resolve
from .contracts import TraceError


_TASKS = (("supplies", "Collect signal supplies", 2), ("beacon", "Light the beacon", 1))
_OBJECTS = ("cache-1", "cache-2", "beacon")
_RULES = {("signal", key): () for key, _, _ in _TASKS}


class SignalParticipant:
    """Interpret one observed task and object on the checked trail per tick."""

    def __init__(self, zone):
        self.zone = zone
        self.confirmed = 0
        self.deadline = None
        self.previous = self.pending = None

    def step(self, frame, obj, *, released, at_marker=True):
        """Return one intent. A missing acknowledgement cannot cause a retry."""
        goal = resolve(frame, _RULES, previous=self.previous)
        if goal["reason"] != "invalid-frame" and (
                self.previous is None or frame["time"] > self.previous["time"]):
            self.previous = frame

        def reply(state, action, reason):
            if not released and action != "move":
                state, action = "releasing", "release"
            return dict(state=state, action=action, reason=reason, task=goal["objectiveId"],
                        waypoint=goal["marker"])

        if goal["questId"] != "signal" or goal["state"] not in ("travel", "complete"):
            return reply("hold", "wait", goal["reason"])
        if frame["zoneId"] != self.zone:
            return reply("hold", "wait", "off-trail-zone")
        if frame["combat"]:
            return reply("combat", "wait", "waiting-for-combat-clear")

        # An empty or contradictory terminal journal cannot close this
        # quest. Only the completed prefix and next unlocked task may appear.
        rows = frame["quest"]["objectives"]
        progress = [(r["id"], r["done"], r["total"], r["complete"]) for r in rows]
        if goal["state"] == "complete":
            if progress == [("supplies",2,2,True), ("beacon",1,1,True)]:
                self.confirmed = 3
                return reply("complete", "wait", "quest-complete")
            return reply("hold", "wait", "incomplete-journal")
        if progress in ([("supplies",0,2,False)], [("supplies",1,2,False)]):
            token = _OBJECTS[goal["done"]]
        elif progress == [("supplies",2,2,True), ("beacon",0,1,False)]:
            token = "beacon"
        else:
            return reply("hold", "wait", "unexpected-objective")
        markers = rows[-1]["markers"]
        if len(markers) != 1 or markers[0]["id"] != token:
            return reply("hold", "wait", "unexpected-marker")
        # A newer timestamp can still carry an older counter. Do not
        # revisit a confirmed cache, even if it appears usable again.
        confirmed = sum(r["done"] for r in rows)
        if confirmed < self.confirmed:
            return reply("hold", "wait", "regressed-journal")
        self.confirmed = confirmed
        if self.pending == token:
            if frame["time"] > self.deadline:
                return reply("hold", "wait", "credit-timeout")
            return reply("awaiting-progress", "wait", "unconfirmed-credit")
        # Consecutive samples can share XYZ during the follower's final
        # settle. Consume the whole checked prefix before using the object.
        if not at_marker or frame["xyz"] != goal["marker"]:
            return reply("travel", "move", "follow-trail")
        if not released:
            return reply("releasing", "release", "at-object")
        # The marker alone only indicates where to look. Require an exact
        # usable object observation at this sample before requesting use.
        if (not isinstance(obj, dict) or obj.get("usable") is not True
                or obj.get("id") != token or obj.get("zoneId") != frame["zoneId"]
                or obj.get("xyz") != frame["xyz"]):
            return reply("hold", "wait", "no-usable-object")
        self.pending = token
        # Allow up to five simulated seconds for an independent update.
        self.deadline = frame["time"] + 5
        return reply("interacting", "interact", "confirmed-object")


def _observation(zone, pos, time, counts, marker):
    """Expose only unlocked tasks, mirroring the patrol journal contract."""
    rows = []
    for (key, name, total), done in zip(_TASKS, counts, strict=True):
        rows.append(dict(id=key, name=name, done=done, total=total, complete=done==total,
                         markers=[] if done==total else [marker]))
        if done < total:
            break
    quest = dict(id="signal", name="Signal for help", domain="instant", objectives=rows,
                 complete=counts == [2,1], failed=False)
    return dict(time=time, zoneId=zone, xyz=pos, alive=True, combat=False, instance=False, quest=quest)


def continue_chain(result, zone):
    """Append the second quest in place, preserving time and walked indices.

    Place two distinct caches by distance along the final leg. The beacon
    sits at the destination. A group member can collect the second cache
    while the CPU is en route. All travel uses original 50 ms samples.
    """
    route, events, path = result["route"], result["events"], result["path"]
    last = events[-1]
    at = last["routeIndex"]
    if (last["state"] != "complete" or last["questId"] != "practice-patrol"
            or last["counts"] != [2,1,1] or not last["released"] or last["combat"]
            or last["selected"] is not None or path[-1] != route[at]):
        raise TraceError("incomplete patrol before signal quest")
    distances = list(accumulate((dist(a,b) for a,b in pairwise(route[at:])), initial=0.))
    stops = [at + bisect_left(distances, distances[-1]*f) for f in (.30,.65)] + [len(route)-1]
    if not at < stops[0] < stops[1] < stops[2]:
        raise TraceError("signal quest requires distinct trail stops")
    result.update(status="stopped", questComplete=False, releasedAtEnd=False,
                  interactions=0, completedQuests=["practice-patrol"])
    actor = SignalParticipant(zone)
    counts = [0,0]
    released = True
    credit = None
    for tick in range(1, 1001):
        update = None
        if credit and tick == credit[0]:
            _, task, update = credit
            counts[task] += 1
            if update == "group":
                result["groupCredits"] += 1
            credit = None

        stage = sum(counts)
        marker = obj = None
        if stage < len(stops):
            marker = dict(id=_OBJECTS[stage], zoneId=zone, xyz=route[stops[stage]])
            if at == stops[stage] and credit is None:
                obj = dict(marker, usable=True)
        frame = _observation(zone, route[at], last["time"] + tick*.5, counts, marker)
        decision = actor.step(frame, obj, released=released,
                              at_marker=marker is not None and at == stops[stage])
        action = decision["action"]
        event = dict(decision, time=frame["time"], questId="signal", counts=counts.copy(),
                     objectId=obj["id"] if obj else None, update=update, phase="trail",
                     index=len(path)-1, routeIndex=at, target=None, selected=None, positions={},
                     combat=False, visible=[], released=released, strikes=result["strikes"],
                     scan="following-trail", detour=False)
        events.append(event)
        if decision["state"] == "complete":
            result["completedQuests"].append("signal")
            result.update(status="complete", questComplete=True)
            break
        if action == "move":
            after = min(at+10, stops[stage])
            if after <= at:
                raise TraceError("signal quest cannot advance along this trail")
            path.extend(route[at+1:after+1])
            at = after
            if result["mode"] == "chain-group" and stage == 1:
                credit = (tick+1, 0, "group")
        elif action == "interact":
            if not released or not obj or credit:
                raise TraceError("unconfirmed signal interaction")
            result["interactions"] += 1
            credit = (tick+2, int(stage == 2), "interaction")
        elif decision["state"] == "hold":
            break
        released = action != "move"
    result["releasedAtEnd"] = events[-1]["released"] and events[-1]["action"] != "move"
