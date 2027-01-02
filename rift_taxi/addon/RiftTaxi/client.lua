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

function taxi.player(checkMentor)
    local id = Inspect.Unit.Lookup("player")
    local p = id and detail(Inspect.Unit.Detail, id)
    if not p or p.id ~= id or not p.zone or not p.name or not p.calling
        or p.offline or p.availability ~= "full" then return end
    local me = fields(p, "id name calling level role zone locationName health healthMax combat " ..
        "coordX coordY coordZ combo mana power energy charge spirit focus afk pvp")
    if checkMentor then me.mentoring=p.mentoring end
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
        -- Use the already-read personal reward field only for an IA. A
        -- projected reward is neither an award nor a reason to take action.
        if q.domain=="instant" and type(d.rewardExperience)=="number"
            and d.rewardExperience>=0 and d.rewardExperience<=2147483647 and d.rewardExperience%1==0 then
            q.rewardExperience=d.rewardExperience
        end
        q.objective = {}
        for i, obj in pairs(d.objective or {}) do
            q.objective[i] = fields(obj, "description count countDone complete indicator")
        end
        quests[#quests+1] = q
    end
    return quests
end

-- Only the manual "survey here" command needs a second journal check.
-- The player can lose the last object between panel updates. Confirm
-- membership and read just this IA, without rebuilding the whole book.
function taxi.recheckObjective(s)
    local id=s.quest.id
    local list=Inspect.Quest.List()
    if type(list)~="table" then return end
    local present=list[id]~=nil
    if not present then
        for key,value in pairs(list) do
            if type(key)=="number" and value==id then present=true break end
        end
    end
    if not present then return end
    local q=detail(Inspect.Quest.Detail,id)
    if not q or q.id~=id or q.name~=s.quest.name or q.domain~="instant" or q.complete or q.failed
        or type(q.objective)~="table" then return end
    local o=q.objective[s.index]
    local seen=s.objective
    if not taxi.objectiveOpen(o) or o.countDone~=seen.countDone or o.count~=seen.count
        or o.description~=seen.description then return end
    -- mapSearch compares all keys, including radii and point markers,
    -- against its immutable copy. The API table may change in place.
    local check={quest=q,objective=o,index=s.index,at=s.at,player=s.player}
    local m=taxi.mapSearch(check,s)
    return m and m.layout==s.map.layout
end

-- Some retained books have ranged, learned records without tooltip
-- text. Try the same public API with the canonical ID alone. Transfer
-- text only across matching records, and preserve either read's veto.
-- Nothing is recovered by guessing from a spell name or another role.
local function supplement(api,id,d,a)
    local one=detail(api.Detail,id)
    if not one or type(one.description)~="string" or not one.description:find("%S")
        or (one.idNew or one.id)~=id or one.id~=d.id or one.name~=d.name then return end
    for _,key in ipairs({"passive","autoattack","positioned","continuous","stealthRequired",
            "castingTime","channeled","cooldown","rangeMin","rangeMax","focusMin","focusMax",
            "costEnergy","costPower","costMana","costCharge","costSpirit","costPlanarCharge"}) do
        if one[key]~=d[key] then return end
    end
    a.description=one.description
    if one.unusable or one.target~=d.target then a.unusable=true end
    if one.outOfRange then a.outOfRange=true end
    if one.currentCooldownPaused then a.currentCooldownPaused=true end
    if (one.currentCooldownRemaining or 0)>(a.currentCooldownRemaining or 0) then
        a.currentCooldownRemaining=one.currentCooldownRemaining
    end
    return true
end

-- Use the active role's learned set, including sparse keys. idNew is the
-- canonical ID for New.Detail, while id may be the legacy ability ID.
local function book(p,at)
    local api = Inspect.Ability.New
    local list = api.List()
    if type(list) ~= "table" then return end
    local records = detail(api.Detail, list)
    local learned, abilities, names = 0, {}, {}
    local prior=taxi.current
    local backoff=prior and at>=prior.at and taxi.sameOwner(p,prior.player)
        and p.role==prior.player.role and prior.retryTooltips
    local retry={}
    for key, val in pairs(list) do
        local id = type(key) == "number" and val or key
        local d = (records and records[id]) or detail(api.Detail, id)
        if not d or (d.idNew or d.id) ~= id or type(d.name)~="string" then return end
        learned = learned + 1
        -- Macros use localized names. Even an excluded learned ability with
        -- the same name makes the intended ID ambiguous.
        local keyName=d.name:lower()
        names[keyName]=(names[keyName] or 0)+1
        if not (d.passive or d.positioned or d.continuous or d.autoattack) then
            local a = fields(d, "name description target castingTime channeled cooldown " ..
                "currentCooldownRemaining currentCooldownPaused outOfRange unusable stealthRequired " ..
                "rangeMax rangeMin costEnergy costPower costMana costCharge costSpirit costPlanarCharge " ..
                "focusMin focusMax")
            a.id, a.legacyId = id, d.id ~= id and d.id or nil
            -- Cache only failed lookup deadlines, never an ability,
            -- cost or positive result. Recheck successes on every tick.
            if records and records[id] and (not a.description or a.description=="")
                and (a.rangeMax or 0)>0 and not a.stealthRequired then
                if backoff and backoff[id] and at<backoff[id] then
                    retry[id]=backoff[id]
                elseif not supplement(api,id,d,a) then
                    retry[id]=at+3
                end
            end
            abilities[id] = a
        end
    end
    for _,a in pairs(abilities) do
        if names[a.name:lower()]>1 then a.ambiguous=true end
    end
    return abilities, learned, retry
end

local function fightingMember(key,p,id)
    local member=Inspect.Unit.Lookup(key)
    if not member or member==p.id or Inspect.Unit.Lookup(key..".target")~=id then return false end
    local ally=detail(Inspect.Unit.Detail,member)
    return ally and ally.id==member and ally.availability=="full" and ally.player
        and ally.combat and not ally.offline and not ally.pvp and ally.zone==p.zone
        and (ally.health or 0)>0 and (taxi.distance(p,ally) or math.huge)<=65
end

function taxi.sample(at,watchPlayer)
    local p = taxi.player()
    if not p then return nil, "Waiting for player and zone" end
    -- Passive abort only. A missing target, quest or ability book may
    -- invalidate the full sample but must not hide contact with a patrol.
    -- Reuse both existing player reads without another unit request.
    if watchPlayer then watchPlayer(p) end
    local id = Inspect.Unit.Lookup("player.target")
    local raw = id and detail(Inspect.Unit.Detail, id)
    local t = raw and fields(raw, "id name health healthMax coordX coordY coordZ " ..
        "player relation pvp combat zone tagged availability blocked offline loot")
    local quests = journal()
    if not quests then return nil, "Refreshing quest journal" end
    local abilities, n, retry = book(p,at)
    if not abilities then return nil, "Refreshing ability book" end
    local after = taxi.player()
    if after and watchPlayer then watchPlayer(after) end
    if not after or after.id ~= p.id or after.zone ~= p.zone or after.shard ~= p.shard
        or after.name ~= p.name or after.calling ~= p.calling or after.role ~= p.role
        or taxi.life(after) ~= taxi.life(p) or not not after.combat ~= not not p.combat
        or id ~= Inspect.Unit.Lookup("player.target") or (id and (not t or t.id ~= id)) then
        return nil, "Player or target changed"
    end
    local s = {at=at, player=p, target=t, quests=quests, abilities=abilities, learned=n,
        retryTooltips=retry}
    -- A cast bar is a separate signal from cooldowns, especially for channels.
    local ok, cast = pcall(Inspect.Unit.Castbar, p.id)
    s.casting = not ok or not not cast
    -- RIFT may omit relation until combat starts. A pet remains ineligible
    -- regardless of whether it happens to have an objective-looking name.
    if t and not t.player then
        t.owner = Inspect.Unit.Lookup("player.target.owner")
    end
    if t and t.relation == "hostile" and not t.player and not t.owner then
        if p.combat and t.combat then
            local incoming=detail(Inspect.Unit.Castbar,t.id)
            if incoming then s.enemyCast=fields(incoming,"remaining duration uninterruptible expired") end
        end
        s.attacker = p.combat and Inspect.Unit.Lookup("player.target.target") == p.id
        -- Ignore our own group slot. An unrelated target selected by an
        -- idle party member cannot authorize a group assist.
        for i=1,20 do
            local key = string.format("group%02d", i)
            if fightingMember(key,p,t.id) then
                s.groupTarget = true
                break
            end
        end
    end
    if p.id ~= Inspect.Unit.Lookup("player") or id ~= Inspect.Unit.Lookup("player.target") then
        return nil, "Player or target changed"
    end
    return s
end

-- Optional search guidance. Inspect.Unit.List is a snapshot of units the
-- client exposes, not a list of all spawns. Limit detail work in busy areas
-- to one rotating batch per second and recheck the preceding best candidate.
-- No object from this scan can become s.target, a binding or a damage source.
local search, batch = nil, 48

-- Only an addressable NPC can be followed. Its unit specifier may
-- change between scans, so re-resolve the ID and owner on every tick.
-- Losing this proof cancels the moving destination immediately.
local function guidePosition(s,t,id,spec)
    if type(spec)~="string" or not taxi.escortTarget(s,t) or t.id~=id
        or Inspect.Unit.Lookup(spec)~=id or Inspect.Unit.Lookup(spec..".owner") then return end
    local d=taxi.distance(s.player,t)
    if d and d<=120 then
        return {id=id,name=t.name,distance=d,x=t.coordX,y=t.coordY,z=t.coordZ,escort=true,spec=spec}
    end
end

-- A batch can be a second old by the time the next target click is
-- ready. Recheck only its winner between scans. The unit can move, die,
-- change ownership or cease to be relevant to the current objective.
local function candidate(s,t,id,spec,bounties)
    if type(t)~="table" or t.id~=id or t.zone~=s.player.zone then return end
    if type(spec)=="string" and (Inspect.Unit.Lookup(spec)~=id
        or Inspect.Unit.Lookup(spec..".owner")) then return end
    local interaction=taxi.linkEpoch and taxi.interactTarget(s,t)
    local bounty
    if taxi.targetReason(s,t)~="objective" and not interaction then
        if not bounties or t.relation~="hostile" then return end
        for i,subject in pairs(bounties) do
            if taxi.exactSubject(subject,t.name) then
                if bounty~=nil then return end
                bounty=i
            end
        end
        if bounty==nil then return end
        local trial={player=s.player,quest=s.quest,objective=s.quest.objective[bounty]}
        if taxi.targetReason(trial,t)~="objective" then return end
    end
    local d=taxi.distance(s.player,t)
    if d and d<=120 then
        -- Rank approaches on the same grade the navigator can attempt.
        -- A selected enemy may still be in ranged combat. This filter
        -- applies only to unsolicited IA destinations and their rechecks.
        local p=s.player
        if s.quest and taxi.steep(t.coordY-p.coordY,(t.coordX-p.coordX)^2+(t.coordZ-p.coordZ)^2) then
            return
        end
        return {id=id,name=t.name,distance=d,x=t.coordX,y=t.coordY,z=t.coordZ,spec=spec,
            interaction=interaction,bounty=bounty}
    elseif s.map and d and d>120 then
        -- Only already-qualified, same-zone observations can reach here.
        -- Never return a distant unit to the targeting or movement path.
        taxi.mapSighting(s,t,d)
    end
end

local function findCandidate(s, cache, bounties)
    local list = Inspect.Unit.List()
    if type(list)~="table" then return end
    local ids={}
    for id in pairs(list) do
        if type(id)=="string" and id~=s.player.id then ids[#ids+1]=id end
    end
    if #ids==0 then return end
    table.sort(ids)
    local request={}
    for i=1,math.min(#ids,batch) do request[ids[(cache.cursor+i-1)%#ids+1]]=true end
    cache.cursor=(cache.cursor+batch)%#ids
    if cache.best and list[cache.best.id]~=nil then request[cache.best.id]=true end
    local units = detail(Inspect.Unit.Detail,request)
    local best
    for id,t in pairs(units or {}) do
        if cache.escort and request[id] and type(t)=="table" then
            local guide=guidePosition(s,t,id,list[id])
            if guide then
                -- Two eligible guides in this batch are ambiguous.
                if best then return end
                best=guide
            end
        elseif request[id] then
            -- An unaddressable NPC (false specifier) may still be useful
            -- to look for. Owner and ability target checks run independently
            -- on the real selection before showing any attack suggestion.
            local found=candidate(s,t,id,list[id],bounties)
            -- Retrieve an owned drop before pulling another living
            -- source. Recheck ownership again on the actual selection.
            if found and (not best or (found.interaction=="loot" and best.interaction~="loot")
                or (found.interaction==best.interaction and (found.distance<best.distance
                    or (found.distance==best.distance and id<best.id)))) then
                best=found
            end
        end
    end
    return best
end

-- Defense has no kill noun. Only use the hostile, unowned NPC actually
-- selected by a nearby fighting member. A macro can resolve to a different
-- unit of the same name. Recheck the real selection above before any cast.
local function assistCandidate(s)
    local p,best=s.player,nil
    for i=1,20 do
        local key=string.format("group%02d",i)
        local id=Inspect.Unit.Lookup(key..".target")
        if id and fightingMember(key,p,id) and not Inspect.Unit.Lookup(key..".target.owner") then
            local t=detail(Inspect.Unit.Detail,id)
            local trial={quest=s.quest,objective=s.objective,player=p,target=t,groupTarget=true}
            if t and t.id==id and t.zone==p.zone and taxi.targetReason(trial,t)=="assist" then
                local d=taxi.distance(p,t)
                if d and d<=55 and (not best or d<best.distance) then
                    best={id=id,name=t.name,distance=d,x=t.coordX,y=t.coordY,z=t.coordZ,assist=true}
                end
            end
        end
    end
    return best
end

function taxi.findNearby(s)
    local subject=not s.task and taxi.killSubject(s.objective)
    local mode=s.task and s.task.mode
    local guide
    if s.quest and taxi.linkEpoch then
        if taxi.interactTarget(s,s.target) then search=nil return end
        guide=taxi.escortSubject(s.objective)
        if s.task then subject=taxi.taskSubject(s.task)
        else subject=subject or taxi.interactSubject(s.objective) or guide end
    end
    local p=s.player
    if not s.contribution or taxi.targetReason(s,s.target) or taxi.hold(s)
        or (s.personal and s.personal.complete) then search=nil return end
    if s.quest and taxi.linkEpoch and not guide and taxi.defenseObjective(s.objective) then
        search=nil
        return assistCandidate(s)
    end
    if not subject or p.combat then search=nil return end
    -- Let the first scan after an interaction see the next stage.
    -- A stalled counter cannot extend the wait. Rebuild on a new
    -- objective or link and never treat the counter as proof of use.
    local pending=s.contribution.scanAfterUse
    if pending then
        search=nil
        if s.quest and not guide and pending.link==taxi.linkEpoch
            and pending.index==s.index and pending.label==taxi.label(s.objective)
            and pending.total==s.objective.count and pending.done==s.objective.countDone
            and s.at>=pending.at and s.at-pending.at<1 then return end
        s.contribution.scanAfterUse=nil
    end
    -- Rebuild from this journal, including on a cached unit recheck.
    -- Rescan as soon as a multi-kill list becomes a single objective.
    local bounties=taxi.otherBounties(s)
    s.multipleBounties=bounties~=nil
    if not search or search.run~=s.contribution or search.index~=s.index
        or search.multiple~=s.multipleBounties
        or search.subject~=subject or search.escort~=guide or search.mode~=mode then
        search={run=s.contribution,index=s.index,subject=subject,cursor=0,escort=guide,
                mode=mode,multiple=s.multipleBounties}
    end
    if not search.at or s.at-search.at>=1 then
        search.at=s.at
        local ok, result=pcall(findCandidate,s,search,bounties)
        if not ok then s.mapSight=nil end
        search.best=ok and result or nil
    elseif not guide and search.best then
        local best=search.best
        if best.assist then
            search.best=assistCandidate(s)
        else
            search.best=candidate(s,detail(Inspect.Unit.Detail,best.id),best.id,best.spec,bounties)
        end
    end
    if guide then
        local best=search.best
        if best then
            local unit=detail(Inspect.Unit.Detail,best.id)
            best=guidePosition(s,unit,best.id,best.spec)
            search.best=best
        end
        -- The assist candidate is independently validated on selection.
        -- It never replaces the stored identity of the moving guide.
        local enemy=assistCandidate(s)
        if enemy and (not best or (best.distance<=18 and enemy.distance<=20)) then return enemy end
        return best
    end
    if not search.best and s.quest and taxi.linkEpoch and s.at-search.at<.2 then
        search.best=assistCandidate(s)
    end
    return search.best
end
