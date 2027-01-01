-- Resolve English IA instructions from one current sample. planTask reads
-- only the quest bag for hand-ins and tool pickups. No item IDs, bag contents
-- or orders survive a sample. Keep attempted unit IDs and a pending
-- placement pickup in memory only for this quest.
local _, taxi = ...
local pickups={collect=true,gather=true,find=true,fetch=true,retrieve=true,
    obtain=true,harvest=true,steal=true,recover=true,take=true,loot=true}
local deliveries={bring=true,deliver=true,give=true,["return"]=true}
-- Decoration uses the named object rules, including its modifiers.
-- A "with" or "using" clause still requires a matching quest grant.
local operations={assemble=true,decorate=true,light=true,ignite=true,disable=true,repair=true,cleanse=true,disarm=true,
    sabotage=true,close=true,open=true,search=true,examine=true,inspect=true,read=true,
    touch=true,seal=true,extinguish=true,unlock=true,restore=true,attune=true,charge=true,
    purify=true,interact=true,aid=true,revive=true,disrupt=true}
local containers={chest=true,chests=true,crate=true,crates=true,cache=true,caches=true,
    barrel=true,barrels=true,box=true,boxes=true,sack=true,sacks=true,container=true,containers=true}
local articles={a=true,an=true,the=true}
local location={at=true,["in"]=true,near=true,by=true,around=true,inside=true,outside=true,
    within=true,along=true,across=true,throughout=true}
-- Trackers can show a result ("Pelts looted from Wolves") in place
-- of a command. Only convert explicit verbs for a known type of task.
local passive={collected="collect",gathered="gather",retrieved="retrieve",obtained="obtain",
    harvested="harvest",recovered="recover",looted="loot",stolen="steal",opened="open",
    assembled="assemble",decorated="decorate",repaired="repair",disabled="disable",cleansed="cleanse",extinguished="extinguish",
    disarmed="disarm",sabotaged="sabotage",sealed="seal",purified="purify",
    unlocked="unlock",activated="activate",released="release",rescued="rescue",freed="free"}
local function instruction(o)
    local text=taxi.label(o):gsub("^pick up ","collect "):gsub("^interact with ","interact ")
    -- Normalize step boundaries before separating a hunt, its pickup
    -- and the final destination. Preserve quantities and named sources.
    text=text:gsub(" and then "," and "):gsub(" then "," and ")
        :gsub(" and pick up "," and collect "):gsub(" to pick up "," to collect ")
    local verb,tail=text:match("^(%a+) (.+)$")
    if verb=="smash" and taxi.smashOpen(text) then
        return "open",tail:match("^open (.+)$"),true
    end
    if pickups[verb] or deliveries[verb] or operations[verb] or verb=="use"
        or taxi.interactSubject(o) or taxi.killSubject(o) then return verb,tail end
    local goods,result,source=text:match("^(.+) (%a+) from (.+)$")
    if pickups[passive[result]] then return passive[result],goods.." from "..source end
    local unit,action=text:match("^(.+) (%a+)$")
    if passive[action] then return passive[action],unit end
    return verb,tail
end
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

-- A purpose describes the beneficiary, not part of the object's name.
-- Parse only a complete "so [that] ... can ..." after the tool checks.
-- A second step or alternative makes the proposed shortcut ambiguous.
-- The survey still uses noun's normal length, location and player rules.
local function surveyObject(tail)
    if tail:match(" so$") then return end
    local object,purpose=tail:match("^(.-) so (.+)$")
    if not object then return tail end
    local actor,action=purpose:match("^(.-) can (%a.+)$")
    if not actor or actor=="that" or not actor:match("%a") then return end
    if action:find(" can ",1,true) or (" "..purpose.." "):find(" so ",1,true) then return end
    for word in tail:gmatch("%S+") do
        if word=="and" or word=="or" then return end
    end
    return object
end

local function sameItem(a,b)
    return taxi.exactSubject(a,b) or taxi.exactSubject(b,a)
end

-- A journal count may measure hand-ins. Use it as a fallback only for
-- one item. Require explicit, distinct quantities for a mixed shipment.
local function shipment(goods,count)
    local many=goods:find(" and ",1,true)
    local items={}
    for part in (goods.." and "):gmatch("(.-) and ") do
        local name=noun(part)
        local number=part:match("^(%d+) ") or part:match("^the (%d+) ")
        if not name or (many and not number) then return end
        local required=tonumber(number) or count or 1
        if type(required)~="number" or required<1 or required>65535 or required%1~=0 then return end
        for _,item in ipairs(items) do if sameItem(name,item.name) then return end end
        items[#items+1]={name=name,required=required,have=0}
    end
    if #items>0 then return items end
end

-- Quest inventory is a separate slot specifier. Never fall back to
-- Inspect.Item.List(nil), which would inspect unrelated belongings.
-- Read all slots in one batch and aggregate only identical item types.
-- Any incomplete, duplicated or contradictory row invalidates the count.
local function countSupplies(items)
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
    if not next(ids) then return true end
    local details=Inspect.Item.Detail(ids)
    if type(details)~="table" then return end
    for id in pairs(ids) do
        local row=details[id]
        if type(row)~="table" or row.id~=id or type(row.name)~="string" then return end
        local matched=false
        for _,item in ipairs(items) do
            if taxi.exactSubject(item.name,row.name) then
                if matched then return end
                matched=true
                local stack=row.stack
                if stack==nil then stack=1 end
                if type(row.type)~="string" or row.type=="" or (item.kind and item.kind~=row.type)
                    or type(stack)~="number" or stack<1 or stack>65535 or stack%1~=0 then return end
                item.kind,item.have=row.type,item.have+stack
            end
        end
    end
    return true
end

-- A delivery verb alone never authorizes collecting an arbitrary object.
-- A compound instruction can switch its destination with no tracker change.
-- The tracker count for that instruction often measures deliveries, not items.
local function fetch(o,verb,tail,sourceOnly,enemy)
    local item,recipient
    if deliveries[verb] then
        if sourceOnly then return end
        item,recipient=tail:match("^(.+) to (.+)$")
        if not item then return end
    else
        local first,action,rest=tail:match("^(.+) and (%a+) (.+)$")
        if deliveries[action] then
            if sourceOnly then return end
            local where=rest:match("^to (.+)$") or rest:match("^it to (.+)$")
                or rest:match("^them to (.+)$") or rest:match("^it back to (.+)$")
                or rest:match("^them back to (.+)$")
            if not where then return end
            item,recipient=first,where
        else
            item=tail
        end
    end
    local goods,source=item:match("^(.+) from (.+)$")
    local hunted
    if enemy then
        -- The leading kill supplied the source. Do not turn a second
        -- source into permission to fight or interact with either one.
        if source or item:find(" by ",1,true) then return end
        goods,source,hunted=item,enemy,true
    elseif not source then
        local what,how,whom=item:match("^(.+) by (%a+) (.+)$")
        if how=="defeating" or how=="killing" or how=="slaying" then
            goods,source,hunted=what,whom,true
        end
    end
    local name
    if recipient then
        local npc=noun(recipient)
        local items=shipment(goods or item,o.count)
        if not npc or not items or (source and #items>1) then return end
        local ok,known=pcall(countSupplies,items)
        if not ok or not known then return {mode="unverified_bag"} end
        for _,line in ipairs(items) do
            if line.have<line.required then name=line.name break end
        end
        if not name then return {mode="deliver",subject=npc} end
        if deliveries[verb] and not source then
            -- A hand-in can be the only instruction. Continue looking
            -- for the exact supplies, never the recipient, until stocked.
            return {mode="need_items",supply=name}
        end
    else
        name=noun(goods or item)
        if not name then return end
    end
    if source then
        local unit=noun(source)
        if not unit then return end
        local container=not hunted and containers[unit:match("%a+$")]
        if deliveries[verb] and not container and not hunted then
            -- "Bring ... from ..." may name a supplier. A delivery
            -- does not by itself license attacking the named source.
            return {mode="collect",subject=unit,item=name,friendly=true}
        end
        return {mode=container and "container" or "drop",subject=unit,item=name,
            giver=not hunted and (verb=="retrieve" or verb=="obtain" or verb=="fetch" or verb=="take")}
    end
    return {mode="collect",subject=name,item=name,corpse=verb=="loot"}
end

local function acquisition(o,verb,tail,sourceOnly)
    if pickups[verb] or deliveries[verb] then return fetch(o,verb,tail,sourceOnly) end
    local enemy=taxi.killSubject(o)
    if enemy then
        -- Reuse the inventory and recipient checks for a single journal
        -- row such as "Kill wolves to loot 2 pelts and return them to
        -- Tara". Match the first pickup before the later "to Tara".
        local source,action,goods=tail:match("^(.-) to (%a+) (.+)$")
        if not pickups[action] then source,action,goods=tail:match("^(.-) and (%a+) (.+)$") end
        if pickups[action] then
            local plan=noun(source)==enemy and fetch(o,action,goods,sourceOnly,enemy)
            if plan then return plan end
            -- An ambiguous acquisition must not fall back to a plain
            -- kill or an unobserved partial-name search.
            if not sourceOnly then return {mode="need_items"} end
        end
    end
end

local function attempts(s,readOnly)
    local c=s.contribution
    if not c then return end
    local key=tostring(s.index).."/"..taxi.label(s.objective)
    -- Passive classification can see a spent ID but must not create
    -- history, even when a speculative prop later fails qualification.
    if readOnly then return c.attempts and c.attempts[key] end
    c.attempts=c.attempts or {}
    c.attempts[key]=c.attempts[key] or {}
    return c.attempts[key]
end

-- An automatic drop may land before a targeting ability is granted.
-- A verified copy can veto another pickup, never authorize a cast. A
-- spell-only pickup can still work without any inventory observation.
local function carryingTool(name)
    local item={name=name,have=0}
    local ok,known=pcall(countSupplies,{item})
    return ok and known and item.have>0
end

local function toolTask(s,implement,unit,verb,source)
    local subject=noun(unit)
    if subject and implement then
        local grant,missing=taxi.targetGrant(s,implement,subject,verb)
        if grant then
            return {mode="use",subject=subject,grant=grant,friendly=verb=="thaw"}
        end
        if missing then
            if not source then return {mode="need_tool",implement=implement} end
            -- One pickup can precede the grant by several samples. A
            -- second matching chest is not a reason to collect twice.
            local used=attempts(s)
            if used and not next(used) and not carryingTool(implement) then return source end
        end
    end
    return {mode="need_tool"}
end

-- Called only from a validated placement click. A compound instruction
-- can still need a separate, named pickup at the point just attempted.
-- Neither that attempt nor a later group tick proves a personal pickup.
function taxi.awaitPickup(s)
    local o=s.objective
    local label=taxi.label(o)
    local items=label:match(" and pick up (.+)$") or label:match(" and collect (.+)$")
    local name=items and noun(items:gsub("^any ",""):gsub(" found$",""))
    if name and type(o.countDone)=="number" and type(o.count)=="number" and o.countDone<o.count then
        s.contribution.pendingPickup={index=s.index,label=label,done=o.countDone,count=o.count,
            name=name,point=s.site,role=s.player.role}
    end
end

-- Unlinked survey uses only the instruction and the existing source-only
-- parser. Never consume a pending pickup, inspect inventory or resolve a
-- grant for a passive survey. All ordinary callers omit this argument.
function taxi.planTask(s,observeOnly)
    if not s.quest or s.quest.domain~="instant" or not s.objective then return end
    local o=s.objective
    local pending=s.contribution and s.contribution.pendingPickup
    if pending and not observeOnly then
        if s.beforeQuest and pending.role==s.player.role and pending.index==s.index
            and pending.label==taxi.label(o) and pending.done==o.countDone and pending.count==o.count then
            return {mode="collect",subject=pending.name,pickupAt=pending.point}
        end
        s.contribution.pendingPickup=nil
    end
    if taxi.riftDefense(o) then return end
    local verb,tail,propOnly=instruction(o)
    if not tail then return end
    -- The existing water-barrel instruction names an implement in the
    -- world. It is neither a cast nor an attack against the bonfire.
    if taxi.interactSubject(o) and verb=="douse" then return end
    local tool,unit,action
    -- "Deliver Wassail to thaw out Frozen Guards" states a purpose,
    -- not a shipment of eight items to an NPC named "thaw out ...".
    -- Require the complete phrasal verb. Ordinary deliveries still
    -- require the named recipient and verified personal bag counts.
    if verb=="deliver" or verb=="use" then
        tool,unit=tail:match("^(.+) to thaw out (.+)$")
        if tool then
            if observeOnly then return {mode="need_tool"} end
            return toolTask(s,noun(tool),unit,"thaw")
        end
    end
    if pickups[verb] or taxi.killSubject(o) then
        local first,use=tail:match("^(.+) and use it (.+)$")
        if use then
            local source=acquisition(o,verb,first,true)
            if observeOnly then return source or {mode="need_tool"} end
            unit=use:match("^on (.+)$")
            if not unit then action,unit=use:match("^to (%a+) (.+)$") end
            return toolTask(s,source and source.item,unit,action or "use",source)
        end
    end
    if verb=="use" then
        tool,unit=tail:match("^(.+) on (.+)$")
        if not tool then tool,action,unit=tail:match("^(.+) to (%a+) (.+)$") end
    elseif taxi.destructible(o) or operations[verb] or verb=="free" or verb=="rescue" then
        unit,tool=tail:match("^(.+) using (.+)$")
        if not tool then unit,tool=tail:match("^(.+) with (.+)$") end
    end
    if tool then
        if observeOnly then return {mode="need_tool"} end
        return toolTask(s,noun(tool),unit,action or verb)
    end
    if operations[verb] or (not taxi.interactSubject(o)
        and (verb=="release" or verb=="activate" or verb=="rescue" or verb=="free")) then
        -- Do not change active resolution or shorten the saved label.
        local name=tail
        if observeOnly then name=surveyObject(tail) end
        local subject=noun(name)
        if subject then return {mode="operate",subject=subject,propOnly=propOnly} end
    end
    return acquisition(o,verb,tail,observeOnly)
end

-- A sparse journal can list a hand-in or tool use before its source.
-- Follow only one open acquisition for that missing item. Retain its
-- real index, marker and counters. Reconsider the requirement on the
-- next sample. Scanning other rows must not inspect the bag again.
function taxi.resolveTask(s)
    s.task=taxi.planTask(s)
    local needed=s.task and (s.task.supply or s.task.implement)
    if not needed then return end
    local source,index,plan
    for i,o in pairs(s.quest.objective or {}) do
        if i~=s.index and taxi.objectiveOpen(o) then
            local verb,tail=instruction(o)
            local job=tail and acquisition(o,verb,tail,true)
            if job and sameItem(needed,job.item) then
                if source then return end
                source,index,plan=o,i,job
            end
        end
    end
    if source then
        if s.task.implement then
            local used=attempts({contribution=s.contribution,index=index,objective=source})
            if not used or next(used) or carryingTool(needed) then return end
        end
        s.objective,s.index,s.task=source,index,plan
    end
end

-- Calls to the secure buttons are attempts. Do not infer collection,
-- hand-in, rescue, or any other credit from the click. A later stage may
-- legitimately refer to the same unit again, including under the same index.
function taxi.noteInteraction()
    local s=taxi.current
    if not (taxi.linkEpoch and s and s.quest and s.contribution and s.objective
        and s.target and s.interaction and ((taxi.hover==8 and s.canInteract)
            or (taxi.hover==10 and s.grantReady))) then return end
    attempts(s)[s.target.id]=true
    -- The controller already waits one second after a use. Defer the
    -- next batch scan within that interval until the journal updates.
    -- Scanning immediately just sees the spent target and can leave
    -- an empty cache exactly when the next approach is ready to start.
    local o=s.objective
    if type(o.countDone)=="number" and type(o.count)=="number" and o.countDone<o.count then
        s.contribution.scanAfterUse={index=s.index,label=taxi.label(o),done=o.countDone,
            total=o.count,at=s.at,link=taxi.linkEpoch}
    end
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

-- In "Kegs of ...", only the head of the phrase changes number.
-- Keep both the modifiers and the contents intact. Restrict this
-- exception to props so it cannot widen a bounty or a bag match.
function taxi.propMatch(subject,name)
    local head,contents=subject:match("^(.-) of (.+)$")
    if head then
        if head=="keg" or head:match(" keg$") then return taxi.words(name)==subject end
        local prefix=head=="kegs" and "" or head:match("^(.* )kegs$")
        if prefix then
            local full=taxi.words(name)
            return full==subject or full==prefix.."keg of "..contents
        end
    end
    return taxi.exactSubject(subject,name)
end

-- No family or prefix matching. Living drops require a hostile selection
-- in targetReason. A dead source requires the current character's actual
-- loot ID. A friendly recipient may not be an enemy, player or owned unit.
-- The returned mode is also used to validate the interaction on the link.
function taxi.interactTarget(s,t,readOnly)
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
    if job and job.propOnly then
        if not taxi.propMatch(subject,t.name) or not markedProp(s.objective,t) then return end
    elseif not taxi.exactSubject(subject,t.name) then return end
    local site=job and job.pickupAt
    if site and not (type(t.coordX)=="number" and type(t.coordY)=="number"
        and type(t.coordZ)=="number"
        and (t.coordX-site.x)^2+(t.coordY-site.y)^2+(t.coordZ-site.z)^2<=9) then return end
    local used=attempts(s,readOnly)
    if used and used[t.id] then
        if readOnly then return nil,"spent" end
        return
    end
    if job and job.propOnly then return "prop" end
    if (mode=="drop" or (job and job.corpse)) and t.health==0 and t.loot==p.id
        and (not t.relation or t.relation=="hostile") then return "loot" end
    if mode=="drop" then
        if not job.giver or t.relation~="friendly" then return end
        mode="collect"
    end
    if (mode=="deliver" or (job and job.friendly)) and t.relation~="friendly" then return end
    if t.relation and t.relation~="friendly" and not (mode=="use" and t.relation=="hostile") then return end
    if type(t.health)=="number" and t.health>0 and t.health<math.huge then return mode end
    if (mode=="collect" or mode=="container" or mode=="operate") and markedProp(s.objective,t) then
        return "prop"
    end
end
