-- Optional one-way visual interface to Taxi's local one-adventure controller.
-- The player toggles the grid on each UI load. No automatic re-arm, chat,
-- file writes, network messages, input dispatch or protected commands here.
-- rift_taxi/ia/link.py checks the 78-byte layout, checksum and field ranges.
local _, taxi = ...
local function tag(value)
    if not value then return 0 end
    local n=17
    for i=1,#value do n=(n*257+value:byte(i))%4294967291 end
    return n==0 and 1 or n
end

local function hp(unit)
    if not unit or not unit.health or unit.health<=0 then return 0 end
    if not unit.healthMax or unit.healthMax<=0 then return 0 end
    return math.max(1,math.min(100,math.floor(unit.health*100/unit.healthMax)))
end

local function kind(o)
    if not o or not o.description then return 6 end
    if taxi.killSubject(o) then return 1 end
    if taxi.riftDefense(o) then return 2 end
    if taxi.interactSubject(o) then return 3 end
    if taxi.travelObjective(o) then return 7 end
    local verb=o.description:lower():match("^%s*(%a+)")
    if verb=="defend" or verb=="survive" or verb=="protect" then return 2 end
    if verb=="escort" or verb=="follow" then return 4 end
    if verb=="collect" or verb=="activate" or verb=="use" or verb=="free"
        or verb=="gather" or verb=="loot" or verb=="rescue" or verb=="light" then return 3 end
    return 5
end

-- A 0/9 selection can hide a completed row or a second counter at
-- 1/2. Check the same journal snapshot, including sparse keys. An open
-- uncounted instruction has no counter to check. A declared positive
-- total without a reading cannot establish a fresh start.
local function otherObjectivesClear(q,index)
    if type(q.objective)~="table" or not q.objective[index] then return false end
    for i,row in pairs(q.objective) do
        if i~=index then
            if type(row)~="table" or row.complete
                or (row.countDone~=nil and row.countDone~=0)
                or (row.count and row.count~=0 and row.countDone==nil) then
                return false
            end
        end
    end
    return true
end

local function interacting()
    -- Native.Question stays loaded when invisible on build 1185. This
    -- narrower signal covers services such as mail, bank and auction.
    -- It cannot vouch for arbitrary popups, chat or unobscured controls.
    local state=Inspect.Interaction()
    if type(state)~="table" then return true end
    for _,available in pairs(state) do
        if available then return true end
    end
    return false
end

-- The controller checks the *serialized* distance as well as the
-- client's precise readiness bit. Quantizing the two endpoints
-- independently can push a legal 2.998-unit action just beyond three.
-- Preserve the destination for a closer approach in that case.
local function gridCoord(n)
    assert(type(n)=="number" and n>-131072 and n<131072,"Position unavailable")
    local encoded=math.floor(n*64+.5)
    assert(encoded<8388608,"Position outside signed grid")
    return encoded
end

local function closeOnGrid(player,dest,reach)
    local dx=gridCoord(player.coordX)-gridCoord(dest.x)
    local dy=gridCoord(player.coordY)-gridCoord(dest.y)
    local dz=gridCoord(player.coordZ)-gridCoord(dest.z)
    return dx*dx+dy*dy+dz*dz<=((reach or 3)*64)^2
end

local destinations={objective=3,attacker=4,assist=5}
-- Keep the 78-byte grid. An older reader rejects an unknown kind. The
-- interaction mode comes from the selected unit or the newly rechecked
-- candidate, so one journal label can transition from combat to loot.
local kinds={interact=3,drop=1,collect=9,container=9,deliver=10,loot=11,operate=12,
    use=13,unverified_bag=14,need_tool=15,need_items=16,prop=18}
function taxi.linkPacket(s,seq)
    local q,p,t=s.quest,s.player,s.target
    local o=q and s.objective
    local c=q and s.contribution
    local last=s.finished>0 and s.log[#s.log]
    local reason=o and taxi.targetReason(s,t)
    local mark=o and taxi.activeMarker(s)
    local source,dest,action=0,nil,0
    local refused
    if s.interaction and t.coordX and t.coordY and t.coordZ then
        source,dest=6,{x=t.coordX,y=t.coordY,z=t.coordZ}
        if closeOnGrid(p,dest) then
            if s.canInteract and (hp(t)>0 or s.interaction=="loot" or s.interaction=="prop") then action=8
            elseif s.grantReady and hp(t)>0 then action=10 end
        end
    elseif reason and t.coordX and t.coordY and t.coordZ then
        source,dest=destinations[reason],{x=t.coordX,y=t.coordY,z=t.coordZ}
        local slot,_,utility,range=taxi.decide(s)
        refused=range
        if s.bound and hp(t)>0 then action=slot or utility or 0 end
    elseif o and s.nearby then
        source,dest=2,s.nearby
    elseif mark then
        source,dest=1,mark
    end
    -- Self-care and quest placement are distinct from a targeted attack.
    -- A new magic byte prevents any older decoder from acting on them.
    -- Between 35% and 55% HP a self-heal can be ready alongside a
    -- validated defensive attack. Keep the attack as a fallback when
    -- the heal has not landed or its attempt budget is exhausted.
    local both=o and s.recoverReady and p.combat and action>0 and action<=6
    if o and s.recoverReady and not both then action=9
    elseif o and s.toolReady and source==1 and closeOnGrid(p,dest) then action=10 end
    local reach=0
    for _,a in ipairs(s.slots) do
        if not a.finisher then reach=math.max(reach,a.reach) end
    end
    -- Either endpoint can round across the maximum attack distance.
    -- Preserve exact cooldown waits and out-of-reach approaches. The
    -- reader treats both reserved values as NO ready button, verifies
    -- their geometric bounds and keeps the original learned reach.
    -- The target name can remain visible when its position drops out.
    -- Never compare a fallback marker or a nearby unit to spell range.
    if action==0 and source>=3 and source<=5 and s.bound and hp(t)>0 and reach>=1 and reach<=255 then
        local inside=taxi.distance(p,t)<=reach
        if inside~=closeOnGrid(p,dest,math.floor(reach)) then action=inside and 128 or 64 end
    end
    -- 0.7.8 reports the other objectives without adding cells to the
    -- grid. A previous add-on cannot attest to their starting counts.
    local packet={228,47,152}
    local function push(n,size)
        for i=size-1,0,-1 do packet[#packet+1]=math.floor(n/256^i)%256 end
    end
    local function coord(n)
        push(gridCoord(n),3)
    end
    local function count(n)
        -- Clamping or truncating malformed values can manufacture zero.
        push(type(n)=="number" and n>=0 and n<65535 and n%1==0 and n or 65535,2)
    end
    local unavailable=not p.health or not p.healthMax or p.healthMax<=0
    local flags=(p.combat and 1 or 0)+(s.casting and 2 or 0)+(p.afk and 4 or 0)
        +(p.pvp and 8 or 0)+(s.ambiguous and 16 or 0)+(interacting() and 32 or 0)
        +(unavailable and 64 or 0)+(Inspect.System.Secure()~=false and 128 or 0)
    push(flags,1)
    push(seq,2)
    push(math.floor(s.at*100),3)
    push(tag(p.name.."@"..p.shard),4)
    push(tag(p.id),4)
    push(tag(p.zone),4)
    push(tag(q and q.id),4)
    -- A changing "3/8" in the label is progress on the same objective.
    push(tag(o and (tostring(s.index).."/"..(o.description or ""):gsub("%d+%s*/%s*%d+","#/#"))),4)
    push(tag(t and t.id),4)
    push(tag(last and not last.historical and last.id),4)
    coord(p.coordX)
    coord(p.coordY)
    coord(p.coordZ)
    coord(dest and dest.x or 0)
    -- A map marker may only have horizontal coordinates. A zero height
    -- is not a floor assertion. Actor and NPC coordinates require all axes.
    coord(dest and dest.y or 0)
    coord(dest and dest.z or 0)
    push(hp(p),1)
    push(hp(t),1)
    local mode=s.interaction or (s.nearby and s.nearby.interaction) or (s.task and s.task.mode)
    local goal=q and (s.tool and 8 or kinds[mode] or kind(o)) or 0
    if s.task and reason then goal=reason=="objective" and 1 or 2 end
    -- Rights can arrive after the death update. Explain the wait only
    -- while that source is still selected and no alternative is visible.
    if mode=="drop" and not s.nearby and not reason and t and t.health==0
        and t.loot~=p.id and taxi.exactSubject(s.task.subject,t.name) then goal=17 end
    -- 0.7.6 reserves a third non-button observation. Only approach a
    -- living selected hunt target in the outer part of learned reach.
    -- An ordinary wait, a shorter fallback spell or an imprecise grid
    -- boundary must not become a reason to advance.
    if refused==reach and action==0 and source==3 and goal==1 and flags==0
        and s.bound and hp(p)>=55 and hp(t)>0 and reach>=12 and reach<=255
        and not (o.count and o.countDone and o.count>0 and o.countDone>=o.count)
        and closeOnGrid(p,dest,math.floor(reach)) and not closeOnGrid(p,dest,.6*math.floor(reach)) then
        action=192
    end
    -- The high bit vetoes a zero start only. Do not suppress valid
    -- second-stage actions after the controller has started playing.
    local other=q and o and not otherObjectivesClear(q,s.index)
    push(goal+(other and 128 or 0),1)
    push(source,1)
    push(action,1)
    push(taxi.hover or 0,1)
    local direct=o and not reason and (goal==3 and taxi.interactSubject(o)
        or (goal>=9 and goal<=13) or goal==18)
    push(direct and 3 or math.min(255,reach),1)
    count(o and o.countDone)
    count(o and o.count)
    push(math.min(65535,c and c.hits or 0),2)
    push(math.min(65535,c and c.objectiveHits or 0),2)
    push(s.finished,1)
    push(math.min(255,mark and mark.radius or 0),1)
    local bound=q and (s.bound or (direct and (s.canTarget or s.interaction)))
    -- A direct subject is distinct from a weapon with three units of
    -- reach. This flag never substitutes for a live target or hover.
    push((bound and 1 or 0)+(s.canTarget and 2 or 0)+(s.canStop and 4 or 0)
        +(s.heal and 8 or 0)+(s.tool and 16 or 0)
        +(source==2 and s.nearby.escort and 32 or 0)+(both and 64 or 0)
        +(direct and 128 or 0),1)
    push(taxi.linkEpoch,3)
    assert(#packet==76,"Invalid status length")
    local a,b=0,0
    for _,v in ipairs(packet) do a=(a+v)%255 b=(b+a)%255 end
    packet[77],packet[78]=a,b
    return packet
end

-- The link is visible and occupies a fixed 520 x 40 UI-unit area. Each
-- 10-unit cell carries three bits. Update only cells that actually change.
local cells,colors={},{}
local link,caption,grid
function taxi.installLink(card)
    link=UI.CreateFrame("Frame","RiftTaxiLink",card)
    link:SetPoint("TOPLEFT",card,"TOPLEFT",408,170)
    link:SetWidth(114)
    link:SetHeight(38)
    link:SetMouseMasking("full")
    caption=UI.CreateFrame("Text","RiftTaxiLinkLabel",link)
    caption:SetPoint("CENTER",link,"CENTER",0,0)
    caption:SetFontSize(13)
    caption:SetMouseMasking("limited")
    grid=UI.CreateFrame("Frame","RiftTaxiGrid",card)
    -- The client draws its cursor into the scene. Leave room below
    -- every control, including this link toggle, for the cursor tail.
    grid:SetPoint("TOPLEFT",card,"TOPLEFT",1,254)
    grid:SetWidth(520)
    grid:SetHeight(40)
    grid:SetVisible(false)
    grid:SetMouseMasking("full")
    grid:EventAttach(Event.UI.Input.Mouse.Left.Click,function() end,"RiftTaxi display")
    local function toggle(active)
        grid:SetVisible(false)
        taxi.linkEpoch=nil
        if active then
            taxi.linkEpoch=1+math.floor(Inspect.Time.Frame()*1000)%16777214
            link:SetBackgroundColor(.56,.12,.15,.98)
            caption:SetText("Link off / F12")
        else
            link:SetBackgroundColor(.09,.18,.24,.96)
            caption:SetText("IA link")
        end
    end
    link:EventAttach(Event.UI.Input.Mouse.Left.Click,function()
        if taxi.linkEpoch then toggle(false)
        elseif Inspect.System.Secure()==false and taxi.current then toggle(true) end
    end,"RiftTaxi toggle visible status")
    toggle(false)
end

function taxi.showLink(s,seq)
    if not s or not taxi.linkEpoch then grid:SetVisible(false) return end
    local packet=taxi.linkPacket(s,seq)
    local bit=0
    local function channel()
        local n=math.floor(packet[1+math.floor(bit/8)]/2^(7-bit%8))%2
        bit=bit+1
        return n
    end
    for i=1,208 do
        if not cells[i] then
            local c=UI.CreateFrame("Frame","RiftTaxiCell"..i,grid)
            c:SetPoint("TOPLEFT",grid,"TOPLEFT",((i-1)%52)*10,math.floor((i-1)/52)*10)
            c:SetWidth(10)
            c:SetHeight(10)
            c:SetMouseMasking("limited")
            cells[i]=c
        end
        local r,g,b=channel(),channel(),channel()
        local color=4*r+2*g+b
        if colors[i]~=color then
            cells[i]:SetBackgroundColor(.025+.83*r,.025+.83*g,.025+.83*b,1)
            colors[i]=color
        end
    end
    grid:SetVisible(true)
end
