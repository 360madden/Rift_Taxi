-- Live adapter for the public RIFT 4.4 add-on API. Called by panel.lua. Each
-- observation is independent of the filesystem, character list and route editor.
-- Only publish a sample between two matching player and target lookups.
local _, taxi = ...
local function detail(api, arg)
    local ok, d = pcall(api, arg)
    if ok and type(d) == "table" then return d end
end

local function fields(d, names)
    local out = {}
    for key in names:gmatch("%S+") do out[key] = d[key] end
    return out
end

function taxi.player()
    local id = Inspect.Unit.Lookup("player")
    local p = id and detail(Inspect.Unit.Detail, id)
    if not p or p.id ~= id or not p.zone or not p.name or not p.calling
        or p.offline or p.availability ~= "full" then return end
    local me = fields(p, "id name calling level role zone locationName health healthMax combat " ..
        "coordX coordY coordZ combo mana power energy charge spirit focus afk pvp")
    me.shard = (Inspect.Shard() or {}).name
    if me.shard then return me end
end

-- A quest can vanish between List and Detail. Never present the preceding
-- frame as current. Preserve the real sparse objective key and count types.
local function journal()
    local list = Inspect.Quest.List()
    if type(list) ~= "table" then return end
    local quests = {}
    for key, val in pairs(list) do
        local id = type(key) == "number" and val or key
        local d = detail(Inspect.Quest.Detail, id)
        if not d or d.id ~= id then return end
        local q = fields(d, "name id domain complete failed watch track categoryName")
        q.objective = {}
        for i, obj in pairs(d.objective or {}) do
            q.objective[i] = fields(obj, "description count countDone complete indicator")
        end
        quests[#quests+1] = q
    end
    return quests
end

-- Use the active role's learned set, including sparse keys. idNew is the
-- canonical ID for New.Detail, while id may be the legacy ability ID.
local function book()
    local api = Inspect.Ability.New
    local list = api.List()
    if type(list) ~= "table" then return end
    local records = detail(api.Detail, list)
    local learned, abilities = 0, {}
    for key, val in pairs(list) do
        local id = type(key) == "number" and val or key
        local d = (records and records[id]) or detail(api.Detail, id)
        if not d or (d.idNew or d.id) ~= id or not d.name then return end
        learned = learned + 1
        if not (d.passive or d.positioned or d.continuous or d.autoattack) then
            local a = fields(d, "name description target castingTime channeled cooldown " ..
                "currentCooldownRemaining currentCooldownPaused outOfRange unusable stealthRequired " ..
                "rangeMax rangeMin costEnergy costPower costMana costCharge costSpirit costPlanarCharge " ..
                "focusMin focusMax")
            a.id, a.legacyId = id, d.id ~= id and d.id or nil
            abilities[id] = a
        end
    end
    return abilities, learned
end

function taxi.sample(at)
    local p = taxi.player()
    if not p then return nil, "Waiting for player and zone" end
    local id = Inspect.Unit.Lookup("player.target")
    local raw = id and detail(Inspect.Unit.Detail, id)
    local t = raw and fields(raw, "id name health healthMax coordX coordY coordZ " ..
        "player relation pvp combat zone tagged availability blocked offline")
    local quests = journal()
    if not quests then return nil, "Refreshing quest journal" end
    local abilities, n = book()
    if not abilities then return nil, "Refreshing ability book" end
    local after = taxi.player()
    if not after or after.id ~= p.id or after.zone ~= p.zone or after.shard ~= p.shard
        or after.name ~= p.name or after.calling ~= p.calling or after.role ~= p.role
        or id ~= Inspect.Unit.Lookup("player.target") or (id and (not t or t.id ~= id)) then
        return nil, "Player or target changed"
    end
    local s = {at=at, player=p, target=t, quests=quests, abilities=abilities, learned=n}
    -- A cast bar is a separate signal from cooldowns, especially for channels.
    local ok, cast = pcall(Inspect.Unit.Castbar, p.id)
    s.casting = not ok or not not cast
    -- RIFT may omit relation until combat starts. A pet remains ineligible
    -- regardless of whether it happens to have an objective-looking name.
    if t and not t.player then
        t.owner = Inspect.Unit.Lookup("player.target.owner")
    end
    if t and t.relation == "hostile" and not t.player and not t.owner then
        s.attacker = p.combat and Inspect.Unit.Lookup("player.target.target") == p.id
        -- Ignore our own group slot. An unrelated target selected by an
        -- idle party member cannot authorize a group assist.
        for i=1,20 do
            local key = string.format("group%02d", i)
            local member = Inspect.Unit.Lookup(key)
            if member and member ~= p.id and Inspect.Unit.Lookup(key..".target") == t.id then
                local ally = detail(Inspect.Unit.Detail, member)
                if ally and ally.combat and ally.zone == p.zone and not ally.offline and ally.player
                    and (ally.health or 0) > 0 then
                    s.groupTarget = true
                    break
                end
            end
        end
    end
    if p.id ~= Inspect.Unit.Lookup("player") or id ~= Inspect.Unit.Lookup("player.target") then
        return nil, "Player or target changed"
    end
    return s
end
