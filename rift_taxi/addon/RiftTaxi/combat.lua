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

-- An absent cost is ordinary for an unused pool. Reject malformed
-- observations before ordering the book or summing reserves. In Lua a
-- NaN would otherwise pass a simple "balance < cost" rejection test.
local function validCost(x)
    return x==nil or x==0 or positive(x)
end

-- Accept only explicit, numbered damage tiers. RIFT can report three
-- Attack Points or five Combo Points. Flavor text such as "lasts 15s"
-- before the amount should never be interpreted as the damage value.
local function pointTable(text)
    if not text:find("point",1,true) then return end
    -- Use a dense array so sparse tooltips survive SavedVariables. Zero
    -- is deliberately unusable. Never interpolate a missing point tier.
    local highest,tiers=0,{0,0,0,0,0}
    for row in text:gmatch("[^\r\n]+") do
        local count,line=row:match("^%s*(%d+)%s+points?:%s*(.+)")
        if count then
            local n=tonumber(count)
            local amount=tonumber(line:match("(%d+)%s+to%s+%d+%s+damage")
                or line:match("(%d+)%s+damage"))
            if n<1 or n>5 or tiers[n]~=0 or not positive(amount) then return end
            tiers[n],highest=amount,math.max(highest,n)
        end
    end
    if highest==5 or (highest==3 and text:find("attack point",1,true)) then
        return highest,tiers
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
        or a.positioned or (a.costPlanarCharge~=nil and a.costPlanarCharge~=0)
        or not positive(a.rangeMax) then return end
    for key in pairs(resources) do
        if not validCost(a[key]) then return end
    end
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
    local points,tiers = pointTable(text)
    local amount = tiers and tiers[points] or text:match("^deals%s+(%d+)[%s%w%.]-damage")
        or text:match("^inflicts%s+(%d+)[%s%w%.]-damage")
    amount=tonumber(amount)
    if not positive(amount) or (not tiers and (text:find("per combo point",1,true)
        or text:find("per attack point",1,true) or text:find("consumes attack point",1,true)
        or text:find("consumes combo point",1,true) or text:match("points?:"))) then return end
    -- An instant application of periodic damage does not deliver its
    -- full tooltip now. Only credit an explicit, unconditional self heal
    -- on the same direct attack, never a proc, group effect or drain cost.
    local duration=tonumber(text:match("damage[^%.]- over (%d+%.?%d*)%s*s") or "")
    local immediate=not a.channeled and (a.castingTime or 0)==0
        and not text:find(" over ",1,true) and not text:find("every ",1,true)
        and not text:find("per second",1,true) and not text:find("each second",1,true)
    local heal=immediate and not tiers and tonumber(
        text:match("%. heals the caster for (%d+) health%.?$")
        or text:match("%. heals you for (%d+) health%.?$"))
    -- Estimated throughput only orders suggestions. It never creates damage,
    -- credit, readiness, a missing cost or a missing cooldown observation.
    -- These point awards are deliberately narrow. A proc, a duration by
    -- itself or another class's Attack Points cannot establish a sequence.
    local buildsOne=immediate and not tiers and text:find(". awards 1 combo point.",1,true)~=nil
    local buildsSeveral=a.channeled and duration and duration>=2 and (a.castingTime or 0)>=2
        and text:find(". awards 1 combo point each second.",1,true)~=nil
    return {id=a.id, name=name, finisher=tiers ~= nil, points=points, tiers=tiers,
        immediate=immediate, sustain=positive(heal), amount=amount,
        buildsOne=buildsOne, buildsSeveral=buildsSeveral,
        spendsCombo=tiers~=nil and text:find("combo point",1,true)~=nil,
        rank=amount / math.max(1, a.castingTime or 0, duration or 0),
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
    local primary, finisher, strongest, interrupt, sustain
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
                if a.sustain then sustain=sustain or a end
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
    take(sustain)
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
        local cost=a[key]
        if not validCost(cost) or (positive(cost) and (not positive(p[field]) or p[field]<cost)) then
            why.resource=field
            return false
        end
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
    if slot.finisher and not positive(slot.tiers[p.combo]) then why.combo = true return false end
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

-- Separate "usable now" from "cooldown ends inside this cast". Only
-- the former can ever authorize button 6. Reserve a sample and aiming
-- margin and never extrapolate past an unknown or paused cooldown.
local function interruptWindow(s,d)
    local t,cast=s.target,s.enemyCast
    if not (s.interrupt and s.bound and s.player.combat and t.combat
        and t.relation=="hostile" and (t.tagged==true or s.attacker or s.groupTarget)) then return end
    local pending=cast and not cast.uninterruptible and not cast.expired
        and positive(cast.remaining) and cast.remaining>=.35
        and positive(cast.duration) and cast.remaining<=cast.duration
    local why={}
    if ready(s,s.interrupt,d,why) then return true,pending end
    local a=s.abilities[s.interrupt.id]
    if pending and why.wait and why.wait<=1.5 and why.wait+.35<=cast.remaining
        and not a.unusable and taxi.affordable(s,a,{}) then return false,false,a end
end

-- Test each resource independently. Never convert health, infer regen,
-- add costs across unrelated pools or manufacture a new ready button.
local function leavesReserve(p,a,following,interrupt)
    for key,field in pairs(resources) do
        local reserve=(following[key] or 0)+(interrupt and interrupt[key] or 0)
        if reserve>0 and (p[field] or 0)<(a[key] or 0)+reserve then return false end
    end
    return true
end

-- Avoid wasting a long channel's point awards at the cap. Compare the
-- tooltip minimums only on a target durable enough for all three actions.
-- The only proposal here is an already usable direct shot. Never queue
-- the spender or assume the point was earned. Recheck on the next sample.
local function buildBeforeChannel(s,channel,builder,spender,armed)
    if not (channel and channel.buildsSeveral and builder and spender) then return false end
    local shot,finish=s.slots[builder],s.slots[spender]
    if not finish.spendsCombo or s.player.combo~=finish.points-1
        or finish.amount<=channel.rank or finish.amount<=finish.tiers[s.player.combo]
        or s.target.health<=channel.amount+shot.amount+finish.amount then return false end
    local interrupt=armed and s.abilities[s.interrupt.id]
    return leavesReserve(s.player,s.abilities[shot.id],s.abilities[finish.id],interrupt)
end

-- Order only the current locked row, never rebind a macro mid-fight.
-- Preserve ordinary full-point spending and sustained throughput. Prefer
-- an immediate answer when target HP or our own safety makes time matter.
local function attackChoice(s,d,armed,reserve,why)
    local p,t=s.player,s.target
    -- Cross-multiply so exactly 55/100 does not round into pressure.
    local pressure=p.combat and 100*p.health<55*p.healthMax
    local best,priority,early,damage=nil,-1,nil,0
    local builder,quick
    for i,slot in ipairs(s.slots) do
        if ready(s,slot,d,why) then
            local a=s.abilities[slot.id]
            if reserve and (not slot.immediate or not leavesReserve(p,a,reserve)) then
                -- Reconsider on the next fresh tick. Avoid spending the
                -- interrupt cost or occupying its reaction window.
                why.interrupt=true
            elseif slot.finisher and p.combo<slot.points then
                local earned=slot.tiers[p.combo]
                if slot.immediate and earned>damage then early,damage=i,earned end
            else
                if slot.buildsOne and (not builder or slot.rank>s.slots[builder].rank) then
                    builder=i
                end
                if armed and pressure and slot.immediate and not slot.finisher
                    and leavesReserve(p,a,s.abilities[s.interrupt.id])
                    and (not quick or slot.rank>s.slots[quick].rank) then quick=i end
                local level=0
                if slot.immediate and slot.amount>=t.health then level=4
                elseif pressure and slot.sustain then level=3
                elseif slot.finisher then level=2
                -- Below half health keep the option to react, unless
                -- the only usable damage requires committing to a cast.
                elseif armed and p.health<.50*p.healthMax and slot.immediate then level=1 end
                local prev=s.slots[best]
                if level>priority or (level==priority and
                        ((slot.finisher and not prev.finisher)
                        or (slot.finisher==prev.finisher and slot.rank>prev.rank))) then
                    best,priority=i,level
                end
            end
        end
    end
    -- Use an earned tier early only for a likely immediate finish or
    -- as the remaining option that keeps an imminent interrupt funded.
    -- Raw group progress never supplies target health or combo points.
    if early and priority<4 and (damage>=t.health or (reserve and not best and why.interrupt)) then
        return early
    end
    if priority==0 then
        local slot=s.slots[best]
        local a=s.abilities[slot.id]
        -- Near the end of a dangerous fight, favor a direct attack
        -- that leaves the interrupt usable over a long channel. No
        -- change to a lethal hit, self-sustain or full finisher above.
        if quick and a.channeled and (a.castingTime or 0)>=2 and t.health<=slot.amount then
            return quick
        end
        if buildBeforeChannel(s,slot,builder,early,armed) then return builder end
    end
    return best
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
    local armed,interrupt,reserve=interruptWindow(s,d)
    if interrupt then
        return nil,string.format("Interrupt  %s    /    %.1fs left",s.interrupt.name,s.enemyCast.remaining),6
    end
    if #s.slots==0 then return nil,"No matching single-target attack" end
    local why={}
    local best=attackChoice(s,d,armed,reserve,why)
    if best then return best, s.slots[best].name end
    if why.interrupt then return nil,"Saving resources for interrupt" end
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
