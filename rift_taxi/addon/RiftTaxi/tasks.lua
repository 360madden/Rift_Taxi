-- Resolve English IA instructions from one current sample. planTask reads
-- only the quest bag when a hand-in requires it. No item IDs, bag contents
-- or orders survive a sample. The only state retained is a per-quest set of
-- attempted unit IDs, kept in memory so a slow server cannot cause spam.
local _, taxi = ...
local pickups={collect=true,gather=true,find=true,fetch=true,retrieve=true,
    obtain=true,harvest=true,steal=true,recover=true,take=true,loot=true}
local deliveries={bring=true,deliver=true,give=true,["return"]=true}
local operations={light=true,ignite=true,disable=true,repair=true,cleanse=true,disarm=true,
    sabotage=true,close=true,open=true,search=true,examine=true,inspect=true,read=true,
    touch=true,seal=true,extinguish=true,unlock=true,restore=true,attune=true,charge=true,
    purify=true,interact=true,aid=true,revive=true,disrupt=true}
local containers={chest=true,chests=true,crate=true,crates=true,cache=true,caches=true,
    barrel=true,barrels=true,box=true,boxes=true,sack=true,sacks=true,container=true,containers=true}
local articles={a=true,an=true,the=true}
local location={at=true,["in"]=true,near=true,by=true,around=true,inside=true,outside=true,
    within=true,along=true,across=true,throughout=true}
local function noun(phrase)
    if not phrase then return end
    local name={}
    for token in phrase:gmatch("%S+") do
        if location[token] then break end
        if token=="and" or token=="or" or token=="to" or token=="from"
            or token=="using" or token=="with" or token=="on" or token=="for" then return end
        if #name>0 or not (articles[token] or token:match("^%d+$")) then name[#name+1]=token end
    end
    local n=table.concat(name," ")
    if #n>=3 and #n<=64 and not n:match("players?$") then return n end
end

-- Quest inventory is a separate slot specifier. Never fall back to
-- Inspect.Item.List(nil), which would inspect unrelated belongings.
-- Read all slots in one batch and aggregate only identical item types.
-- Any incomplete, duplicated or contradictory row invalidates the count.
local function quantity(item)
    local spec=Utility.Item.Slot.Quest()
    if not spec then return end
    local slots=Inspect.Item.List(spec)
    if type(slots)~="table" then return end
    local ids,size={},0
    for _,id in pairs(slots) do
        size=size+1
        if size>128 then return end
        if id~=false then
            if type(id)~="string" or id=="" or ids[id] then return end
            ids[id]=true
        end
    end
    if not next(ids) then return 0 end
    local details=Inspect.Item.Detail(ids)
    if type(details)~="table" then return end
    local total,kind=0,nil
    for id in pairs(ids) do
        local row=details[id]
        if type(row)~="table" or row.id~=id or type(row.name)~="string" then return end
        if taxi.exactSubject(item,row.name) then
            local stack=row.stack
            if stack==nil then stack=1 end
            if type(row.type)~="string" or row.type=="" or (kind and kind~=row.type)
                or type(stack)~="number" or stack<1 or stack>65535 or stack%1~=0 then return end
            kind,total=row.type,total+stack
        end
    end
    return total
end

-- A delivery verb alone never authorizes collecting an arbitrary object.
-- A compound instruction can switch its destination with no tracker change.
-- The tracker count for that instruction often measures deliveries, not items.
local function fetch(o,verb,tail)
    local item,recipient
    if deliveries[verb] then
        item,recipient=tail:match("^(.+) to (.+)$")
        if not item then return end
    else
        local first,action,rest=tail:match("^(.+) and (%a+) (.+)$")
        if deliveries[action] then
            local pronoun,where=rest:match("^(%a+) to (.+)$")
            if pronoun~="it" and pronoun~="them" then return end
            item,recipient=first,where
        else
            item=tail
        end
    end
    local goods,source=item:match("^(.+) from (.+)$")
    local hunted
    if not source then
        local what,how,whom=item:match("^(.+) by (%a+) (.+)$")
        if how=="defeating" or how=="killing" or how=="slaying" then
            goods,source,hunted=what,whom,true
        end
    end
    local name=noun(goods or item)
    if not name then return end
    if recipient then
        local npc=noun(recipient)
        if not npc then return end
        local required=tonumber(item:match("^(%d+) ")) or o.count or 1
        if type(required)~="number" or required<1 or required>65535 or required%1~=0 then return end
        local ok,have=pcall(quantity,name)
        if not ok or not have then return {mode="unverified_bag"} end
        if have>=required then return {mode="deliver",subject=npc} end
        if deliveries[verb] then
            -- A hand-in can be the only instruction. Continue looking
            -- for the exact supplies, never the recipient, until stocked.
            return {mode="need_items",supply=name}
        end
    end
    if source then
        local unit=noun(source)
        if not unit then return end
        local container=containers[unit:match("%a+$")]
        return {mode=container and "container" or "drop",subject=unit,
            giver=not hunted and (verb=="retrieve" or verb=="obtain" or verb=="fetch" or verb=="take")}
    end
    return {mode="collect",subject=name,corpse=verb=="loot"}
end

function taxi.planTask(s)
    if not s.quest or s.quest.domain~="instant" or not s.objective then return end
    local o=s.objective
    local text=taxi.label(o):gsub("^pick up ","collect "):gsub("^interact with ","interact ")
    local verb,tail=text:match("^(%a+) (.+)$")
    if not tail then return end
    -- The existing water-barrel instruction names an implement in the
    -- world. It is neither a cast nor an attack against the bonfire.
    if taxi.interactSubject(o) and verb=="douse" then return end
    local tool,unit
    if verb=="use" then
        tool,unit=tail:match("^(.+) on (.+)$")
    elseif taxi.destructible(o) or operations[verb] or verb=="free" or verb=="rescue" then
        unit,tool=tail:match("^(.+) using (.+)$")
        if not tool then unit,tool=tail:match("^(.+) with (.+)$") end
    end
    if tool then
        local subject,implement=noun(unit),noun(tool)
        local grant=subject and implement and taxi.targetGrant(s,implement,subject,verb)
        if not grant then return {mode="need_tool"} end
        return {mode="use",subject=subject,grant=grant}
    end
    if pickups[verb] or deliveries[verb] then return fetch(o,verb,tail) end
    if operations[verb] then
        local subject=noun(tail)
        if subject then return {mode="operate",subject=subject} end
    end
    if taxi.killSubject(o) then
        local source,action,goods=tail:match("^(.+) to (%a+) (.+)$")
        if not action then source,action,goods=tail:match("^(.+) and (%a+) (.+)$") end
        if pickups[action] and noun(source) and noun(goods) then
            return {mode="drop",subject=noun(source)}
        end
    end
end

-- Calls to the secure buttons are attempts. Do not infer collection,
-- hand-in, rescue, or any other credit from the click. A later stage may
-- legitimately refer to the same unit again, including under the same index.
local function attempts(s)
    local c=s.contribution
    if not c then return end
    c.attempts=c.attempts or {}
    local key=tostring(s.index).."/"..taxi.label(s.objective)
    c.attempts[key]=c.attempts[key] or {}
    return c.attempts[key]
end

function taxi.noteInteraction()
    local s=taxi.current
    if not (taxi.linkEpoch and s and s.quest and s.contribution and s.objective
        and s.target and s.interaction and ((taxi.hover==8 and s.canInteract)
            or (taxi.hover==10 and s.grantReady))) then return end
    attempts(s)[s.target.id]=true
    s.canInteract,s.grantReady=false,false
end

-- Some props lack health fields entirely. Never convert a dead unit,
-- incomplete NPC, area marker or a map point alone into an interaction.
-- Require a named, fully visible, neutral unit at a tight objective
-- indicator with a known floor. Range is checked separately on selection.
local function markedProp(o,t)
    if t.health~=nil or t.healthMax~=nil or t.relation or t.loot or t.tagged
        or type(t.coordX)~="number" or type(t.coordY)~="number" or type(t.coordZ)~="number"
        or type(o.indicator)~="table" then return false end
    for _,m in pairs(o.indicator) do
        if type(m)=="table" and type(m.x)=="number" and type(m.y)=="number"
            and type(m.z)=="number" and m.y~=0 and type(m.radius)=="number"
            and m.radius>=0 and m.radius<=3
            and (m.x-t.coordX)^2+(m.y-t.coordY)^2+(m.z-t.coordZ)^2<=math.max(1,m.radius)^2 then
            return true
        end
    end
    return false
end

function taxi.taskSubject(job)
    return job.subject or job.supply
end

-- No family or prefix matching. Living drops require a hostile selection
-- in targetReason. A dead source requires the current character's actual
-- loot ID. A friendly recipient may not be an enemy, player or owned unit.
-- The returned mode is also used to validate the interaction on the link.
function taxi.interactTarget(s,t)
    local p=s.player
    if not s.quest or not s.objective or not t or not t.id or t.id==p.id or t.player
        or t.owner or t.pvp or t.offline or t.blocked or t.combat or p.combat
        or t.zone~=p.zone or t.availability~="full" or t.tagged=="other" then return end
    local job=s.task
    local subject,mode
    if job then
        subject,mode=taxi.taskSubject(job),job.supply and "collect" or job.mode
    else
        subject,mode=taxi.interactSubject(s.objective),"interact"
        if not subject and taxi.destructible(s.objective)
            and (t.relation=="friendly" or not t.health) then
            subject,mode=taxi.killSubject(s.objective),"operate"
        end
    end
    if not taxi.exactSubject(subject,t.name) then return end
    local used=attempts(s)
    if used and used[t.id] then return end
    if (mode=="drop" or (job and job.corpse)) and t.health==0 and t.loot==p.id
        and (not t.relation or t.relation=="hostile") then return "loot" end
    if mode=="drop" then
        if not job.giver or t.relation~="friendly" then return end
        mode="collect"
    end
    if mode=="deliver" and t.relation~="friendly" then return end
    if t.relation and t.relation~="friendly" and not (mode=="use" and t.relation=="hostile") then return end
    if type(t.health)=="number" and t.health>0 and t.health<math.huge then return mode end
    if (mode=="collect" or mode=="container" or mode=="operate") and markedProp(s.objective,t) then
        return "prop"
    end
end
