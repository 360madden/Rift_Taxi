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

local function free(a)
    return (a.costPower or 0)==0 and (a.costEnergy or 0)==0 and (a.costMana or 0)==0
        and (a.costCharge or 0)==0 and (a.costSpirit or 0)==0
end

local function toolMatches(a,subject)
    -- A grant can be a spell or a passive buff. Match both the displayed
    -- name and the actual effect. This never opens inventory, spends a
    -- charge, chooses a ground cursor or guesses a player's key binding.
    if not free(a) then return false end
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

-- A targeted grant uses the same lower Quest button as placement,
-- but only on the verified unit. A matching ordinary skill or an item
-- in a bag is insufficient. Require a new unique ability, a full tool
-- name, and one simple effect explicitly naming the requested subject.
local effects={destroys=true,shatters=true,breaks=true,disables=true,repairs=true,decorates=true,assembles=true,
    frees=true,rescues=true,cleanses=true,purifies=true,activates=true,ignites=true,
    lights=true,extinguishes=true,opens=true,unlocks=true,seals=true,disarms=true,
    restores=true,charges=true,heals=true,captures=true,marks=true,weakens=true,uproots=true}
local alternatives={destroy={shatters=true,breaks=true},repair={restores=true},free={rescues=true},
    rescue={frees=true},cleanse={purifies=true},ignite={lights=true},sabotage={destroys=true,disables=true}}
function taxi.targetGrant(s,implement,subject,verb)
    local arrival=s.arrivingGrant
    if not s.beforeQuest and not arrival then return end
    local match,seen
    for id,a in pairs(s.abilities) do
        local name=taxi.words(a.name)
        local named=taxi.exactSubject(implement,name:gsub("^use ",""))
            or (verb=="thaw" and taxi.exactSubject(implement,name:gsub("^deliver ","")))
        -- The secure command addresses a name. Even if only one
        -- description matches, a namesake would make it ambiguous.
        if named and seen then return end
        if named then seen=true end
        -- A portal can clear the pre-quest book. Only an independently
        -- recognized grant, identical on both sides, can substitute for
        -- that comparison. All checks below use the destination record.
        local proven=(s.beforeQuest and not s.beforeQuest[id])
            or (arrival and id==arrival.id and a.legacyId==arrival.legacyId
                and a.name==arrival.name and a.description==arrival.description)
        if named and proven and eligible(a,id) and free(a)
            and not a.description:find("[\r\n]") and not a.description:find("%.%s*%S") then
            local effect,object=taxi.words(a.description):match("^(%a+) (.+)$")
            local fits=verb=="use" or effect==verb.."s" or effect==verb.."es"
                or (alternatives[verb] and alternatives[verb][effect])
            -- Preserve both nouns. A plain "Use" instruction cannot
            -- turn any utility with the same label into a thaw action.
            local thaw=verb=="thaw" and effect=="thaws"
            if thaw then object=object:gsub("^out ","") end
            if (effects[effect] or thaw) and fits
                and taxi.exactSubject(subject,object:gsub("^an? ",""):gsub("^the ","")) then
                match=a
            end
        end
    end
    -- An old or incompatible tool with this name cannot justify
    -- fetching a second copy. Only a wholly missing tool can do so.
    return match,s.beforeQuest and not seen
end

function taxi.canUseGrant(s,a)
    if not a or s.interaction~="use" or not s.target or a.target~=s.target.id
        or not usable(s,a) or s.player.combat or s.player.health/s.player.healthMax<.55 then return false end
    local d=taxi.distance(s.player,s.target)
    return d and d>=math.max(0,a.rangeMin or 0) and d<=math.min(3,a.rangeMax or 3)
end

function taxi.utilities(s,lockedHeal)
    if not s.quest or s.quest.complete or not s.objective or not taxi.linkEpoch then return end
    local subject=not s.task and taxi.placeSubject(s.objective)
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

-- A click records only an attempt, never placement or personal credit.
-- Keep the attempt with the in-memory quest, scoped by objective and
-- spell. Reopening the UI cannot reconstruct it from saved variables.
local function placements(s)
    local c=s.contribution
    c.placements=c.placements or {}
    local key=tostring(s.index).."/"..s.tool.id
    c.placements[key]=c.placements[key] or {}
    return c.placements[key]
end

function taxi.notePlacement()
    local s=taxi.current
    if s and s.interaction=="use" then return taxi.noteInteraction() end
    if not (taxi.linkEpoch and s and s.quest and s.toolReady and s.site and s.tool
        and s.objective and s.contribution and taxi.hover==10) then return end
    local used=placements(s)
    used[#used+1]={point=s.site,done=s.objective.countDone}
    taxi.awaitPickup(s)
    s.toolReady=false
end

function taxi.placementMarker(s)
    local used=placements(s)
    local last,done=used[#used],s.objective.countDone
    if last and (not done or not last.done or done<=last.done) then return end
    return taxi.nearest(s,function(m)
        -- Ignore imprecise areas, missing floors and inaccessible
        -- elevations before ranking any of the remaining point markers.
        if not m.elevation or m.y==0 or (m.radius or 0)>3 or (m.radius or 0)<0
            or m.distance>210 or math.abs(m.elevation)>math.min(24,math.max(4,.45*m.distance)) then
            return
        end
        for _,attempt in ipairs(used) do
            local p=attempt.point
            if (m.x-p.x)^2+(m.y-p.y)^2+(m.z-p.z)^2<=9 then return end
        end
        return m.distance^2+m.elevation^2
    end)
end

-- Display and navigation must agree. While a pickup is pending, a
-- future placement marker cannot stand in for a usable, observed item.
function taxi.activeMarker(s)
    if s.tool then return s.site end
    if s.task and s.task.pickupAt then return end
    -- Compare the map recommendation in passive mode first. Keep every
    -- linked controller decision on the original nearest-center policy.
    if s.map and not taxi.linkEpoch then return s.map.mixed and s.map.center or s.map.marker end
    return taxi.nearest(s)
end

function taxi.canPlace(s,a)
    if not usable(s,a) or s.player.combat or s.target or (a.target and a.target~=s.player.id)
        or s.player.health/s.player.healthMax<.55 then return false end
    local m=s.site
    return m and m.distance^2+m.elevation^2<=9
end
