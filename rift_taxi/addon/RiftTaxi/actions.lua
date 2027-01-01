-- RIFT's secure click bindings. Rebuild the row only while editing is allowed.
-- Each real button always has one visible, fixed action during combat. Neither
-- the sampler nor the suggestion code can click a button or change a macro
-- under a secure lock. Stop is independent of the current ability profile.
local _, taxi = ...
local ctx = UI.CreateContext("RiftTaxiButtons")
ctx:SetSecureMode("restricted")
local left, top = 392, 176
taxi.left, taxi.top = left, top
local buttons, bound, visible = {}, nil, false
local owner, interrupt
local stop = "stopcasting\nstopattack"

local function make(index)
    local name = "RiftTaxiAction"..index
    local f = UI.CreateFrame("Frame", name, ctx)
    f:SetSecureMode("restricted")
    f:SetVisible(false)
    -- Keep Stop in its original position. An optional interrupt goes on
    -- a new row and never displaces a learned attack or takes its number.
    local utility=index>=6
    local offset=({[6]=0,[7]=232,[8]=329,[9]=0,[10]=260})[index] or (index-1)*116
    f:SetPoint("TOPLEFT", UIParent, "TOPLEFT", left+offset,
        index>=9 and top+304 or utility and top+170 or top+130)
    local width=({[5]=58,[6]=230,[7]=95,[8]=77,[9]=258,[10]=258})[index] or 114
    f:SetWidth(width)
    f:SetHeight(38)
    f:SetMouseMasking("full")
    -- Cursor events are observed on the actual secure control. Merely
    -- predicting that the cursor should be inside its rectangle is unsafe.
    f:EventAttach(Event.UI.Input.Mouse.Cursor.In,function() taxi.hover=index end,name.." enter")
    f:EventAttach(Event.UI.Input.Mouse.Cursor.Out,function()
        if taxi.hover==index then taxi.hover=nil end
    end,name.." leave")
    if index==8 then
        f:EventAttach(Event.UI.Input.Mouse.Left.Click,taxi.noteInteraction,name.." attempted")
    elseif index==10 then
        -- Observe the attempt independently of the secure cast macro.
        -- The callback cannot cast, edit a binding or grant credit.
        f:EventAttach(Event.UI.Input.Mouse.Left.Click,taxi.notePlacement,name.." attempted")
    end
    if index == 5 then f:SetBackgroundColor(.52,.12,.16,.98)
    elseif utility then f:SetBackgroundColor(.32,.23,.08,.98)
    else f:SetBackgroundColor(.05,.25,.31,.98) end
    local label = UI.CreateFrame("Text", name.."Text", f)
    label:SetPoint("CENTER",f,"CENTER",0,0)
    if index~=5 then
        label:SetWidth(width-12)
        label:SetWordwrap(true)
    end
    label:SetFontSize(13)
    label:SetFontColor(.98,.99,1)
    label:SetMouseMasking("limited")
    return {frame=f, label=label}
end

-- Two independent controls below the grid. A harmless label or the
-- player's regular attack row cannot authorize a different utility.
-- Bind a stable heal outside combat even at full health so it can be
-- used later when secure editing is locked. Never edit under lock.
local extras={}
local function bindUtility(index,p,a,prefix,safe)
    local b=extras[index]
    if not b and a and safe then
        b=make(index)
        b.label:SetHeight(36)
        b.label:SetFontSize(12)
        extras[index]=b
    end
    if not b then return false end
    local same=a and b.id==a.id and b.name==a.name and b.owner==p.id
        and b.shard==p.shard and b.player==p.name and b.calling==p.calling and b.role==p.role
    if not same and safe and (b.id or a) then
        b.frame:SetVisible(false)
        b.id=nil
        local command=a and "cast "..a.name or nil
        if b.frame:EventMacroSet(Event.UI.Input.Mouse.Left.Click,command)~=false and a then
            b.id,b.name,b.owner,b.shard,b.player,b.calling,b.role=
                a.id,a.name,p.id,p.shard,p.name,p.calling,p.role
            b.label:SetText(prefix..a.name)
            b.frame:SetVisible(true)
            same=true
        end
    end
    return same and b.frame:GetVisible() or false
end

function taxi.syncUtilities(s,shown)
    local safe=Inspect.System.Secure()==false
    local heal,tool
    local lockedHeal=not safe and extras[9] and extras[9].id
    if s and shown then heal,tool=taxi.utilities(s,lockedHeal) end
    local p=s and s.player
    local recovery=bindUtility(9,p,heal,"Recover    ",safe)
    local grant=shown and s and s.interaction=="use" and s.task.grant or nil
    local placement=bindUtility(10,p,tool or grant,"Quest    ",safe)
    if s then
        s.heal=recovery and heal or nil
        s.tool=placement and tool or nil
        s.site=s.tool and taxi.placementMarker(s) or nil
        s.recoverReady=taxi.canRecover(s,s.heal)
        s.toolReady=safe and taxi.canPlace(s,s.tool)
        s.grantReady=safe and placement and taxi.canUseGrant(s,grant)
    end
end

-- Keep observation and targeting distinct. A name can select an NPC, but
-- every subsequent action still requires the actual selected unit's details.
-- No chat commands, selectors or second command can be embedded in a name.
function taxi.targetCommand(nearby,subject)
    if not subject and not (nearby and nearby.assist) then return end
    local name=nearby and nearby.name or subject
    if type(name)~="string" or #name>64 or not name:match("^[%a][%a%d '%-]*$") then return end
    if nearby then
        if nearby.assist or taxi.matches(subject,name) or taxi.familyName(subject,name)
            or taxi.leaderName(subject,name) then
            return "targetexact "..name
        end
        return
    end
    if taxi.creatureFamily(subject) or taxi.leaderGroup(subject) then return end
    -- A partial name is a discovery fallback when the client does not
    -- list a matching unit. It must never authorize casting by itself.
    return "target "..taxi.searchName(name)
end

local targetButton, targetMacro, interactButton
function taxi.syncTarget(s,shown)
    local safe=Inspect.System.Secure()==false
    if not targetButton and safe then
        targetButton=make(7)
        targetButton.label:SetText("Target")
        interactButton=make(8)
        interactButton.label:SetText("Interact")
        interactButton.bound=interactButton.frame:EventMacroSet(
            Event.UI.Input.Mouse.Left.Click,"interact")~=false
    end
    if not targetButton then return end
    local command,interaction,usable
    if shown and taxi.linkEpoch and s and s.quest and not s.quest.complete
        and not taxi.targetReason(s,s.target) and not taxi.hold(s) then
        local subject=taxi.interactSubject(s.objective)
        if s.task then subject=taxi.taskSubject(s.task) end
        interaction=taxi.interactTarget(s,s.target)
        if interaction then
            usable=interaction~="use" and safe and (taxi.distance(s.player,s.target) or math.huge)<=3
        elseif (not subject and not s.task) or s.nearby then
            -- A friendly NPC requires an observed exact-name candidate.
            -- Never search by partial name for a non-combat interaction.
            local target=subject or taxi.killSubject(s.objective)
            -- A destroyed structure or a defeated enemy can stay selected
            -- for several updates before the next stage arrives. Never
            -- reselect it by partial name. A verified next unit and an
            -- owned corpse above are still independently eligible.
            local stale=s.target and (s.target.health==0 or s.target.relation=="friendly")
                and taxi.matches(target,s.target.name)
            -- Between two open kills the journal can lag behind the
            -- dead selection. Never guess a partial name in that gap.
            if s.nearby or not (stale or s.multipleBounties) then
                command=taxi.targetCommand(s.nearby,target)
            end
        end
    end
    if safe then interactButton.frame:SetVisible(not not (usable and interactButton.bound)) end
    if safe and command~=targetMacro then
        targetButton.frame:SetVisible(false)
        targetMacro=nil
        if targetButton.frame:EventMacroSet(Event.UI.Input.Mouse.Left.Click,command)~=false then
            targetMacro=command
            targetButton.frame:SetVisible(command~=nil)
        end
    end
    if s then
        s.interaction=interaction
        s.canInteract=usable and interactButton.bound and interactButton.frame:GetVisible()
        s.canTarget=command~=nil and command==targetMacro and targetButton.frame:GetVisible()
        s.canStop=visible and buttons[5] and buttons[5].frame:GetVisible()
    end
end

local function setVisible(v)
    for i,b in pairs(buttons) do
        b.frame:SetVisible(v and (i==5 or (i==6 and interrupt~=nil) or (bound and bound[i]~=nil)) or false)
    end
    visible = v
end

-- An inability to bind Stop or any proposed slot invalidates the entire row.
-- A stale slot caption must never be repurposed to indicate "next action".
local function bind(s)
    bound, owner, interrupt = nil, nil, nil
    setVisible(false)
    for i=6,1,-1 do
        buttons[i] = buttons[i] or make(i)
        local b, a = buttons[i], i==6 and s.interrupt or s.slots[i]
        local action = i == 5 and stop or (a and "cast "..a.name or nil)
        local accepted = b.frame:EventMacroSet(Event.UI.Input.Mouse.Left.Click, action)
        if accepted == false then return false end
        local prefix=i==6 and "Interrupt    " or (i.."  ")
        local caption=i == 5 and "Stop" or (a and (prefix..a.name) or "")
        -- Keep long captions inside the clickable region. The underlying
        -- action always uses the full, unique spell name.
        if i~=5 then
            local wrap=#caption>(i==6 and 29 or 14)
            b.label:SetHeight(wrap and 36 or 20)
            b.label:SetFontSize(wrap and 12 or 13)
        end
        b.label:SetText(caption)
    end
    bound, owner, interrupt = s.slots, s.player, s.interrupt
    return true
end

function taxi.sync(s, shown)
    local safe = Inspect.System.Secure() == false
    if not s or not shown then
        if visible and safe then setVisible(false) end
        return false
    end
    local p=s.player
    local owned=owner and owner.id==p.id and owner.name==p.name and owner.shard==p.shard
        and owner.calling==p.calling and owner.role==p.role
    local sameInterrupt=interrupt==s.interrupt or (interrupt and s.interrupt
        and interrupt.id==s.interrupt.id and interrupt.name==s.interrupt.name)
    -- Buffs and mentoring can change damage estimates or cast time without
    -- changing the learned abilities. Keep the actual bound order under lock.
    if not safe and bound then
        if not owned then return false end
        -- Losing just the interrupt does not disable valid numbered attacks.
        if not sameInterrupt then s.interrupt=nil end
        -- Compare against every currently eligible ability. A ranking
        -- change can displace a valid bound attack from the top four.
        local available, stable = s.eligible, {}
        for i,v in ipairs(bound) do
            if not available[v.id] or available[v.id].name ~= v.name then return false end
            stable[i] = available[v.id]
        end
        s.slots = stable
    end
    local matches = owned and bound and (not safe or sameInterrupt) and #s.slots == #bound
    for i,v in ipairs(s.slots) do
        if not matches or v.id ~= bound[i].id or v.name ~= bound[i].name then
            matches = false
            break
        end
    end
    if not matches and (not safe or not bind(s)) then return false end
    local q = s.quest or s.personal
    -- A hostile can attack during an interaction or other non-kill IA.
    -- The game freezes visibility on combat entry. Keep the learned
    -- buttons available while linked. Approving any action still needs
    -- targetReason and ready() on the current target, every update.
    local want = q~=nil and not s.departure and not q.complete and (#s.slots>0 or s.interrupt~=nil) and s.objective~=nil
        and (taxi.killSubject(s.objective)~=nil or taxi.targetReason(s,s.target)~=nil
            or (s.quest~=nil and taxi.linkEpoch~=nil))
    if want ~= visible and safe then setVisible(want) end
    return want and visible
end
