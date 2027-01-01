-- Replay the offline bar recorder without a character, network or GUI.
-- Check both sparse API calls and what survives the model's history restore.
local path="rift_taxi/addon/RiftTaxi/"
local function make(bar,withEvents)
    local api,tracker={},{}
    assert(loadfile(path.."model.lua"))({},api)
    assert(loadfile(path.."experience.lua"))({},api)
    local calls,callback=0,nil
    Inspect={Experience=function() calls=calls+1 return bar() end}
    Command={Event={Attach=function(evt,fn)
        assert(evt=="xp" and not callback)
        callback=fn
    end}}
    Event=withEvents and {Experience={Accumulated="xp"}} or {}
    api.xpListen()
    local p={id="same",calling="mage",shard="home",name="One",zone="z1",level=65}
    local function observe(at,q,ctx)
        tracker={player=p,at=at,quest=q,contribution=ctx}
        api.xpFrame(tracker)
        return tracker
    end
    local function close(at,start)
        local r={at=at,started=start}
        tracker.quest=nil -- The model clears the old quest before the callback resumes.
        api.xpFinish(tracker,r)
        return r
    end
    return api,p,observe,close,callback,function() return calls end
end

local value=800
local function bar() return {needed=1000,accumulated=value,rested=900,unrelated="discard"} end
local who={id="q1",domain="instant",name="Quest",rewardExperience=42}
local active={}
do
    local api,p,observe,close,signal,count=make(bar,true)
    for i=1,1000 do observe(i*.1) signal(nil,10) end
    assert(count()==0,"a personal or idle frame must not read the bar")
    for i=0,39 do observe(101+i*.1,who,active) end
    assert(count()==1,"no steady polling of the XP API")
    for i=1,1000 do signal(nil,805) end
    value=805
    observe(105,who,active)
    assert(count()==2,"coalesce one burst")
    for i=1,9 do
        value=value+1
        signal(nil,value)
        observe(105+i*.1,who,active)
    end
    assert(count()==2,"regular pulse reads are rate limited")
    value=847
    signal(nil,value)
    local entry=close(105.95,101)
    assert(count()==3)
    local x=entry.experience
    assert(x and x.listed==42 and x.pulses==1010 and not x.reset)
    assert(x.first.at==101 and x.first.accumulated==800 and x.first.needed==1000)
    assert(x.prior.at==105 and x.prior.accumulated==805)
    assert(x.finish.at==105.95 and x.finish.accumulated==847 and not x.follow)
    assert(not x.first.unrelated and not x.first.rested and not x.first.level)
    -- Later XP may belong to another quest. No new event has occurred.
    value=851
    signal(nil,value)
    local changed={}
    observe(106,who,changed)
    observe(106.6,who,changed)
    observe(107.4,who,changed)
    assert(not x.follow and count()==4)
    observe(107.5,who,changed)
    assert(x.follow.at==107.5 and x.follow.accumulated==851 and x.overlap)
    assert(count()==5 and not x.lateReset)
    value=860
    observe(108,who,changed)
    assert(x.follow.accumulated==851)
    local duplicate=api.copyXP(x,101,105.95)
    assert(duplicate~=x and duplicate.first~=x.first and duplicate.follow.accumulated==851)
    assert(not api.copyXP(x,101,104),"different event")
    x.follow.at=139
    assert(not api.copyXP(x,101,105.95),"stale follow-up")
end

do
    local api,p,observe,close,signal,count=make(bar,true)
    value=880
    observe(0,who,active)
    for i=1,100 do
        signal(nil,880)
        observe(i*.1,who,active)
    end
    assert(count()<=11,"a burst cannot schedule catch-up work")
    signal(nil,12)
    signal(nil,950)
    value=950
    local first=close(10.1,0)
    assert(first.experience.reset,"a reset followed by a larger value was hidden")
    signal(nil,10)
    signal(nil,999)
    value=999
    for i=1,20 do observe(10.1+i*.1) end
    assert(first.experience.lateReset and not first.experience.overlap)
    assert(count()<=13,"only one delayed read")
    local old=count()
    for i=1,1000 do signal(nil,5) observe(14+i*.1) end
    assert(count()==old)
end

for _,problem in ipairs({"clock","stale","other","phase","lost","shard","gap","new finish","ambiguous"}) do
    local api,p,observe,close,signal=make(bar,true)
    observe(10,who,active)
    local x=close(10.1,10).experience
    if problem=="clock" then observe(9)
    elseif problem=="stale" then observe(14)
    elseif problem=="other" then p.id="other"
    elseif problem=="phase" then p.zone="z2"
    elseif problem=="lost" then api.xpFrame(nil)
    elseif problem=="shard" then p.shard="another"
    elseif problem=="gap" then observe(11.2)
    elseif problem=="new finish" then
        observe(10.2,who,{})
        close(10.3,10.2)
    else api.xpFrame({ambiguous=true,player=p,at=10.3}) end
    for i=1,20 do observe(10.1+i*.1) end
    assert(not x.follow,problem)
end

do
    -- Missing or throwing optional APIs cannot create a zero observation.
    local api,p,observe,close,callback,count=make(function() error("not ready") end,false)
    assert(not callback)
    observe(0,who,active)
    local e=close(.25,0)
    assert(e.experience.listed==42 and not e.experience.first and not e.experience.finish)
    assert(e.experience.pulses==nil)
    Inspect.Experience=nil
    observe(1,{id="q3",domain="instant",rewardExperience=-1},{})
    assert(not close(1.3,1).experience)
    for i,r in ipairs({{}, {accumulated=9,needed=0}, {accumulated=9999,needed=10},
                       {accumulated=-1,needed=9}, {accumulated=.5,needed=5},
                       {accumulated=true,needed=99}, {accumulated=1,needed=math.huge}}) do
        Inspect.Experience=function() return r end
        observe(i+1,{id="qa",domain="instant"},{})
        assert(not close(i+1.1,i+1).experience)
    end
    api.xpFrame(nil)
    Inspect.Experience=bar
    observe(12,who,{})
    local x=close(12.2,12).experience
    assert(x.first and x.finish and not x.pulses,"fallback without events")
end
-- The display may see an IA before the saved-variable event fires. A
-- mid-quest reading must not be backdated to that first display frame.
do
    local api,p,observe,close,signal,count=make(bar,true)
    value=800
    local c={started=10}
    observe(10.2,who,c)
    value=810
    local r=close(10.4,10)
    local x=r.experience
    assert(not x.first and x.prior.at==10.2 and x.prior.accumulated==800,"late attachment")
    assert(x.finish.accumulated==810 and count()==2)
    assert(api.copyXP(x,10,10.4).prior.at==10.2)
    x.finish=nil
    x.follow={at=12,accumulated=811,needed=1000}
    assert(not api.copyXP(x,10,10.4),"orphan delayed reading")
end
print("XP boundaries, burst budget, level resets and independent delayed readings passed")
