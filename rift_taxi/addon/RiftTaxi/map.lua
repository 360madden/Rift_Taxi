-- Resolve all current IA highlights once per journal observation. The
-- chosen marker is always one full, original indicator. Distances to
-- its rim describe a horizontal search area, never a walkable route.
local _,taxi=...
local function coord(n)
    return type(n)=="number" and math.abs(n)<=1000000
end

local function indicator(m)
    return type(m)=="table" and coord(m.x) and coord(m.z)
        and (m.y==nil or coord(m.y))
        and (m.radius==nil or (coord(m.radius) and m.radius>=0 and m.radius<255))
end

local function earlier(a,b)
    if a.x~=b.x then return a.x<b.x end
    if a.z~=b.z then return a.z<b.z end
    if a.radius~=b.radius then return a.radius<b.radius end
    return (a.y or -math.huge)<(b.y or -math.huge)
end

-- Private profiles are compiled before installation. No journal, database,
-- terrain file or external service is consulted while RIFT is running.
-- Preserve slot type, full keys and punctuation. Suppress ambiguous or
-- changed geometry rather than matching by title, species or zone alone.
local function bind(layout,s)
    local zone=taxi.mapData[s.player.zone]
    local quest=zone and zone.quests[s.quest.id]
    local slot=quest and quest[layout.slot]
    local stage=slot and slot[layout.label]
    local areas=stage and stage[layout.total or 0]
    if not areas then return end
    local matches={}
    for i,a in ipairs(layout.areas) do
        for _,b in ipairs(areas) do
            if math.abs(a.x-b.x)<=.01 and math.abs(a.z-b.z)<=.01
                and math.abs(a.radius-b.radius)<=.01 and (a.y==b.y
                or (a.y and b.y and math.abs(a.y-b.y)<=.01)) then
                if matches[i] then matches[i]=nil break end
                matches[i]=b
            end
        end
    end
    layout.matches,layout.ground=matches,zone.ground
end

-- Never retain RIFT's mutable objective tables. Compare every indicator,
-- including removals, sparse keys and changed heights. Sorting is limited
-- to a new layout and gives a repeatable tie break and history order.
local function geometry(indicators,previous,label,s)
    local same=previous and true
    local count=0
    for key,m in pairs(indicators) do
        count=count+1
        if same then
            local b=previous.keys[key]
            same=b and type(m)=="table" and b.x==m.x and b.y==m.y and b.z==m.z and b.radius==m.radius
        end
        -- The copied numbers already passed the finite/radius checks.
        if not same and not indicator(m) then return end
    end
    if count==0 then return end
    if same and count==previous.count then return previous end
    -- An escort has a live leader. Keep its previous fallback semantics.
    if taxi.escortSubject(s.objective) then return end
    local areas,keys={},{}
    local dense=true
    for key,m in pairs(indicators) do
        local a={x=m.x,y=m.y,z=m.z,radius=m.radius}
        areas[#areas+1],keys[key]=a,a
        dense=dense and type(key)=="number" and key%1==0 and key>=1 and key<=count
    end
    -- A point for a scout or tool can coexist with search areas. Keep
    -- the original center policy for that row and compare circles on
    -- demand. Never turn the point itself into a radius.
    if dense then areas=keys end
    local circles={}
    for _,a in ipairs(areas) do
        if a.radius and a.radius>3 then circles[#circles+1]=a end
    end
    if #circles==0 then return end
    if not dense then table.sort(circles,earlier) end
    local layout={areas=circles,keys=keys,count=count,label=label,slot=s.index,total=s.objective.count,
        role=s.player.role,text=s.objective.description}
    bind(layout,s)
    return layout
end

-- Only already-positioned survey records use this union. The common
-- selected-area hit returns without a second pass. Keep an unzoned unit
-- unzoned even when its XZ happens to fall inside a current highlight.
function taxi.mapAt(s,x,z,marker)
    if not coord(x) or not coord(z) then return end
    if marker and coord(marker.x) and coord(marker.z) and coord(marker.radius)
        and marker.radius>0 and marker.radius<255
        and (x-marker.x)^2+(z-marker.z)^2<=marker.radius^2 then return marker end
    if s.map and (s.map.count>1 or s.map.mixed) then
        for _,a in ipairs(s.map.layout.areas) do
            if (x-a.x)^2+(z-a.z)^2<=a.radius^2 then return a end
        end
    end
end

local function measure(p,m,d)
    return {x=m.x,y=m.y,z=m.z,radius=m.radius,distance=d,
        elevation=m.y and coord(p.coordY) and m.y-p.coordY or nil}
end

-- The regular panel can see a qualifying hunt detail outside the 120 m
-- action window. Keep one measured, in-highlight sighting per fresh batch
-- for display and research. No ID, publication, polling or cached winner.
function taxi.mapSighting(s,t,d)
    local old=s.mapSight
    if not s.map or taxi.linkEpoch or not coord(s.player.coordY) or not coord(t.coordY) or not coord(t.coordX)
        or not coord(t.coordZ) or type(t.name)~="string" or #t.name>256
        or (old and (d>old.distance or (d==old.distance and t.name>=old.name))) then return end
    for i,a in ipairs(s.map.layout.areas) do
        if (t.coordX-a.x)^2+(t.coordZ-a.z)^2<=a.radius^2 then
            s.mapSight={name=t.name,x=t.coordX,y=t.coordY,z=t.coordZ,distance=d,area=i,
                marker=s.map.count>32 and a or nil}
            return
        end
    end
end

-- Signed indices are exact within the bounded world frame. A cell stores
-- the full Y range of four complete 2 m terrain squares. Never substitute
-- the marker height for missing terrain or a deck for the terrain below.
local function floorAt(grid,x,z)
    local n=grid and grid[math.floor(x/4)*524288+math.floor(z/4)]
    if n then
        -- The profile compiler packs two 25-bit decimetre bounds.
        return (math.floor(n/33554432)-10000000)/10,(n%33554432-10000000)/10
    end
end

local function support(grid,p)
    local low,high=floorAt(grid,p.coordX,p.coordZ)
    return low and coord(p.coordY) and high-low<=4 and p.coordY>=low-.55 and p.coordY<=high+.55
end

local function approach(grid,p,a,d)
    if d<=a.radius then return "inside" end
    -- Match navigation's inset. A height warning applies only when the
    -- *entire* sampled band exceeds the 24 m vertical budget. No ray,
    -- obstacle, bridge, grade or route is certified by a render surface.
    local t=math.max(0,a.radius-8)/d
    local low,high=floorAt(grid,a.x+(p.coordX-a.x)*t,a.z+(p.coordZ-a.z)*t)
    if not low then return "unknown" end
    if low>p.coordY+24 then return "high" end
    if high<p.coordY-24 then return "low" end
    return "band"
end

-- Mirror Navigator.approach's direct walking limit of max(4 m, 45%
-- grade). Use squared horizontal span. The centre height of an IA
-- circle says nothing about a unit's floor and never goes here.
function taxi.steep(rise,span)
    return math.abs(rise)>4 and rise*rise>.2025*span
end

local function remote(p,o)
    if o.indicator==nil then return true end
    if type(o.indicator)~="table" then return end
    for _,m in pairs(o.indicator) do
        if not indicator(m) or (m.x-p.coordX)^2+(m.z-p.coordZ)^2<=(320+(m.radius or 0))^2 then return end
    end
    return true
end

-- At an explicitly reviewed waiting point an offer can show the remote
-- destination's circles or none at all. Suppress passive roster work only
-- in this small 3D scene. One indicator within the full 320 m walking
-- budget cancels the hint. Keep every original circle in the journal.
function taxi.atDeparture(s)
    local p,o=s.player,s.objective
    local zone=taxi.mapData[p.zone]
    local hubs=zone and zone.departures
    if not hubs or not o or s.target or p.combat or not coord(p.coordX)
        or not coord(p.coordY) or not coord(p.coordZ) then return end
    local waiting
    for _,home in ipairs(hubs) do
        local span=(p.coordX-home.x)^2+(p.coordZ-home.z)^2
        local rise=p.coordY-home.y
        if span+rise*rise<=24^2 and not taxi.steep(rise,span) then waiting=true break end
    end
    if not waiting or not remote(p,o) then return end
    -- The first row can be remote while another open bounty is local.
    for _,other in pairs(s.quest.objective) do
        if other~=o and taxi.objectiveOpen(other) and not remote(p,other) then return end
    end
    return true
end

-- At most 32 distinct sites per matched circle. A surveyed or
-- journaled unit takes precedence over a public reference. No number of
-- duplicate reports can amplify a site's influence. Keep missing Y nil.
local function history(grid,p,a,leads)
    local best,weight,distance=nil,0
    local elevation
    if not leads or not coord(p.coordY) then return nil,0 end
    for _,v in ipairs(leads) do
        local low,high=v.y,v.y
        if not low then low,high=floorAt(grid,v.x,v.z) end
        if (not low or (low<=p.coordY+24 and high>=p.coordY-24))
            and (v.x-a.x)^2+(v.z-a.z)^2<=a.radius^2 then
            local w=v.source=="map" and 4 or 8
            local span=(v.x-p.coordX)^2+(v.z-p.coordZ)^2
            -- Only a measured site gets a direct grade check. An
            -- unknown floor or a terrain interval cannot locate a
            -- reported object on one of several decks. Keep the 24 m
            -- outer band and continue looking for an alternative.
            if v.y and taxi.steep(v.y-p.coordY,span) then
                local rise=v.y-p.coordY
                if not elevation or math.abs(rise)<math.abs(elevation) then elevation=rise end
            elseif w>weight or (w==weight and span<distance) then
                best,weight,distance=v,w,span
            end
        end
    end
    if best then return best,weight end
    return nil,0,elevation
end

function taxi.mapSearch(s,previous)
    local p,o=s.player,s.objective
    if not s.quest or s.quest.domain~="instant" or not o or s.tool
        or (s.task and s.task.pickupAt) or type(o.indicator)~="table"
        or not coord(p.coordX) or not coord(p.coordY) or not coord(p.coordZ) or not p.zone then return end
    local old=previous and previous.map
    local prior=old and old.layout
    local label=prior and prior.text==o.description and prior.label
        or (o.description or ""):gsub("%d+%s*/%s*%d+","#/#")
    -- observe() has already verified the same character, zone, clock,
    -- quest and contribution. Use the survey scene's 24 m position limit
    -- and 350 ms time limit even on a same-zone teleport or clock gap.
    if prior and (prior.slot~=s.index or prior.label~=label
        or prior.total~=o.count or prior.role~=p.role) then
        prior=nil
    end
    local layout=geometry(o.indicator,prior,label,s)
    if not layout then return end
    -- A gap cancels the choice, even when every key and dimension
    -- still matches. Reuse immutable geometry to avoid logging an idle
    -- change on every slow update. Never retain an API object.
    local fresh=layout==prior and s.at-previous.at<.35
    if fresh and p.coordX==old.x and p.coordY==old.y and p.coordZ==old.z then return old end
    local held=fresh and (old.x-p.coordX)^2+(old.y-p.coordY)^2+(old.z-p.coordZ)^2<=24^2
        and old.choice
    local choice,gap,distance,score
    local closest,span
    local supported=support(layout.ground,p)
    local ground,lead,reference,cautions,elevation=nil,nil,nil,0,nil
    for i,a in ipairs(layout.areas) do
        local d=math.sqrt((a.x-p.coordX)^2+(a.z-p.coordZ)^2)
        if not closest or d<span or (d==span and earlier(a,layout.areas[closest])) then closest,span=i,d end
        local edge=math.max(0,d-a.radius)
        -- A small tie margin dampens oscillation near a bisector. Crossing
        -- into a circle always beats remaining outside another circle.
        local profile=layout.matches and layout.matches[i]
        local status=profile and supported and approach(layout.ground,p,a,d) or "unknown"
        local caution=status=="high" or status=="low"
        local site,credit,rise=nil,0
        local cost=edge-(i==held and 2 or 0)
        -- Even the strongest site can change the score by only 8 m.
        -- Skip its lookup if the full credit would still lose. Always
        -- test containment and the terrain band of every circle.
        if caution then cautions=cautions+1
        elseif profile and profile.leads and (not choice or (edge==0 and gap>0)
            or ((edge==0)==(gap==0) and cost-8<=score)) then
            site,credit,rise=history(layout.ground,p,a,profile.leads)
        end
        local report=not caution and profile and profile.reference
        if report and not site then credit=2 end
        cost=cost-credit+(caution and 24 or 0)
        if not choice or (edge==0 and gap>0) or ((edge==0)==(gap==0)
            and (cost<score or (cost==score and (d<distance or
                (d==distance and earlier(a,layout.areas[choice])))))) then
            choice,gap,distance,score=i,edge,d,cost
            ground,lead,reference,elevation=status,site,report,rise
        end
    end
    local marker=measure(p,layout.areas[choice],distance)
    local mixed=layout.count~=#layout.areas
    local center=mixed and taxi.nearest(s) or choice==closest and marker or measure(p,layout.areas[closest],span)
    return {layout=layout,choice=choice,marker=marker,center=center,count=#layout.areas,mixed=mixed,
        edge=gap,inside=gap==0,ground=ground,lead=lead,reference=reference,cautions=cautions,
        x=p.coordX,y=p.coordY,z=p.coordZ,historyRise=elevation}
end

function taxi.floorAdvice(rise)
    return string.format("History %.0f m %s   /   Check floor",math.abs(rise),rise>0 and "above" or "below")
end

-- Compute details for the local slash command only. This includes the
-- losing circles whose site ranking could be skipped on a regular tick.
function taxi.mapLines(s)
    local m,p=s.map,s.player
    local layout,lines=m.layout,{}
    local supported=support(layout.ground,p)
    for i,a in ipairs(layout.areas) do
        local d=math.sqrt((a.x-p.coordX)^2+(a.z-p.coordZ)^2)
        local profile=layout.matches and layout.matches[i]
        local floor=profile and supported and approach(layout.ground,p,a,d) or "unknown"
        local edge=math.ceil(math.max(0,d-a.radius))
        local detail=string.format("%sArea %d/%d   %.0f, %.0f   radius %.0f m   edge %d m   ground %s",
            i==m.choice and "* " or "",i,m.count,a.x,a.z,a.radius,edge,floor)
        if profile and floor~="high" and floor~="low" then
            local v,_,rise=history(layout.ground,p,a,profile.leads)
            if v then detail=detail..string.format("   Historical %s %.0f, %.0f",v.source,v.x,v.z)
            elseif rise then detail=detail.."   "..taxi.floorAdvice(rise)
            elseif profile.reference then detail=detail.."   Historical area report" end
        end
        lines[#lines+1]=detail
    end
    return lines
end
