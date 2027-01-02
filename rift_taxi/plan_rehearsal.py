"""Rehearse an exported Taxi plan offline with the existing corridor model.

Run python -m rift_taxi.plan_rehearsal PLAN.json --out TRACE.json.
The CLI interpolates authored heights. Python callers can supply an offline
surface model. An explicit encounter scenario supplies synthetic health, without
issuing commands or claiming combat success. No physical controls are used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from dataclasses import replace
from pathlib import Path

from .contracts import TraceError, _read_bounded
from .control import HeldInputController, LivePose, SessionBinding
from .corridor_follow import bearing
from .saved_route import CombatFrame, SavedRoute
from .offline_wave import WaveRoute
from .steering import _angle_delta
from .route_plan import MAX_BYTES, loads_plan
from .simulation import _bounded_number
from .watch_journey import ACTOR, OUTCOMES, _health


SCENARIOS = ("pause", *OUTCOMES)
MAX_SAMPLES = 8000
MAX_RESULT_BYTES = 4 << 20
MAX_BLOCKERS = 512


class _MemoryKeys:
    """Inert key state for deterministic movement and release assertions."""
    def __init__(self):
        self.keys, self.edges = set(), 0

    def write_key(self, key, is_down):
        (self.keys.add if is_down else self.keys.discard)(key)
        self.edges += 1
        return True


def _blocked_sweep(sweep, circles):
    """Overlay synthetic XZ exclusion disks on the real map validator.

    Radii include the actor allowance. Test the entire closed segment, even
    when a single step would pass from one side of a disk to the other.
    """
    # A long chain can have hundreds of synthetic disks. Most calls check
    # a single .30-unit step. Index each disk in every four-unit cell its
    # closed bounding box touches, including across negative map coordinates.
    # Keep the original continuous segment test below as the only verdict.
    disks = tuple(tuple(c) for c in circles)
    cells = {}
    if len(disks) > 16:
        for circle in disks:
            x, z, radius = circle
            # Round outward at cell boundaries to preserve tangent hits.
            pad = radius + 1e-9
            for u in range(math.floor((x-pad)/4), math.floor((x+pad)/4)+1):
                for v in range(math.floor((z-pad)/4), math.floor((z+pad)/4)+1):
                    cells.setdefault((u,v), []).append(circle)

    def nearby(a,b):
        if not cells:
            return disks
        x0, z0 = math.floor(a[0]/4), math.floor(a[2]/4)
        x1, z1 = math.floor(b[0]/4), math.floor(b[2]/4)
        if (x0, z0) == (x1, z1):
            return cells.get((x0,z0), ())
        # An unusually long validation chord must not enumerate a map-wide
        # rectangle. A bounded scan of all disks is safer and cheaper there.
        if (abs(x1-x0)+1)*(abs(z1-z0)+1) > 16:
            return disks
        candidates = set()
        for u in range(min(x0,x1), max(x0,x1)+1):
            for v in range(min(z0,z1), max(z0,z1)+1):
                candidates.update(cells.get((u,v), ()))
        return candidates

    def check(a,b):
        result = sweep(a,b)
        if result is not None and result is not True:
            return result
        dx,dz = b[0]-a[0], b[2]-a[2]
        length2 = dx*dx+dz*dz or 1.
        for x,z,radius in nearby(a,b):
            t = ((x-a[0])*dx+(z-a[2])*dz)/length2
            t = min(1.,max(0.,t))
            if math.hypot(a[0]+t*dx-x,a[2]+t*dz-z) <= radius:
                raise TraceError("mapped obstacle rehearsal barrier")
        return result
    return check


def rehearse_plan(path: str | Path, *, scenario="pause", half_width=1.0, attack_at=(),
                  hostiles=1, displacements=(), wave_at=(), blockers=(), waves_per_fight=1,
                  prolonged=False, surface_profile=None, height_at=None, validate_sweep=None,
                  bridge_bounds=(), damage_per_second=0, heal_response=True, emergency=False, emergency_response=True,
                  last_stand=False, reinforce=False, late_hostiles=0, late_delay=.4,
                  repeated=False, late_delays=(), late_counts=(), ambush_on_detour=False, late_dps=0) -> dict:
    """Read one bounded snapshot for both the rehearsal and the plan digest."""
    raw = _read_bounded(Path(path), MAX_BYTES, "route plan")
    return rehearse_bytes(raw, scenario=scenario, half_width=half_width, attack_at=attack_at,
                          hostiles=hostiles, displacements=displacements,
                          wave_at=wave_at, blockers=blockers, waves_per_fight=waves_per_fight, prolonged=prolonged,
                          surface_profile=surface_profile, height_at=height_at, validate_sweep=validate_sweep,
                          bridge_bounds=bridge_bounds, damage_per_second=damage_per_second,
                          heal_response=heal_response, emergency=emergency, emergency_response=emergency_response,
                          last_stand=last_stand, reinforce=reinforce, late_hostiles=late_hostiles,
                          late_delay=late_delay, repeated=repeated, late_delays=late_delays,
                          late_counts=late_counts, ambush_on_detour=ambush_on_detour, late_dps=late_dps)


def rehearse_bytes(raw: bytes, *, scenario="pause", half_width=1.0, attack_at=(),
                   hostiles=1, displacements=(), wave_at=(), blockers=(), waves_per_fight=1,
                   prolonged=False, surface_profile=None, height_at=None, validate_sweep=None,
                   bridge_bounds=(), damage_per_second=0, heal_response=True, emergency=False, emergency_response=True,
                   last_stand=False, reinforce=False, late_hostiles=0, late_delay=.4,
                   repeated=False, late_delays=(), late_counts=(), ambush_on_detour=False, late_dps=0,
                   tight_bends=False, turn_hint=None, tree_guides=()) -> dict:
    """Return a bounded model trace with seconds and zero-based point indices.

    The optional tighter terrain approach applies to this new rehearsal
    only. It cannot restart a stopped route or replace previous evidence.
    """
    if type(raw) is not bytes:
        raise TraceError("expected the original route plan bytes")
    if scenario not in SCENARIOS:
        raise TraceError("unknown encounter scenario")
    width = _bounded_number(half_width, "half width", .25, 4.)
    plan = loads_plan(raw)
    if type(hostiles) is not int or not 1 <= hostiles <= 6:
        raise TraceError("expected 1 to 6 hostile actors")
    if (type(damage_per_second) is not int or not 0 <= damage_per_second <= 100
            or type(heal_response) is not bool or damage_per_second and hostiles < 2):
        raise TraceError("use 0–100 HP loss per second with groups of 2 to 6")
    if (type(emergency) is not bool or type(emergency_response) is not bool
            or emergency and not damage_per_second or not emergency_response and not emergency):
        raise TraceError("emergency defense requires incoming damage and an enabled shield test")
    if type(last_stand) is not bool or last_stand and not emergency:
        raise TraceError("last stand requires an emergency shield scenario")
    if type(repeated) is not bool or repeated and not reinforce:
        raise TraceError("repeated defense requires reinforcement checks")
    if (type(reinforce) is not bool or type(late_hostiles) is not int
            or late_hostiles not in (0, 2, 3, 4, 5, 6) or (reinforce or late_hostiles) and not last_stand):
        raise TraceError("late groups require last stand and 2 to 6 attackers")
    if type(late_counts) not in (tuple,list) or len(late_counts) > 5 or late_counts and (
            late_hostiles or not repeated or any(type(n) is not int or n not in (1, 2) for n in late_counts)):
        raise TraceError("use one or two attackers per repeated late group")
    delay = _bounded_number(late_delay, "late arrival delay", .05, 2.5)
    if (not (late_hostiles or late_counts) and delay != .4) or abs(delay*20-round(delay*20)) > 1e-8:
        raise TraceError("use 0.05-second steps with a late group")
    # Scheduling and defense are independent. Tests can send an excessive
    # fifth group, or the same schedule with repeated defense disabled.
    if type(late_delays) not in (tuple,list) or len(late_delays) > 5:
        raise TraceError("use at most five ordered late delays")
    if late_delays and (not (late_hostiles or late_counts) or delay != .4):
        raise TraceError("late delays require a group and replace the single delay")
    offsets = []
    for value in late_delays:
        seconds = _bounded_number(value, "late arrival delay", .05, 5.5)
        frame = round(seconds*20)
        if abs(seconds*20-frame) > 1e-8 or offsets and frame <= offsets[-1]:
            raise TraceError("use increasing late delays in 0.05-second steps")
        offsets.append(frame)
    if (late_hostiles or late_counts) and not offsets:
        offsets.append(round(delay*20))
    if late_counts and len(late_counts) != len(offsets):
        raise TraceError("each late group needs one arrival delay")
    counts = tuple(late_counts) or (late_hostiles,)*len(offsets)
    if type(late_dps) is not int or not 0 <= late_dps <= 100 or late_dps and not counts:
        raise TraceError("late damage requires scheduled attackers and 0–100 HP/s each")
    if type(prolonged) is not bool or (prolonged and hostiles < 2):
        raise TraceError("prolonged combat requires groups of 2 to 6")
    limit = 9 if prolonged else 3
    if type(waves_per_fight) is not int or not 1 <= waves_per_fight <= limit:
        raise TraceError(f"expected 1 to {limit} waves per planned fight")
    arrivals = []
    for value in wave_at:
        t = _bounded_number(value, "wave time", 0, 400)
        if len(arrivals) >= 32 or (arrivals and t <= arrivals[-1]):
            raise TraceError("use at most 32 increasing wave times")
        arrivals.append(t)
    if hostiles == 1 and (arrivals or waves_per_fight > 1):
        raise TraceError("reinforcements require groups of 2 to 6")
    circles = []
    for disk in blockers:
        if type(disk) not in (tuple,list) or len(disk) != 3 or len(circles) >= MAX_BLOCKERS:
            raise TraceError(f"expected at most {MAX_BLOCKERS} XZ and radius triples")
        x,z = (_bounded_number(v,"blocker coordinate",-1e6,1e6) for v in disk[:2])
        circles.append((x,z,_bounded_number(disk[2],"blocker radius",.01,20.)))
    knocks = []
    for event in displacements:
        if type(event) not in (tuple,list) or len(event) != 3 or len(knocks) >= 32:
            raise TraceError("expected at most 32 displacement triples")
        when = _bounded_number(event[0], "displacement time", 0, 400)
        dx,dz = (_bounded_number(v, "displacement", -20, 20) for v in event[1:])
        if (knocks and when <= knocks[-1][0]) or not (dx or dz):
            raise TraceError("use increasing times and nonzero displacements")
        knocks.append((when,dx,dz))
    if (knocks or circles) and not all(callable(f) for f in (height_at,surface_profile,validate_sweep)):
        raise TraceError("displacements and barriers require terrain and collision checks")
    if type(ambush_on_detour) is not bool or ambush_on_detour and (
            not circles or plan["intent"] != "travel_and_defend" or not reinforce
            or scenario != "recovered" or attack_at or arrivals or knocks):
        raise TraceError("detour ambushes require mapped barriers and a defensive reinforcement trial")
    if circles:
        validate_sweep = _blocked_sweep(validate_sweep, circles)
    options = dict(half_width=width, surface_profile=surface_profile, bridge_bounds=bridge_bounds,
                   height_at=height_at, validate_sweep=validate_sweep, tight_bends=tight_bends,
                   turn_hint=turn_hint)
    if tree_guides:
        if hostiles != 1 or attack_at or circles or knocks:
            raise TraceError("tree preflight cannot change a scheduled trial")
        options["tree_guides"] = tree_guides
    if hostiles > 1:
        if damage_per_second:
            options["recovery"] = True
        if emergency:
            options["emergency"] = True
        if last_stand:
            options["last_stand"] = True
        if reinforce:
            options["reinforce"] = True
        if repeated:
            options["repeated"] = True
        route = WaveRoute(plan, ACTOR, prolonged=prolonged, **options)
    else:
        route = SavedRoute(plan, ACTOR, **options)
    applied, rejoins = [], []
    waves, scheduled = [], []
    holds = []
    held_since = None
    points = route.points
    missing = [i for i, p in enumerate(points) if p["xyz"][1] is None]
    samples, events, actions = [], [], []
    defenses, emergencies, stands = [], [], []
    reinforcements = []
    late_due = {}
    late_ids = set()
    late_half = 1
    ambushed = set()
    shield_until = -1.
    hp, fighting_frames, resting_frames = 100, 0, 0
    response_due = None
    xyz = tuple(points[0]["xyz"])
    yaw = bearing(xyz, points[1]["xyz"])
    dt = .05
    attacks = [_bounded_number(a, "attack time", 0, 400) for a in attack_at]
    if len(attacks) > 32 or any(a >= b for a, b in zip(attacks, attacks[1:])):
        raise TraceError("use at most 32 increasing attack times")
    index = resumes = 0
    interrupted = clear_seen = False
    start = strike_tick = None
    status, reason = "blocked", "sample-budget"
    target = route.target
    backend = _MemoryKeys()
    session = SessionBinding("offline", 1, 1, "0"*64, 1, ACTOR, plan["mapId"])
    tick = 0.
    # Apply every movement decision through the same gate as a held-key
    # driver. The only backend here records transitions in local memory.
    with HeldInputController(session, backend, clock=lambda: tick) as controller:
        for i in range(MAX_SAMPLES):
            tick = round(i*dt, 6)
            if xyz[1] is None:
                status, reason = "blocked", "unknown-height"
                break
            incoming = []
            if route.waiting and start is None:
                if scenario == "pause":
                    status, reason = "paused", "fight-not-modeled"
                    break
                start = i
                incoming.append(str(i))
                # Relative to the actual stop, even if the approach was delayed.
                scheduled.extend(i+15*n for n in range(1,waves_per_fight))
            new_hit = False
            # Position-triggered trials stay aligned to actual detour motion
            # even when a different approach or fight changes elapsed time.
            # Inject once on the first measured step, then after every two
            # completed U turns. Never use a timer to assume a turn was made.
            if ambush_on_detour and start is None and samples and "W" in samples[-1]["movement"]:
                prior = samples[-1]
                bypass = prior.get("returnIndex")
                if bypass is not None and rejoins[bypass]["reroute"]:
                    done = prior.get("turnsPassed", 0)
                    section = (bypass, done//2)
                    if (section not in ambushed and done < max(1, rejoins[bypass]["switchbacks"])
                            and math.dist(xyz[::2], prior["xyz"][::2]) > 1e-6):
                        ambushed.add(section)
                        start, strike_tick = i, None
                        incoming.append(f"detour-{i}")
                        scheduled.extend(i+15*n for n in range(1,waves_per_fight))
                        events.append(dict(time=tick, xyz=list(xyz), state="ambush",
                                           pointIndex=route.target, reason="observed-detour-step",
                                           returnIndex=bypass, turnsPassed=done))
            while index < len(attacks) and tick >= attacks[index]:
                # Repeated damage during a single battle does not create
                # another encounter or reset the fault schedule. A new
                # attacker after an observed clear can interrupt healing.
                new_hit = True
                if start is None or (strike_tick is not None and clear_seen):
                    start = i
                    strike_tick = None
                    incoming.append(str(i))
                index += 1
            # Unlike repeated damage, an explicit arrival introduces a new
            # roster. Never restart the safety clock or discard survivors.
            while arrivals and arrivals[0] <= tick:
                arrivals.pop(0)
                incoming.append(f"extra-{i}-{len(incoming)}")
            if scheduled and scheduled[0] == i:
                scheduled.pop(0)
                incoming.append(f"planned-{i}")
            # A late group has its own roster. Never restart the hold or
            # grant another shield when adding it to an ongoing fight.
            # Retain all scheduled arrivals even after a clear. A new
            # attacker during rest must be observed, never silently dropped.
            late_tokens = late_due.pop(i, {})
            late_ids.update(late_tokens)
            incoming.extend(late_tokens)
            if hostiles > 1 and incoming:
                if start is None:
                    start = i
                strike_tick = None
                new_hit = True
                for token in incoming:
                    count = late_tokens.get(token, hostiles)
                    route.observe_wave(token, xyz, count, scenario in ("recovered","pause"))
                    waves.append(dict(time=tick, xyz=list(xyz), count=count, encounter=token))
                    events.append(dict(time=tick, xyz=list(xyz), state="wave", pointIndex=route.target,
                                       count=count, reason="late-arrival" if token in late_tokens else "hostile-arrival"))
            # Recovery in this scenario depends on the simulated strike.
            # A withheld or out-of-range action cannot silently win a fight.
            age = None if start is None else (i-start)*dt
            outcome = scenario
            if start is not None and scenario in ("recovered", "pause"):
                survivors = hostiles > 1 and route.survivors
                outcome = "persistent" if strike_tick is None or survivors else "recovered"
                if outcome == "recovered":
                    age = (i-strike_tick)*dt
            health = _health(tick, age, outcome, not backend.keys)
            extra = active_late = 0
            # Keep the HP model independent from the controller. Incoming
            # groups never reset damage. An unacknowledged request earns no
            # health, and combat ending takes time to restore full health.
            if damage_per_second and not health.dead:
                if health.combat:
                    if not fighting_frames:
                        hp = min(hp,health.current)
                    resting_frames = 0
                    if fighting_frames and fighting_frames % 10 == 0 and tick > shield_until:
                        # Alternate floor/ceil at half-second ticks for odd rates.
                        hp -= (damage_per_second+(fighting_frames//10)%2)//2
                        # Pulse before any strike at this timestamp. Carry
                        # half HP across groups on the original attack clock.
                        if late_dps and late_ids:
                            active_late = route.live_count(late_ids)
                            extra, late_half = divmod(late_half + active_late*late_dps, 2)
                            hp -= extra
                    fighting_frames += 1
                else:
                    fighting_frames = 0
                    late_ids.clear()
                    late_half = 1
                    resting_frames += 1
                    if resting_frames % 5 == 0 and response_due is None:
                        hp = min(100,hp+10)
                if response_due is not None and i == response_due and hp > 0 and heal_response:
                    hp = min(100,hp+35)
                health = replace(health,current=max(0,hp),dead=hp<=0)
            if new_hit:
                health = replace(health, attacked=True)
            combat = (CombatFrame(xyz, True, True, encounter_id=str(start)) if health.combat
                      else CombatFrame(area_clear=not health.attacked))
            clear_seen = combat.area_clear
            knocked = None
            if knocks and tick >= knocks[0][0]:
                if not health.combat:
                    raise TraceError("displacement requires an active combat frame")
                _,dx,dz = knocks.pop(0)
                x,z = xyz[0]+dx,xyz[2]+dz
                height = height_at(x,z)
                # No ground at the measured XZ must block the route. Leave
                # the last Y unchanged for the rejected observation only.
                landed = (x,xyz[1] if height is None else height,z)
                knocked = dict(time=tick, fromXYZ=list(xyz), xyz=list(landed))
                applied.append(knocked)
                xyz = landed
            d = route.update(xyz, yaw, health, combat)
            motion, target = d.motion, d.target
            state = motion.state
            keys = []
            if motion.forward:
                keys.append("W")
            if motion.turn_degrees:
                keys.append("D" if motion.turn_degrees > 0 else "A")
            if state in ("stopped", "blocked", "arrived"):
                controller.stop(motion.reason)
            else:
                pose = LivePose(session, i+1, tick, xyz, yaw, True, True, tick)
                controller.apply(keys, pose)
            if backend.keys != set(keys):
                raise TraceError("offline movement gate mismatch")
            # Distinguish time spent fighting and healing from travel, turns
            # and settling. A blocked or final stop can also end a hold.
            if state == "holding" and held_since is None:
                held_since = tick
            elif state != "holding" and held_since is not None:
                holds.append(dict(start=held_since, end=tick, seconds=round(tick-held_since,6),
                                  reason=motion.reason))
                held_since = None
            if state == "holding":
                interrupted = True
            elif interrupted and keys:
                resumes += 1
                interrupted = False
            if d.ability:
                if backend.keys or not health.released:
                    raise TraceError("combat without confirmed movement release")
                strike_tick = i
                actions.append(dict(time=tick, pointIndex=target, ability=d.ability,
                                    binding="4", planned=route.waiting, xyz=list(xyz)))
                if hostiles > 1:
                    actions[-1].update(route.hit)
            row = dict(time=tick, pointIndex=target, xyz=list(xyz), state=state)
            if active_late:
                row.update(lateDamage=extra, activeLate=active_late)
            if emergency and route.emergency_request is not None:
                request = route.emergency_request
                if state != "holding" or keys or not health.released or d.ability or route.recovery_request:
                    raise TraceError("unsafe emergency request")
                # Retire any failed heal. The shield can prevent damage but
                # cannot restore HP or change the observed hostile count.
                response_due = None
                if emergency_response:
                    shield_until = request["deadline"]
                emergencies.append(dict(time=tick, xyz=list(xyz), pointIndex=target,
                                        health=health.current, reason=request["reason"], deadline=request["deadline"]))
                events.append(dict(row, state="emergency", reason=request["reason"], hp=health.current))
            if last_stand and route.last_stand_request is not None:
                attempt = route.last_stand_request
                for ordinal, (offset, count) in enumerate(zip(offsets, counts), 1):
                    # Every offset is relative to the original loss, never
                    # to the previous strike or the previous reinforcement.
                    late_due.setdefault(i+offset, {})[f"late-{i}-{ordinal}"] = count
                if (state != "holding" or keys or not health.released or d.ability
                        or route.emergency_request or route.recovery_request or not emergencies):
                    raise TraceError("unsafe last stand")
                # A failed shield provides no benefit. All subsequent damage
                # and cooldowns continue on the original encounter clock.
                shield_until = -1.
                stands.append(dict(time=tick, xyz=list(xyz), pointIndex=target, health=health.current,
                                   reason=attempt["reason"], remaining=attempt["remaining"],
                                   deadline=attempt["deadline"], reserve=attempt["reserve"]))
                events.append(dict(row, state="last-stand", reason=attempt["reason"],
                                   hp=health.current, remaining=attempt["remaining"], reserve=attempt["reserve"]))
            if reinforce and route.reinforcement_admitted is not None:
                group = route.reinforcement_admitted
                if (not stands or state != "holding" or keys or not health.released or d.ability
                        or group["deadline"] != stands[-1]["deadline"]):
                    raise TraceError("unsafe late group decision")
                reinforcements.append(dict(group))
                row["reinforced"] = group["count"]
                row["lateGroup"] = group.get("ordinal", 1)
                events.append(dict(row, state="reinforced", reason="rechecked-reserve",
                                   remaining=group["remaining"], reserve=group["reserve"], hp=health.current))
            if stands and "clearedAt" not in stands[-1] and not health.combat and not route.survivors and (
                    state == "holding" and health.released and combat.area_clear and not health.dead):
                stands[-1].update(clearedAt=tick, healthAtClear=health.current)
                events.append(dict(row, state="stand-clear", reason="observed-clear", hp=health.current))
            if last_stand and route.last_stand_active:
                row["lastStand"] = True
            elif emergency and route.emergency_active:
                row["emergency"] = True
            if damage_per_second and route.recovery_request is not None:
                if state != "holding" or keys or not health.released or d.ability or response_due is not None:
                    raise TraceError("unsafe recovery request")
                response_due = i+5
                defenses.append(dict(time=tick, xyz=list(xyz), pointIndex=target,
                                     health=health.current,charge=route.recovery_request["charge"]))
                row["defense"] = "requested"
                events.append(dict(row,state="recovery-request", reason="falling-health", hp=health.current))
            if damage_per_second and route.recovery_confirmed:
                if response_due is None or i < response_due or not heal_response:
                    raise TraceError("unobserved recovery")
                defenses[-1].update(confirmedAt=tick,healthAfter=health.current)
                response_due = None
                row["defense"] = "confirmed"
                events.append(dict(row,state="recovery-confirmed",reason="observed-rise",hp=health.current))
            if prolonged and state == "holding":
                row["heldSeconds"] = round(tick-held_since,6)
                if emergency and route.rest_only:
                    row["restOnly"] = True
                    if not samples[-1].get("restOnly"):
                        events.append(dict(row, state="resting", reason="postcombat-recovery", hp=health.current))
                if row["heldSeconds"] >= 12 and samples[-1].get("heldSeconds",0) < 12:
                    events.append(dict(row, state="extended", reason="rest-only" if row.get("restOnly") else "confirmed-progress"))
            if hostiles > 1 and health.combat:
                row["hostilesLeft"] = route.survivors
            if knocked:
                row["displaced"] = True
                events.append(dict(row, state="displaced", reason="combat-displacement"))
            anchor = route.rejoin_anchor if state not in ("holding","blocked","stopped") else None
            if tree_guides and route.follower and state not in ("blocked", "stopped", "arrived"):
                # This is a new departure, not a continuation of the failed
                # attempt. Record the actual corridor and observed stop.
                goal = points[target]["xyz"]
                if not rejoins:
                    guides = [list(p) for p in route.follower.path.guides]
                    detail = dict(preplanned=True, detour=True, reroute=True, bends=len(guides)-2,
                                  advanceXZ=math.dist(xyz[::2],goal[::2]), switchbacks=0,
                                  tight=bool(route.follower.tight_indices))
                    rejoins.append(dict(time=tick, xyz=list(xyz), anchor=list(goal), pointIndex=target,
                                        guides=guides, **detail))
                    events.append(dict(row, state="rejoining", reason="tree-detour", **detail))
                if state == "settled":
                    rejoins[0].update(settledAt=tick, missXZ=math.dist(xyz[::2],goal[::2]))
                    events.append(dict(row, state="rejoined", reason="detour-settled"))
                else:
                    row.update(returnIndex=0, returnTo=list(goal))
            # A second fight can pause the same correction. Count only a
            # measured arrival at the original anchor as a completed return.
            if anchor is not None and (not rejoins or "settledAt" in rejoins[-1]):
                correction = route.station_return or route.follower.active
                guides = [list(p) for p in correction.path.guides]
                advance = 0. if route.station_return else route.follower.rejoin_advance
                bypass = not route.station_return and route.follower.rejoin_bypass
                bends = route.follower.rejoin_bends if bypass else 0
                tight = route.follower.rejoin_tight if bends else False
                turns = route.follower.rejoin_switchbacks if tight else 0
                rejoins.append(dict(time=tick, xyz=list(xyz), anchor=list(anchor), pointIndex=target,
                                    guides=guides, detour=len(guides)>2, advanceXZ=advance, reroute=bypass, bends=bends, tight=tight, switchbacks=turns))
                if turns >= 2:
                    # Only report a completed reversal at a measured exit
                    # vertex. A nearby parallel arm or a proposed detour is
                    # not evidence that the turn has been walked.
                    rejoins[-1].update(turnExits=list(correction.rejoin_turn_exits), passedTurns=[])
                events.append(dict(row, state="rejoining", reason="forward-rejoin" if advance else "return-to-interruption",
                                   detour=len(guides)>2, advanceXZ=advance, reroute=bypass, bends=bends, tight=tight, switchbacks=turns))
            if anchor is not None:
                row["returnTo"] = list(anchor)
                row["returnIndex"] = len(rejoins)-1
            if rejoins and "turnExits" in rejoins[-1] and "settledAt" not in rejoins[-1]:
                chain = rejoins[-1]
                exits, passed = chain["turnExits"], chain["passedTurns"]
                # Retain the same chain in the visual replay through combat,
                # even though the hold suppresses every movement intent.
                row["returnIndex"] = len(rejoins)-1
                if anchor is not None and len(passed) < len(exits):
                    point = chain["guides"][exits[len(passed)]]
                    if math.dist(xyz[::2], point[::2]) <= .01 and abs(xyz[1]-point[1]) <= .10:
                        passed.append(tick)
                        events.append(dict(row, state="switchback", reason="observed-turn-exit",
                                           turn=len(passed), total=len(exits)))
                row["turnsPassed"] = len(passed)
                if state == "holding" and samples and samples[-1]["state"] != "holding":
                    events.append(dict(row, state="detour-paused", reason=motion.reason, total=len(exits)))
                elif keys and samples and samples[-1]["state"] == "holding":
                    events.append(dict(row, state="detour-resumed", reason=motion.reason, total=len(exits)))
            if motion.reason in ("rejoined","station-rejoined"):
                goal = rejoins[-1]["anchor"]
                rejoins[-1].update(settledAt=tick, missXZ=math.dist(xyz[::2],goal[::2]))
                events.append(dict(row, state="rejoined", reason=motion.reason))
            turn_seconds = abs(motion.turn_degrees)/route.follower.rate if motion.turn_degrees else 0.
            samples.append(dict(row, yaw=yaw, released=health.released,
                                forwardSeconds=motion.forward_seconds, turnDegrees=motion.turn_degrees,
                                turnSeconds=turn_seconds,
                                movement=keys, ability=d.ability, health=health.current,
                                combat=health.combat))
            if not events or (events[-1]["state"], events[-1]["pointIndex"]) != (state, target):
                events.append(dict(row, reason=motion.reason))
            if d.ability:
                events.append(dict(row, state="sweeping-strike", reason="simulated-4"))
            if state in ("stopped", "blocked", "arrived"):
                status, reason = state, motion.reason
                break
            if start is not None and state != "holding":
                start = strike_tick = None
            # Integrate only admitted motion, using the same XYZ prediction
            # checked by the corridor and any optional ground/sweep callbacks.
            # Release each partial command at its own deadline. Otherwise
            # W would outlive the modeled braking step or a small final turn
            # would be applied for an entire observation interval.
            deadlines = {key: motion.forward_seconds if key == "W" else turn_seconds for key in keys}
            for duration in sorted(set(deadlines.values())):
                if duration < dt-1e-10:
                    tick = row["time"]+duration
                    controller.apply([k for k in keys if deadlines[k] > duration], pose)
            if "W" in keys:
                xyz = d.next_xyz
            yaw = _angle_delta(yaw+motion.turn_degrees, 0.)

    elapsed = samples[-1]["time"] if samples else 0.
    if held_since is not None:
        holds.append(dict(start=held_since, end=elapsed, seconds=round(elapsed-held_since,6),
                          reason=reason))
    if not events or events[-1]["state"] != status:
        events.append(dict(time=elapsed, pointIndex=target, xyz=list(xyz), state=status, reason=reason))
    # Reaching the destination does not prove we defended a requested
    # schedule. An arrival after the hold may have begun a separate fight.
    # Count only groups admitted against their original shield-loss budget.
    incomplete = bool(offsets and (not stands or len(reinforcements) < len(stands)*len(offsets)))
    report = dict(schema="taxi.plan-rehearsal/1", classification="OFFLINE_MODEL_ONLY",
                planSha256=hashlib.sha256(raw).hexdigest(), scenario=scenario, halfWidth=width,
                status=status, reason=reason, elapsedSeconds=elapsed, requiredStops=route.targets,
                settledStops=route.settled, missingHeightIndices=missing, samples=samples, events=events,
                simulatedActions=actions, resumes=resumes, recoveries=route.guard.resumes,
                reinforce=reinforce, lateHostiles=late_hostiles, lateDelay=offsets[0]/20 if offsets else delay,
                repeated=repeated, lateDelays=[f/20 for f in offsets], lateCounts=list(counts),
                lateTrialIncomplete=incomplete,
                lateDamagePerSecond=late_dps, extraDamage=sum(s.get("lateDamage", 0) for s in samples),
                ambushOnDetour=ambush_on_detour, detourAmbushes=len(ambushed),
                reinforcements=reinforcements,
                reserveRefusal=route.reserve_refusal if hostiles > 1 else None,
                pendingLateArrivals=[f/20 for f in sorted(late_due) for _ in late_due[f]],
                lastStand=last_stand, lastStands=stands,
                emergency=emergency, emergencyResponse=emergency_response, emergencies=emergencies,
                damagePerSecond=damage_per_second, healResponse=heal_response, defenses=defenses,
                minimumHealth=min((s["health"] for s in samples),default=None),
                holds=holds, prolonged=prolonged, extensions=route.extensions if prolonged else 0,
                hostiles=hostiles, displacements=applied, unusedDisplacements=knocks, rejoins=rejoins,
                waves=waves, unusedWaves=arrivals, blockers=circles, wavesPerFight=waves_per_fight,
                unusedAttacks=attacks[index:], lastObservedRelease=samples[-1]["released"] if samples else None,
                movementEdges=backend.edges, releasedAtEnd=not backend.keys,
                gameInputSent=False, physicalQualification=False, worldCollisionVerified=False,
                combatOutcomeVerified=False, requiresFreshQualification=True, executionEligible=False)
    if tight_bends:
        report["tightBends"] = route.tight_guides
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rehearse a saved Taxi route offline.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS, default="pause")
    parser.add_argument("--hostiles", type=int, default=1, help="synthetic group size, 1 to 6")
    parser.add_argument("--wave-at", type=float, action="append", default=[], help="new group at this second")
    parser.add_argument("--waves-per-fight", type=int, default=1, help="1–3 groups, up to 9 with --prolonged")
    parser.add_argument("--prolonged", action="store_true", help="model progress-based combat extensions")
    parser.add_argument("--damage-per-second", type=int, default=0, help="synthetic incoming HP loss in combat")
    parser.add_argument("--late-dps", type=int, default=0, help="extra HP/s per surviving reinforcement")
    parser.add_argument("--emergency", action="store_true", help="test one temporary shield if healing fails or runs out")
    parser.add_argument("--reinforce", action="store_true", help="reassess one small group after shield loss")
    parser.add_argument("--late-hostiles", type=int, default=0, help="add 2–6 attackers during the last stand")
    parser.add_argument("--late-count", type=int, action="append", default=[],
                        help="one or two late attackers per delay, instead of --late-hostiles")
    parser.add_argument("--repeated", action="store_true", help="reassess successive late pairs after shield loss")
    parser.add_argument("--late-delay", type=float, action="append", default=[],
                        help="seconds from shield loss to each group, repeat for multiple arrivals")
    parser.add_argument("--last-stand", action="store_true", help="test finishing a small group after shield loss")
    parser.add_argument("--no-emergency-response", action="store_true", help="let incoming damage through the shield")
    parser.add_argument("--no-heal-response", action="store_true", help="simulate a failed recovery")
    parser.add_argument("--attack-at", type=float, action="append", default=[],
                        help="inject an ambush at this elapsed second, repeatable")
    parser.add_argument("--half-width", type=float, default=1., help="assumed corridor half width in source units")
    parser.add_argument("--out", type=Path, help="new JSON trace file, otherwise print the trace")
    args = parser.parse_args(argv)
    try:
        report = rehearse_plan(args.plan, scenario=args.scenario, half_width=args.half_width,
                               attack_at=args.attack_at, hostiles=args.hostiles,
                               wave_at=args.wave_at, waves_per_fight=args.waves_per_fight, prolonged=args.prolonged,
                               damage_per_second=args.damage_per_second, heal_response=not args.no_heal_response,
                               emergency=args.emergency, emergency_response=not args.no_emergency_response,
                               last_stand=args.last_stand, reinforce=args.reinforce,
                               late_hostiles=args.late_hostiles, repeated=args.repeated,
                               late_delays=args.late_delay, late_counts=args.late_count, late_dps=args.late_dps)
        text = json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n"
        if len(text) > MAX_RESULT_BYTES:  # ASCII JSON, including the final newline
            raise TraceError("rehearsal exceeds 4 MiB")
        if args.out:
            with args.out.open("xb") as stream:
                stream.write(text.encode("ascii"))
            print(json.dumps({k: v for k, v in report.items() if k not in ("samples", "events")}))
        else:
            print(text, end="")
        complete = (report["status"] == "arrived" and not report["unusedAttacks"]
                    and not report["unusedWaves"] and not report["lateTrialIncomplete"])
        return 0 if complete else 1
    except (OSError, TraceError) as exc:
        parser.exit(2, f"Cannot rehearse the plan. {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
