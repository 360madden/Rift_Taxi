-- RiftTaxi live quest model. RIFT supplies the private table to every file in
-- this add-on. No global/UI dependencies here, so tests can replay the exact
-- event order and clock gaps offline. Only Event.Quest.Complete settles an IA.
local _, taxi = ...
local history, settled, owner, confirmed = {}, nil, nil, 0
local changes = {}
local recent = 1.0  -- seconds, five ordinary observations before an event expires
local finalHit = .4 -- at most two ordinary observations after a target clears

local function sameOwner(a, b)
    return a and b and a.id == b.id and a.name == b.name and a.shard == b.shard
        and a.zone == b.zone and a.calling == b.calling
end

-- Restoring history is deliberately narrower than loading a whole journal.
-- Only the first live character may consume the saved records, and no saved
-- data participates in observation, target, readiness or completion checks.
local function number(n)
    return type(n)=="number" and n>=0 and n<math.huge
end
local function label(s)
    return type(s)=="string" and #s>0 and #s<=256 and not s:find("%c")
end
local function restore(saved, p)
    if type(saved)~="table" or (saved.version~=1 and saved.version~=2) then return end
    local before, rows = saved.player, saved.completions
    if type(before)~="table" or type(rows)~="table" or #rows>32 or #history>0
        or before.id~=p.id or before.name~=p.name or before.shard~=p.shard
        or before.calling~=p.calling then return end
    for _, row in ipairs(rows) do
        if type(row)=="table" and row.source=="Event.Quest.Complete"
            and label(row.id) and label(row.name) and label(row.zone)
            and number(row.at) and number(row.started) and row.at>=row.started
            and number(row.hits) and row.hits%1==0 and number(row.damage) then
            local entry = {id=row.id, name=row.name, source=row.source, at=row.at, started=row.started,
                zone=row.zone, hits=row.hits, damage=row.damage, historical=true}
            if label(row.lastAbility) then entry.lastAbility=row.lastAbility end
            if number(row.learnedHits) and row.learnedHits<=row.hits and row.learnedHits%1==0
                and number(row.learnedDamage) and row.learnedDamage<=row.damage then
                entry.learnedHits, entry.learnedDamage = row.learnedHits, row.learnedDamage
            end
            history[#history+1] = entry
        end
    end
end

-- Stable ordering handles sparse numeric keys and opaque objective identifiers.
-- An exhausted counter can move the display to the next objective. A missing
-- count on an interaction has no such meaning.
local function firstOpen(q)
    local chosen, index
    for i, o in pairs(q.objective or {}) do
        local done = o.complete or (type(o.count) == "number" and o.count > 0
            and type(o.countDone) == "number" and o.countDone >= o.count)
        local earlier = not index or (type(i) == "number" and type(index) == "number"
            and i < index) or (type(i) ~= "number" and type(index) ~= "number"
            and tostring(i) < tostring(index)) or (type(i) == "number" and type(index) ~= "number")
        if not done and earlier then chosen, index = o, i end
    end
    return chosen, index
end

-- Guidance only. Public objective indicators contain x/y/z values, and
-- sometimes just a center and radius. Preserve missing height as unknown.
function taxi.nearest(s)
    local p, obj = s.player, s.objective
    if not obj or not p.coordX or not p.coordZ then return end
    local nearest
    for _, m in pairs(obj.indicator or {}) do
        if type(m)=="table" and type(m.x)=="number" and type(m.z)=="number" then
            local d = math.sqrt((m.x-p.coordX)^2 + (m.z-p.coordZ)^2)
            if not nearest or d < nearest.distance then
                nearest = {x=m.x, y=m.y, z=m.z, radius=m.radius, distance=d,
                    elevation=m.y and p.coordY and (m.y-p.coordY) or nil}
            end
        end
    end
    return nearest
end

-- Some RIFT objective descriptions include a changing "1/5" suffix.
-- Normalize just that counter for comparisons. Retain the exact game text.
local function description(o)
    return ((o.description or ""):gsub("%d+%s*/%s*%d+", "#/#"))
end

-- Only record changes, never frames of idle time. There is no raw chat,
-- other player's identity, or attempt to resume off these private records.
local function record(s, kind)
    local o, t = s.objective or {}, s.target
    local last = changes[#changes]
    local npc = taxi.targetReason(s,t) and t.name or nil
    local c = s.contribution
    if last and last.kind == kind and last.id == s.quest.id and last.index == s.index
        and last.done == o.countDone and last.total == o.count and last.label == o.description
        and last.target == npc and last.hits == c.hits and last.zone == s.player.zone then return end
    changes[#changes+1] = {kind=kind, at=s.at, id=s.quest.id, quest=s.quest.name,
        index=s.index, label=o.description, done=o.countDone, total=o.count, target=npc,
        hits=c.hits, damage=c.damage, learnedHits=c.learnedHits, learnedDamage=c.learnedDamage,
        lastAbility=c.lastAbility, zone=s.player.zone,
        x=s.player.coordX, y=s.player.coordY, z=s.player.coordZ, marker=taxi.nearest(s)}
    if #changes > 192 then table.remove(changes,1) end
end

-- Losing the authoritative source must also disarm pending event attribution.
function taxi.invalidate()
    taxi.current = nil
end

function taxi.observe(s, saved)
    local previous = taxi.current
    if not owner or owner.id ~= s.player.id or owner.shard ~= s.player.shard
        or owner.name ~= s.player.name or owner.calling ~= s.player.calling
        or (previous and s.at < previous.at) then
        previous, history, settled, confirmed = nil, {}, nil, 0
        changes = {}
    end
    if previous and not sameOwner(previous.player, s.player) then previous = nil end
    owner = s.player
    if saved then restore(saved, owner) end
    s.finished, s.progress, s.log = confirmed, 0, history
    s.changes = changes
    local active
    for _, q in pairs(s.quests) do
        if q.domain == "instant" and q.id and not q.failed then
            if active then s.ambiguous = true end
            active = q
        end
    end
    if not s.ambiguous and (not active or active.id ~= settled) then settled = nil end
    if active and not s.ambiguous and not settled then
        s.quest = active
        if previous and previous.quest and previous.quest.id == active.id
            and s.at - previous.at <= recent then
            s.contribution = previous.contribution
        else
            s.contribution = {hits=0, damage=0, learnedHits=0, learnedDamage=0, started=s.at}
        end
        if not active.complete then s.objective, s.index = firstOpen(active) end
        local old = previous and previous.objective
        -- A kill can clear the selection just before Event.Combat.Damage.
        -- Keep the original ID and observation time briefly, solely for
        -- attribution. Never inherit it across a change of goal or target.
        if previous and s.contribution == previous.contribution and old and s.objective
            and previous.index == s.index and description(old) == description(s.objective)
            and not s.target then
            local t = previous.target
            if taxi.targetReason(previous,t) then
                s.cleared = {id=t.id, at=previous.at}
            elseif previous.cleared and s.at - previous.cleared.at <= finalHit then
                s.cleared = previous.cleared
            end
        end
        if previous and previous.quest and previous.quest.id == active.id
            and s.at - previous.at <= recent and old and s.objective and s.index == previous.index
            and description(s.objective) == description(old) and s.objective.count == old.count
            and type(old.countDone) == "number" and type(s.objective.countDone) == "number" then
            s.progress = math.max(0, s.objective.countDone - old.countDone)
        end
        record(s, active.complete and "journal-complete" or "observed")
    end
    taxi.current = s
    return s
end

-- RIFT's Event.Combat.Damage documents an optional legacy ability field.
-- Some effects (including auto attacks and channel ticks) have no learned
-- equivalent. Only an unambiguous ID, corroborated by any supplied name,
-- may identify the spell. A missing ID does not erase a known caster.
local function learnedAbility(book, event)
    local a = book[event.abilityNew or event.ability]
    if not a and not event.abilityNew and event.ability then
        for _, item in pairs(book) do
            if item.legacyId == event.ability then
                if a then return end
                a = item
            end
        end
    end
    if a and (not event.abilityName or a.name == event.abilityName) then return a end
end

function taxi.hit(event, player, at)
    local s = taxi.current
    if not s or not s.quest or not s.objective or not sameOwner(s.player, player)
        or at < s.at or at - s.at > recent or player.pvp or event.caster ~= player.id
        or type(event.damage) ~= "number" or not (event.damage > 0 and event.damage < math.huge)
        then return false end
    if s.target then
        if event.target ~= s.target.id or not taxi.targetReason(s,s.target) then return false end
    elseif not s.cleared or event.target ~= s.cleared.id or at - s.cleared.at > finalHit then
        return false
    end
    local a = learnedAbility(s.abilities,event)
    local c = s.contribution
    c.hits, c.damage = c.hits + 1, c.damage + event.damage
    c.lastAbility, c.lastAt = a and a.name, at
    if a then
        c.learnedHits, c.learnedDamage = c.learnedHits + 1, c.learnedDamage + event.damage
    end
    return true
end

-- Event attribution uses the last still-current quest, because a completed
-- instant quest can already be absent from Inspect.Quest.List in the handler.
-- Never infer personal contribution from an objective shared with the group.
function taxi.finish(id, player, at)
    local s = taxi.current
    if not s or not s.quest or s.quest.id ~= id or settled or not sameOwner(s.player, player)
        or at < s.at or at - s.at > recent then return false end
    settled = id
    local c = s.contribution
    record(s, "confirmed")
    changes[#changes].at = at
    history[#history+1] = {id=id, name=s.quest.name, at=at, source="Event.Quest.Complete",
        zone=player.zone, started=c.started, hits=c.hits, damage=c.damage, lastAbility=c.lastAbility,
        learnedHits=c.learnedHits, learnedDamage=c.learnedDamage}
    if #history > 32 then table.remove(history, 1) end
    confirmed = confirmed + 1
    s.finished = confirmed
    s.quest, s.objective = nil, nil
    return true
end
