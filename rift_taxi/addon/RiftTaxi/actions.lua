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
local stop = "stopcasting\nstopattack"

local function make(index)
    local name = "RiftTaxiAction"..index
    local f = UI.CreateFrame("Frame", name, ctx)
    f:SetSecureMode("restricted")
    f:SetVisible(false)
    f:SetPoint("TOPLEFT", UIParent, "TOPLEFT", left+(index-1)*116, top+130)
    f:SetWidth(index == 5 and 58 or 114)
    f:SetHeight(38)
    f:SetMouseMasking("full")
    if index == 5 then f:SetBackgroundColor(.52,.12,.16,.98)
    else f:SetBackgroundColor(.05,.25,.31,.98) end
    local label = UI.CreateFrame("Text", name.."Text", f)
    label:SetPoint("CENTER",f,"CENTER",0,0)
    label:SetFontSize(13)
    label:SetFontColor(.98,.99,1)
    label:SetMouseMasking("limited")
    return {frame=f, label=label}
end

local function setVisible(v)
    for i,b in pairs(buttons) do
        b.frame:SetVisible(v and (i==5 or (bound and bound[i] ~= nil)) or false)
    end
    visible = v
end

-- An inability to bind Stop or any proposed slot invalidates the entire row.
-- A stale slot caption must never be repurposed to indicate "next action".
local function bind(slots)
    bound = nil
    setVisible(false)
    for i=5,1,-1 do
        buttons[i] = buttons[i] or make(i)
        local b, a = buttons[i], slots[i]
        local action = i == 5 and stop or (a and "cast "..a.name or nil)
        local accepted = b.frame:EventMacroSet(Event.UI.Input.Mouse.Left.Click, action)
        if accepted == false then return false end
        b.label:SetText(i == 5 and "Stop" or (a and (i.."  "..a.name) or ""))
    end
    bound = slots
    return true
end

function taxi.sync(s, shown)
    local safe = Inspect.System.Secure() == false
    if not s or not shown then
        if visible and safe then setVisible(false) end
        return false
    end
    -- Buffs and mentoring can change damage estimates or cast time without
    -- changing the learned abilities. Keep the actual bound order under lock.
    if not safe and bound then
        -- Compare against every currently eligible ability. A ranking
        -- change can displace a valid bound attack from the top four.
        local available, stable = s.eligible, {}
        for i,v in ipairs(bound) do
            if not available[v.id] or available[v.id].name ~= v.name then return false end
            stable[i] = available[v.id]
        end
        s.slots = stable
    end
    local matches = bound and #s.slots == #bound
    for i,v in ipairs(s.slots) do
        if not matches or v.id ~= bound[i].id or v.name ~= bound[i].name then
            matches = false
            break
        end
    end
    if not matches and (not safe or not bind(s.slots)) then return false end
    local q = s.quest or s.personal
    local want = q~=nil and not q.complete and #s.slots>0 and s.objective~=nil
        and (taxi.killSubject(s.objective)~=nil or taxi.targetReason(s,s.target)~=nil)
    if want ~= visible and safe then setVisible(want) end
    return want and visible
end
