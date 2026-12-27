-- IA discovery diagnostics for public unit observations. This module can
-- read one journal snapshot and unit details. It never writes s, attempts,
-- the status grid, macros or selection. Its labels describe evidence only.
-- Consume each review in the current snapshot. Even "candidate" is neither
-- a visibility/line-of-sight guarantee nor permission to act.
local _,taxi=...

-- Resolve once per objective. Preserve the exact slot even for sparse
-- journals. A placement or area-only task need not have an API unit at all.
function taxi.discoveryPlan(s)
    local o=s.objective
    if not s.quest or s.quest.domain~="instant" or not o or s.ambiguous then return end
    local subject,mode
    if s.tool then mode="ground"
    elseif s.task then
        subject=taxi.taskSubject(s.task)
        mode=s.task.supply and "collect" or s.task.mode
    else
        subject=taxi.killSubject(o)
        if subject then mode=taxi.destructible(o) and "destructible" or "hunt"
        elseif taxi.interactSubject(o) then subject,mode=taxi.interactSubject(o),"interact"
        elseif taxi.escortSubject(o) then subject,mode=taxi.escortSubject(o),"escort"
        else mode=taxi.defenseObjective(o) and "defense" or "marker" end
    end
    -- Cape Jule supplies a plural instruction. No retained observation
    -- establishes a corresponding singular unit. Keep this exception out
    -- of the shared matcher and secure button search name.
    local hint=subject=="storm legion automata" and "storm legion automaton" or nil
    return {mode=mode,subject=subject,hint=hint,label=taxi.label(o),index=s.index,quest=s.quest.id}
end

local function finite(n)
    return type(n)=="number" and n>-math.huge and n<math.huge
end

-- Return reason, semantic class and (when measured) 3D world distance.
-- Resolve a specifier only after cheap filters. False specifiers can still
-- describe a visible unit. As in client.lua they prove no owner or binding.
function taxi.reviewUnit(plan,s,t,id,spec)
    if type(t)~="table" or not id or t.id~=id then return "missing" end
    if t.player or id==s.player.id then return "player" end
    if t.availability~="full" then return "partial" end
    if t.zone~=s.player.zone then return "zone" end
    if not plan or not plan.subject then return "no_subject" end
    local subject=plan.subject
    local hint=plan.hint and taxi.words(t.name)==plan.hint
    local objective=taxi.targetReason(s,t)=="objective"
    if not hint and not objective and not taxi.exactSubject(subject,t.name) then return "unrelated" end
    if type(spec)=="string" and Inspect.Unit.Lookup(spec)~=id then return "rebound" end
    if t.owner or (type(spec)=="string" and Inspect.Unit.Lookup(spec..".owner")) then return "owned" end
    if t.offline or t.pvp or t.blocked or t.tagged=="other" then return "excluded" end
    if not finite(t.coordX) or not finite(t.coordY) or not finite(t.coordZ) then return "no_position" end
    local distance=taxi.distance(s.player,t)
    if not finite(distance) then return "no_position" end
    if hint then return "spelling",plan.mode,distance end
    local kind,reason=taxi.interactTarget(s,t,true)
    if not kind and objective then kind=plan.mode=="destructible" and "destructible" or "hunt" end
    if not kind and plan.mode=="escort" and type(spec)=="string" and taxi.escortTarget(s,t) then
        kind="escort"
    end
    if kind then return distance<=120 and "candidate" or "distant",kind,distance end
    if reason then return reason,plan.mode,distance end
    if t.combat or s.player.combat then return "combat",plan.mode,distance end
    if t.health==0 and t.loot~=s.player.id then return "loot_owner",plan.mode,distance end
    if t.relation then return "relation",plan.mode,distance end
    if t.health==nil then return "unproved_prop",plan.mode,distance end
    return "ineligible",plan.mode,distance
end
