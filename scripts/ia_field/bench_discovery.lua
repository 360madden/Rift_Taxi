-- Deterministic synthetic public API workload, called from bench_discovery.py
-- or tests/discovery_benchmark.lua. Resolve modules relative to a checkout
-- or an isolated wheel root. The supplied fake Inspect has no action API.
-- Generate membership and motion outside the timed slice. Inside it count
-- and construct List and Detail results, as well as assist and owner checks.
-- The engine's object lifetime, transfer, visibility and cost are unknown.
local sizes={sparse=24,crowd=1920,burst=480,churn=480,missed=480,loading=480,
    combat=480,none=480,far=480,hunt=480,overload=1920}
local arrival={burst=4,churn=4,overload=4,missed=4,loading=5,combat=5}
-- The optional paired workload uses the entire staged model, including
-- journal recording. Synthetic data replaces only this invented zone.
local function mapFixture(taxi,s,options)
    local areas={}
    for i=1,options.areas do
        local x,r=i==1 and 60 or 150+40*(i-2),i==1 and 22 or 120
        s.objective.indicator[i]={x=x,y=10,z=0,radius=r}
        local a={x=x,y=10,z=0,radius=r,leads={}}
        for j=1,options.sites do
            a.leads[j]={x=x+j/2,y=10,z=0,source="journal"}
        end
        areas[i]=a
    end
    if taxi.mapData then
        local label=s.objective.description:gsub("0/5","#/#")
        local grid={}
        for i=0,100 do grid[i*524288]=10000090*33554432+10000110 end
        taxi.mapData[s.player.zone]={ground=grid,quests={[s.quest.id]={[1]={[label]={[5]=areas}}}}}
    end
end

local function newTrial(case,mode,quantile,rate,options)
    local size=assert(sizes[case])
    local taxi={}
    local root=options and options.root or "rift_taxi/addon/RiftTaxi"
    assert(loadfile(root.."/RiftAddon.toc"))()
    for _,name in ipairs(RunOnStartup) do
        if name~="actions.lua" and name~="panel.lua" then
            assert(loadfile(root.."/"..name))({toc={Version=Version}},taxi)
        end
    end
    local r={rows=0,lists=0,listed=0,lookups=0,assist=0,batches=0,rechecks=0,
        falseMatches=0,unsafeReads=0,peakBatch=0,peakQueue=0,arrival=arrival[case] or 0,
        observed=0,notifications=0,peakDelay=0,oldest=0,overflows=0,errors=0,pairs=0,
        urgentRows=0,normalRows=0,urgentWait=0,cancelled=0}
    local legacy,panel=mode==0,mode=="panel"
    local observer=not legacy and not panel and taxi.newSurvey(mode,rate)
    taxi.linkEpoch=legacy and 42 or nil
    local targetIndex=math.ceil(quantile*size)
    local wanted="unit"..string.format("%05d",targetIndex)
    local hunt=panel or case=="hunt"
    local unitName=hunt and "Gale Warden" or "Storm Legion Automata"
    local task=hunt and "Kill Gale Wardens 0/5" or "Disable Storm Legion Automata 0/5"
    local objective={description=task,count=5,countDone=0,indicator={{x=70,y=10,z=0,radius=50}}}
    local player={name="Player",id="self",zone="z0000000000000001",shard="Study",role=1,
        coordX=0,coordY=10,coordZ=0,health=100,healthMax=100}
    local s={quest={id="q0000000000000002",domain="instant",objective={[1]=objective}},
        player=player,contribution={},objective=objective,index=1,at=0,abilities={}}
    if legacy then s.task=taxi.planTask(s) end
    if panel then r.hints=0 end
    if options then
        mapFixture(taxi,s,options)
        r.modelSamples,r.mapSamples,r.historySamples=0,0,0
    end

    local world,list={},{}
    local now,frame,load,events=0,0,false,{}
    local function add(id,kind)
        local valid=id==wanted and case~="none"
        local x=valid and (case=="far" and 180 or 25) or 15
        -- A homogeneous crowd alone would reward caching a single name.
        -- Include a mix of repetition and wholly distinct negative names.
        local other=case=="hunt" and ("Unrelated creature "..id)
            or case=="crowd" and ("Ordinary Bystander "..(kind%230))
            or "Ordinary Bystander"
        local t={id=id,name=valid and unitName or other,availability="full",
            health=100,healthMax=100,coordX=x,coordY=10,coordZ=0,zone=player.zone,
            type=valid and "t0000000000000001" or "t0000000000000003",born=now}
        world[id],list[id]=t,false
        if valid then
            if hunt then t.relation="hostile" end
        elseif kind==1 then t.name,t.player=unitName,true
        elseif kind==2 then t.name,t.availability=unitName,"partial"
        elseif kind==3 then t.name,t.zone=unitName,"elsewhere"
        elseif kind==4 then t.name="Storm Legion Automaton"
        elseif kind==5 then t.name,t.health,t.healthMax=unitName,nil,nil
        elseif kind==6 then t.name,t.relation=unitName,hunt and "friendly" or "hostile"
        elseif kind==7 then t.name,list[id]=unitName,"focus"
        end
    end
    for i=1,size do
        local id="unit"..string.format("%05d",i)
        if id~=wanted or r.arrival==0 then add(id,i) end
    end

    local function read(id)
        if load or player.combat then r.unsafeReads=r.unsafeReads+1 end
        local t=world[id]
        if t and not t.read then
            t.read=true
            r.observed=r.observed+1
            r.peakDelay=math.max(r.peakDelay,now-t.born)
        end
        return t
    end
    Inspect={System={Secure=function() return false end},Unit={}}
    -- A coarse panel clock is deterministic even on a slow test host.
    -- Leave the earlier unclocked comparisons available for replay.
    local clocked=options and options.clocked
    if clocked then Inspect.Time={Real=function() return now end} end
    function Inspect.Unit.List()
        r.lists=r.lists+1
        local out={}
        for id,spec in pairs(list) do out[id]=spec r.listed=r.listed+1 end
        return out
    end
    function Inspect.Unit.Detail(ids)
        if type(ids)=="string" then
            r.rechecks=r.rechecks+1
            return read(ids)
        end
        local out,n={},0
        for id in pairs(ids) do out[id]=read(id) n=n+1 end
        r.batches,r.rows=r.batches+1,r.rows+n
        r.peakBatch=math.max(r.peakBatch,n)
        return out
    end
    function Inspect.Unit.Lookup(spec)
        r.lookups=r.lookups+1
        if spec:sub(1,5)=="group" then r.assist=r.assist+1 end
        if spec=="focus" then return "changed" end
    end

    -- Each mode gets the same events, including a deliberately lost one.
    -- Loading drops the old generation. No activation, clicks or combat
    -- commands are simulated. The old scanner is sampled at linked 10 Hz.
    local function event(kind,ids)
        events[#events+1]={kind,ids}
    end
    local function setup(tick)
        frame,now,events=tick,tick/60,{}
        load=case=="loading" and now>=2 and now<7
        player.combat=case=="combat" and now>=2 and now<9
        if load then s.contribution=nil
        elseif not s.contribution then s.contribution={} end
        if frame%12==0 or legacy and frame%6==0 then s.at=now end
        if options and options.moving then player.coordX=frame%120/60 end
        if r.arrival>0 and frame==r.arrival*60 then
            add(wanted)
            if case=="burst" then
                -- Three consecutive, individually bounded notifications
                -- deliver 192 IDs in one frame, including the wanted NPC.
                for i=1,3 do
                    local ids={}
                    for j=1,64 do
                        local id="burst"..i.."-"..j
                        if i==2 and j==32 then id=wanted else add(id) end
                        ids[id]=false
                    end
                    event("full",ids)
                end
            elseif case~="missed" then event("full",{[wanted]=false}) end
        end
        if case=="churn" and frame%3==0 or case=="overload" then
            local step=case=="churn" and frame/3 or frame
            -- Reuse only the rotating slot. Old identifiers leave before
            -- the next arrival. Keep the actual objective stationary.
            local count=case=="churn" and 1 or 2
            local gone,added={},{}
            for j=1,count do
                local id="rotating"..(step%64).."-"..j
                if world[id] then gone[id]=false end
                add(id)
                added[id]=false
            end
            if next(gone) then event("none",gone) end
            event("full",added)
        end
    end

    -- Verify the published result, never the simulated request. In the
    -- study the saved observations carry template and geometry but no ID.
    -- Those independently distinguish all eligible fixtures from decoys.
    local function accept(ok,distant)
        if not ok or now<r.arrival or case=="none" or load or player.combat then
            r.falseMatches=r.falseMatches+1
        elseif distant then r.distant=r.distant or now
        else r.first=r.first or now end
    end
    local function tick()
        local lists,batches,lookups,checks=r.lists,r.batches,r.lookups,r.rechecks
        local previousRows=r.rows
        local age,work,site
        if options and frame%(legacy and 6 or 12)==0 then
            if load then taxi.invalidate()
            else
                s=taxi.observe({at=now,player=player,quests={s.quest},abilities={}},nil,panel and taxi.findNearby)
                assert(taxi.activeMarker(s))
                r.modelSamples=r.modelSamples+1
                if s.map then
                    r.mapSamples=r.mapSamples+1
                    if s.map.lead then r.historySamples=r.historySamples+1 end
                end
            end
        end
        if panel then
            if not load and frame%12==0 then
                if s.nearby then accept(s.nearby.id==wanted and case~="far") end
                local seen=s.mapSight
                if seen then
                    assert(case=="far" and seen.x==180 and seen.area==2 and not seen.id and not s.nearby)
                    r.hints=r.hints+1
                end
            end
        elseif legacy then
            if not load and frame%6==0 then
                local found=taxi.findNearby(s)
                if found then accept(found.id==wanted and case~="far") end
            end
        else
            local slot=observer.slot
            for _,e in ipairs(events) do
                observer:notify(e[1],e[2],now)
                r.notifications=r.notifications+1
            end
            local prior=observer.scene
            local cursor=prior and prior.cursor
            local inDiff=prior and prior.diff
            -- The normal minute includes the panel's elapsed field. In
            -- longer queue stress tests keep the bounded recorder on its
            -- final in-window timestamp. Only the synthetic frame clock
            -- continues, and no resulting book is a real survey receipt.
            observer.stats.elapsed=math.min(now,59.999)
            observer:update(not load and s or nil,now,clocked and now or nil)
            work=#events>0 or prior~=observer.scene or inDiff~=nil or prior and prior.cursor~=cursor
            if r.batches>batches then age=observer.stats.age end
            while slot~=observer.slot do
                slot=slot%64+1
                local row=observer.book.rows[slot]
                if row.reason=="candidate" or row.reason=="distant" then
                    local far=row.reason=="distant"
                    accept(row.template=="t0000000000000001" and row.name==unitName
                        and far==(case=="far"),far)
                    if row.paired then
                        r.pairs=r.pairs+1
                        r.repeatDelay=math.max(row.elapsed,r.repeatDelay or 0)
                    end
                    site=row
                end
            end
        end
        local bulk=lists~=r.lists or batches~=r.batches
        local api=bulk or checks~=r.rechecks or lookups~=r.lookups
        return api or work,api,r.rows-previousRows,age,site,bulk
    end
    local function results()
        if observer then
            r.peakQueue,r.oldest=observer.stats.peak,observer.stats.oldest
            r.overflows,r.errors=observer.stats.overflows,observer.stats.errors
            r.urgentRows,r.normalRows=observer.stats.urgentRows,observer.stats.normalRows
            r.urgentWait,r.cancelled=observer.stats.urgentWait,observer.stats.cancelled
            if clocked then r.deferred=observer.stats.deferred end
            r.saved=#observer.book.rows
            -- Outside the measured slice, verify that even an empty
            -- roster exercised the timed observer capture path.
            r.observerSamples,r.observerEndpoints=0,0
            for _,stage in ipairs(observer.book.stages) do
                local w=stage.observer
                if w then
                    r.observerSamples=r.observerSamples+w.samples
                    r.observerEndpoints=r.observerEndpoints+(w.last and 2 or 1)
                end
            end
        end
        return r
    end
    return setup,tick,results
end
return newTrial
