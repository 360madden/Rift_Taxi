-- Live IA recovery guidance for panel.lua. Consume existing player and
-- ability observations, never saved vitals, old unit IDs or popup state.
-- The functions below do not scan units, click, cast or change bindings.
-- Only the most recent incident in this UI session is retained. Its
-- snapshots are observations, never authorization or proof of a cast.
local _,taxi=...

-- Missing data (especially across a transfer) is distinct from zero.
-- RIFT's link uses that distinction when setting its unavailable bit.
function taxi.life(p)
    if p and type(p.health)=="number" and type(p.healthMax)=="number"
        and p.health>=0 and p.health<math.huge and p.healthMax>0 and p.healthMax<math.huge then
        return p.health==0 and "down" or "alive"
    end
end

local function coord(n)
    return type(n)=="number" and math.abs(n)<=1000000
end

-- A player's feet are not the selected unit, a marker, or a proven spawn.
-- Keep partial coordinates out of the journal even in a loading frame.
function taxi.recoveryPoint(p,at)
    local point={zone=p.zone,at=at}
    local label=p.locationName
    if type(label)=="string" and #label<=128 and label:find("%S") and not label:find("%c") then
        point.location=label
    end
    if taxi.life(p) then point.health,point.healthMax=p.health,p.healthMax end
    if coord(p.coordX) and coord(p.coordY) and coord(p.coordZ) then
        point.x,point.y,point.z=p.coordX,p.coordY,p.coordZ
    end
    return point
end

local down={"Recovery   Respawn or Return to Graveyard if needed.",
    "Right-click the Messenger of the Vigil (angel).",
    "Select Resurrect me, then Resurrect with the usual penalty."}
local angel={"Messenger of the Vigil   Resurrect me > Resurrect",
    "Accept the standard penalty. Verify positive HP before travel."}
local unknown={"Wait for current player health and location."}
local home={"Alive in Sanctum. No Recall or teleport needed."}
local busy={"Alive. Wait for combat or casting to end."}
local check={"Alive. Check your Soul Recall destination first."}
local wait={"Alive. Soul Recall to Sanctum is unavailable."}
local ready={"Cast Soul Recall once, then verify arrival in Sanctum."}

-- A zone can include both Sanctum and an unsafe field site. Require a
-- current city label, and check it before looking at the ability book.
-- Only the observed English binding is supported. A cooldown duration
-- alone does not say how much time is left on the current cooldown.
function taxi.recoveryGuide(s,p)
    local state=taxi.life(p)
    if not state then return unknown end
    if state=="down" then
        -- An actual selection can narrow the instructions. Mere name
        -- matches from nearby search and other players never qualify.
        local t=s and s.target
        if t and t.name=="Messenger of the Vigil" and t.availability=="full"
            and t.zone==p.zone and not (t.player or t.owner or t.offline or t.pvp)
            and t.relation~="hostile" and taxi.sameOwner(s.player,p)
            and taxi.life(s.player)==state then return angel end
        return down
    end
    if p.locationName=="Sanctum of the Vigil" or p.locationName=="Sanctum" then return home end
    -- A transfer may publish the old location with the new zone. The
    -- observed Plaza is in the capital, while Sanctum Watch is outside.
    if p.locationName=="Tavril Plaza" then
        return p.zone=="z487C9102D2EA79BE" and home or unknown
    end
    if not s or not taxi.sameOwner(s.player,p) or taxi.life(s.player)~=state
        or type(p.locationName)~="string" or p.locationName==""
        or p.locationName~=s.player.locationName then return unknown end
    if p.combat or p.afk or p.pvp or s.player.combat or s.casting
        or Inspect.System.Secure()~=false then return busy end
    for id,a in pairs(s.abilities) do
        if a.name=="Soul Recall" and a.id==id and not a.ambiguous
            and type(a.description)=="string"
            and a.description:find("Returns you to your recall point in Sanctum.",1,true)==1 then
            if a.unusable or a.outOfRange or a.currentCooldownPaused
                or (a.currentCooldownRemaining or 0)~=0 then return wait end
            return ready
        end
    end
    return check
end

local function changed(a,p)
    return a.id~=p.id or a.name~=p.name or a.shard~=p.shard or a.calling~=p.calling
end

-- An IA can disappear before the last damage arrives. Keep just one
-- recent player sample across a transfer. The limit runs from the last
-- IA frame, never from an idle tick, a group change or a warning. This
-- only associates observations in time. It cannot identify the attacker.
local recent,lastTick,hurt
local function watchExit(s,p,state)
    if recent and (s.at<lastTick or s.at-recent.at>30 or s.ambiguous
        or changed(recent,p) or recent.role~=p.role) then
        recent,hurt=nil,nil
    end
    if s.quest and not s.ambiguous and state=="alive" then
        -- Copy the few fields we need into a scratch table. No growing
        -- history or references to mutable quest and player tables.
        recent=recent or {}
        recent.id,recent.name,recent.shard,recent.calling=p.id,p.name,p.shard,p.calling
        recent.at,recent.role,recent.quest,recent.slot=s.at,p.role,s.quest.id,s.index
        recent.zone,recent.locationName=p.zone,p.locationName
        recent.coordX,recent.coordY,recent.coordZ=p.coordX,p.coordY,p.coordZ
        recent.health,recent.healthMax=p.health,p.healthMax
        hurt=nil
    elseif recent and not hurt and state=="alive" and p.zone~=recent.zone
        and p.health<p.healthMax then
        hurt=taxi.recoveryPoint(p,s.at)
        print("RIFT Taxi   Check health after the IA transfer. You are below full HP.")
    end
    lastTick=s.at
end

-- Review one same-character incident through transfers. Keep the first
-- down, first positive HP and first home samples separate. No inferred
-- graveyard from a change of zone, no claim about who took each step.
-- At most one local message per distinct phase, even if combat flickers.
local owner,record,pending,announced
function taxi.observeRecovery(s,watching)
    local p=s.player
    if owner and (changed(owner,p) or s.at<owner.at) then
        owner,record,pending,announced=nil,nil,nil,nil
    end
    local state=taxi.life(p)
    if recent or s.quest then watchExit(s,p,state) end
    if state=="down" and (s.quest or watching or pending or recent) and (not pending or record.alive) then
        owner={id=p.id,name=p.name,shard=p.shard,calling=p.calling,at=s.at}
        record={down=taxi.recoveryPoint(p,s.at),quest=s.quest and s.quest.id,slot=s.quest and s.index}
        if recent and not s.quest then
            record.afterIA=taxi.recoveryPoint(recent,recent.at)
            record.afterIA.quest,record.afterIA.slot=recent.quest,recent.slot
            record.returnedHurt=hurt
        end
        recent,hurt=nil,nil
        pending,announced=true,{}
    end
    if not pending then return record end
    owner.at=s.at
    local guide=taxi.recoveryGuide(s,p)
    if state=="alive" and not record.alive then record.alive=taxi.recoveryPoint(p,s.at) end
    if guide==home then
        record.home=taxi.recoveryPoint(p,s.at)
        pending=nil
    end
    -- Keep this in the local console even with the panel hidden. Do not
    -- show the card, enable the link or restart a stopped study.
    if state=="down" or guide==ready or guide==home then s.recoveryGuide=guide end
    if not announced[guide] then
        announced[guide]=true
        for _,line in ipairs(guide) do print("RIFT Taxi   "..line) end
    end
    return record
end
