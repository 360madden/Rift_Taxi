"""Run moving-target Instant Adventure practice on an offline route.

pursue() is the desktop worker entry. Hunter sees current observations,
a search marker, the local survey and controller readback only. Scenario
generation, patrol timing, damage and quest credit belong to the simulated
world. No game, file, key, or network access. The local pursuit models
ground motion, not calibrated real-time steering or live ability timing.
"""
import math

from .adventure_combat import Combat
from .adventure_objectives import resolve
from .adventure_practice import RULES, _frame
from .adventure_search import ATTACK_RANGE, SIGHT_RANGE, select
from .contracts import TraceError
from .pursuit_path import Ground
from .pursuit_sites import sites


def _search(reason):
    return dict(state="search", reason=reason, targetId=None, xyz=None)


def _stride(points):
    """Consume at most half a second at six units/s, preserving every turn."""
    distance = 0.
    for i in range(1,len(points)):
        distance += math.dist(points[i-1], points[i])
        if distance > 3.:
            return points[1:i]
    return points[1:]


class Hunter:
    """Replan each observation. The world never supplies a mob's next pose."""

    def __init__(self, ground, *, rules=RULES):
        """Bind quest and objective IDs to eligible species for this run.

        The desktop uses the patrol fixture. Other offline missions supply
        their own explicit rules. Only quest updates can advance the count.
        """
        self.ground = ground
        self.rules = rules
        self.combat = Combat(pursuit=True)
        self.current = self.previous = self.area = None
        self.scans = []

    def _scan(self, pos, marker):
        # Investigate the objective first, then sweep around it if no
        # eligible mob was observed. A leash or an obstacle may rule out a
        # sector. A failed search never earns objective credit.
        while self.scans:
            point = self.scans[0]
            if math.dist(pos,point) > .4:
                path = self.ground.path(pos,point,marker=marker)
                if path:
                    return point,path
            self.scans.pop(0)
        return None,[]

    def step(self, frame, mobs, *, hunting, selected, released, ready):
        """Return one intent and the checked substeps for this observation only."""
        obj = resolve(frame,self.rules,previous=self.previous,current=self.current)
        if obj["reason"] != "invalid-frame" and (not self.previous or frame["time"] > self.previous["time"]):
            self.previous = frame
        self.current = obj
        choice = _search("following-trail")
        waypoint = None
        path = []
        detour = False
        if not hunting or obj["state"] != "hunt":
            # A return to the same marker after losing the quest feed is
            # a fresh search, even if the quest counters are unchanged.
            self.area = None
            self.scans = []
        if hunting and obj["state"] == "hunt":
            pos,marker = frame["xyz"],obj["marker"]
            key = (obj["questId"],obj["objectiveId"],obj["done"],marker)
            if self.area != key:
                self.area = key
                self.scans = [marker]
                for dx,dz in ((12,0),(0,12),(-12,0),(0,-12)):
                    p = self.ground.point(marker[0]+dx,marker[2]+dz)
                    if p:
                        self.scans.append(p)

            def reachable(mob):
                nonlocal path
                path = self.ground.path(pos,mob["xyz"],marker=marker)
                return bool(path)

            choice = select(obj,pos,mobs,zone_id=frame["zoneId"],locked=selected,reachable=reachable)
            waypoint = choice["xyz"]
            if choice["state"] == "search":
                waypoint,path = self._scan(pos,marker)
                if not path:
                    choice.update(state="hold",reason="search-exhausted")
            if path and not self.ground.line(pos,waypoint,marker=marker):
                detour = True
                if choice["state"] == "attack":
                    choice.update(state="approach",reason="blocked-swing")
        reply = self.combat.step(frame,obj,choice,mobs,selected=selected,released=released,ready=ready)
        # A release, target change, death or objective update invalidates
        # the entire unused path, including points beyond this stride.
        move = _stride(path) if reply["action"]=="move" else []
        return dict(reply, objective=obj, choice=choice, move=move,
                    waypoint=waypoint,detour=bool(move and detour))


def _visible(zone, areas, tick, health, pos):
    """Sample independent patrols. Only nearby, living observations leave here."""
    rows = []
    for i,token in enumerate(("first","second","boss")):
        xyz = areas[i].position(tick)
        if health[token] > 0 and math.dist(pos,xyz) <= SIGHT_RANGE:
            rows.append(dict(id=token, name=("Scout 1","Scout 2","Captain")[i],
                             species="scout" if i<2 else "captain", zoneId=zone, xyz=xyz,
                             alive=True, hostile=True, visible=True, attackable=True, health=health[token]))
    # Lookalikes at the search marker are closer than the roaming scouts.
    for token,species in (("decoy","sentry"),("bystander","scout")):
        xyz = areas[0].marker if token=="decoy" else areas[0].patrol[0]
        if math.dist(pos,xyz) <= SIGHT_RANGE:
            rows.append(dict(id=token,name="Scout",species=species,zoneId=zone,xyz=xyz,
                             alive=True,hostile=token!="bystander",visible=True,attackable=True,health=2))
    return rows


def pursue(route, zone, mode, surface):
    """Practice three hunts and exact reentries on a checked 50 ms travel trace.

    Route progress freezes at each departure. Every interrupted hunt must
    reach the identical sample again before any further route progress.
    The objective feed changes independently of combat and can cancel a
    chase while the old target is alive, selected and moving.
    """
    if mode not in ("pursuit","pursuit-group"):
        raise TraceError("unknown pursuit mode")
    areas,blockers = sites(surface,route)
    ground = Ground(surface,blockers)
    hunter = Hunter(ground)
    walked, events = [route[0]], []
    health = dict(first=2,second=2,boss=3)
    counts = [0,0,0]
    at = strikes = kills = group = busy_until = ready_at = idle = 0
    selected = credit = excursion = None
    released = True
    status = "stopped"
    for tick in range(2000):
        update = None
        if credit and tick == credit[0]:
            _,task,update = credit
            counts[task] += 1
            credit = None
        pos = walked[-1]
        stage = counts[0]+counts[1]
        if at == len(route)-1 and stage == 3 and excursion is None:
            counts[2] = 1
        if excursion is None and stage < 3 and at == areas[stage].anchor:
            excursion = stage
        hunting = excursion is not None and stage == excursion
        returning = excursion is not None and not hunting
        markers = [areas[min(counts[0],1)].marker, areas[2].marker, route[-1]]
        frame = _frame(zone,[pos,*markers],0,tick,[1,2,3],counts,tick<busy_until)
        visible = _visible(zone,areas,tick,health,pos)
        reply = hunter.step(frame,visible,hunting=hunting,selected=selected,
                            released=released,ready=tick >= ready_at)
        token,action = reply["targetId"],reply["action"]
        obj,choice = reply["objective"],reply["choice"]
        movement = reply["move"]
        phase = ("rejoin" if returning else "trail" if not hunting else
                 "chase" if choice["targetId"] or token else "scan")
        event = dict(time=frame["time"],index=len(walked)-1,routeIndex=at,task=obj["objectiveId"],
                     state=reply["state"],action=action,reason=reply["reason"],counts=counts.copy(),
                     target=token,selected=selected,update=update,combat=frame["combat"],
                     visible=[m["id"] for m in visible],positions={m["id"]:m["xyz"] for m in visible},
                     scan=choice["reason"],released=released,strikes=strikes,phase=phase,
                     waypoint=route[at] if returning else reply["waypoint"] if hunting
                     else obj["marker"],detour=reply["detour"])
        events.append(event)
        if (obj["state"] == "complete" and released and selected is None and
                not frame["combat"] and reply["state"] == "complete"):
            status = "complete"
            break
        released = True
        if action == "move":
            if returning:
                path = ground.path(pos,route[at])
                movement = _stride(path)
                event["detour"] = bool(movement and not ground.line(pos,route[at]))
                if movement and movement[-1] == route[at]:
                    excursion = None
            elif not hunting:
                end = areas[stage].anchor if stage < 3 else len(route)-1
                after = min(at+10,end)
                movement = route[at+1:after+1]
                at = after
            if not movement:
                event.update(reason="no-supported-path",action="wait")
                break
            walked.extend(movement)
            released, idle = False, 0
            # Credit from another group member as we pursue the second
            # scout. No defeated mob, fake strike or arrival is needed.
            if (mode == "pursuit-group" and stage == 1 and phase == "chase"
                    and selected and not group and math.dist(pos,route[at]) > 7):
                credit = (tick+1,0,"group")
                group += 1
        elif action == "clear":
            selected = None
        elif action == "select":
            selected = token
        elif action == "attack":
            target = next((m for m in visible if m["id"]==token),None)
            if (not hunting or token!=selected or not event["released"] or not target
                    or not target["hostile"] or target["species"] not in obj["species"]
                    or math.dist(pos,target["xyz"]) > ATTACK_RANGE
                    or not ground.line(pos,target["xyz"],marker=obj["marker"])):
                raise TraceError("unconfirmed pursuit strike")
            strikes += 1
            health[token] -= 1
            event.update(strikes=strikes,health=health[token])
            ready_at,busy_until = tick+2,tick+3
            if health[token] == 0:
                kills += 1
                credit = (tick+2,int(token=="boss"),"kill")
        idle += 1
        if event["released"] and (choice["state"]=="hold" or idle>32):
            event["reason"] = choice["reason"] if choice["state"]=="hold" else "no-progress"
            break
    return dict(status=status,mode=mode,kills=kills,groupCredits=group,strikes=strikes,
                releasedAtEnd=events[-1]["released"] and events[-1]["action"]!="move",
                events=events,path=walked,route=route,blockers=blockers,
                markers=[areas[0].anchor,areas[2].anchor,len(route)-1],
                mobs=[dict(id=token,name=name) for token,name in
                      (("first","Scout 1"),("second","Scout 2"),("boss","Captain"),
                       ("decoy","Sentry"),("bystander","Friendly"))])
