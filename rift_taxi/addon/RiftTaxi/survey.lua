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
local recovery,retry=30,5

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

local function insert(self,g,id,spec,at,urgent)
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
    n.queue,n.next,n.prev=q,nil,q.last
    if q.last then q.last.next=n else q.first=n end
    q.last,q.size=n,q.size+1
    self.stats.peak=math.max(self.stats.peak,g.normal.size+g.urgent.size)
end

function taxi.newSurvey(batch)
    assert(batch==8 or batch==16 or batch==24,"unsupported survey size")
    local stats={lists=0,batches=0,rows=0,duplicates=0,peak=0,overflows=0,errors=0,
        resets=0,age=0,invalidations=0,events=0,oldest=0}
    return setmetatable({batch=batch,due=0,allowList=0,stats=stats,
        book={version=1,counts={},rows={},stages={},stats=stats},slot=0,stageSlot=0},Survey)
end

-- Availability.Full includes false specifiers. Partial/None cancel even
-- when an old List has yet to reach this ID. A huge invalidation has an
-- unknown tail. Abandon the generation rather than guess which IDs left.
-- Callbacks never request details or walk unrelated journal entries.
function Survey:notify(event,units,now)
    local g=self.scene
    if not g or not g.plan.subject then return end
    self.stats.events=self.stats.events+1
    local count=0
    for id,spec in pairs(units) do
        count=count+1
        if count>chunk then
            retryLater(self,g,now)
            if event~="full" then self.scene=nil end
            return
        end
        if g.snapshot and not g.changed[id] then
            if g.changes>=maxChanged then
                -- Bound memory even with more churn than an entire list.
                g.snapshot,g.changed=nil,nil
                g.sweeping=false
                retryLater(self,g,now)
            else
                g.changed[id],g.changes=true,g.changes+1
            end
        end
        if event=="full" then
            insert(self,g,id,spec,now,true)
        else
            self.stats.invalidations=self.stats.invalidations+1
            if g.pending[id] then remove(g,g.pending[id]) end
        end
    end
end

-- The engine List call itself cannot be subdivided. Hold at most one
-- snapshot, walk at most 64 entries per update, never sort or clone it.
-- The next recovery waits for this cursor and its normal queue to drain.
-- Queue age includes time spent waiting in the original list.
local function seed(self,g,now)
    if not g.snapshot and g.normal.size==0 and now>=g.refresh and now>=self.allowList then
        self.stats.lists=self.stats.lists+1
        self.allowList=now+retry
        local ok,list=pcall(Inspect.Unit.List)
        if not ok or type(list)~="table" then
            self.stats.errors=self.stats.errors+1
            g.refresh=now+retry
            return
        end
        g.snapshot,g.cursor,g.stamp,g.changed,g.changes=list,nil,now,{},0
        g.sweeping=true
        g.refresh=now+recovery
    end
    if not g.snapshot then return end
    for i=1,chunk do
        if g.normal.size>=normalCap then return end
        local id,spec=next(g.snapshot,g.cursor)
        if id==nil then
            g.snapshot,g.changed,g.cursor=nil,nil,nil
            return
        end
        g.cursor=id
        if not g.changed[id] then insert(self,g,id,spec,g.stamp,false) end
    end
end

local function finite(x)
    return type(x)=="number" and x>-math.huge and x<math.huge
end

-- Preserve the journal's original casing, sparse index and total for
-- external comparison. Changing progress alone does not imply a new task.
-- A different run, actor, phase, role, zone, discontinuous clock or large
-- position jump discards all IDs even if the noun happens to be the same.
local function bind(self,s,now)
    local g,p,o=self.scene,s.player,s.objective
    if g and g.sample==s and g.sampleTime==s.at then return g end
    local label=(o.description or ""):gsub("%d+%s*/%s*%d+","#/#")
    if not g or g.actor~=p.id or g.shard~=p.shard or g.name~=p.name or g.zone~=p.zone
        or g.role~=p.role or g.run~=s.contribution or g.quest~=s.quest.id
        or g.label~=label or g.total~=o.count or g.index~=s.index
        or (p.coordX-g.x)^2+(p.coordY-g.y)^2+(p.coordZ-g.z)^2>24^2 then
        self.stats.resets=self.stats.resets+1
        local lens={player=p,quest=s.quest,objective=o,index=s.index,contribution=s.contribution}
        lens.task=taxi.planTask(lens,true)
        g={actor=p.id,shard=p.shard,name=p.name,zone=p.zone,role=p.role,
            run=s.contribution,quest=s.quest.id,label=label,total=o.count,index=s.index,
            lens=lens,plan=taxi.discoveryPlan(lens),pending={},normal={size=0},
            urgent={size=0},refresh=now}
        self.scene=g
        -- Counters describe samples, never distinct identities. Include
        -- the whole stage even when no named subject or unit is exposed.
        self.stageSlot=self.stageSlot%16+1
        g.summary={quest=g.quest,zone=g.zone,slot=g.index,total=g.total,label=label,
            mode=g.plan.mode,rows=0,partial=0,named=0,positioned=0,unknownHeight=0,
            farXZ=0,far3D=0,candidate=0,distant=0,sweeps=0}
        self.book.stages[self.stageSlot]=g.summary
    end
    g.sample,g.sampleTime,g.x,g.y,g.z=s,s.at,p.coordX,p.coordY,p.coordZ
    g.lens.player,g.lens.objective,g.lens.quest=p,o,s.quest
    return g
end

-- One bounded ring, no player names, unit IDs, specifiers, owner IDs or
-- typed automation requests. A saved reason never refreshes the queue.
-- Persist the nearest journal indicator separately from the observed NPC.
local function record(self,g,t,reason,kind,distance)
    local counts=self.book.counts
    counts[reason]=(counts[reason] or 0)+1
    local stage=g.summary
    stage.rows=stage.rows+1
    if reason=="candidate" or reason=="distant" or reason=="partial" then
        stage[reason]=stage[reason]+1
    end
    -- Include bystanders in exposure measurements, never their names.
    -- Partial, player and cross-zone rows cannot extend measured coverage.
    if t and type(t)=="table" and reason~="missing" and reason~="player"
        and reason~="zone" and reason~="partial" then
        if type(t.name)=="string" and #t.name>0 then stage.named=stage.named+1 end
        if finite(t.coordX) and finite(t.coordZ) then
            local span=(g.x-t.coordX)^2+(g.z-t.coordZ)^2
            if span>14400 then stage.farXZ=stage.farXZ+1 end
            if finite(t.coordY) then
                stage.positioned=stage.positioned+1
                if span+(g.y-t.coordY)^2>14400 then stage.far3D=stage.far3D+1 end
            else stage.unknownHeight=stage.unknownHeight+1 end
        end
    end
    if reason=="player" or reason=="unrelated" or reason=="missing"
        or reason=="partial" or reason=="zone" or reason=="no_subject" then return end
    if type(t.name)~="string" or #t.name>256 or #g.label>1024 then return end
    local row={quest=g.quest,zone=g.zone,slot=g.index,label=g.label,total=g.total,
        reason=reason,kind=kind,name=t.name,mode=g.plan.mode}
    if type(t.type)=="string" and #t.type==17 and t.type:match("^t%x+$") then row.template=t.type end
    if finite(t.coordX) and finite(t.coordY) and finite(t.coordZ) then
        row.x,row.y,row.z=t.coordX,t.coordY,t.coordZ
        row.horizontal=math.sqrt((g.x-row.x)^2+(g.z-row.z)^2)
        row.dy,row.spatial=row.y-g.y,distance or taxi.distance(g.lens.player,t)
    end
    local m=taxi.nearest(g.lens)
    if m then row.mx,row.my,row.mz,row.radius=m.x,m.y,m.z,m.radius end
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
    for i=1,self.batch do
        local item=i%2==1 and g.urgent.first or g.normal.first
        item=item or g.urgent.first
        if not item then break end
        remove(g,item)
        request[item.id],batch[i],n=true,item,i
        stats.age=math.max(stats.age,now-item.at)
    end
    if n==0 then return end
    self.due=now+self.batch/48
    stats.batches,stats.rows=stats.batches+1,stats.rows+n
    stats.oldest=math.max(stats.oldest,stats.age)
    local ok,results=pcall(Inspect.Unit.Detail,request)
    if not ok or type(results)~="table" then
        stats.errors=stats.errors+1
        g.sweeping=false
        g.refresh=math.min(g.refresh,now+retry)
        return
    end
    for i=1,n do
        local item=batch[i]
        local t=results[item.id]
        record(self,g,t,taxi.reviewUnit(g.plan,g.lens,t,item.id,item.spec))
    end
end

function Survey:update(s,now)
    local p=s and s.player
    -- Check clock discontinuities even on ticks with no fresh player.
    -- Preserve rate limits across stage changes. A clock reset invalidates
    -- deadlines in the old time base as well as the old scene.
    if self.last and (now<self.last or now-self.last>=.35) then
        self.scene=nil
        if now<self.last then self.due,self.allowList=now,now end
    end
    self.last=now
    if not p or taxi.linkEpoch or p.combat or taxi.hold(s) or not p.id or not p.zone
        or not s.quest or s.quest.domain~="instant" or not s.quest.id or s.quest.complete or s.quest.failed
        or s.ambiguous or not s.objective or s.index==nil
        or type(s.objective.description)~="string" or #s.objective.description>1024
        or not s.contribution or not taxi.objectiveOpen(s.objective)
        or now<s.at or now-s.at>=.35 or not finite(p.coordX) or not finite(p.coordY)
        or not finite(p.coordZ) or Inspect.System.Secure()~=false then
        self.scene=nil
        return
    end
    local g=bind(self,s,now)
    if not g.plan.subject then return end
    seed(self,g,now)
    if now+1e-8>=self.due and (g.normal.first or g.urgent.first) then inspect(self,g,now) end
    if g.sweeping and not g.snapshot and not g.normal.first then
        g.summary.sweeps=g.summary.sweeps+1
        g.sweeping=false
    end
end
