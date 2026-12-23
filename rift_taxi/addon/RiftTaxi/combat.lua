-- Pure RIFT Taxi policy for a small learned ability bar. The client supplies
-- the current spell book and unit observations. Returned numbers are slots,
-- never key codes. A slot is only a suggestion for a separately activated
-- secure frame. Unknown or localized effects stay out of the attack bar.
local _, taxi = ...
local function positive(x)
    return type(x) == "number" and x > 0 and x < math.huge
end

-- Exclude movement, consumable resources, crowd control and splash effects.
-- Keep exact ids for decisions, and allow only single-line spell names with
-- no macro syntax for the one 'cast' binding on each fixed frame.
local function describe(a)
    local name = a.name
    if type(name) ~= "string" or #name > 64 or not name:match("^[%a][%a%d ':%-]*$")
        or name:match(" $") or a.passive or a.autoattack or a.continuous or a.stealthRequired
        or a.positioned or a.costPlanarCharge or not positive(a.rangeMax) then return end
    local text = (a.description or ""):lower()
    for _, word in ipairs({"enemies", "targets", "nearby", "each enemy", "threat", "teleport",
        "rushes", "leaps", "knocks", "backwards", "taunt", "self damage", "sacrifices"}) do
        if text:find(word,1,true) then return end
    end
    local finish = text:match("5 points:%s*(%d+)%s+damage")
        or text:match("5 points:.-,%s*(%d+)%s+damage")
    local amount = finish or text:match("^deals%s+(%d+)[%s%w%.]-damage")
        or text:match("^inflicts%s+(%d+)[%s%w%.]-damage")
    if not amount or (not finish and text:find("per combo point", 1, true)) then return end
    -- Estimated throughput only orders suggestions. It never creates damage,
    -- credit, readiness, a missing cost or a missing cooldown observation.
    return {id=a.id, name=name, finisher=finish ~= nil,
        rank=tonumber(amount) / math.max(1, a.castingTime or 0),
        reach=a.rangeMax, repeatable=not positive(a.cooldown)}
end

-- Deterministic across table order and cooldown changes. Reserve space for
-- a repeatable attack and a finisher before considering longer cooldowns.
function taxi.profile(abilities)
    local choices, names = {}, {}
    for id, a in pairs(abilities) do
        if a.name then names[a.name] = (names[a.name] or 0) + 1 end
        local item = describe(a)
        if item and item.id == id then choices[#choices+1] = item end
    end
    table.sort(choices, function(a,b)
        if a.reach ~= b.reach then return a.reach > b.reach end
        if a.rank ~= b.rank then return a.rank > b.rank end
        return a.id < b.id
    end)
    local slots, used = {}, {}
    local function take(a)
        if not used[a.id] and names[a.name] == 1 and #slots < 4 then
            slots[#slots+1], used[a.id] = a, true
            return true
        end
    end
    for _, a in ipairs(choices) do if not a.finisher and a.repeatable and take(a) then break end end
    for _, a in ipairs(choices) do if a.finisher and take(a) then break end end
    for _, a in ipairs(choices) do take(a) end
    return slots
end

local function distance(p,t)
    if not p.coordX or not p.coordY or not p.coordZ or not t.coordX or not t.coordY or not t.coordZ then return end
    return math.sqrt((p.coordX-t.coordX)^2 + (p.coordY-t.coordY)^2 + (p.coordZ-t.coordZ)^2)
end

-- A matching complete name or its ordinary plural must be present as words.
-- Do not mistake a short substring for a quest target. The other evidence
-- accepted is a fighting group member on this target or an actual attacker.
local function mentions(text, name)
    if type(name) ~= "string" or #name < 3 or type(text) ~= "string" then return false end
    local function words(s) return s:lower():gsub("[^%w]+", " "):match("^%s*(.-)%s*$") end
    local line, unit = " "..words(text).." ", words(name)
    return #unit >= 3 and (line:find(" "..unit.." ",1,true) or line:find(" "..unit.."s ",1,true))
end

local resources = {costPower="power", costMana="mana", costEnergy="energy", costSpirit="spirit",
    costCharge="charge"}
local function ready(s, slot, d)
    local a = s.abilities[slot.id]
    if not a or a.id ~= slot.id or a.name ~= slot.name or a.target ~= s.target.id
        or a.outOfRange or a.unusable or a.currentCooldownPaused or positive(a.currentCooldownRemaining)
        or not positive(a.rangeMax) or not (d <= a.rangeMax and d >= (a.rangeMin or 0))
        or (slot.finisher and (s.player.combo or 0) < 5) then return false end
    for key, field in pairs(resources) do
        if positive(a[key]) and (s.player[field] or 0) < a[key] then return false end
    end
    return true
end

function taxi.decide(s)
    local p, t = s.player, s.target
    if not s.quest or s.quest.domain ~= "instant" or s.quest.failed or s.quest.complete
        or s.ambiguous or not s.objective then return nil, "No open IA objective" end
    if p.pvp or not positive(p.healthMax) or not positive(p.health) or p.health/p.healthMax < .35 then
        return nil, "Hold for safety"
    end
    if s.casting then return nil, "Casting" end
    if not t or not t.id or not positive(t.health) or t.id == p.id or t.player or t.owner or t.pvp
        or t.relation ~= "hostile" or t.availability ~= "full" or (t.zone and t.zone ~= p.zone) then
        return nil, "Select a hostile objective"
    end
    if not (s.groupTarget or s.attacker or mentions(s.objective.description,t.name)) then
        return nil, "Unconfirmed objective target"
    end
    local d = distance(p,t)
    if not d then return nil, "Unknown range" end
    local best, rank
    for i, slot in ipairs(s.slots) do
        if ready(s, slot, d) then
            local score = slot.rank + (slot.finisher and 1000000 or 0)
            if not rank or score > rank then best, rank = i, score end
        end
    end
    if not best then return nil, "Check range, resources or cooldown" end
    return best, s.slots[best].name
end
