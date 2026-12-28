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
    if type(p.locationName)=="string" and #p.locationName<=128 then point.location=p.locationName end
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

-- Review one same-character incident through transfers. Keep the first
-- down, first positive HP and first home samples separate. No inferred
-- graveyard from a change of zone, no claim about who took each step.
-- At most one local message per distinct phase, even if combat flickers.
local owner,record,pending,announced
function taxi.observeRecovery(s,watching)
    local p=s.player
    if owner and (owner.id~=p.id or owner.name~=p.name or owner.shard~=p.shard
        or owner.calling~=p.calling or s.at<owner.at) then
        owner,record,pending,announced=nil,nil,nil,nil
    end
    local state=taxi.life(p)
    if state=="down" and (s.quest or watching or pending) and (not pending or record.alive) then
        owner={id=p.id,name=p.name,shard=p.shard,calling=p.calling,at=s.at}
        record={down=taxi.recoveryPoint(p,s.at),quest=s.quest and s.quest.id,slot=s.quest and s.index}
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
