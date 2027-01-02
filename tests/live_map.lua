-- Exercise the actual add-on with an inert journal. No Inspect.* resource
-- is present here. Area selection must work without any extra API reads.
local taxi={}
local dir="rift_taxi/addon/RiftTaxi/"
assert(loadfile(dir.."RiftAddon.toc"))()
for _,name in ipairs(RunOnStartup) do
    if name~="actions.lua" and name~="panel.lua" then
        assert(loadfile(dir..name))({toc={Version=Version}},taxi)
    end
end
local zone,id="z0000000000000011","q0000000000000022"
local function area(x,r,y,z) return {x=x,y=y,z=z or 0,radius=r} end
local now=0
local function sample(areas,options)
    local c=options or {}
    now=now+(c.dt or .1)
    local p={id=c.owner or "me",name="Actor",zone=c.zone or zone,shard="Test",role=c.role or 1,
        calling="rogue",coordX=c.x or 0,coordY=c.y or 10,coordZ=c.z or 0,health=100,healthMax=100}
    local o={description=c.text or "Kill the scouts 0/5",count=c.total or 5,
        countDone=c.done or 0,indicator=areas}
    local q={id=c.id or id,name="Same title",domain="instant",objective={[c.slot or 3]=o}}
    if c.secondary then q.objective.extra=c.secondary end
    if c.personal then q.domain=nil q.track=true end
    local s={at=now,quests={q,c.other},player=p,abilities={},learned=0,slots={}}
    return taxi.observe(s,nil,c.scan)
end

do
    local a,b=area(50,10,15),area(130,105)
    local s=sample({[12]=a,west=b})
    local m=taxi.activeMarker(s)
    assert(m.x==130,"a wider area is 15 closer at its boundary")
    assert(m.y==nil and m.elevation==nil and m.radius==105 and m.distance==130)
    assert(s.map.count==2 and s.map.edge==25 and not s.map.inside)
    assert(s.changes[1].marker.x==130 and #s.changes[1].areas==2)
    assert(s.changes[1].areas[1].x==50 and s.changes[1].areas[2].x==130)
    local same=sample({west=area(130,105),[12]=area(50,10,15)},{x=1})
    assert(same.map.layout==s.map.layout and #same.changes==1 and same.map.edge==24)
    assert(m.distance==130 and same.map.marker.distance==129,"no mutation of past measurements")
    local still=sample({[12]=a,west=b},{x=1})
    assert(still.map==same.map and #still.changes==1,"static scene repeated the entire search")
    b.radius=79
    local next=sample({west=b,[12]=a})
    assert(next.map.layout~=s.map.layout and next.map.marker.x==50 and #next.changes==2)
    assert(next.changes[1].areas[2].radius==105,"source table mutation rewrote history")
    local wide={}
    for i=1,20 do wide[i]=area(100+i,5) end
    wide[21]=area(200,201)
    local all=sample(wide)
    assert(all.map.count==21 and all.map.inside and all.map.marker.x==200)
    assert(#all.changes[#all.changes].areas==21,"do not cap ranking at survey capacity")
    local overlap=sample({area(20,26),area(12,13)})
    assert(overlap.map.marker.x==12 and overlap.map.edge==0)
    assert(overlap.map.choice==2,"normal journal numbering must survive spatial ordering")
    assert(sample({area(22,22)}).map.inside,"the perimeter is included")
end

do
    -- Keep the same edge through a one metre reversal. A changed key,
    -- clock gap or area immediately discards the old preference.
    local both={area(-30,20),area(30,20)}
    local function held(c)
        sample(both,{x=-2})
        c.x=.5
        return taxi.activeMarker(sample(both,c)).x
    end
    assert(held({})==-30)
    assert(held({done=1,text="Kill the scouts 1 / 5"})==-30)
    for _,v in ipairs({{dt=.36},{role=2},{slot="3"},{owner="they"},{zone="other"},
            {id="other"},{total=6},{text="Kill the Scouts 0/5"}}) do assert(held(v)==30) end
    sample(both,{x=-2})
    both[1].y=11
    assert(sample(both,{x=.5}).map.marker.x==30)
    assert(sample(both,{x=-2}).map.marker.x==-30)
    assert(sample(both,{x=2}).map.marker.x==30)
    taxi.invalidate()
    assert(sample(both).map.marker.x==-30,"deterministic on equal edges")
    taxi.invalidate()
    assert(sample({both[2],both[1]}).map.marker.x==-30,"layout order cannot break geometric ties")
    local crossing={area(-30,20),area(30,29)}
    sample(crossing,{x=-6})
    assert(sample(crossing,{x=1}).map.inside,"holding cannot take us out of an area")
    sample(both,{x=-2,z=0})
    assert(sample(both,{x=.5,z=26}).map.marker.x==30,"a position jump retained a stale preference")
    local n=#taxi.current.changes
    for _=1,8 do sample(both,{x=.5,z=26,dt=.45}) end
    assert(#taxi.current.changes==n,"slow idle updates flooded the change journal")
end

do
    -- A map hint never manufactures a unit, a button, or a different
    -- precision placement. A live, validated nearby source still wins.
    local both={area(50,10),area(130,105)}
    local s=sample(both)
    Inspect={Interaction=function() return {} end,System={Secure=function() return false end}}
    taxi.linkEpoch=7
    local wire=taxi.linkPacket(s,1)
    assert(taxi.activeMarker(s).x==50,"linked navigation must keep the original marker")
    assert(#wire==78 and wire[59]==1 and wire[60]==0 and not s.nearby and not s.target)
    s.nearby={x=5,y=10,z=1}
    assert(taxi.linkPacket(s,2)[59]==2)
    taxi.linkEpoch=nil
    s.task={pickupAt={}}
    assert(not taxi.activeMarker(s))
    s.tool,s.site=true,{x=3}
    assert(taxi.activeMarker(s)==s.site)
    assert(not sample(both,{personal=true}).map)
    assert(not sample(both,{other={id="q2",domain="instant"}}).map)
    local mixed=sample({area(50,2),area(130,105),area(80,40)})
    assert(mixed.map and mixed.map.mixed and mixed.map.count==2,"lost circles beside a point")
    assert(taxi.activeMarker(mixed).x==50 and mixed.map.marker.x==130 and mixed.map.center.x==50)
    local row=mixed.changes[#mixed.changes]
    assert(row.marker.x==50 and row.areaMarker.x==130 and row.areas[row.areaChoice].x==130)
    assert(taxi.mapAt(mixed,180,0,mixed.map.center).x==130)
    local lone=sample({area(50,nil),area(130,105)})
    assert(lone.map.mixed and taxi.mapAt(lone,180,0,lone.map.center).x==130)
    assert(not sample({area(50,nil),area(60,2)}).map)
    assert(not sample({area(50,255),area(130,105)}).map)
    assert(not sample({area(50,0/0)}).map)
    assert(not sample({area(math.huge,30)}).map)
    assert(not sample({}).map)
    assert(not sample(both,{text="Escort the messengers 0/5"}).map)
end

do
    -- A second highlight still counts for *diagnostics* even on the far
    -- side of the player. No unknown name becomes an actionable target.
    local s=sample({area(25,10),area(-170,28)},{text="Kill Sandcrawlers 0/5"})
    local t={id="bug",zone=zone,relation="hostile",name="Sandcrawler Warden",
        health=5,coordX=-165,coordY=10,coordZ=0,availability="full"}
    local plan=taxi.discoveryPlan(s)
    assert(taxi.reviewUnit(plan,s,t,t.id,false,s.map.marker)=="name_variant","other highlight ignored")
    assert(not taxi.targetReason(s,t))
    t.coordX=-141
    assert(taxi.reviewUnit(plan,s,t,t.id,false,s.map.marker)=="unrelated")
end

do
    -- Synthetic compiled profile. Ground uses complete 4 m cells and Y
    -- intervals. The marker Y can be missing or on an entirely different
    -- floor from the actual entry band eight metres inside the circle.
    local function key(x,z) return math.floor(x/4)*524288+math.floor(z/4) end
    local left,right=area(-35,10,54),area(30,10)
    local data={area(-35,10,54),area(30,10)}
    local function band(a,b) return (10*a+10000000)*33554432+10*b+10000000 end
    local ground={[key(0,0)]=band(9,11),[key(-33,0)]=band(8,11),[key(28,0)]=band(35,37)}
    taxi.mapData[zone]={ground=ground,quests={[id]={[3]={["Kill the scouts #/#"]={[5]=data}}}}}
    local function choose(c)
        taxi.invalidate()
        return sample({left,right},c).map
    end
    local m=choose()
    assert(m.marker.x==-35 and m.ground=="band" and m.cautions==1,"missed high near rim")
    assert(m.marker.y==54 and m.marker.elevation==44,"never replace a real marker height")
    assert(choose({y=60}).marker.x==30,"observer on another floor")
    ground[key(0,0)]=nil
    assert(choose().marker.x==30,"missing local ground")
    ground[key(0,0)]=band(9,11)
    ground[key(28,0)]=nil
    assert(choose().marker.x==30,"missing edge floor")
    ground[key(28,0)]=band(8,10)
    data[1].leads={{x=-34,z=0,y=11,source="journal"}}
    local hinted=choose({text="Kill the scouts 1 / 5",done=1})
    assert(hinted.marker.x==-35 and hinted.lead.x==-34 and hinted.lead.source=="journal")
    assert(hinted.marker.radius==10 and hinted.edge==25)
    local row=taxi.current.changes[#taxi.current.changes]
    assert(row.areaGround=="band" and row.areaLead.x==-34 and not row.unit,"history must stay separate")
    assert(row.areaEdge==25 and row.areaCount==2 and row.areaChoice==1)
    for _,c in ipairs({{slot="3"},{total=6},{text="Kill the Scouts 0/5"},
            {zone="other"},{id="q0000000000000099"}}) do
        local other=choose(c)
        assert(other.marker.x==30 and not other.lead,"unrelated stage inherited history")
    end
    left.y=nil
    assert(not choose().lead,"lost elevation must change area identity")
    left.y=54
    data[1].leads[1].y=70
    assert(choose().marker.x==30,"do not guide to another floor")
    -- A lead in a circle too far behind to win cannot change ranking.
    -- Moving the observer then makes it competitive on the same layout.
    data[1].leads[1].y=10
    taxi.invalidate()
    local far=sample({right,left},{x=12}).map
    local closer=sample({right,left},{x=0}).map
    assert(far.marker.x==30 and not far.lead and closer.layout==far.layout and closer.marker.x==-35)
    data[1].leads={{x=-34,z=0,source="map"}}
    m=choose({x=-1})
    assert(m.marker.x==-35 and m.lead and not m.lead.y)
    assert(choose({x=21}).marker.x==30,"history never overrides containment")
    data[1].leads,data[1].reference=nil,true
    m=choose({x=-2})
    assert(m.marker.x==-35 and m.reference and not m.lead,"counts cannot become coordinates")
end

do
    -- A 2.8 m horizontal separation can hide twelve metres of stairs
    -- within a single highlight. Match the walking grade, never marker Y.
    local circle=area(0,40,70)
    local profile=area(0,40,70)
    local deck={x=2.8,y=22,z=0,source="journal"}
    profile.leads={deck}
    taxi.mapData[zone]={quests={[id]={[3]={["Kill the scouts #/#"]={[5]={profile}}}}}}
    taxi.invalidate()
    local below=sample({circle})
    assert(below.map.inside and not below.map.lead,"overhead history received a proximity bonus")
    assert(taxi.mapLines(below)[1]:find("above",1,true) and not below.changes[#below.changes].areaLead)
    -- Reusing the same layout after ascending must recompute the grade.
    local here=sample({circle},{y=22})
    assert(here.map.layout==below.map.layout and here.map.lead==deck)
    local above=sample({circle},{y=34})
    assert(not above.map.lead and taxi.mapLines(above)[1]:find("below",1,true))
    -- Another lead, including a lower-weight one, can still win. A
    -- distant point that satisfies the slope limit remains useful.
    local same={x=9,y=10,z=0,source="map"}
    profile.leads[2]=same
    taxi.invalidate()
    assert(sample({circle}).map.lead==same)
    assert(sample({circle},{x=-30}).map.lead==deck)
    assert(sample({circle},{y=18}).map.lead==deck,"4 m at close range is allowed")
    assert(not sample({circle},{y=17.9}).map.lead,"neither lead passes from between floors")
    taxi.mapData[zone]=nil
end

do
    -- A fresh objective detail already paid for in the 48-row scan can
    -- fall in a second, distant area. It must never gain target semantics.
    local a={area(-50,20),area(210,50)}
    local t={id="far",availability="full",zone=zone,health=5,relation="hostile",
        name="Scout",coordX=183,coordY=11,coordZ=0}
    local units={far=t}
    local lists,details=0,0
    Inspect.Unit={List=function() lists=lists+1 return {far=false} end,
        Detail=function(keys) details=details+1 assert(type(keys)=="table" and keys.far) return units end,
        Lookup=function() error("no new specifier request") end}
    local function scan()
        taxi.invalidate()
        return sample(a,{scan=taxi.findNearby})
    end
    local s=scan()
    assert(not s.target and not s.nearby and s.mapSight and s.mapSight.area==2)
    assert(s.mapSight.x==183 and not s.mapSight.id and s.mapSight.name=="Scout")
    local row=s.changes[#s.changes]
    assert(row.areaSight and row.areaSight.z==0 and not row.unit and not row.target)
    local after=sample(a,{scan=taxi.findNearby})
    assert(not after.mapSight and lists==1 and details==1,"stale far marker or extra API call")
    for _,change in ipairs({{"zone","other"},{"owner","other"},{"tagged","other"},{"availability","partial"},
            {"coordX",145},{"coordY",0/0},{"name","Scout Sentry"},{"player",true},{"health",0}}) do
        local old=t[change[1]]
        t[change[1]]=change[2]
        assert(not scan().mapSight,change[1])
        t[change[1]]=old
    end
    t.zone=nil
    assert(not scan().mapSight)
    t.zone=zone
    taxi.linkEpoch=3
    local linked=sample(a)
    assert(not linked.map and not linked.mapSight and taxi.activeMarker(linked).x==-50)
    taxi.linkEpoch=nil
end

do
    -- A remote offer can advance in a hub while waiting for travel.
    -- Keep every raw circle but spend no roster work at this site.
    local scans=0
    local function scanned() scans=scans+1 end
    local opts={scan=scanned}
    local far={area(4000,80),area(4900,100)}
    taxi.mapData[zone]={quests={},ground={},departures={{x=0,y=10,z=0},{x=250,y=10,z=0}}}
    local hub=sample(far,opts)
    assert(hub.departure and scans==0,"searched the departure hub")
    assert(sample(far,{x=248,scan=scanned}).departure and scans==0,"lost second waiting point")
    assert(hub.map.count==2 and #hub.changes[#hub.changes].areas==2)
    local later=sample(far,{scan=scanned,done=2})
    assert(later.progress==2 and later.contribution.hits==0 and scans==0)
    assert(sample(nil,opts).departure and scans==0,"unmarked offer spent a scan")
    assert(not sample({far[1],area(400,90)},opts).departure and scans==1,"ignored local edge")
    assert(not sample({far[1],area(6,0)},opts).departure and scans==2,"ignored precise local point")
    assert(not sample(far,{x=25,scan=scanned}).departure and scans==3,"same-zone travel suppressed")
    assert(not sample(far,{y=22,scan=scanned}).departure and scans==4,"different floor suppressed")
    assert(not sample(far,{zone="new",scan=scanned}).departure and scans==5)
    taxi.linkEpoch=1
    assert(not sample(far,opts).departure and scans==6,"profile changed linked behavior")
    taxi.linkEpoch=nil
    local second={description="Kill the guards",indicator={area(340,20)},countDone=1,count=2}
    local mixed=sample(far,{secondary=second,scan=scanned})
    assert(mixed.index==3 and not mixed.departure and scans==7,"missed the second open objective")
    second.countDone=2
    assert(sample(far,{secondary=second,scan=scanned}).departure and scans==7)
    second.countDone=1
    second.indicator[1].radius=19
    assert(sample(far,{secondary=second,scan=scanned}).departure and scans==7)
    taxi.mapData[zone]=nil
    taxi.invalidate()
end

-- Let the installed-wheel check feed the real compiler's literal into
-- the same reader, including negative coordinates and typed stage keys.
return taxi,sample,area
