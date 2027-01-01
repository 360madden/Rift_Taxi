-- RiftTaxi live quest model. RIFT supplies the private table to every file in
-- this add-on. No global/UI dependencies here, so tests can replay the exact
-- event order and clock gaps offline. Only Event.Quest.Complete settles an IA.
local _, taxi = ...
local history, settled, owner, confirmed = {}, nil, nil, 0
local turnIns, turnedIn = {}, {}
local changes,areaCopies = {},0
local historyLimit=128 -- bounded bridge to the offline completion archive
local recent = 1.0  -- seconds, five ordinary observations before an event expires
local finalHit = .4 -- at most two ordinary observations after a target clears

local function sameOwner(a, b)
    return a and b and a.id == b.id and a.name == b.name and a.shard == b.shard
        and a.zone == b.zone and a.calling == b.calling
end
-- The panel rechecks the same identity between ticks before reading
-- status or changing its local selection. Role is checked there too.
taxi.sameOwner = sameOwner

-- Restoring history is deliberately narrower than loading a whole journal.
-- Only the first live character may consume the saved records, and no saved
-- data participates in observation, target, readiness or completion checks.
local function number(n)
    return type(n)=="number" and n>=0 and n<math.huge
end
local function label(s)
    return type(s)=="string" and #s>0 and #s<=256 and not s:find("%c")
end

-- The detailed change list rolls over independently. Retain only the
-- endpoints of an IA, including the last *observed* objective count.
-- Store the observed feet, nearest marker and qualified target separately.
-- Keep no actor IDs or reference to arbitrary saved subtables. Missing
-- indicator height stays unknown. These coordinates are private history.
local function coord(v) return type(v)=="number" and math.abs(v)<=1000000 end
local function position(x,y,z)
    if coord(x) and coord(y) and coord(z) then return {x=x,y=y,z=z} end
end
local function observedUnit(role,x,y,z)
    if role~="objective" and role~="attacker" and role~="assist" then return end
    local point=position(x,y,z)
    if point then point.role=role end
    return point
end
local function stageCopy(row)
    if type(row)~="table" or not label(row.label) then return end
    local function count(n) return number(n) and n%1==0 and n<65535 end
    if not (count(row.index) or (label(row.index) and #row.index<=64)) then return end
    local out={index=row.index,label=row.label}
    if count(row.total) and row.total>0 then
        out.total=row.total
        if count(row.done) and row.done<=out.total then out.done=row.done end
    end
    -- A new change records feet directly in XYZ. A stored endpoint
    -- uses the explicit 'feet' name to prevent location substitution.
    local feet=type(row.feet)=="table" and row.feet or row
    out.feet=position(feet.x,feet.y,feet.z)
    local u=row.unit
    if type(u)=="table" then out.unit=observedUnit(u.role,u.x,u.y,u.z) end
    local m=row.marker
    if type(m)=="table" and coord(m.x) and coord(m.z) then
        out.marker={x=m.x,z=m.z}
        if coord(m.y) then out.marker.y=m.y end
        if number(m.radius) and m.radius<=1000000 then out.marker.radius=m.radius end
    end
    return out
end

local function restore(saved, p)
    if type(saved)~="table" or (saved.version~=1 and saved.version~=2) then return end
    local before, rows = saved.player, saved.completions
    if type(before)~="table" or type(rows)~="table" or #rows>historyLimit or #history>0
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
            entry.firstStage,entry.lastStage=stageCopy(row.firstStage),stageCopy(row.lastStage)
            if row.experience and taxi.copyXP then
                entry.experience=taxi.copyXP(row.experience,row.started,row.at)
            end
            local feet=row.finishFeet
            if type(feet)=="table" then entry.finishFeet=position(feet.x,feet.y,feet.z) end
            if number(row.serverTime) and row.serverTime>0 and row.serverTime<253402300800 then
                entry.serverTime=row.serverTime
            end
            if number(row.linkEpoch) and row.linkEpoch%1==0 and row.linkEpoch<16777216 then
                entry.linkEpoch=row.linkEpoch
            end
            if label(row.addonVersion) and #row.addonVersion<=32
                and row.addonVersion:match("^%d+%.%d+%.%d+$") then entry.addonVersion=row.addonVersion end
            if number(row.learnedHits) and row.learnedHits<=row.hits and row.learnedHits%1==0
                and number(row.learnedDamage) and row.learnedDamage<=row.damage then
                entry.learnedHits, entry.learnedDamage = row.learnedHits, row.learnedDamage
            end
            -- Older formats did not distinguish unrelated hostile units.
            -- Missing counts are unknown, never backfill from total hits.
            if number(row.objectiveHits) and row.objectiveHits<=row.hits and row.objectiveHits%1==0
                and number(row.objectiveDamage) and row.objectiveDamage<=row.damage then
                entry.objectiveHits,entry.objectiveDamage=row.objectiveHits,row.objectiveDamage
            end
            history[#history+1] = entry
        end
    end
end

-- Guidance only. Public objective indicators contain x/y/z values, and
-- sometimes just a center and radius. Preserve missing height as unknown.
function taxi.nearest(s,metric)
    local p, obj = s.player, s.objective
    if not obj or not p.coordX or not p.coordZ then return end
    local nearest,best
    for _, m in pairs(obj.indicator or {}) do
        if type(m)=="table" and type(m.x)=="number" and type(m.z)=="number" then
            local d = math.sqrt((m.x-p.coordX)^2 + (m.z-p.coordZ)^2)
            local point={x=m.x,y=m.y,z=m.z,radius=m.radius,distance=d,
                elevation=type(m.y)=="number" and p.coordY and (m.y-p.coordY) or nil}
            -- A placement needs different filtering and distance than
            -- the general horizontal marker shown by the journal.
            local score=d
            if metric then score=metric(point) end
            if score and (not nearest or score<best or (score==best
                and (point.x<nearest.x or (point.x==nearest.x and point.z<nearest.z)))) then
                nearest,best=point,score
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

-- A temporary quest button can disappear while zoning. The final
-- saved book then cannot explain what the add-on saw at departure.
-- Keep at most one name and short description in this character's
-- change log. An unmatched candidate is never used to choose a spell.
local function toolObservation(s)
    if not (s.quest and s.task and taxi.linkEpoch) then return end
    local a,state=s.task.grant,"matched"
    if not a then
        if s.task.mode~="need_tool" then return end
        if not s.beforeQuest then return "no-baseline" end
        for id,ability in pairs(s.abilities) do
            if not s.beforeQuest[id] then
                if a then return "multiple" end
                a,state=ability,"candidate"
            end
        end
        if not a then return "unchanged" end
    end
    local name,text=a.name,a.description
    if type(name)~="string" or #name>96 then name=nil end
    if type(text)~="string" or #text>512 then text=nil end
    return state,name,text
end

-- Preserve the 192-row change ring and the inert importer's token budget
-- even on pathological maps. Keep full layouts on the newest rows up to
-- 1,024 circles total. Older rows still carry both the chosen circle and
-- the circle belonging to any observed unit, even when these differ.
local function trimChanges()
    if #changes>192 then
        local lost=table.remove(changes,1)
        if lost.areas then areaCopies=areaCopies-#lost.areas end
    end
    if areaCopies<=1024 then return end
    for _,row in ipairs(changes) do
        if row.areas then
            local hit=row.areaSight
            if hit then hit.marker=row.areas[hit.area] end
            areaCopies=areaCopies-#row.areas
            row.areas,row.areasLimited=nil,true
            if areaCopies<=1024 then break end
        end
    end
end

-- Only record changes, never frames of idle time. There is no raw chat,
-- other player's identity, or attempt to resume off these private records.
local function record(s, kind, previous)
    local o, t = s.objective or {}, s.target
    local q = s.quest or s.personal
    local domain = s.quest and "instant" or "personal"
    local last = changes[#changes]
    local reason = taxi.targetReason(s,t)
    local npc = reason and t.name or nil
    local c = s.contribution
    local toolState,toolName,toolText=toolObservation(s)
    local map=s.map
    local before=previous and previous.map
    local unchanged=not map and not before or map and before and map.layout==before.layout
        and map.choice==before.choice and map.lead==before.lead and map.ground==before.ground
    local hit,prior=s.mapSight,last and last.areaSight
    if hit and (not prior or hit.name~=prior.name or hit.area~=prior.area
        or (hit.x-prior.x)^2+(hit.y-prior.y)^2+(hit.z-prior.z)^2>4) then unchanged=false end
    if last and unchanged and last.kind == kind and last.domain == domain and last.id == q.id and last.index == s.index
        and last.done == o.countDone and last.total == o.count and last.label == o.description
        and last.target == npc and last.reason == reason
        and last.toolState==toolState and last.toolName==toolName and last.toolText==toolText
        and last.hits == c.hits and last.zone == s.player.zone then return end
    changes[#changes+1] = {kind=kind, at=s.at, id=q.id, quest=q.name, domain=domain,
        index=s.index, label=o.description, done=o.countDone, total=o.count, target=npc,
        hits=c.hits, damage=c.damage, learnedHits=c.learnedHits, learnedDamage=c.learnedDamage,
        reason=reason, objectiveHits=c.objectiveHits, objectiveDamage=c.objectiveDamage,
        lastAbility=c.lastAbility, zone=s.player.zone,
        toolState=toolState, toolName=toolName, toolText=toolText,
        x=s.player.coordX, y=s.player.coordY, z=s.player.coordZ, marker=map and map.marker or taxi.nearest(s)}
    -- Save plain geometry separately from feet and measured unit XYZ.
    -- Cap only the journal copy, never selection or area membership.
    if map then
        local row=changes[#changes]
        if map.mixed then row.marker,row.areaMarker=map.center,map.marker end
        row.areaCount,row.areaChoice=map.count,map.choice
        row.areaGround,row.areaEdge,row.areaLead=map.ground,map.edge,map.lead
        row.areaSight=s.mapSight
        if map.reference then row.areaReference=true end
        if map.count<=32 then
            row.areas=map.layout.areas
            areaCopies=areaCopies+map.count
        else row.areasLimited=true end
    end
    -- No new scan or per-frame search. Hold the already computed records
    -- only on this contribution, which is discarded at a zone or IA change.
    if s.quest and s.objective then
        if reason and t.zone==s.player.zone then
            changes[#changes].unit=observedUnit(reason,t.coordX,t.coordY,t.coordZ)
        end
        c.firstStage=c.firstStage or changes[#changes]
        c.lastStage=changes[#changes]
    end
    trimChanges()
end

-- An IA can grant its tool before the player accepts travel. Keep only
-- the already validated spell identity for one crossing, never the old
-- book, target, macro, position, range or readiness. The first sample in
-- the new zone must revalidate the tool against the live role and row.
-- The 30-second gap matches the companion's maximum transfer window.
local verifiedGrant
local function resolveLinked(s,prior,continuing)
    local p,o=s.player,s.objective
    if not s.beforeQuest and prior and o and prior.role==p.role and prior.link==taxi.linkEpoch
        and prior.quest==s.quest.id and prior.index==s.index and prior.label==taxi.label(o)
        and prior.count==o.count and s.at>=prior.at and s.at-prior.at<=30 then
        -- A second zone change or a missing destination grant ends
        -- continuity. Within the zone require the ordinary short gap.
        if (not prior.crossed and p.zone~=prior.zone and prior.done==0 and o.countDone==0)
            or (prior.crossed and continuing and p.zone==prior.zone) then
            s.arrivingGrant=prior
        end
    end
    taxi.resolveTask(s)
    local grant=s.task and s.task.grant
    local crossed=s.arrivingGrant~=nil
    s.arrivingGrant=nil
    if grant and p.role and o and type(o.count)=="number" and o.count>0 then
        return {role=p.role,link=taxi.linkEpoch,zone=p.zone,at=s.at,crossed=crossed,
            quest=s.quest.id,index=s.index,label=taxi.label(o),count=o.count,done=o.countDone,
            id=grant.id,legacyId=grant.legacyId,name=grant.name,description=grant.description}
    end
end

-- Losing the authoritative source disarms all pending attribution.
-- Only the display choice and revocable grant identity survive a gap.
local interruptedChoice
function taxi.invalidate()
    if taxi.current then interruptedChoice=taxi.current.choice end
    taxi.current = nil
end

function taxi.observe(s, saved, scan)
    local previous = taxi.current
    local priorGrant=verifiedGrant
    verifiedGrant=nil  -- any inactive, ambiguous or unmatched sample revokes it
    if not owner or owner.id ~= s.player.id or owner.shard ~= s.player.shard
        or owner.name ~= s.player.name or owner.calling ~= s.player.calling
        or (previous and s.at < previous.at) then
        previous, history, settled, confirmed = nil, {}, nil, 0
        changes, turnIns, turnedIn = {}, {}, {}
        areaCopies=0
        interruptedChoice=nil
        priorGrant=nil
    end
    -- A display preference can follow the same player across a portal.
    -- Combat observations and damage attribution remain zone-local.
    local choice = previous and previous.choice or interruptedChoice
    interruptedChoice=nil
    if previous and not sameOwner(previous.player, s.player) then previous = nil end
    owner = s.player
    if saved then restore(saved, owner) end
    s.finished, s.progress, s.log = confirmed, 0, history
    s.changes, s.turnIns = changes, turnIns
    -- Keep each completed ID suppressed until the journal actually drops
    -- it. Several turn-ins may arrive before a single server refresh.
    local active, present = nil, {}
    for _, q in pairs(s.quests) do
        if q.domain==nil and turnedIn[q.id] then present[q.id]=true end
        if q.domain == "instant" and q.id and not q.failed then
            if active then s.ambiguous = true end
            active = q
        end
    end
    turnedIn=present
    if not s.ambiguous and (not active or active.id ~= settled) then settled = nil end
    if active then
        if not s.ambiguous and not settled then s.quest=active end
    else
        s.choice=choice
        s.personal=taxi.personal(s, previous, turnedIn)
    end
    active = s.quest or s.personal
    if active then
        local prior = previous and (previous.quest or previous.personal)
        local continuing = prior and prior.domain==active.domain and prior.id==active.id
            and s.at-previous.at<=recent
        -- A quest tool must be a new spell on the current role. Remember
        -- only an in-session set of IDs, never a saved or different book.
        -- Without a previous same-zone sample there is no fresh
        -- comparison. resolveLinked may revalidate one known grant.
        if s.quest and previous and previous.player.role==s.player.role
            and s.at-previous.at<=recent and not previous.ambiguous then
            if continuing then
                s.beforeQuest=previous.beforeQuest
            elseif previous.abilities and next(previous.abilities) then
                s.beforeQuest={}
                for id in pairs(previous.abilities) do s.beforeQuest[id]=true end
            end
        end
        if continuing then
            s.contribution=previous.contribution
        else
            s.contribution = {hits=0, damage=0, learnedHits=0, learnedDamage=0, started=s.at,
                objectiveHits=0,objectiveDamage=0}
        end
        if not active.complete or s.personal then
            s.objective, s.index = taxi.openObjective(s,active)
            -- Resolve after selecting the actual IA objective, before
            -- search, attribution or any button state can use its nouns.
            if taxi.linkEpoch and s.quest then verifiedGrant=resolveLinked(s,priorGrant,continuing) end
            -- A passive scan can associate fresh, distant details with
            -- highlights. A linked scan retains its own bounty selection.
            if not taxi.linkEpoch and s.quest then
                s.map=taxi.mapSearch(s,continuing and previous)
                s.departure=taxi.atDeparture(s)
            end
            if scan and not s.departure then
                s.nearby=scan(s)
                -- A second open bounty can be visible before the first.
                -- Use its actual journal row for recording and controls.
                -- A candidate never becomes the player's selection.
                local index=s.nearby and s.nearby.bounty
                if index~=nil then s.objective,s.index=active.objective[index],index end
            end
        end
        local old = previous and previous.objective
        -- A kill can clear the selection just before Event.Combat.Damage.
        -- Keep the original ID and observation time briefly, solely for
        -- attribution. Never inherit it across a change of goal or target.
        if previous and s.contribution == previous.contribution and old and s.objective
            and previous.index == s.index and description(old) == description(s.objective)
            and not s.target then
            local t = previous.target
            local reason=taxi.targetReason(previous,t)
            if reason then
                s.cleared = {id=t.id, at=previous.at, reason=reason}
            elseif previous.cleared and s.at - previous.cleared.at <= finalHit then
                s.cleared = previous.cleared
            end
        end
        if continuing and old and s.objective and s.index == previous.index
            and description(s.objective) == description(old) and s.objective.count == old.count
            and type(old.countDone) == "number" and type(s.objective.countDone) == "number" then
            s.progress = math.max(0, s.objective.countDone - old.countDone)
        end
        record(s, active.complete and "journal-complete" or "observed",previous)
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

-- Track only the same personal damage events already qualified below.
-- Equal game-frame timestamps share one entry. Keep this window solely
-- on the live contribution, outside saved history and the control grid.
local windowSeconds,windowSize=5,128
local function rememberDamage(c,at,amount)
    local ring=c.window or {}
    c.window=ring
    local last=ring[c.cursor]
    if last and last.at==at then
        last.damage=last.damage+amount
        return
    end
    c.cursor=(c.cursor or 0)%windowSize+1
    local old=ring[c.cursor]
    if old then c.incompleteUntil=old.at+windowSeconds end
    ring[c.cursor]={at=at,damage=amount}
end

-- Five real seconds even on the first hit. Idle time ages out naturally.
-- Never estimate a rate from a partial window after a ring overflow.
function taxi.dps(c,at)
    if not number(at) or (c.incompleteUntil and at<c.incompleteUntil) then return end
    local sum=0
    if c.window then
        for _,hit in ipairs(c.window) do
            if hit.at<=at and at<hit.at+windowSeconds then sum=sum+hit.damage end
        end
    end
    return sum/windowSeconds
end

function taxi.hit(event, player, at)
    local s = taxi.current
    if not s or not (s.quest or s.personal) or not s.objective or not sameOwner(s.player, player)
        or (s.personal and s.personal.complete)
        or not number(at) or at < s.at or at - s.at > recent or player.pvp or event.caster ~= player.id
        or type(event.damage) ~= "number" or not (event.damage > 0 and event.damage < math.huge)
        then return false end
    local reason
    if s.target then
        if event.target ~= s.target.id then return false end
        reason=taxi.targetReason(s,s.target)
    elseif not s.cleared or event.target ~= s.cleared.id or at - s.cleared.at > finalHit then
        return false
    else
        reason=s.cleared.reason
    end
    if not reason then return false end
    local a = learnedAbility(s.abilities,event)
    local c = s.contribution
    if c.lastAt and at<c.lastAt then return false end
    rememberDamage(c,at,event.damage)
    c.hits, c.damage = c.hits + 1, c.damage + event.damage
    c.lastAbility, c.lastAt = a and a.name, at
    -- Target qualification and learned spell attribution are independent.
    -- Neither can establish kill credit for a shared adventure.
    if reason=="objective" then
        c.objectiveHits,c.objectiveDamage=c.objectiveHits+1,c.objectiveDamage+event.damage
    end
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
    local q = s and (s.quest or s.personal)
    if not q or q.id~=id or not sameOwner(s.player, player)
        or at < s.at or at - s.at > recent or (s.quest and settled) or (s.personal and turnedIn[id])
        then return false end
    local c = s.contribution
    record(s, "confirmed")
    changes[#changes].at = at
    local log = s.quest and history or turnIns
    log[#log+1] = {id=id, name=q.name, at=at, source="Event.Quest.Complete",
        zone=player.zone, started=c.started, hits=c.hits, damage=c.damage, lastAbility=c.lastAbility,
        objectiveHits=c.objectiveHits,objectiveDamage=c.objectiveDamage,
        learnedHits=c.learnedHits, learnedDamage=c.learnedDamage}
    if #log>(s.quest and historyLimit or 32) then table.remove(log, 1) end
    if s.quest then
        local entry=log[#log]
        entry.firstStage,entry.lastStage=stageCopy(c.firstStage),stageCopy(c.lastStage)
        -- The last open objective and the completion event may be in
        -- different places. Neither proves a spawn or an interaction.
        entry.finishFeet=position(player.coordX,player.coordY,player.coordZ)
        verifiedGrant=nil
        settled,confirmed=id,confirmed+1
        s.finished=confirmed
    else
        turnedIn[id]=true
    end
    s.quest, s.personal, s.objective, s.index = nil, nil, nil, nil
    return true
end
