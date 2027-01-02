-- Optional IA discovery study using only public unit events and Inspect.
-- Constructed only by explicit request or offline tests. Never called by the
-- movement controller. No UI, targeting, spell, macro, chat or link writes.
-- panel.lua runs update AFTER core work, only with panel hidden and link off.
-- Queues belong to a single observed scene. Only aggregate diagnostics and
-- a small ring of place observations can reach the character's journal.
local _,taxi=...
local Survey={}
Survey.__index=Survey
local normalCap,urgentCap,chunk,maxChanged=128,256,64,2048
local recovery,retry,compareEvery=30,5,6

-- Pending IDs occupy one intrusive FIFO node each. Unlike array removal,
-- promotion, coalescing and cancellation have constant cost. No stale IDs
-- sit behind an arbitrarily large pile of cancelled requests.
local function unlink(q,n)
    if n.prev then n.prev.next=n.next else q.first=n.next end
    if n.next then n.next.prev=n.prev else q.last=n.prev end
    q.size=q.size-1
end

local function remove(g,n)
    unlink(n.queue,n)
    g.pending[n.id]=nil
end

local function retryLater(self,g,now)
    g.refresh=math.min(g.refresh,now+retry)
    self.stats.overflows=self.stats.overflows+1
end

local function insert(self,g,id,spec,at,urgent,front)
    if type(id)~="string" or id==g.actor then return end
    local q=urgent and g.urgent or g.normal
    local n=g.pending[id]
    if n then
        self.stats.duplicates=self.stats.duplicates+1
        if not urgent then return end
        n.spec=spec
        if q==n.queue or q.size>=urgentCap then return end
        unlink(n.queue,n)
    else
        if urgent and q.size>=urgentCap then retryLater(self,g,at) return end
        n={id=id,spec=spec,at=at}
        g.pending[id]=n
    end
    if urgent then n.urgentAt=at end
    -- A matching unlisted clue can disappear before a Full burst
    -- drains. Only its single zone retry can take the next urgent slot.
    -- Initial cursor checks and all regular arrivals retain FIFO order.
    if front then
        n.queue,n.next,n.prev=q,q.first,nil
        if q.first then q.first.prev=n else q.last=n end
        q.first=n
    else
        n.queue,n.next,n.prev=q,nil,q.last
        if q.last then q.last.next=n else q.first=n end
        q.last=n
    end
    q.size=q.size+1
    self.stats.peak=math.max(self.stats.peak,g.normal.size+g.urgent.size)
end

function taxi.newSurvey(batch,rate)
    assert(batch==8 or batch==16 or batch==24,"unsupported survey size")
    -- The panel always uses 48. Only the offline comparison tries a
    -- separate doubled budget to quantify the cost in dense scenes.
    rate=rate or 48
    assert(rate==48 or (rate==96 and batch==8),"unsupported survey budget")
    local stats={lists=0,batches=0,rows=0,duplicates=0,peak=0,overflows=0,errors=0,
        resets=0,age=0,invalidations=0,events=0,oldest=0,deferred=0,cancelled=0,
        urgentRows=0,normalRows=0,urgentWait=0,comparisons=0,diffNew=0}
    return setmetatable({batch=batch,period=batch/rate,due=0,allowList=0,stats=stats,
        -- At most eight speculative reference checks in a study, even
        -- when every owner check fails or the scene repeatedly changes.
        variantBudget={remaining=8},
        book={version=1,counts={},rows={},stages={},stats=stats},slot=0,stageSlot=0},Survey)
end

-- Keep the last baseline for membership tests until we have a subject
-- or the next full pass starts. Only newly listed IDs need a detail
-- request. Cap the set of IDs added since that baseline. If exhausted,
-- leave baseline service intact and fall back to the next full pass.
local function forgetDiff(g)
    g.base,g.diff,g.extra=nil,nil,nil
end

local function remember(self,g,id,now)
    if not g.base or g.base[id]~=nil or g.extra[id] then return end
    if g.extras>=maxChanged then
        forgetDiff(g)
        retryLater(self,g,now)
        return
    end
    g.extra[id],g.extras=true,g.extras+1
end

-- A Zone notification is a wake-up only. Never copy its value, the
-- player's zone or a previous detail onto a row. Retry each missing ID
-- at most once per scene, sharing eight admissions across the minute.
local function retryZone(self,g,id,now,clue)
    local prior=g.unzonedIDs and g.unzonedIDs[id]
    if type(prior)~="table" or g.pending[id]
        or (self.zoneReads or 0)>=8 or g.urgent.size>=urgentCap then return end
    insert(self,g,id,prior.spec,now,true,clue and prior.hover)
    local n=g.pending[id]
    n.retry,n.hover=prior,prior.hover
    g.unzonedIDs[id]=true
    g.waitingZone=g.waitingZone-1
    self.zoneReads=(self.zoneReads or 0)+1
    local a=g.summary
    a.zoneRetry=a.zoneRetry or {queued=0,confirmed=0,[g.clueKey or "harvest"]=0}
    a.zoneRetry.queued=a.zoneRetry.queued+1
    if clue then a.zoneRetry[g.clueKey]=a.zoneRetry[g.clueKey]+1 end
end

-- Availability.Full includes false specifiers. Partial/None cancel even
-- when an old List has yet to reach this ID. A huge invalidation has an
-- unknown tail. Abandon the generation rather than guess which IDs left.
-- Callbacks never request details or walk unrelated journal entries.
function Survey:notify(event,units,now)
    local g=self.scene
    if not g or not g.plan.subject then return end
    -- Consumed or invalidated IDs stay in the distinct count. Ignore
    -- redundant Zone notifications before they can crowd out Full or
    -- invalidation work and force an otherwise unnecessary roster pass.
    if event=="zone" and ((g.waitingZone or 0)==0 or (self.zoneReads or 0)>=8) then return end
    self.stats.events=self.stats.events+1
    if self.eventFrame~=now then self.eventFrame,self.visited=now,0 end
    local count=0
    for id,spec in pairs(units) do
        count=count+1
        -- Bound many tiny notifications within one frame as well as
        -- an isolated large table. Invalidations must fail closed.
        if count>chunk or self.visited>=3*chunk then
            retryLater(self,g,now)
            g.follow=nil
            if event~="full" and event~="zone" then self.scene=nil end
            return
        end
        self.visited=self.visited+1
        if event=="zone" then
            if spec==g.zone then retryZone(self,g,id,now) end
        else
            -- Identity transitions invalidate the previous omission.
            if g.unzonedIDs and type(g.unzonedIDs[id])=="table" then
                g.unzonedIDs[id]=true
                g.waitingZone=g.waitingZone-1
            end
            if g.incompleteHover==id then g.incompleteHover=nil end
            local n=g.pending[id]
            if n then n.retry,n.hover=nil,nil end

            -- Even another Full event may be an identity transition.
            if g.follow and g.follow.id==id then g.follow=nil end
            if g.snapshot and g.snapshot[id]~=nil and not g.changed[id] then
                if g.changes>=maxChanged then
                    -- Bound memory even with more churn than an entire list.
                    g.snapshot,g.changed=nil,nil
                    g.sweeping=false
                    retryLater(self,g,now)
                else
                    g.changed[id],g.changes=true,g.changes+1
                end
            end
            if g.diff and g.diff.list[id]~=nil and not g.diff.skip[id] then
                local d=g.diff
                if d.count>=maxChanged then
                    g.diff=nil
                    retryLater(self,g,now)
                else d.skip[id],d.count=true,d.count+1 end
            end
            if event=="full" then
                remember(self,g,id,now)
                insert(self,g,id,spec,now,true)
            else
                self.stats.invalidations=self.stats.invalidations+1
                if g.pending[id] then
                    self.stats.cancelled=self.stats.cancelled+1
                    remove(g,g.pending[id])
                end
                if g.extra and g.extra[id] then g.extra[id],g.extras=nil,g.extras-1 end
            end
        end
    end
end

local function finite(x)
    return type(x)=="number" and x>-math.huge and x<math.huge
end

-- Compare the current, already sampled target only at a successful
-- List or Detail boundary. A selection can be absent from List, queued
-- by an event or changed while a snapshot drains. These are independent
-- counts, never an identity join between frames. No new Inspect calls.
local function compareSelection(g,members,details)
    local t=g.sample.target
    if not t or type(t.id)~="string" or t.id=="" or t.id==g.actor
        or (details and not members[t.id]) or t.player or t.owner or t.pvp
        or t.offline or t.blocked or t.tagged=="other" or t.availability~="full"
        or t.relation~="hostile" or not finite(t.health) or t.health<=0
        or (t.zone~=nil and t.zone~=g.zone)
        or type(t.name)~="string" or #t.name==0 or #t.name>64 then return end

    local a=g.summary.selection
    if not a then
        a={checks=0,listed=0,hints=0,listedHints=0,requests=0,sameName=0,noZone=0}
        g.summary.selection=a
    end
    if details then
        -- Compare the returned entry under the requested ID. Equal text
        -- under a different ID and stale or partial replies prove nothing.
        a.requests=a.requests+1
        local row=details[t.id]
        if type(row)=="table" and row.id==t.id and not row.player
            and row.availability=="full" and row.name==t.name then
            a.sameName=a.sameName+1
            if row.zone==nil then a.noZone=a.noZone+1 end
        end
        return
    end

    -- List values may be false. Never use the specifier as a truth test.
    local listed=members[t.id]~=nil
    a.checks=a.checks+1
    if listed then a.listed=a.listed+1 end
    -- A hostile selection cannot corroborate a cursor over a neutral
    -- object. The field role also requires a current area and zone.
    if g.clueKey=="prop" and not g.plan.hunt then return end
    local reason=taxi.discoveryHint(g.plan,t.name)
    if not reason then return end
    if reason=="name_variant" and g.plan.role and (not t.zone or not finite(t.coordY)
        or not taxi.mapAt(g.lens,t.coordX,t.coordZ,g.marker)) then return end
    a.hints=a.hints+1
    if listed then a.listedHints=a.listedHints+1 end
    -- One complete selected snapshot per scene, separate from all scan
    -- rows. Never fill a missing coordinate or zone from another sample.
    if a.example or not finite(t.coordX) or not finite(t.coordY) or not finite(t.coordZ) then return end
    local e={name=t.name,reason=reason,listed=listed,zoneKnown=t.zone~=nil,
        px=g.x,py=g.y,pz=g.z,x=t.coordX,y=t.coordY,z=t.coordZ}
    local m=taxi.mapAt(g.lens,e.x,e.z,g.marker) or g.marker
    if m then e.mx,e.my,e.mz,e.radius=m.x,m.y,m.z,m.radius end
    a.example=e
end

-- Count only keys reached by the scheduler's existing two cursors. A
-- List failure and an unfinished traversal with zero visits are both
-- different from a proven empty table. Keep issue order even when the
-- comparison finishes first. A normal minute admits at most 12 calls
-- at the five-second retry floor. Bound storage separately in case of
-- frame-clock resets or longer simulations. Never throttle work here.
local function beginRoster(g,full,success)
    local rows=g.summary.roster
    if #rows>=12 then g.summary.rosterLimited=true return end
    local r={kind=full and "baseline" or "comparison",state=success and "partial" or "failed",
        player=0,strings=0,numeric=0,other=0}
    rows[#rows+1]=r
    return r
end

-- An actual nil from next is the only completion signal. If a reset,
-- match, invalidation or timeout discards this cursor, its saved prefix
-- stays partial. Count before membership and queue filters, including
-- keys with false values. Never copy a key or specifier into the book.
local function visit(r,id,actor)
    if not r then return end
    if id==nil then r.state="complete"
    elseif id==actor then r.player=r.player+1
    elseif type(id)=="string" then r.strings=r.strings+1
    elseif type(id)=="number" then r.numeric=r.numeric+1
    else r.other=r.other+1 end
end

-- An unannounced arrival can miss the entire 30 s no-target window.
-- Compare membership while unresolved, including while a dense baseline
-- is still draining. Share the 64-entry iteration budget between both
-- cursors. Never mutate, sort or clone an engine-owned snapshot. List
-- itself is indivisible. At most two returned tables coexist.
local function seed(self,g,now)
    local full=not g.snapshot and g.normal.size==0 and now>=g.refresh
    local compare=g.base and not g.diff and now>=g.compareAt
    -- When the full pass is due and only one normal slice remains,
    -- let it finish. An interim comparison would spend the same List
    -- call and postpone the full pass for another five seconds.
    if compare and not full and not g.snapshot and now>=g.refresh
        and g.normal.size<=self.batch/2 then return end
    if (full or compare) and now>=self.allowList then
        self.stats.lists=self.stats.lists+1
        self.allowList=now+retry
        local ok,list=pcall(Inspect.Unit.List)
        local success=ok and type(list)=="table"
        local roster=beginRoster(g,full,success)
        -- Sample a passive mouseover only at existing list boundaries.
        -- Some props may have a specifier without a roster entry.
        -- Deduplicate a stationary cursor and use the normal batch clock.
        local clues=g.clues
        if success and clues and g.lens.map then
            clues.checks=clues.checks+1
            local found,id=pcall(Inspect.Unit.Lookup,"mouseover")
            -- An unlisted ID can precede its first detail. Give one
            -- still-bound, incomplete hover per survey a second chance
            -- on a normal list boundary. No new poll or zone allowance.
            local delayed=g.incompleteHover and g.incompleteHover==id
            g.incompleteHover=nil
            local bound=found and type(id)=="string" and id~="" and id~=g.actor
            local listed=bound and list[id]~=nil
            if not found then clues.lookupErrors=clues.lookupErrors+1 end
            if bound then clues.bound=clues.bound+1 end
            if listed then clues.listed=clues.listed+1 end
            if bound and not listed and (id~=g.hover or delayed) and not g.pending[id] then
                if g.urgent.size<urgentCap then
                    insert(self,g,id,"mouseover",now,true)
                    g.pending[id].hover=true
                    clues.hover=clues.hover+1
                    if delayed then self.hoverRechecked=true end
                else
                    -- An admission refused by the cap has not been read.
                    -- Only reconsider at the next ordinary list boundary.
                    id=nil
                end
            end
            g.hover=found and id or nil
        end
        if not success then
            self.stats.errors=self.stats.errors+1
            g.refresh=now+retry
        elseif full then
            compareSelection(g,list)
            g.baselineRoster=roster
            g.snapshot,g.cursor,g.stamp,g.changed,g.changes=list,nil,now,{},0
            g.base,g.diff,g.extra,g.extras=list,nil,{},0
            g.sweeping=true
            g.refresh=now+recovery
        else
            compareSelection(g,list)
            self.stats.comparisons=self.stats.comparisons+1
            g.diff={list=list,skip={},count=0,stamp=now,roster=roster}
        end
        g.compareAt=now+compareEvery
    end
    local budget=chunk
    while g.diff and budget>chunk/2 do
        local d=g.diff
        local id,spec=next(d.list,d.cursor)
        visit(d.roster,id,g.actor)
        if id==nil then g.diff=nil break end
        d.cursor,budget=id,budget-1
        if g.base[id]==nil and not g.extra[id] and not d.skip[id] then
            -- New to this comparison, before queue admission. This
            -- cannot establish which event (if any) the engine sent.
            self.stats.diffNew=self.stats.diffNew+1
            remember(self,g,id,now)
            insert(self,g,id,spec,d.stamp,true)
        end
    end
    if not g.snapshot then return end
    for i=1,budget do
        if g.normal.size>=normalCap then return end
        local id,spec=next(g.snapshot,g.cursor)
        visit(g.baselineRoster,id,g.actor)
        if id==nil then
            g.snapshot,g.changed,g.cursor=nil,nil,nil
            return
        end
        g.cursor=id
        if not g.changed[id] then insert(self,g,id,spec,g.stamp,false) end
    end
end

-- The console and the scheduler must agree on what can be sampled.
-- Checking a prospective search never allocates a survey, inspects a bag
-- or seeds the unit queues. Recompute from the fresh sample on scene entry.
local function eligible(s,now)
    local p=s and s.player
    if not p or taxi.linkEpoch or s.departure or p.combat or taxi.hold(s) or not p.id or not p.zone
        or not s.quest or s.quest.domain~="instant" or not s.quest.id or s.quest.complete or s.quest.failed
        or s.ambiguous or not s.objective or s.index==nil
        or type(s.objective.description)~="string" or #s.objective.description>1024
        or not s.contribution or not taxi.objectiveOpen(s.objective)
        or now<s.at or now-s.at>=.35 or not finite(p.coordX) or not finite(p.coordY)
        or not finite(p.coordZ) or Inspect.System.Secure()~=false then return false end
    return true
end

-- Private mouseover clues for exact first instructions, looked up only
-- on preview or scene entry. The tracker establishes a question to test.
-- The singular names here are hypotheses, never target aliases. Two
-- instructions have no ordinary subject. Observe only the monument or
-- weapon, without reading a bag or inferring a completed hand-in.
local intrepid={
    ["A Light to Read By"]={mode="operate",name="dwarven lantern",labels={
        ["Light Dwarven Lanterns in the Library of the Runemasters"]=true}},
    ["An End to the Pain"]={mode="destructible",name="painstalker drake egg",labels={
        ["Destroy Painstalker Drake eggs in the Halls of Knowledge"]=true}},
    ["Countering the Countermeasures"]={mode="operate",name="defensive weaponry controls",labels={
        ["Disable the Defensive Weaponry Controls in the Great Hall"]=true,
        ["Disable the Defensive Weaponry Controls in the Throne of the Rune King"]=true}},
    ["Dark Idolatry"]={mode="collect",name="explosive barrel",labels={
        ["Collect an Explosive Barrel"]=true}},
    ["Lost Treasures of Hammerknell"]={mode="collect",name="lost treasure",labels={
        ["Collect Lost Treasure in the Great Hall"]=true,
        ["Collect Lost Treasure in the Throne of the Rune King"]=true}},
    ["Not Entirely Stable"]={mode="operate",name="runic stabilizer",labels={
        ["Repair the Runic Stabilizers in the Boundless Quarry"]=true}},
    ["Restored Glory"]={mode="operate",name="desecrated monument",marker=true,labels={
        ["Restore the Desecrated Monuments of Hammerknell to their former glory"]=true}},
    ["Revoking the Abyssal Claim"]={mode="destructible",name="abyssal totem",labels={
        ["Destroy the Abyssal Totems defiling the Stoneborn Harbor"]=true}},
    ["They Don't Make Them Like This Anymore!"]={mode="collect",name="lost weapon",marker=true,labels={
        ["Recover Lost Weapons and deliver them to the Runeguard staging area in the Throne of the Rune King"]=true}},
    ["Tome Raider"]={mode="collect",name="tome of lost knowledge",labels={
        ["Recover Tomes of Lost Knowledge in the Library of the Runemasters"]=true}},
    ["Unholy Growths"]={mode="destructible",name="death spine",labels={
        ["Destroy Death Spines in the Halls of Shaping"]=true,
        ["Destroy Death Spines in the Library of the Runemasters"]=true}},
    ["You Don't Want to Know What's in the Box"]={mode="collect",name="explosive barrel",labels={
        ["Collect an Explosive Barrel"]=true}},
    ["Seeds of Destruction"]={mode="destructible",name="seed of destruction",labels={
        ["Destroy the Seeds of Destruction in The Heart of Darkness"]=true}},
}

-- A point or a missing highlight cannot support a private object
-- projection. Only reconsider these tasks when an area appears or
-- disappears, never because a distance or progress count changed.
local function areaRule(s)
    if s.map and not s.tool and s.index==1 then return intrepid[s.quest.name] end
end

local function resolve(s,rule)
    local lens={player=s.player,quest=s.quest,objective=s.objective,index=s.index,contribution=s.contribution}
    lens.task=taxi.planTask(lens,true)
    local plan=taxi.discoveryPlan(lens)
    if rule and rule.labels[(s.objective.description:gsub(" %d+%s*/%s*%d+$",""))] then
        if rule.marker and plan.mode=="marker" then
            plan.mode,plan.subject,plan.cluesOnly=rule.mode,rule.name,true
        end
        if plan.mode==rule.mode and plan.subject then plan.propName=rule.name end
    end
    return plan,lens
end

function taxi.surveyPlan(s,now)
    if eligible(s,now) then return (resolve(s,areaRule(s))) end
end

-- The original keg, golem and vessel searches have their own diagnostics.
-- Keep that search unchanged. Only use these pairs for the optional notice.
local propTitle={
    ["Smash open the Tainted Kegs of Hammerknell Ale in the Halls of Ingenuity"]="Barrel Bashers",
    ["Smash open the Tainted Kegs of Hammerknell Ale in the Mason's Corridor"]="Barrel Bashers",
    ["Smash Corrupted Rune Vessels in the Mason's Corridor"]="Corrupted Rune Vessels",
    ["Smash Corrupted Rune Vessels in the Throne of the Rune King"]="Corrupted Rune Vessels",
    ["Sabotage deactivated Golems in the Halls of Ingenuity"]="Some Disassembly Required",
    ["Sabotage deactivated Golems in the Mason's Corridor"]="Some Disassembly Required",
}

function taxi.propPreview(s,now)
    if not eligible(s,now) or s.index~=1 or s.tool or not s.map then return end
    local rule=areaRule(s)
    local o=s.objective
    local line,done,total=o.description:match("^(.-) (%d+)%s*/%s*(%d+)$")
    if line and (tonumber(done)~=o.countDone or tonumber(total)~=o.count) then return end
    if o.count~=nil or o.countDone~=nil then
        if not finite(o.count) or not finite(o.countDone) or o.count%1~=0 or o.countDone%1~=0
            or o.countDone<0 or o.countDone>=o.count then return end
    end
    line=line or o.description
    if not (rule and rule.labels[line] or propTitle[line] and propTitle[line]==s.quest.name) then return end
    local plan=resolve(s,rule)
    if plan.subject and (plan.propName or propTitle[line]) then return plan,line end
end

-- Keep text from the quest and location only. Never retain a player
-- table or its owner fields. Limit both strings and marker copying at
-- scene entry. A ninth marker sets a flag. The ordinary nearest check
-- still examines the original indicator set, including omitted entries.
local function placeText(value)
    if type(value)=="string" and #value>0 and #value<=256 then return value end
end

local function entryAreas(a,indicators)
    a.areas={}
    if type(indicators)~="table" then return end
    local visits=0
    for key,m in pairs(indicators) do
        if visits==8 then a.areasLimited=true break end
        visits=visits+1
        if type(m)=="table" and finite(m.x) and finite(m.z) then
            local item={x=m.x,z=m.z}
            if finite(m.y) then item.y=m.y end
            if finite(m.radius) and m.radius>=0 then item.radius=m.radius end
            if finite(key) and key%1==0 and math.abs(key)<65535 then item.key=key
            elseif type(key)=="string" and #key>0 and #key<=64 then item.key=key end
            a.areas[#a.areas+1]=item
        else a.areasLimited=true end
    end
end

-- Save the observer even when the roster is empty. Frame age and
-- elapsed wall time come from different clocks. Store relative values
-- only. A later journal save may contain an entirely different player
-- position. Update one reusable endpoint per fresh sample, never
-- poll another unit, store an absolute clock, or append a movement log.
local function observe(g,s,now,elapsed,m)
    if not finite(elapsed) or elapsed<0 or elapsed>=60
        or (g.observedAt and s.at<=g.observedAt) then return end
    g.observedAt=s.at
    local a,p,o=g.summary,s.player,s.objective
    local w=a.observer
    local point
    if not w then
        a.questName,a.region=placeText(s.quest.name),placeText(s.quest.categoryName)
        entryAreas(a,o.indicator)
        w={samples=0,first={}}
        a.observer,point=w,w.first
    else
        if not w.last then w.last={} end
        point=w.last
    end
    w.samples=w.samples+1
    point.x,point.y,point.z=p.coordX,p.coordY,p.coordZ
    point.elapsedMs=math.floor(elapsed*1000)
    point.ageMs=math.floor((now-s.at)*1000)
    point.place=placeText(p.locationName)
    point.done=nil
    if finite(o.count) and o.count>0 and finite(o.countDone)
        and o.countDone>=0 and o.countDone<=o.count and o.countDone%1==0 then
        point.done=o.countDone
    end
    if finite(p.health) and p.health>=0 and finite(p.healthMax) and p.healthMax>0 then
        point.health,point.healthMax=p.health,p.healthMax
    else point.health,point.healthMax=nil,nil end
    -- A different height, absent radius or entirely missing marker
    -- clears the old fields. No coordinate comes from another tick.
    if m then point.mx,point.my,point.mz,point.radius=m.x,m.y,m.z,m.radius
    else point.mx,point.my,point.mz,point.radius=nil,nil,nil,nil end
end

-- Preserve the journal's original casing, sparse index and total for
-- external comparison. Changing progress alone does not imply a new task.
-- A different run, actor, phase, role, zone, discontinuous clock or large
-- position jump discards all IDs even if the noun happens to be the same.
local function bind(self,s,now)
    local g,p,o=self.scene,s.player,s.objective
    if g and g.sample==s and g.sampleTime==s.at then return g end
    local rule=areaRule(s)
    local label=(o.description or ""):gsub("%d+%s*/%s*%d+","#/#")
    if not g or g.actor~=p.id or g.shard~=p.shard or g.name~=p.name or g.zone~=p.zone
        or g.role~=p.role or g.run~=s.contribution or g.quest~=s.quest.id or g.title~=s.quest.name
        or g.label~=label or g.total~=o.count or g.index~=s.index or g.areaRule~=rule
        or (p.coordX-g.x)^2+(p.coordY-g.y)^2+(p.coordZ-g.z)^2>24^2 then
        self.stats.resets=self.stats.resets+1
        local plan,lens=resolve(s,rule)
        g={actor=p.id,shard=p.shard,name=p.name,zone=p.zone,role=p.role,areaRule=rule,
            run=s.contribution,quest=s.quest.id,title=s.quest.name,label=label,total=o.count,index=s.index,
            lens=lens,plan=plan,pending={},normal={size=0},
            urgent={size=0},refresh=now,farIDs={}}
        self.scene=g
        -- Most counts describe samples. Distinct IDs are scoped to this
        -- scene only, never stable NPC identities or spawn assertions.
        self.stageSlot=self.stageSlot%16+1
        g.summary={quest=g.quest,zone=g.zone,slot=g.index,total=g.total,label=label,
            mode=g.plan.mode,roster={},rows=0,partial=0,named=0,positioned=0,unknownHeight=0,
            detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=0,unnamed=0,
                noZone=0,wrongZone=0,namedNoZone=0,namedWrongZone=0},
            namedFarXZ=0,namedFar3D=0,maxNamed3D=0,distinctFarIDs=0,limitedIDs=false,
            farXZ=0,far3D=0,candidate=0,distant=0,sweeps=0,pairs=0,rechecks=0,expired=0}
        self.book.stages[self.stageSlot]=g.summary
        -- One object category per scene. Both share the original list,
        -- batch, retry and sample caps. Plain Smash also permits an
        -- attackable subject. Keep its original combat and selection
        -- checks separate from any healthless prop under the pointer.
        if plan.mode=="collect" and plan.subject and plan.label:match("^harvest ")
            and lens.task.item==plan.subject and not lens.task.friendly then
            g.clueKey="harvest"
        elseif plan.propName or (plan.subject and
            ((plan.mode=="operate" and (plan.propOnly or plan.label:match("^sabotage ")))
            or (plan.mode=="destructible" and plan.label:match("^smash ")))) then
            g.clueKey="prop"
        end
        if g.clueKey then
            g.clues={checks=0,bound=0,listed=0,lookupErrors=0,hover=0,hints=0,zoned=0,examples={}}
            g.summary[g.clueKey]=g.clues
        end
    end
    g.sample,g.sampleTime,g.x,g.y,g.z=s,s.at,p.coordX,p.coordY,p.coordZ
    g.lens.player,g.lens.objective,g.lens.quest=p,o,s.quest
    g.lens.map=s.map
    -- Save the first marker even for an empty search. A sample can have
    -- several indicators, or none. Keep the original range and elevation
    -- and flag changes of identity separately from ordinary player travel.
    -- Resolve once per fresh journal sample and reuse for any unit rows.
    -- Keep the nearest-center observation independently checkable in
    -- older archives even when guidance chose a different boundary.
    local m=s.map and s.map.center or taxi.nearest(g.lens)
    local old=g.marker
    if g.sampledMarker and ((old==nil)~=(m==nil) or (old and m and
        (old.x~=m.x or old.y~=m.y or old.z~=m.z or old.radius~=m.radius))) then
        g.summary.changedMarker=true
    end
    if m and not g.summary.marker then g.summary.marker=m end
    g.marker,g.sampledMarker=m,true
    observe(g,s,now,self.stats.elapsed,m)
    return g
end

-- A full non-player record can lack its own zone. Keep these measurements
-- under the observer's scene, separate from all eligible rows. XZ/XYZ and
-- the marker comparison describe the numbers returned by this one call.
-- They cannot establish co-location or the range of a confirmed NPC.
local function unzoned(g,t,item,clue)
    local a=g.summary.unzoned
    if not a then
        a={distinctIDs=0,limitedIDs=false,xz=0,xyz=0,farXZ=0,far3D=0,inside=0,
            checked=0,hints=0,variants=0,hintXYZ=0,hintInside=0,examples={}}
        g.summary.unzoned,g.unzonedIDs,g.waitingZone=a,{},0
    end
    -- Private runtime IDs live only in the current queue generation.
    -- After the cap, the count is a lower bound. Samples still count.
    if not g.unzonedIDs[t.id] then
        if a.distinctIDs<64 then
            -- Retain identity only in the existing bounded scene set.
            -- No runtime keys or specifiers are serialized.
            if #t.name<=64 and not t.owner and not t.offline and not t.pvp then
                g.unzonedIDs[t.id]={name=t.name,template=t.type,spec=item.spec,hover=item.hover}
                g.waitingZone=g.waitingZone+1
            else g.unzonedIDs[t.id]=true end
            a.distinctIDs=a.distinctIDs+1
        else a.limitedIDs=true end
    end
    local x,y,z,m=t.coordX,t.coordY,t.coordZ,g.marker
    local xz=finite(x) and finite(z)
    local xyz=xz and finite(y)
    local inside=xz and taxi.mapAt(g.lens,x,z,m)
    m=inside or m
    if xz then
        local span=(x-g.x)^2+(z-g.z)^2
        a.xz=a.xz+1
        if span>120^2 then a.farXZ=a.farXZ+1 end
        if inside then a.inside=a.inside+1 end
        if xyz then
            a.xyz=a.xyz+1
            if span+(y-g.y)^2>120^2 then a.far3D=a.far3D+1 end
        end
    end

    -- A name alone cannot justify a specifier lookup or a new request.
    -- Skip declared pets and PvP units. Do not retain arbitrary bystanders.
    -- Use the role pattern's 64-byte ceiling before any normalization.
    -- Long distinct strings are expensive in Lua 5.1. Count skipped
    -- labels in namedNoZone but keep them out of the checked denominator.
    if t.owner or t.pvp or t.offline or #t.name>64 then return end
    if g.clueKey=="prop" and not clue and (not g.plan.hunt or item.hover) then return end
    a.checked=a.checked+1
    local reason=taxi.discoveryHint(g.plan,t.name)
    if not reason or (reason=="name_variant" and g.plan.role) then return end
    a.hints=a.hints+1
    if reason=="name_variant" then a.variants=a.variants+1 end
    if xyz then a.hintXYZ=a.hintXYZ+1 end
    if inside then a.hintInside=a.hintInside+1 end

    -- Keep four spellings per scene outside the 64-row evidence ring.
    -- Replace an incomplete example only with a better *whole* sample.
    -- Different units can share a name. This is never an identity join.
    local slot=#a.examples+1
    for i,prior in ipairs(a.examples) do
        if prior.name==t.name then
            if not xz or prior.y or (prior.x and not xyz) then return end
            slot=i
            break
        end
    end
    if slot>4 then return end
    local row={reason=reason,name=t.name,px=g.x,py=g.y,pz=g.z}
    if type(t.type)=="string" and #t.type==17 and t.type:match("^t%x+$") then row.template=t.type end
    if xz then row.x,row.z=x,z end
    if xyz then row.y=y end
    if m then row.mx,row.my,row.mz,row.radius=m.x,m.y,m.z,m.radius end
    a.examples[slot]=row
end

-- A broad object highlight is insufficient for markedProp. Preserve
-- up to four distinct neutral, healthless positions privately, including
-- a second object with the same name. Never feed these to navigation.
local function objectHint(g,t,item,reason)
    local h=g.clues
    if not h or not g.lens.map or t.health~=nil or t.healthMax~=nil or t.relation
        or t.owner or t.pvp or t.offline or t.blocked or t.combat or t.tagged or t.loot
        or (t.zone~=nil and t.zone~=g.zone) or type(t.name)~="string" or #t.name>64
        or not finite(t.coordY) or math.abs(t.coordY)>1e6 then return end
    local match=g.plan.propOnly and taxi.propMatch or taxi.exactSubject
    if g.plan.propName then
        if t.name:lower()~=g.plan.propName then return end
    elseif not match(g.plan.subject,t.name) then return end
    local m=taxi.mapAt(g.lens,t.coordX,t.coordZ,g.marker)
    if not m or m.radius<=3 then return end
    -- Only unproved_prop reached the owner and binding checks. A private
    -- spelling can match after an ordinary name rejection. The supplemental
    -- mouseover was already rebound at the batch read.
    local spec=item.spec
    if type(spec)=="string" and reason~="unproved_prop" then
        if (not item.hover and Inspect.Unit.Lookup(spec)~=t.id) or Inspect.Unit.Lookup(spec..".owner") then return end
    end
    h.hints=h.hints+1
    if t.zone then h.zoned=h.zoned+1 end
    local pos=#h.examples+1
    for i,r in ipairs(h.examples) do
        if r.x==t.coordX and r.y==t.coordY and r.z==t.coordZ and r.name==t.name then
            if r.zoneKnown or not t.zone then return true end
            pos=i
            break
        end
    end
    if pos<=4 then
        h.examples[pos]={name=t.name,x=t.coordX,y=t.coordY,z=t.coordZ,
            px=g.x,py=g.y,pz=g.z,mx=m.x,my=m.y,mz=m.z,radius=m.radius,
            zoneKnown=t.zone==g.zone,hover=not not item.hover}
    end
    return true
end

-- One bounded ring, no player names, unit IDs, specifiers, owner IDs or
-- typed automation requests. A saved reason never refreshes the queue.
-- Persist the nearest journal indicator separately from the observed NPC.
local function record(self,g,item,now,t,reason,kind,distance)
    local counts=self.book.counts
    counts[reason]=(counts[reason] or 0)+1
    local stage=g.summary
    stage.rows=stage.rows+1
    if reason=="name_variant" then stage.variants=(stage.variants or 0)+1 end
    if reason=="candidate" or reason=="distant" or reason=="partial" then
        stage[reason]=stage[reason]+1
    end
    if reason=="candidate" or reason=="distant" then forgetDiff(g) end
    -- Account for each reviewed ID using only the existing keyed result.
    -- An absent entry differs from a table with a missing or stale ID.
    -- Never inspect a name until reviewUnit has verified identity, full
    -- availability and non-player status. Zone rejects cannot add coverage.
    local d=stage.detail
    if reason=="missing" then
        if t==nil then d.noDetail=d.noDetail+1
        elseif type(t)~="table" then d.invalidDetail=d.invalidDetail+1
        elseif t.id==nil then d.noID=d.noID+1
        else d.wrongID=d.wrongID+1 end
    elseif reason=="player" then d.player=d.player+1
    elseif reason~="partial" then
        local named=type(t.name)=="string" and #t.name>0
        if item.retry and t.zone==g.zone and t.name==item.retry.name and t.type==item.retry.template then
            stage.zoneRetry.confirmed=stage.zoneRetry.confirmed+1
        end
        local clue=g.clues and (reason=="zone" or reason=="mouseover" or reason=="unproved_prop"
            or (g.plan.propName and (reason=="unrelated" or reason=="no_subject")))
            and objectHint(g,t,item,reason)
        if reason=="zone" then
            if t.zone==nil then
                d.noZone=d.noZone+1
                if named then
                    d.namedNoZone=d.namedNoZone+1
                    unzoned(g,t,item,clue)
                    -- An exact prop may never send a Zone notification.
                    -- Request once on a later batch, without polling or
                    -- treating a changed group count as personal credit.
                    if clue then retryZone(self,g,item.id,now,true) end
                end
            else
                d.wrongZone=d.wrongZone+1
                if named then d.namedWrongZone=d.namedWrongZone+1 end
            end
            return
        end
        if named then stage.named=stage.named+1 else d.unnamed=d.unnamed+1 end
        if finite(t.coordX) and finite(t.coordZ) then
            local span=(g.x-t.coordX)^2+(g.z-t.coordZ)^2
            if span>120^2 then
                stage.farXZ=stage.farXZ+1
                if named then stage.namedFarXZ=stage.namedFarXZ+1 end
                -- Match the native range study's horizontal grouping.
                -- Keep only a lower bound once 512 distinct keys are seen.
                if not g.farIDs[item.id] then
                    if stage.distinctFarIDs<512 then
                        g.farIDs[item.id]=true
                        stage.distinctFarIDs=stage.distinctFarIDs+1
                    else stage.limitedIDs=true end
                end
            end
            if finite(t.coordY) then
                stage.positioned=stage.positioned+1
                local spatial=span+(g.y-t.coordY)^2
                if spatial>120^2 then
                    stage.far3D=stage.far3D+1
                    if named then stage.namedFar3D=stage.namedFar3D+1 end
                end
                if named and finite(spatial) and spatial>stage.maxNamed3D^2 then
                    stage.maxNamed3D=math.sqrt(spatial)
                end
            else stage.unknownHeight=stage.unknownHeight+1 end
        end
    end
    if reason=="variant_unchecked" then
        stage.uncheckedVariants=(stage.uncheckedVariants or 0)+1
        return
    end
    if g.clues and reason=="unproved_prop" then return end
    if reason=="mouseover" or reason=="player" or reason=="unrelated" or reason=="missing"
        or reason=="partial" or reason=="no_subject" then return end
    if type(t.name)~="string" or #t.name>256 or #g.label>1024 then return end
    -- Count all variants above. Save one example of each name per scene,
    -- at most eight in the whole study, and never evict a prior row.
    if reason=="name_variant" then
        if (self.examples or 0)>=8 or #self.book.rows>=64 then return end
        local plan=g.plan
        plan.saved=plan.saved or {}
        local key=t.name:lower()
        if plan.saved[key] then return end
        plan.saved[key]=true
        self.examples=(self.examples or 0)+1
    end
    local row={quest=g.quest,zone=g.zone,slot=g.index,label=g.label,total=g.total,
        reason=reason,kind=kind,name=t.name,mode=g.plan.mode}
    if type(t.type)=="string" and #t.type==17 and t.type:match("^t%x+$") then row.template=t.type end
    if finite(t.coordX) and finite(t.coordY) and finite(t.coordZ) then
        row.x,row.y,row.z=t.coordX,t.coordY,t.coordZ
        row.horizontal=math.sqrt((g.x-row.x)^2+(g.z-row.z)^2)
        row.dy,row.spatial=row.y-g.y,distance or taxi.distance(g.lens.player,t)
    end
    local m=taxi.mapAt(g.lens,row.x,row.z,g.marker) or g.marker
    if m then row.mx,row.my,row.mz,row.radius=m.x,m.y,m.z,m.radius end
    -- A second sample can test short-term persistence of a distant
    -- result. Charge it to the same batch. Never chase all matches or
    -- extend the window. Name and class must still agree on the same ID.
    if reason=="distant" then
        if item.follow then
            if item.name==t.name and item.kind==kind and item.template==t.type then
                stage.pairs=stage.pairs+1
                row.paired,row.elapsed=true,now-item.at
                row.motion=math.sqrt((row.x-item.x)^2+(row.y-item.y)^2+(row.z-item.z)^2)
            end
        elseif not g.follow then
            g.follow={id=item.id,spec=item.spec,follow=true,at=now,sample=g.sampleTime,
                name=t.name,template=t.type,kind=kind,x=row.x,y=row.y,z=row.z}
        end
    end
    self.slot=self.slot%64+1
    self.book.rows[self.slot]=row
    self.book.last=self.slot
end

-- Serve both lanes within every populated slice. With sustained arrivals,
-- at least half the budget goes to older discovery work. Unused slots can
-- go to either lane. No ticks are replayed and no tokens accrue while idle.
local function inspect(self,g,now)
    local request,batch,n={}, {},0
    local stats=self.stats
    stats.age=0
    if g.follow and g.sampleTime>g.follow.sample then
        local item=g.follow
        g.follow=nil
        if g.pending[item.id] then remove(g,g.pending[item.id]) end
        request[item.id],batch[1],n=true,item,1
        g.summary.rechecks=g.summary.rechecks+1
        stats.age=now-item.at
    end
    for i=n+1,self.batch do
        local item=i%2==1 and g.urgent.first or g.normal.first
        item=item or g.urgent.first
        if not item then break end
        if item.urgentAt then
            stats.urgentRows=stats.urgentRows+1
            stats.urgentWait=math.max(stats.urgentWait,now-item.urgentAt)
        else stats.normalRows=stats.normalRows+1 end
        remove(g,item)
        request[item.id],batch[i],n=true,item,i
        stats.age=math.max(stats.age,now-item.at)
    end
    if n==0 then return end
    self.due=now+self.period
    stats.batches,stats.rows=stats.batches+1,stats.rows+n
    stats.oldest=math.max(stats.oldest,stats.age)
    local ok,results=pcall(Inspect.Unit.Detail,request)
    if not ok or type(results)~="table" then
        stats.errors=stats.errors+1
        g.sweeping=false
        g.refresh=math.min(g.refresh,now+retry)
        return
    end
    compareSelection(g,request,results)
    for i=1,n do
        local item=batch[i]
        local t=results[item.id]
        -- An unlisted mouseover can disappear while waiting for space.
        -- Never credit the old ID after the cursor changes.
        if item.hover then
            if Inspect.Unit.Lookup("mouseover")~=item.id then t=nil
            elseif not self.hoverRechecked and not item.retry and (not t or
                (type(t)=="table" and t.id==item.id and not t.player and not t.owner
                 and t.availability=="partial")) then
                g.incompleteHover=item.id
            end
        end
        if item.retry and type(t)=="table" and (t.name~=item.retry.name or t.type~=item.retry.template) then
            -- A rebound must not supply a zone for the earlier object.
            -- Leave rediscovery to the next independent list or event.
            t=nil
        end
        record(self,g,item,now,t,taxi.reviewUnit(g.plan,g.lens,t,item.id,item.spec,g.marker,self.variantBudget,item.hover))
    end
end

function Survey:update(s,now,start)
    -- Check clock discontinuities even on ticks with no fresh player.
    -- Preserve rate limits across stage changes. A clock reset invalidates
    -- deadlines in the old time base as well as the old scene.
    if self.last and (now<self.last or now-self.last>=.35) then
        self.scene=nil
        if now<self.last then self.due,self.allowList=now,now end
    end
    self.last=now
    if not eligible(s,now) then
        self.scene=nil
        return
    end
    local g=bind(self,s,now)
    if not g.plan.subject then return end
    local before=self.stats.lists
    seed(self,g,now)
    if g.follow and now-g.follow.at>=.35 then
        g.follow=nil
        g.summary.expired=g.summary.expired+1
    end
    if now+1e-8>=self.due and (g.normal.first or g.urgent.first
        or (g.follow and g.sampleTime>g.follow.sample)) then
        -- The panel supplies a real clock, but a whole roster call can
        -- fit in one clock tick. Separate its bulk work from Detail even
        -- then. The next update rechecks the deadline and eligibility.
        -- Lists are at least five seconds apart, so this cannot starve IDs.
        local currentReal=start and Inspect.Time.Real()
        if self.stopReal and (not finite(currentReal) or currentReal<start or currentReal>=self.stopReal) then
            return
        elseif before~=self.stats.lists and start then
            self.stats.deferred=self.stats.deferred+1
        else inspect(self,g,now) end
    end
    if g.sweeping and not g.snapshot and not g.normal.first then
        g.summary.sweeps=g.summary.sweeps+1
        g.sweeping=false
    end
end
