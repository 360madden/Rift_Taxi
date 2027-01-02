-- IA discovery diagnostics for public unit observations. This module can
-- read one journal snapshot and unit details. It never writes s, attempts,
-- the status grid, macros or selection. Its labels describe evidence only.
-- Consume each review in the current snapshot. Even "candidate" is neither
-- a visibility/line-of-sight guarantee nor permission to act.
local _,taxi=...

-- The Kingsward hunt uses an uninflected collective. Preserve only
-- attested role labels as research hints. Other words after a faction,
-- similarly spelled units and unobserved aliases need their own evidence.
-- No public roster, template, quest key or location enters this lookup.
local awakened={
    ["awakened devotee"]=true,["awakened corruptor"]=true,["awakened patrolman"]=true
}

-- The game displayed this complete kill instruction on a differently
-- named live hostile. Bind both strings, never just the faction. The
-- observation supports a tip and the existing private variant bucket,
-- never targetReason, partial targeting, contribution or the link.
local cultists="abyssal darktide cultists"
local warblade="darktide warblade"
local function observedRole(q,label)
    if label=="kill abyssal darktide cultists" and taxi.words(q.name)==cultists then return warblade end
end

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
    local hunt=mode=="hunt" or mode=="destructible"
    -- Some maps name a species followed by a role. Only derive a pattern
    -- from a single plural noun. Do not add this rule to the live matcher.
    local variant
    if mode=="hunt" and subject and #subject<=64 and subject:match("^%a+s$") then
        local root=taxi.searchName(subject)
        if #root>=5 and root~=subject then variant="^"..root.." %a%a%a+$" end
    end
    local label=taxi.label(o)
    return {mode=mode,subject=subject,hint=hint,variant=variant,label=label,index=s.index,quest=s.quest.id,
        role=mode=="hunt" and observedRole(s.quest,label),
        hunt=hunt,propOnly=s.task and s.task.propOnly,
        leaders=hunt and taxi.leaderGroup(subject),family=hunt and taxi.creatureFamily(subject)}
end

local function finite(n)
    return type(n)=="number" and n>-math.huge and n<math.huge
end

-- Reject only impossible *names*. Checking targetReason on every unrelated
-- unit reparses the same instruction. Use the real matcher for each branch
-- including age variants, family names and named leaders. Memoize only the
-- last impossible label for repeated bystanders. No cached ID, position or
-- health can establish eligibility, even for two identical names.
local function possible(plan,name)
    if type(name)~="string" or name==plan.miss then return false end
    if plan.hint and taxi.words(name)==plan.hint then return true,"spelling" end
    local subject=plan.subject
    if plan.hunt then
        if plan.role and #name==#plan.role and name:lower()==plan.role then return true,"name_variant" end
        -- These three whole labels are disjoint from the exact and
        -- age forms. Avoid a second normalization in same-role crowds.
        if subject=="awakened" and plan.mode=="hunt" and #name<=64 and awakened[name:lower()] then
            return true,"name_variant"
        end
        if taxi.discoveryHuntName(plan,name) then return true end
        if plan.variant and #name<=64 then
            -- The general -ies rule yields Faery. Retain the attested
            -- Faerie spelling for this role pattern only. A broad -ie
            -- fallback would invent singulars for unrelated objectives.
            local lower=name:lower()
            if lower:match(plan.variant) or (subject=="faeries" and lower:match("^faerie %a%a%a+$")) then
                return true,"name_variant"
            end
        end
    elseif plan.propOnly then
        if taxi.propMatch(subject,name) then return true end
    elseif taxi.exactSubject(subject,name) then return true end
    if #name<=256 then plan.miss=name end
    return false
end

-- Passive lexical check for uncertain zone responses. No eligibility
-- review or owner lookup. Reuse the same bounded spelling rules as the
-- regular survey without manufacturing a unit zone for reviewUnit.
function taxi.discoveryHint(plan,name)
    local match,hint=possible(plan,name)
    if match then return hint or "subject" end
end

-- Return reason, semantic class and (when measured) 3D world distance.
-- Resolve a specifier only after cheap filters. False specifiers can still
-- describe a visible unit. As in client.lua they prove no owner or binding.
function taxi.reviewUnit(plan,s,t,id,spec,marker,variantBudget,hover)
    if type(t)~="table" or not id or t.id~=id then return "missing" end
    if t.player or id==s.player.id then return "player" end
    if t.availability~="full" then return "partial" end
    if t.zone~=s.player.zone then return "zone" end
    -- A supplemental object mouseover is a private observation only.
    -- Keep even a healthy, friendly namesake out of the sighting ring.
    if hover then return "mouseover" end
    if not plan or not plan.subject or plan.cluesOnly then return "no_subject" end
    local match,hint=possible(plan,t.name)
    if not match then return "unrelated" end
    -- Test all current circles, including those farther from the observer.
    -- A name variant is only a rejection for offline study, even nearby.
    -- Reject cheap mismatches before any owner lookup or distance work.
    if hint=="name_variant" and (t.relation~="hostile"
        or t.owner or not finite(t.health) or t.health<=0
        or not taxi.mapAt(s,t.coordX,t.coordZ,marker)) then
        return "unrelated"
    end
    local objective=not hint and taxi.targetReason(s,t)=="objective"
    if plan.hunt and not hint and not objective and not taxi.exactSubject(plan.subject,t.name) then
        return "unrelated"
    end
    -- A string specifier costs up to two lookups before a private
    -- example is safe to retain. Spend that budget only on a possible
    -- new spelling. Never reuse the owner of a different same-name ID.
    -- Exact subjects still require all their usual checks.
    if hint=="name_variant" and type(spec)=="string" and variantBudget then
        if variantBudget.remaining==0 or (plan.saved and plan.saved[t.name:lower()]) then
            return "variant_unchecked"
        end
        variantBudget.remaining=variantBudget.remaining-1
    end
    if type(spec)=="string" and Inspect.Unit.Lookup(spec)~=id then return "rebound" end
    if t.owner or (type(spec)=="string" and Inspect.Unit.Lookup(spec..".owner")) then return "owned" end
    if t.offline or t.pvp or t.blocked or t.tagged=="other" then return "excluded" end
    if not finite(t.coordX) or not finite(t.coordY) or not finite(t.coordZ) then return "no_position" end
    local distance=taxi.distance(s.player,t)
    if not finite(distance) then return "no_position" end
    if hint then return hint,plan.mode,distance end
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

-- Reuse only the selected detail that sample() already rebound and
-- owner-checked. No roster scan, query, cache or saved unit. Let a real
-- attacker, assist or exact second bounty keep its ordinary guidance.
function taxi.selectedRole(s)
    local t,q=s.target,s.quest
    if not t or type(t.name)~="string" or #t.name~=#warblade or t.name:lower()~=warblade
        or not q or not s.map or not s.player.zone or q.complete or q.failed
        or not taxi.objectiveOpen(s.objective) or taxi.targetReason(s,t) then return end
    local plan=taxi.discoveryPlan(s)
    return plan and plan.role and taxi.reviewUnit(plan,s,t,t.id,nil,s.map.marker)=="name_variant"
end
