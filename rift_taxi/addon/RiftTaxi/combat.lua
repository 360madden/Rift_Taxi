-- Pure RIFT Taxi policy for a small learned ability bar. The client supplies
-- the current spell book and unit observations. Returned numbers are slots,
-- never key codes. A slot is only a suggestion for a separately activated
-- secure frame. Unknown or localized effects stay out of the attack bar.
local _, taxi = ...
local function positive(x)
    return type(x) == "number" and x > 0 and x < math.huge
end
local resources = {costPower="power", costMana="mana", costEnergy="energy", costSpirit="spirit",
    costCharge="charge"}

-- Accept only explicit, numbered damage tiers. RIFT can report three
-- Attack Points or five Combo Points. Flavor text such as "lasts 15s"
-- before the amount should never be interpreted as the damage value.
local function pointTable(text)
    local highest, value
    for count,line in text:gmatch("(%d+)%s+points?:%s*([^\r\n]+)") do
        local n=tonumber(count)
        local amount=line:match("(%d+)%s+damage")
        if amount and (not highest or n>highest) then highest,value=n,amount end
    end
    if highest==5 or (highest==3 and text:find("attack point",1,true)) then
        return highest,value
    end
end

-- Exclude movement, consumable resources, crowd control and splash effects.
-- Keep exact ids for decisions, and allow only single-line spell names with
-- no macro syntax for the one 'cast' binding on each fixed frame.
local function describe(a)
    local name = a.name
    if type(a.id)~="string" or type(a.description)~="string"
        or type(name) ~= "string" or #name > 64 or not name:match("^[%a][%a%d ':%-]*$")
        or name:match(" $") or a.ambiguous or a.passive or a.autoattack or a.continuous or a.stealthRequired
        or a.positioned or positive(a.costPlanarCharge) or not positive(a.rangeMax) then return end
    -- English tooltips group thousands but also use commas to separate
    -- point durations from damage. Only remove digit-group separators.
    local text = a.description:lower():gsub("(%d),(%d%d%d)", "%1%2")
    if text:find("costs? [^%.]-health") or text:find("consumes? [^%.]-health") then return end
    for _, word in ipairs({"enemies", "targets", "nearby", "each enemy", "threat", "teleport",
        "rushes", "leaps", "knocks", "backwards", "taunt", "self damage", "sacrifices",
        "damage to you", "damage to the caster", "damage to self", "other enemies", "foes",
        "radius", "cone ", "in an area", "chains to", "additional target", " others",
        "stuns ", "fears ", "disorients ", "pulls the", "jumps to", "charges at"}) do
        if text:find(word,1,true) then return end
    end
    -- A short, explicit single-enemy interrupt gets its own control.
    -- Do not infer one from the spell name or a passive proc. A cast time
    -- makes the estimated reaction window unreliable, so require instant.
    local first=text:match("^([^%.]+)")
    if not a.channeled and (a.castingTime or 0)==0
        and (first=="interrupts target foe" or first=="interrupts the target"
        or first=="interrupts the target's cast" or first=="interrupts the target's spellcasting") then
        return {id=a.id,name=name,interrupt=true,reach=a.rangeMax,rank=-(a.cooldown or 0)}
    end
    local points,finish = pointTable(text)
    local amount = finish or text:match("^deals%s+(%d+)[%s%w%.]-damage")
        or text:match("^inflicts%s+(%d+)[%s%w%.]-damage")
    if not positive(tonumber(amount)) or (not finish and (text:find("per combo point",1,true)
        or text:find("per attack point",1,true) or text:find("consumes attack point",1,true)
        or text:find("consumes combo point",1,true) or text:find("points:",1,true))) then return end
    -- Estimated throughput only orders suggestions. It never creates damage,
    -- credit, readiness, a missing cost or a missing cooldown observation.
    return {id=a.id, name=name, finisher=finish ~= nil, points=points,
        rank=tonumber(amount) / math.max(1, a.castingTime or 0),
        reach=a.rangeMax, repeatable=not positive(a.cooldown)}
end

-- Prefer a genuinely cheaper fallback. Comparing energy to mana by their
-- raw amounts would give meaningless results on hybrid books.
local function cheaper(a,b)
    local less=false
    for field in pairs(resources) do
        local first,second=a[field] or 0,b[field] or 0
        if first>second then return false end
        if first<second then less=true end
    end
    return less
end

-- Stable across table order, cooldowns and target changes. Reserve slots for
-- a ranged repeatable attack, a finisher, the strongest builder at any range
-- and a cheaper fallback. Fill unused positions in the original sort order.
function taxi.profile(abilities)
    local choices, names = {}, {}
    for id, a in pairs(abilities) do
        if type(a.name)=="string" then
            local key=a.name:lower()
            names[key]=(names[key] or 0)+1
        end
        local item = describe(a)
        if item and item.id == id then choices[#choices+1] = item end
    end
    table.sort(choices, function(a,b)
        if a.reach ~= b.reach then return a.reach > b.reach end
        if a.rank ~= b.rank then return a.rank > b.rank end
        return a.id < b.id
    end)
    local slots, used, eligible = {}, {}, {}
    local primary, finisher, strongest, interrupt
    for _,a in ipairs(choices) do
        if names[a.name:lower()]==1 then
            if a.interrupt then
                interrupt=interrupt or a
            elseif a.finisher then
                eligible[a.id]=a
                finisher=finisher or a
            else
                eligible[a.id]=a
                if a.repeatable then primary=primary or a end
                if not strongest or a.rank>strongest.rank then strongest=a end
            end
        end
    end
    local cheap=primary
    for _,a in ipairs(choices) do
        if cheap and eligible[a.id] and a.repeatable and not a.finisher
            and cheaper(abilities[a.id],abilities[cheap.id]) then cheap=a end
    end
    local function take(a)
        if a and eligible[a.id] and not used[a.id] and #slots<4 then
            slots[#slots+1],used[a.id]=a,true
        end
    end
    take(primary)
    take(finisher)
    -- Retain a stable order for the remaining reserved slots.
    for _,a in ipairs(choices) do if a==strongest or a==cheap then take(a) end end
    for _, a in ipairs(choices) do take(a) end
    return slots,eligible,interrupt
end

function taxi.distance(p,t)
    if not p.coordX or not p.coordY or not p.coordZ or not t.coordX or not t.coordY or not t.coordZ then return end
    return math.sqrt((p.coordX-t.coordX)^2 + (p.coordY-t.coordY)^2 + (p.coordZ-t.coordZ)^2)
end

-- Attack and recovery controls use the same resource checks. A missing
-- resource value cannot satisfy a positive cost.
function taxi.affordable(s, a, why)
    local p=s.player
    if (a.focusMin and (not p.focus or p.focus < a.focusMin))
        or (a.focusMax and (not p.focus or p.focus > a.focusMax)) then
        why.resource = "focus"
        return false
    end
    for key, field in pairs(resources) do
        if positive(a[key]) and (p[field] or 0) < a[key] then why.resource = field return false end
    end
    return true
end

-- Each diagnostic describes an observed block. A target in nominal range
-- may still be behind the player or terrain. Neither body yaw nor line of
-- sight to arbitrary NPCs is generally exposed by the add-on API.
local function ready(s, slot, d, why)
    local a = s.abilities[slot.id]
    local p = s.player
    if not a or a.id ~= slot.id or a.name ~= slot.name or not positive(a.rangeMax) then return false end
    if slot.finisher and (p.combo or 0) < slot.points then why.combo = true return false end
    if a.outOfRange or not (d <= a.rangeMax and d >= (a.rangeMin or 0)) then
        why.range = true
        -- Actual client rejection inside the tooltip envelope is
        -- different from the calculated distance check above. Only
        -- report a builder that could otherwise hit this very unit.
        -- A minimum range can mean "too close", so never chase it.
        if a.outOfRange==true and not slot.finisher and d<=a.rangeMax and (a.rangeMin or 0)==0
            and a.target==s.target.id and not a.unusable and not a.currentCooldownPaused
            and not positive(a.currentCooldownRemaining) and taxi.affordable(s,a,{}) then
            why.refused=math.max(why.refused or 0,a.rangeMax)
        end
        return false
    end
    if a.target ~= s.target.id then why.target=true return false end
    if a.currentCooldownPaused then why.paused=true return false end
    if positive(a.currentCooldownRemaining) then
        why.wait = math.min(why.wait or math.huge, a.currentCooldownRemaining)
        return false
    end
    if not taxi.affordable(s,a,why) then return false end
    if a.unusable then why.unusable=true return false end
    return true
end

-- A target cast is only guidance for a separately clicked secure button.
-- Reserve a sample interval plus a small margin and do not call attention
-- to a cast the game already considers expired or uninterruptible.
local function shouldInterrupt(s,d)
    local cast,t=s.enemyCast,s.target
    return s.interrupt and s.bound and s.player.combat and t.combat
        and t.relation=="hostile" and (t.tagged==true or s.attacker or s.groupTarget)
        and cast and not cast.uninterruptible and not cast.expired
        and positive(cast.remaining) and cast.remaining>=.35
        and positive(cast.duration) and cast.remaining<=cast.duration
        and ready(s,s.interrupt,d,{})
end

-- Reuse the same hold rules for combat, searches and non-combat guidance.
-- Stop remains independently bound when the game locks the existing row.
function taxi.hold(s)
    local p=s.player
    if p.afk or p.pvp then return "Pause for AFK or PvP" end
    if not positive(p.health) then return "Recover before continuing" end
    if not positive(p.healthMax) or p.health/p.healthMax < .35 then return "Low health - recover" end
    if s.casting then return "Casting" end
end

function taxi.decide(s)
    local p, t = s.player, s.target
    local q = s.quest or s.personal
    if not q or q.failed or q.complete or s.ambiguous or not s.objective
        or (s.quest and q.domain~="instant") or (s.personal and q.domain~=nil)
        then return nil, "No open combat objective" end
    local hold=taxi.hold(s)
    if hold then return nil, hold end
    if s.bound==false then return nil, "Action bar unavailable" end
    if not t then return nil, "Select an objective target" end
    if not taxi.targetReason(s,t) then return nil, "Unconfirmed objective target" end
    local d = taxi.distance(p,t)
    if not d then return nil, "Unknown range" end
    if shouldInterrupt(s,d) then
        return nil,string.format("Interrupt  %s    /    %.1fs left",s.interrupt.name,s.enemyCast.remaining),6
    end
    if #s.slots==0 then return nil,"No matching single-target attack" end
    local best, why = nil, {}
    for i, slot in ipairs(s.slots) do
        if ready(s, slot, d, why) then
            local prev=s.slots[best]
            if not prev or (slot.finisher and not prev.finisher)
                or (slot.finisher==prev.finisher and slot.rank>prev.rank) then best=i end
        end
    end
    if best then return best, s.slots[best].name end
    -- An unavailable builder matters even when every finisher also
    -- lacks points. RIFT reports unusable without a specific cause.
    -- Do not diagnose facing or line of sight from that flag alone.
    if why.unusable then return nil, "Ability unusable - check facing and sight" end
    if why.target then return nil, "Ability target missing or different" end
    if why.paused then return nil, "Ability cooldown paused" end
    if why.wait then return nil, string.format("Cooldown %.1fs", why.wait) end
    if why.resource then return nil, "Check "..why.resource end
    -- Only the range diagnosis has a fourth result. It is a distance,
    -- never an index into either secure action row.
    if why.range then return nil, string.format("Out of range (%.0f away)", d), nil, why.refused end
    if why.combo then return nil, "Build combo points" end
    return nil, "Check target, facing and line of sight"
end
