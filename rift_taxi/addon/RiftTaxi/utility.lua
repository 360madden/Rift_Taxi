-- Optional learned self-care and IA placement spell recognition. This
-- module never edits bindings or executes commands. All decisions are
-- re-evaluated from the current actor, role, journal and active book.
-- Missing tool metadata or an ambiguous match leaves the action unavailable.
local _, taxi = ...

local function eligible(a,id)
    return a.id==id and type(id)=="string" and type(a.name)=="string"
        and #a.name<=56 and a.name:match("^[%a][%a%d ':%-]*$") and not a.name:match(" $")
        and type(a.description)=="string" and not (a.ambiguous or a.passive or a.autoattack
            or a.continuous or a.stealthRequired or a.positioned or a.channeled)
        and (a.costPlanarCharge or 0)==0
end

-- A positive heal must name the caster in the first sentence. Exclude
-- health trades, targeted group spells, movement and secondary effects.
-- Require another, independent current a.target == p.id check before use.
local function healing(p,a)
    if (a.castingTime or 0)~=0 or a.target~=p.id then return end
    local text=a.description:lower():gsub("(%d),(%d%d%d)","%1%2")
    local rest=text:match("^heals the caster for (.+)$") or text:match("^heals you for (.+)$")
    if not rest then return end
    local percent=tonumber(rest:match("^(%d+)%% of maximum health%.?$"))
    if percent and percent>0 and percent<=100 and (p.healthMax or 0)>0 then
        return percent*p.healthMax/100
    end
    local n=rest:match("^(%d+) health%.?$") or rest:match("^(%d+) to %d+ health%.?$")
    if n and tonumber(n)>0 then return tonumber(n) end
end

local function toolMatches(a,subject)
    -- A grant can be a spell or a passive buff. Match both the displayed
    -- name and the actual effect. This never opens inventory, spends a
    -- charge, chooses a ground cursor or guesses a player's key binding.
    if (a.costPower or 0)~=0 or (a.costEnergy or 0)~=0 or (a.costMana or 0)~=0
        or (a.costCharge or 0)~=0 or (a.costSpirit or 0)~=0 then return false end
    local name=a.name:lower()
    if name~=subject and taxi.placeSubject({description=name})~=subject then return false end
    local desc=a.description:lower()
    if desc:find("[\r\n]") or desc:find("%.%s*%S") then return false end
    for _,word in ipairs({"damage","enemy","enemies","hostile","target","teleport","summon",
        "costs","consume","sacrifice","charge","spend","attack","movement","health"}) do
        if desc:find(word,1,true) then return false end
    end
    desc=desc:gsub("^places ","place "):gsub("^plants ","plant "):gsub("^deploys ","deploy ")
    return taxi.placeSubject({description=desc})==subject
end

local function usable(s,a)
    local p=s.player
    return a and not (p.pvp or p.afk or s.casting or a.unusable or a.outOfRange
        or a.currentCooldownPaused) and (a.currentCooldownRemaining or 0)<=0
        and (p.health or 0)>0 and (p.healthMax or 0)>0 and taxi.affordable(s,a,{})
end

function taxi.utilities(s,lockedHeal)
    if not s.quest or s.quest.complete or not s.objective or not taxi.linkEpoch then return end
    local subject=taxi.placeSubject(s.objective)
    local heal,rank,available,tool,ambiguous
    for id,a in pairs(s.abilities) do
        if eligible(a,id) then
            local score=healing(s.player,a)
            if score and (not lockedHeal or id==lockedHeal) then
                -- Prefer a ready spell before ranking its minimum effect.
                -- Keep one eligible binding even while on cooldown. Once
                -- locked, revalidate only the exact spell already bound.
                local ready=usable(s,a)
                if not heal or (ready and not available) or (ready==available
                    and (score>rank or (score==rank and id<heal.id))) then
                    heal,rank,available=a,score,ready
                end
            end
            if subject and s.beforeQuest and not s.beforeQuest[id] and toolMatches(a,subject) then
                if tool then ambiguous=true end
                tool=a
            end
        end
    end
    if ambiguous then tool=nil end
    return heal,tool
end

function taxi.canRecover(s,a)
    return usable(s,a) and a.target==s.player.id and s.player.health/s.player.healthMax<.55
end

function taxi.canPlace(s,a)
    if not usable(s,a) or s.player.combat or s.target or (a.target and a.target~=s.player.id)
        or s.player.health/s.player.healthMax<.55 then return false end
    local m=taxi.nearest(s)
    return m and m.y and m.y~=0 and (m.radius or 0)<=3 and (m.radius or 0)>=0
        and m.elevation and m.distance^2+m.elevation^2<=9
end
