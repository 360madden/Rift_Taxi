"""Run moving-target quests and Instant Adventures on an offline route.

pursue() and pursue_quest() share a worker. Hunter sees current observations,
a search marker, the local survey and controller readback only. Scenario
generation, patrol timing, damage and quest credit belong to the simulated
world. No game, file, key, or network access. The local pursuit models
ground motion, not calibrated real-time steering or live ability timing.
"""
import math

from .adventure_combat import Combat
from .adventure_practice import RULES, _frame, _regroup, patrol_tracker
from .adventure_search import ATTACK_RANGE, SIGHT_RANGE, select
from .contracts import TraceError
from .pursuit_path import Ground
from .pursuit_sites import sites
from .regular_quests import Journal, mission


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

    _DEFAULT_RULES = object()

    def __init__(self, ground, *, rules=_DEFAULT_RULES, domain="instant", zone=None):
        """Bind quest and objective IDs to eligible species for this run.

        Only Instant Adventures default to the patrol fixture. Regular
        quests require their own explicit rules, even for identical IDs.
        Only quest updates can advance the count.
        """
        self.ground = ground
        if rules is self._DEFAULT_RULES:
            rules = RULES if domain == "instant" else {}
        self.tracker = patrol_tracker(rules, domain=domain, zone=zone)
        self.combat = Combat(pursuit=True, domain=domain)
        self.area = None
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
        obj = self.tracker.observe(frame)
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


def _visible(zone, areas, tick, health, pos, roster):
    """Sample independent patrols. Only nearby, living observations leave here."""
    rows = []
    if not areas:
        return rows
    for token,(name,species,site) in roster.items():
        # Offset the second member of a pack along the same patrol.
        xyz = areas[site].position(tick + (5 if token == "extra" else 0))
        if health[token] > 0 and math.dist(pos,xyz) <= SIGHT_RANGE:
            rows.append(dict(id=token, name=name, species=species, zoneId=zone, xyz=xyz,
                             alive=True, hostile=True, visible=True, attackable=True, health=health[token]))
    # Lookalikes at the search marker are closer than the roaming scouts.
    for token,species in (("decoy","sentry"),("bystander",roster["first"][1])):
        xyz = areas[0].marker if token=="decoy" else areas[0].patrol[0]
        if math.dist(pos,xyz) <= SIGHT_RANGE:
            rows.append(dict(id=token,name=roster["first"][1].title(),species=species,zoneId=zone,xyz=xyz,
                             alive=True,hostile=token!="bystander",visible=True,attackable=True,health=2))
    return rows


def pursue(route, zone, mode, surface, *, cooldown=2):
    """Practice three hunts and exact reentries on a checked 50 ms travel trace.

    Route progress freezes at each departure. Every interrupted hunt must
    reach the identical sample again before any further route progress.
    The objective feed changes independently of combat and can cancel a
    chase while the old target is alive, selected and moving.
    """
    if mode not in ("pursuit","pursuit-group","chain","chain-group"):
        raise TraceError("unknown pursuit mode")
    roster = dict(first=("Scout 1","scout",0),second=("Scout 2","scout",1),
                  boss=("Captain","captain",2))
    patrol = _run(route,zone,mode,surface,roster,cooldown=cooldown)
    if mode in ("chain", "chain-group") and patrol["status"] == "complete":
        from .adventure_signal import continue_chain
        continue_chain(patrol, zone)
    return patrol


def pursue_quest(route, zone, mode, surface, credited=0, *, cooldown=2):
    """Start a regular quest at the given journal count on a rehearsed trail."""
    quest = mission(mode,credited)
    roster = {}
    for i,token in enumerate(quest.tokens[:-1]):
        site = int(token == "second")
        roster[token] = (f"{quest.species.title()} {i+1}",quest.species,site)
    roster["boss"] = (quest.leader.title(),quest.leader,2)
    return _run(route,zone,mode,surface,roster,Journal(quest,credited),credited,cooldown=cooldown)


def _run(route, zone, mode, surface, roster, journal=None, credited=0, *, cooldown):
    """Drive one simulated world with a character's cooldown in half-second ticks."""
    areas,blockers = ([],[]) if journal and journal.site is None else sites(surface,route)
    # The two-quest exercise rallies at the captain's trail departure.
    # Leave the remaining surveyed samples for the supply and signal run.
    rally = areas[2].anchor if mode in ("chain","chain-group") else len(route)-1
    ground = Ground(surface,blockers)
    hunter = Hunter(ground,rules=journal.quest.rules,domain="regular") if journal else Hunter(ground,zone=zone)
    walked, events = [route[0]], []
    health = {token:0 if i < credited else 3 if token=="boss" else 2
              for i,token in enumerate(roster)}
    counts = journal.counts if journal else [0,0,0]
    at = strikes = kills = group = busy_until = ready_at = idle = 0
    selected = credit = excursion = None
    released = True
    finished = None
    status = "stopped"
    for tick in range(2000):
        update = None
        if credit and tick == credit[0]:
            _,task,update = credit
            counts[task] += 1
            credit = None
        pos = walked[-1]
        if journal:
            stage = journal.site
            frame = journal.frame(zone,pos,tick,areas,tick<busy_until)
        else:
            stage = counts[0]+counts[1]
            if stage == 3:
                stage = None
                if at == rally and excursion is None:
                    update = _regroup(counts, released, selected, tick < busy_until) or update
            markers = [areas[min(counts[0],1)].marker, areas[2].marker, route[rally]]
            frame = _frame(zone,[pos,*markers],0,tick,[1,2,3],counts,tick<busy_until)
        if excursion is None and stage is not None and at == areas[stage].anchor:
            excursion = stage
        hunting = excursion is not None and stage == excursion
        returning = excursion is not None and not hunting
        visible = _visible(zone,areas,tick,health,pos,roster)
        # After the final journal confirmation, ownership passes back to
        # route travel. The hunter must have released, cleared its target
        # and left combat before this one-way handoff. No later hunt can
        # begin in this simulated mission.
        if finished is None:
            reply = hunter.step(frame,visible,hunting=hunting,selected=selected,
                                released=released,ready=tick >= ready_at)
            if (journal and reply["state"] == "complete" and selected is None
                    and released and not frame["combat"]):
                finished = reply
        if finished is not None:
            if returning or at < len(route)-1:
                reply = dict(finished,state="travel",reason="continue-route",action="move")
            elif not released:
                reply = dict(finished,state="releasing",reason="destination",action="release")
            else:
                reply = finished
        if (not journal and at == rally and excursion is None and reply["action"] == "move"
                and reply["objective"]["state"] == "travel"):
            reply.update(action="release", state="releasing", reason="at-rally-point")
        token,action = reply["targetId"],reply["action"]
        obj,choice = reply["objective"],reply["choice"]
        movement = reply["move"]
        phase = ("rejoin" if returning else "trail" if not hunting else
                 "chase" if choice["targetId"] or token else "scan")
        event = dict(time=frame["time"],index=len(walked)-1,routeIndex=at,task=obj["objectiveId"],
                     questId=obj["questId"],
                     state=reply["state"],action=action,reason=reply["reason"],counts=counts.copy(),
                     target=token,selected=selected,update=update,combat=frame["combat"],
                     visible=[m["id"] for m in visible],positions={m["id"]:m["xyz"] for m in visible},
                     scan=choice["reason"],released=released,strikes=strikes,phase=phase,
                     waypoint=route[at] if returning else reply["waypoint"] if hunting
                     else obj["marker"],detour=reply["detour"])
        events.append(event)
        if (obj["state"] == "complete" and released and selected is None and
                not frame["combat"] and reply["state"] == "complete"):
            # The journal and this world's route must independently agree.
            # The signal chain rallies before the final destination.
            credited_all = journal.site is None if journal else counts == [2,1,1]
            if (credited_all and credit is None and excursion is None and at == rally
                    and pos == route[rally]):
                status = "complete"
            else:
                event.update(state="hold", reason="unconfirmed-finish")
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
                end = areas[stage].anchor if stage is not None else rally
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
            if (mode in ("pursuit-group","chain-group") and stage == 1 and phase == "chase"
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
            ready_at,busy_until = tick+cooldown,tick+3
            if health[token] == 0:
                kills += 1
                credit = (tick+2,int(token=="boss"),"kill")
        idle += 1
        if event["released"] and (choice["state"]=="hold" or idle>32):
            event["reason"] = choice["reason"] if choice["state"]=="hold" else "no-progress"
            break
    names = {key:row[0] for key,row in roster.items()}
    names.update(decoy="Sentry",bystander="Friendly")
    result = dict(status=status,mode=mode,kills=kills,groupCredits=group,strikes=strikes,
                releasedAtEnd=events[-1]["released"] and events[-1]["action"]!="move",
                events=events,path=walked,route=route,blockers=blockers,
                markers=[areas[0].anchor,areas[2].anchor] if areas else [],
                mobs=[dict(id=token,name=name) for token,name in names.items()])
    if journal:
        result.update(quest=journal.info,credited=credited,questComplete=journal.site is None)
    else:
        result["markers"].append(rally)
        result["questComplete"] = status == "complete"
    return result
