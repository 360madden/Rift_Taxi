-- Synthetic Lua 5.1 readers for check_capture.py. The harness supplies the
-- pure adapter and a JSON null sentinel, then replays these frames in Taxi.
local capture, null = ..., python.none
local context = {time = 0, playerId = "self", zoneId = "west", instance = false,
  markerZones = {near = "west", far = "west", other = "east"}}
local player = {id = "self", player = true, zone = "west", combat = false,
  health = 100, coordX = 0, coordY = 10, coordZ = 1}
local objective = {description = "Find the tower", count = 2, countDone = 0,
  indicator = {near = true, other = true, unknown = true}}
local quest = {id = "a", name = "At the ridge", domain = "instant", objective = {objective}}
local active, quests = {a = true, b = true}, {a = quest, b = {id = "b", domain = "zone"}}
local places = {near = {id = "near", coordX = 8, coordZ = 1},
  other = {id = "other", coordX = 0, coordZ = 1},
  far = {id = "far", coordX = 16, coordY = 4, coordZ = 2}}
local units, lists, details, maps = 0, 0, 0, 0
local inspect = {
  Unit = {Detail = function(key)
    units = units + 1
    assert(key == "player")
    return player
  end},
  Quest = {List = function()
    lists = lists + 1
    return active
  end, Detail = function(ids)
    details = details + 1
    assert(ids == active)
    return quests
  end},
  Map = {Detail = function(ids)
    maps = maps + 1
    assert(not ids.unknown)
    return places
  end},
}

local frames = {}
local function sample()
  context.time = #frames
  local frame = assert(capture(inspect, context, null))
  frames[#frames + 1] = frame
  return frame
end

local first = sample().quest.objectives[1]
assert(units == 1 and lists == 1 and details == 1 and maps == 1)
assert(first.id == "1" and #first.markers == 2 and first.markers[1].xyz[2] == null)
assert(first.markers[2].zoneId == "east") -- Matching XZ does not assign the player's zone.
places.near.coordX, objective.countDone = 10, 1
sample()
assert(first.markers[1].xyz[1] == 8 and first.done == 0) -- No aliasing across frames.
player.combat = true
sample()
player.combat, objective.indicator = false, {"far"}
sample()
places.far.id = "wrong"
assert(#sample().quest.objectives[1].markers == 0)
places.far.id, quests.b.domain = "far", "instant"
assert(sample().quest == null) -- Two adventures are ambiguous.
quests.b.domain, player.health = "zone", 0
sample()
player.health = 100
sample()
sample()
context.instance = true
sample()
context.instance = false
sample()
quest.complete = true
sample()
quest.complete, active = false, {}
assert(sample().quest == null)

-- Malformed reads cannot recover a previously valid target.
active = {"a", "b"}
local function read() return capture(inspect, context, null) end
assert(read().quest.id == "a")
quests.extra = {id = "extra", domain = "instant"}
assert(read().quest == null)
quests.extra, quest.id = nil, "changed"
assert(read().quest == null)
quest.id = "a"
for _, name in ipairs({"", " padded", "line\nbreak", string.rep("x", 501)}) do
  quest.name = name
  assert(read().quest == null)
end
quest.name = "At the ridge"
quest.objective["1"] = objective -- Duplicates the numeric ID after conversion.
assert(read().quest == null)
quest.objective = {}
for i = 1, 33 do quest.objective[i] = objective end
assert(read().quest == null)
quest.objective = {objective}
for _, bad in ipairs({-1, 0.5, 1e6 + 1, 0/0, math.huge, "1"}) do
  objective.countDone = bad
  assert(read().quest == null)
end
objective.countDone, objective.count = nil, nil
assert(read().quest.objectives[1].total == 0)
objective.indicator = {"far", "far"}
assert(#read().quest.objectives[1].markers == 0)
objective.indicator = {"far"}
for i = 2, 129 do objective.indicator[i] = "extra" .. i end
assert(#read().quest.objectives[1].markers == 0)
objective.indicator = {"far"}
places.far.coordX = math.huge
assert(#read().quest.objectives[1].markers == 0)
places.far.coordX = 16
context.markerZones = setmetatable({}, {__index = function() return "west" end})
assert(#read().quest.objectives[1].markers == 0)
context.markerZones = {far = "west"}
inspect.Map.Detail = function() error("missing map") end
assert(read().quest == null)

-- Incomplete context must refuse before looking at quests. A guessed
-- instance flag, stale player ID or missing combat state is never valid.
local before = lists
context.time = 0/0
assert(read() == nil)
context.time = 20
for _, field in ipairs({"time", "instance", "zoneId", "playerId", "markerZones"}) do
  local old = context[field]
  context[field] = nil
  assert(read() == nil)
  context[field] = old
end
for key, bad in pairs({id = "other", zone = "east", player = false, combat = 0,
    coordX = math.huge, health = -1, offline = true, warfront = true}) do
  local old = player[key]
  player[key] = bad
  assert(read() == nil)
  player[key] = old
end
assert(lists == before and capture(inspect, context) == nil)
return frames
