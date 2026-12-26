"""Offline Instant Adventure participant and deterministic practice world.

Participant.step accepts fresh objective and mob observations. It has no
access to future spawns or quest credit. practice() drives that interface
against invented encounters on the actual follower's checked XYZ samples.
Only the simulated clock advances. No input, addon, network or file access.
"""
from bisect import bisect_left
from itertools import accumulate, pairwise
import math

from .adventure_combat import Combat
from .adventure_objectives import ObjectiveTracker
from .adventure_search import search_points, select
from .contracts import TraceError


class Participant:
    """Retain target confirmation separately from quest and marker identity."""

    def __init__(self, rules, path, *, zone=None):
        self.path = path
        self.tracker = patrol_tracker(rules, zone=zone)
        self.area = None
        self.scans = []
        self.combat = Combat()

    def step(self, frame, mobs, index, *, selected, reachable, released, ready, melee_clear=None):
        """Choose an action at an observed trail position, never a new pose.

        Approach the objective along the surveyed corridor first. Inside
        its search area, inspect each new observation between scan points.
        Do not pass the last scan while the objective is still pending.
        """
        obj = self.tracker.observe(frame)
        area = (obj["questId"], obj["objectiveId"], obj["marker"])
        if area != self.area:
            self.area = area
            self.scans = search_points(obj, self.path) if obj["state"] == "hunt" else []
        choice = dict(state="search", targetId=None, xyz=None, reason="following-trail")
        limit = len(self.path)-1
        if obj["state"] == "hunt":
            if not self.scans or index > self.scans[-1]:
                choice.update(state="hold", reason="no-search-area")
            elif index >= self.scans[0]:
                choice = select(obj, frame["xyz"], mobs, zone_id=frame["zoneId"],
                                locked=selected, reachable=reachable)
                # A mob can be on the next bend but shielded at melee
                # distance. Keep walking the checked curve instead of
                # attacking through a wall or locking a farther mob and
                # walking past this one. Re-scan from the new pose.
                if (melee_clear and choice["xyz"] is not None
                        and math.dist(frame["xyz"],choice["xyz"]) <= 4
                        and not melee_clear(frame["xyz"],choice["xyz"])):
                    choice = dict(state="search", targetId=None, xyz=None, reason="blocked-swing")
                limit = next((i for i in self.scans if i > index), self.scans[-1])
                if choice["reason"] == "blocked-swing":
                    # Observe the next individual 50 ms step. A whole
                    # half-second stride could pass a narrow opening.
                    limit = min(limit, index+1)
                if index == limit and choice["state"] == "search":
                    choice.update(state="hold", reason="search-exhausted")
            else:
                limit = self.scans[0]
        result = self.combat.step(frame, obj, choice, mobs, selected=selected,
                                  released=released, ready=ready)
        return dict(result, limit=limit, objective=obj, perception=choice)


# These IDs describe the synthetic mission only. No association between
# free-form live quest text and a creature species is inferred.
QUEST = "practice-patrol"
RULES = {(QUEST, "scouts"): ("scout",), (QUEST, "leader"): ("captain",), (QUEST, "join"): ()}
TASKS = (("scouts", "Defeat scouts", 2), ("leader", "Defeat the captain", 1),
         ("join", "Regroup at the destination", 1))


def patrol_tracker(rules, *, zone=None, domain="instant"):
    """Keep custom mission rules independent of the patrol's fixed quotas."""
    if domain == "instant" and rules == RULES:
        return ObjectiveTracker(rules, quest_id=QUEST, tasks=TASKS, zone=zone)
    return ObjectiveTracker(rules, domain=domain)


def _regroup(counts, released, selected, combat):
    """World observation at the rally point, after the last movement.

    Arrival with movement still active leaves the objective open. The
    controller must release and wait for a later stationary observation.
    """
    if counts == [2,1,0] and released and selected is None and not combat:
        counts[2] = 1
        return "regroup"
    return None


def _frame(zone, path, at, tick, markers, counts, combat):
    """Report only unlocked tasks. The group can change one during combat."""
    objectives = []
    for (key, name, total), index, done in zip(TASKS, markers, counts, strict=True):
        objectives.append(dict(id=key, name=name, done=done, total=total, complete=done == total,
                               markers=[dict(id=key, zoneId=zone, xyz=path[index])]))
        if done < total:
            break
    quest = dict(id=QUEST, name="Road patrol", domain="instant", failed=False,
                 complete=counts[-1] == 1, objectives=objectives)
    return dict(time=tick*.5, zoneId=zone, xyz=path[at], alive=True,
                combat=combat, instance=False, quest=quest)


def _encounter(path, zone):
    # Fractions use walked distance, so long rotations at a bank never
    # cluster the encounters. Targets occupy measured ground on the route.
    station = list(accumulate((math.dist(a,b) for a,b in pairwise(path)), initial=0.))
    length = station[-1]
    if length < 48:
        raise TraceError("practice requires at least 48 units of travel")
    def locate(distance):
        return bisect_left(station, distance)
    a, b = .30*length, .73*length
    gap = min(8., length*.09)
    markers = [locate(a), locate(b), len(path)-1]
    positions, mobs = {}, []
    for token, label, species, distance, health in (
        ("bystander", "Scout", "scout", a-gap-3, 2),
        ("decoy", "Scout", "sentry", a-gap-2, 2),
        ("first", "Scout 1", "scout", a-gap, 2),
        ("second", "Scout 2", "scout", a+gap, 2),
        ("boss", "Captain", "captain", b, 3),
    ):
        positions[token] = locate(distance)
        mobs.append(dict(id=token, name=label, species=species, xyz=path[positions[token]],
                         zoneId=zone, alive=True, visible=True, hostile=token!="bystander",
                         attackable=True, health=health))
    return markers, positions, mobs


def practice(path, zone, mode, clear, *, cooldown=2):
    """Run a fresh mission on a released, successful offline trajectory.

    Cooldown is measured in half-second observation ticks.
    Ten 50 ms follower samples per observation. Motion pauses whenever
    selection, combat or delayed progress requires it. Every advance uses
    the intervening original samples, including rotations and hard stops.
    A marker or mob never grants permission to walk a straight shortcut.
    """
    if mode not in ("solo", "group") or not 2 <= len(path) <= 8000:
        raise TraceError("invalid practice settings")
    markers, positions, mobs = _encounter(path, zone)
    actor = Participant(RULES, path, zone=zone)
    counts = [0,0,0]
    events = []
    selected = credit = None
    at = strikes = group = kills = idle = 0
    busy_until = ready_at = 0
    released = True
    status = "stopped"
    for tick in range(2000):
        # Quest credit is separate from a kill. Leave a frame for the
        # controller to observe a defeated mob with unchanged progress.
        update = None
        if credit and tick >= credit[0]:
            _, task, update = credit
            counts[task] += 1
            credit = None
        if at == len(path)-1:
            update = _regroup(counts, released, selected, tick < busy_until) or update
        frame = _frame(zone, path, at, tick, markers, counts, tick < busy_until)
        visible = [m for m in mobs if math.dist(m["xyz"], path[at]) <= 20]

        def reachable(mob):
            # A nearby point on the other side of a switchback is not
            # reachable just because it is close in XZ. Only the next
            # twelve seconds of this checked pass are eligible.
            i = positions[mob["id"]]
            return at <= i <= at+240

        reply = actor.step(frame, visible, at, selected=selected, reachable=reachable,
                           released=released, ready=tick >= ready_at, melee_clear=clear)
        obj, choice = reply["objective"], reply["perception"]
        if at == len(path)-1 and obj["state"] == "travel" and reply["action"] == "move":
            reply.update(action="release", state="releasing", reason="at-rally-point")
        action, token = reply["action"], reply["targetId"]
        target = next((m for m in visible if m["id"] == token), None)
        event = dict(time=frame["time"], index=at, questId=QUEST, task=obj["objectiveId"], counts=counts.copy(),
                     state=reply["state"], action=action, reason=reply["reason"],
                     target=token, selected=selected, update=update, combat=frame["combat"],
                     visible=[m["id"] for m in visible if m["alive"]], scan=choice["reason"],
                     released=released, strikes=strikes)
        events.append(event)
        if (obj["state"] == "complete" and released and selected is None
                and not frame["combat"] and reply["state"] == "complete"):
            # Cross-check the journal against this run. A coherent final
            # frame from another patrol can share every mission ID.
            if at == len(path)-1 and counts == [2,1,1] and credit is None:
                status = "complete"
            else:
                event.update(state="hold", reason="unconfirmed-finish")
            break
        released = True
        if action == "move":
            stop = reply["limit"]
            if choice["state"] == "approach":
                stop = min(stop, positions[choice["targetId"]])
            after = min(at+10, stop)
            if after <= at:
                event["reason"] = "search-exhausted"
                break
            at, released, idle = after, False, 0
        elif action == "clear":
            selected = None
        elif action == "select":
            selected = token  # echoed by the world on the next snapshot
        elif action == "attack":
            if (not target or selected != token or not event["released"] or not target["alive"]
                    or math.dist(path[at], target["xyz"]) > 4 or not reachable(target)
                    or not clear(path[at], target["xyz"])
                    or target["species"] not in obj["species"] or not target["hostile"]):
                raise TraceError("invalid simulated attack")
            strikes += 1
            target["health"] -= 1
            ready_at, busy_until = tick+cooldown, tick+3
            event.update(strikes=strikes, health=target["health"])
            if target["health"] == 0:
                target["alive"] = False
                kills += 1
                credit = (tick+2, int(token == "boss"), "kill")
            elif mode == "group" and counts[0] == 1 and token in ("first","second"):
                # The group finishes while this mob is still alive. A new
                # objective must cancel the old attack even during combat.
                group += 1
                credit = (tick+1, 0, "group")
        if event["released"] and (choice["state"] == "hold" or obj["state"] == "failed"):
            event["reason"] = choice["reason"] if choice["state"] == "hold" else obj["reason"]
            break
        idle += 1
        if idle > 32:
            event["reason"] = "no-progress"
            break
    return dict(status=status, mode=mode, kills=kills, groupCredits=group, strikes=strikes,
                questComplete=status == "complete",
                releasedAtEnd=events[-1]["released"] and events[-1]["action"] != "move",
                events=events, path=path, markers=markers,
                mobs=[dict(id=m["id"], name=m["name"], index=positions[m["id"]]) for m in mobs])
