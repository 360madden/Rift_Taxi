-- Offline Lua 5.1 sample. The chunk returns capture(inspect, context, null).
-- Inject the four Inspect readers and the encoder's JSON null sentinel.
-- No events, global game API, retained state, disk access or commands.
--
-- The caller supplies fresh, independently confirmed time in seconds,
-- playerId, zoneId, instance (true or false), and markerZones keyed by
-- indicator ID. Only use bindings for this observation. Discard the prior
-- target on every call, including a nil, reason refusal. Never reuse a frame.

local function text(value, limit)
  -- Lua 5.1 limits bytes. Replay performs the full Unicode checks.
  return type(value) == "string" and #value > 0 and #value <= limit
    and not value:find("^%s") and not value:find("%s$") and not value:find("%c")
end

local function number(value, low, high)
  return type(value) == "number" and value >= low and value <= high and value < math.huge
end

local function position(detail, null)
  local x, y, z = detail.coordX, detail.coordY, detail.coordZ
  if not number(x, -1e6, 1e6) or not number(z, -1e6, 1e6) then return end
  if y == nil then y = null
  elseif not number(y, -1e6, 1e6) then return end
  return {x, y, z}
end

-- The API documents a table, without promising an iteration order or
-- index layout. Accept only explicit ID lists or sets. Never interpret
-- an embedded position, unit specifier or displayed name as a map record.
local function ids(source, limit)
  if type(source) ~= "table" then return end
  local list, seen = {}, {}
  for k, v in pairs(source) do
    local id
    if type(k) == "string" and v == true then id = k
    elseif number(k, 1, 1e6) and k % 1 == 0 then id = v end
    if not text(id, 128) or seen[id] or #list == limit then return end
    list[#list + 1], seen[id] = id, true
  end
  table.sort(list)
  return list
end

local function flag(value)
  return value == nil or type(value) == "boolean"
end

local function count(value)
  if value == nil then return 0 end
  if number(value, 0, 1e6) and value % 1 == 0 then return value end
end

local function adventure(inspect, zones, null)
  local active = inspect.Quest.List()
  local list = ids(active, 256)
  if not list or #list == 0 then return end
  local details = inspect.Quest.Detail(active)
  if type(details) ~= "table" then return end
  -- A result with extra or missing IDs is not the listed snapshot.
  local returned = 0
  for _ in pairs(details) do
    returned = returned + 1
    if returned > #list then return end
  end
  local quest
  for _, id in ipairs(list) do
    local q = rawget(details, id)
    if type(q) ~= "table" or q.id ~= id then return end
    if q.domain == "instant" then
      if quest then return end -- Multiple candidates cannot be disambiguated.
      quest = q
    end
  end
  if not quest or not text(quest.name, 500) or not flag(quest.complete)
    or not flag(quest.failed) or (quest.complete and quest.failed) then return end

  local objectives, seen, locations, requests = {}, {}, {}, {}
  local source = quest.objective
  if source == nil then source = {} end
  if type(source) ~= "table" then return end
  for key, obj in pairs(source) do
    -- Inspect.Quest.Detail has no documented objective ID field. Preserve
    -- its table key as a quest-local ID, rejecting numeric/string collisions.
    if number(key, 1, 1e6) and key % 1 == 0 then key = tostring(key) end
    if not text(key, 128) or seen[key] or #objectives == 32
      or type(obj) ~= "table" or not text(obj.description, 500)
      or not flag(obj.complete) then return end
    local done, total = count(obj.countDone), count(obj.count)
    if not done or not total then return end
    local markers = {}
    objectives[#objectives + 1] = {id = key, name = obj.description,
      done = done, total = total, complete = obj.complete == true, markers = markers}
    seen[key] = true
    for _, id in ipairs(ids(obj.indicator, 128) or {}) do
      -- Inspect.Map.Detail supplies XYZ but no zone. Never borrow the
      -- actor's zone, even for an indicator at the identical XZ position.
      local zone = rawget(zones, id)
      if text(zone, 128) then
        locations[id] = true
        requests[#requests + 1] = {id, zone, markers}
      end
    end
  end
  table.sort(objectives, function(a, b) return a.id < b.id end)
  if #requests > 0 then
    local places = inspect.Map.Detail(locations)
    for _, request in ipairs(requests) do
      local id, zone, markers = unpack(request)
      local point = type(places) == "table" and rawget(places, id)
      local xyz = type(point) == "table" and point.id == id and position(point, null)
      if xyz then
        markers[#markers + 1] = {id = id, zoneId = zone, xyz = xyz}
      end
    end
  end
  return {id = quest.id, name = quest.name, domain = "instant",
    complete = quest.complete == true, failed = quest.failed == true, objectives = objectives}
end

return function(inspect, context, null)
  if null == nil then return nil, "missing-json-null" end
  if type(context) ~= "table" or getmetatable(context) ~= nil
    or not number(context.time, 0, math.huge)
    or type(context.instance) ~= "boolean"
    or not text(context.playerId, 128) or not text(context.zoneId, 128)
    or type(context.markerZones) ~= "table" then return nil, "unknown-context" end
  local ok, player = pcall(function() return inspect.Unit.Detail("player") end)
  if not ok or type(player) ~= "table" or player.player ~= true or player.offline
    or player.warfront or player.id ~= context.playerId or player.zone ~= context.zoneId
    or type(player.combat) ~= "boolean" or not number(player.health, 0, math.huge)
    then return nil, "unconfirmed-player" end
  local xyz = position(player, null)
  if not xyz then return nil, "unknown-position" end
  -- A failed quest/map read still yields a current player observation
  -- and an explicit empty target. No last-known-good marker survives.
  local ready, quest = pcall(adventure, inspect, context.markerZones, null)
  return {time = context.time, zoneId = context.zoneId, xyz = xyz,
    instance = context.instance, combat = player.combat, alive = player.health > 0,
    quest = ready and quest or null}
end
