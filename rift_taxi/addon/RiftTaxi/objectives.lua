-- RIFT Taxi's English objective rules, used by the live journal, combat
-- guidance and direct damage accounting. No client calls, targeting, macro
-- construction or quest credit here. Match only an explicit combat goal.
local _, taxi = ...
local kills = {kill=true, defeat=true, slay=true, eliminate=true, destroy=true,
    vanquish=true, dispatch=true, smash=true, shatter=true, ["break"]=true}
local stop = {["in"]=true, at=true, on=true, near=true, from=true, by=true,
    around=true, inside=true, outside=true, within=true, along=true, across=true,
    throughout=true, during=true, ["while"]=true, using=true, with=true, before=true,
    ["for"]=true, ["and"]=true, ["or"]=true, ["then"]=true, to=true}
local articles = {the=true, a=true, an=true}
local young = {calf=true, cub=true, pup=true, hatchling=true, whelp=true}
local defense = {defend=true, protect=true, escort=true, survive=true, follow=true}

local function normalize(text)
    if type(text) ~= "string" then return "",0 end
    -- Each run of separators becomes one ASCII space. Drop at most
    -- one on each end instead of scanning the entire string again
    -- with a non-greedy pattern. This preserves apostrophes and digits.
    local s,gaps=text:lower():gsub("[^%w']+", " ")
    if s:byte(1)==32 then s,gaps=s:sub(2),gaps-1 end
    if s:byte(-1)==32 then s,gaps=s:sub(1,-2),gaps-1 end
    return s,gaps
end
-- Keep one return value for existing callers, including table and
-- multiple-assignment contexts that would retain the separator count.
local function words(text)
    return (normalize(text))
end
taxi.words=words

-- Keep progress counters out of target names and grant matching. Only a
-- complete fraction is presentation text. A required count is significant.
function taxi.label(obj)
    local s=obj and obj.description
    if type(s)~="string" then return "" end
    return words(s:gsub("^%s*%d+%s*/%s*%d+%s*[:%-]?%s*","")
        :gsub("%d+%s*/%s*%d+[%s%.%)]*$",""))
end

-- Remove counts and the location clause before matching. Do not promote
-- the object of "free", "protect" or "collect" to an enemy. For compound
-- requests we can safely recognize the first complete name only.
local function subjectFor(obj, verbs)
    if not obj or type(obj.description) ~= "string" then return end
    local verb, tail = taxi.label(obj):match("^(%a+) (.+)$")
    if not verbs[verb] then return end
    if verb=="talk" then tail=tail:match("^to (.+)$") end
    if verb=="speak" then tail=tail:match("^with (.+)$") or tail:match("^to (.+)$") end
    if not tail then return end
    local nouns = {}
    for token in tail:gmatch("%S+") do
        if stop[token] then break end
        if #nouns > 0 or not (articles[token] or token:match("^%d+$")) then
            nouns[#nouns+1] = token
        end
    end
    local subject = table.concat(nouns, " ")
    if #subject >= 3 then return subject end
end

local broken={destroy=true,smash=true,shatter=true,["break"]=true}
-- The two-word command describes opening a prop. Check the normalized
-- verb boundary before any combat, partial-name or damage decision. The
-- same noun after an ordinary "Smash" can still be a destructible.
function taxi.smashOpen(label)
    return label:sub(1,11)=="smash open " or label=="smash open"
end

function taxi.destructible(obj)
    local label=taxi.label(obj)
    if taxi.smashOpen(label) then return false end
    return broken[label:match("^%a+")] or label:match(" destroyed$")~=nil
end

function taxi.killSubject(obj)
    local label=taxi.label(obj)
    -- Some structures are attacked, others require the specified grant.
    -- Never drop an explicit tool clause and improvise an ordinary attack.
    if taxi.smashOpen(label) or label:find(" using ",1,true) or label:find(" with ",1,true) then return end
    -- Kingsward combines tracking and killing in one instruction. Only
    -- drop that exact prefix after excluding tool use. Keep the original
    -- journal label for objective identity and multi-row quest ordering.
    local hunt=label:match("^track and (kill .+)$")
    if hunt then return subjectFor({description=hunt},kills) end
    local nouns,verb=label:match("^(.+) (%a+)$")
    local passive={destroyed="destroy",slain="slay",killed="kill",defeated="defeat"}
    if passive[verb] and not kills[label:match("^%a+")] then
        return subjectFor({description=passive[verb].." "..nouns},kills)
    end
    return subjectFor(obj,kills)
end

-- Only verbs that can describe a direct NPC interaction. "Use the key
-- on X", "Buy X" and "Bring X to Y" require different actions.
local direct={free=true, rescue=true, release=true, activate=true,
    talk=true, speak=true, aid=true}
-- A dousing task names the fires first. Only look for the specific
-- implement when the journal actually calls for nearby water barrels.
-- An arbitrary "using ..." clause could name an item or spell instead.
local function dousingSubject(obj)
    if not obj or type(obj.description)~="string" then return end
    local label=obj.description:gsub("%d+%s*/%s*%d+%s*%.?%s*$","")
    local text=words(label):gsub(" using the nearby "," using nearby ")
    return text:match("^douse .+ using nearby (water barrels?)$")
end
function taxi.interactSubject(obj)
    return subjectFor(obj,direct) or dousingSubject(obj)
end

-- A placeable tool has an explicit verb and object. "Pick up" and "bring"
-- do not license casting a spell. Only the first noun phrase is relevant
-- even if the quest also describes a subsequent collection step.
local placement={place=true,plant=true,deploy=true}
function taxi.placeSubject(obj)
    return subjectFor(obj,placement)
end

function taxi.travelObjective(obj)
    local text=taxi.label(obj)
    return text:match("^travel to %a") or text:match("^go to %a")
        or text:match("^move to %a") or text:match("^reach %a")
        or text:match("^enter %a") or text:match("^head to %a") or text:match("^return to %a")
end

-- Irregular final words that occur in both item and creature names.
-- Keep every modifier. A leaf is not interchangeable with an oak leaf.
local irregular={wolves="wolf",elves="elf",calves="calf",leaves="leaf",loaves="loaf",
    knives="knife",thieves="thief",hooves="hoof",dwarves="dwarf",mice="mouse",teeth="tooth"}
local function irregularUnit(subject)
    -- In "Boxes of Decorations" the quantity modifies the container.
    -- Keep its entire contents phrase, including a plural ending, in
    -- both the discovery command and the actual unit comparison.
    local head,contents=subject:match("^(.-) of (.+)$")
    if head then
        local modifier=head=="boxes" and "" or head:match("^(.* )boxes$")
        if modifier then return modifier.."box of "..contents end
        if head=="box" or head:match(" box$") then return subject end
    end
    local prefix,last=subject:match("^(.* )(%a+)$")
    local noun=irregular[last or subject]
    if noun then return (prefix or "")..noun end
end

-- Only compare whole words. The extra family rule applies to a plural
-- request, with one prefix (Roaming Leatherback) or an age suffix
-- (Leatherback Calf). "Leatherback Hunter" is a different creature.
local function plural(subject, name)
    local known=irregularUnit(subject)
    if known then return known==name end
    return subject == name.."s"
        or (name:match("man$") and subject==name:sub(1,-3).."en")
        or (name:match("[^aeiou]y$") and subject == name:sub(1,-2).."ies")
        or (name:match("lf$") and subject == name:sub(1,-2).."ves")
        or ((name:match("[sxz]$") or name:match("[cs]h$")) and subject == name.."es")
end

-- Discovery only. A visible candidate always uses its actual spelling.
-- Test any suffix change against the same whole-word matcher used for
-- the real selection. A partial search never establishes eligibility.
function taxi.searchName(subject)
    local noun=irregularUnit(subject)
    if noun then return noun end
    if #subject<=4 or not subject:match("s$") or subject:match("ss$") then return subject end
    if subject:match("[^aeiou]ies$") then
        noun=subject:sub(1,-4).."y"
    elseif subject:match("[xz]es$") or subject:match("[cs]hes$") or subject:match("sses$") then
        noun=subject:sub(1,-3)
    else
        noun=subject:sub(1,-2)
    end
    return #noun>=3 and plural(subject,noun) and noun or subject
end

function taxi.exactSubject(subject,name)
    local unit=words(name)
    return subject and #unit>=3 and (subject==unit or plural(subject,unit)) or false
end

local function matches(subject,unit)
    if #unit < 3 then return false end
    if unit == subject or plural(subject, unit) then return true end
    local suffix, age = unit:match("^(.+) (%a+)$")
    if young[age] and plural(subject, suffix) then return true end
    local family = unit:match("^%a+ (.+)$")
    return family and #family >= 5 and plural(subject, family) or false
end

function taxi.matches(subject,name)
    if not subject then return false end
    return matches(subject,words(name))
end

-- "Kill X Y Creatures" describes a group. Require two full words and
-- one further noun on the actual NPC. Never search by either word alone.
function taxi.creatureFamily(subject)
    return subject and subject:match("^(%a%a%a+ %a%a%a+) creatures$")
end

local function familyMember(family,unit)
    return unit:match("^"..family.." %a%a%a+$")~=nil
end

function taxi.familyName(subject,name)
    local family=taxi.creatureFamily(subject)
    return family and familyMember(family,words(name))
end

-- A role can refer to several individually named opponents. Never
-- shorten it to a faction, search for a literal plural or infer a
-- roster from the incidental enemies between us and the objective.
function taxi.leaderGroup(subject)
    return subject and subject:match("^leaders of the (%a%a%a+ %a[%a ]+)$")
end

local function leader(group,unit)
    return unit=="leader of the "..group or unit==group.." leader"
end

function taxi.leaderName(subject,name)
    local group=taxi.leaderGroup(subject)
    return group and leader(group,words(name)) or false
end

-- Only the passive survey has a pre-resolved hunt plan. Normalize
-- each label once even for group objectives, using the same predicates
-- as direct matching. This function cannot establish eligibility.
function taxi.discoveryHuntName(plan,name)
    local unit,gaps=normalize(name)
    -- Count separators during the existing normalization. Singular
    -- forms preserve the word count. The longest accepted extension
    -- adds one prefix or one age suffix. Group and leader forms are
    -- no longer than the request. Keep this bound in sync with matches.
    if gaps>1 then
        if not plan.maxGaps then
            local _,n=plan.subject:gsub(" ","")
            plan.maxGaps=n+1
        end
        if gaps>plan.maxGaps then return false end
    end
    return matches(plan.subject,unit) or (plan.leaders and leader(plan.leaders,unit))
        or (plan.family and familyMember(plan.family,unit))
end

local function inObjectiveArea(s,t)
    local p=s.player
    if not (s.quest and s.quest.domain=="instant" and t.relation=="hostile"
            and t.zone==p.zone
            and type(p.coordX)=="number" and type(p.coordZ)=="number"
            and type(t.coordX)=="number" and type(t.coordZ)=="number"
            and type(t.coordY)=="number") then return false end
    -- Both actors have to be in the SAME current objective circle.
    -- Validate the real selection again, even after an exact-name macro.
    for _,m in pairs(s.objective.indicator or {}) do
        if type(m)=="table" and type(m.x)=="number" and type(m.z)=="number"
            and type(m.radius)=="number" and m.radius>0 and m.radius<255
            and (p.coordX-m.x)^2+(p.coordZ-m.z)^2<=m.radius^2
            and (t.coordX-m.x)^2+(t.coordZ-m.z)^2<=m.radius^2 then return true end
    end
    return false
end

-- An elemental rift is a combat event. Its name is not an instruction
-- to interact with a similarly named unit or attack every unit nearby.
local planes={air=true,earth=true,fire=true,water=true,life=true,death=true}
function taxi.riftDefense(o)
    local text=taxi.label(o):gsub("^close an? ","close "):gsub("^close the ","close ")
    if text:find(" using ",1,true) or text:find(" with ",1,true) then return false end
    local plane=text:match("^close (%a+) rifts?$") or text:match("^close (%a+) rifts? in .+")
    return planes[plane] or false
end

function taxi.defenseObjective(o)
    return o and (defense[words(o.description):match("^%a+")] or taxi.riftDefense(o)) or false
end

local escort={escort=true,follow=true}
function taxi.escortSubject(o)
    return subjectFor(o,escort)
end

-- Movement only. A guide can fight while waiting for the group. It
-- must be a living, friendly NPC with the full requested name, never a
-- family match, enemy, friendly player or an observed pet.
function taxi.escortTarget(s,t)
    local p=s.player
    return s.quest and s.objective and t and t.id and t.id~=p.id and not p.combat
        and t.zone==p.zone and t.availability=="full" and t.relation=="friendly"
        and not (t.player or t.owner or t.pvp or t.offline or t.blocked)
        and (t.health or 0)>0 and words(t.name)==taxi.escortSubject(s.objective)
end

-- Inspect.Unit.Detail specifies NO relation for a neutral unit. Require
-- full availability and explicit objective evidence in that case. Group
-- and self-defense exceptions can only apply to a hostile non-player.
function taxi.targetReason(s, t)
    local p = s.player
    if not t or not t.id or t.id == p.id or t.player or t.owner or t.pvp or t.offline
        or t.availability ~= "full" or t.blocked or (t.zone and t.zone ~= p.zone)
        or (t.relation ~= nil and t.relation ~= "hostile")
        or type(t.health) ~= "number" or not (t.health > 0 and t.health < math.huge)
        then return end
    -- A named objective often fights back. Preserve that stronger evidence
    -- and label unrelated defensive or assist suggestions separately.
    local subject=not s.task and taxi.killSubject(s.objective)
    local leaders=s.quest and taxi.leaderGroup(subject)
    if t.tagged ~= "other" then
        if s.task and s.task.mode=="drop" and t.relation=="hostile" and t.zone==p.zone
            and taxi.exactSubject(s.task.subject,t.name) then
            return "objective"
        elseif s.quest and (leaders or taxi.creatureFamily(subject)) then
            if (taxi.familyName(subject,t.name) or taxi.leaderName(subject,t.name))
                and inObjectiveArea(s,t) then return "objective" end
        elseif taxi.matches(subject, t.name) then
            return "objective"
        end
    end
    if not s.quest or not s.objective or t.relation~="hostile" or t~=s.target then return end
    if s.attacker then return "attacker" end
    -- Named bosses with no role in their name can be assisted only
    -- through current fighting-member evidence in the same circle.
    -- Personal defense above remains possible during the approach.
    if leaders and not inObjectiveArea(s,t) then return end
    if s.groupTarget and t.combat and t.tagged~="other" and (subject or taxi.defenseObjective(s.objective)) then
        return "assist"
    end
end

-- A journal may expose several independent goals with sparse integer or
-- opaque keys. Prefer a selected, eligible NPC among *open* objectives.
-- Keep deterministic order otherwise. A missing count on an interaction
-- is not evidence of completion.
local function earlier(i, j)
    if j == nil then return true end
    if type(i)=="number" then return type(j)~="number" or i<j end
    return type(j)~="number" and tostring(i)<tostring(j)
end

function taxi.objectiveOpen(o)
    return type(o)=="table" and not o.complete and not (type(o.count)=="number"
        and o.count>0 and type(o.countDone)=="number" and o.countDone>=o.count)
end

-- Only independent, plain bounties can share a visibility scan. Keep
-- the ordinary journal order for escorts, loot instructions, structures,
-- creature families and anything qualified by a place or a second verb.
local function bounty(o)
    local subject=taxi.killSubject(o)
    if not subject or taxi.destructible(o) or taxi.creatureFamily(subject)
        or taxi.leaderGroup(subject) then return end
    local verb,tail=taxi.label(o):match("^(%a+) (.+)$")
    if not kills[verb] then return end
    tail=tail:gsub("^%d+ ",""):gsub("^the ",""):gsub("^an? ","")
    if tail==subject then return subject end
end

function taxi.otherBounties(s)
    if not taxi.linkEpoch or not s.quest or s.quest.domain~="instant" or s.task
        or not bounty(s.objective) then return end
    local others
    for i,o in pairs(s.quest.objective or {}) do
        if i~=s.index and taxi.objectiveOpen(o) then
            local subject=bounty(o)
            if not subject then return end
            others=others or {}
            others[i]=subject
        end
    end
    return others
end

function taxi.openObjective(s,q)
    local chosen, index, matched
    for i,o in pairs(q.objective or {}) do
        if taxi.objectiveOpen(o) then
            -- Only compare the actual named goal here. An assist or an
            -- attacker does not select an unrelated journal entry.
            local match = taxi.targetReason({player=s.player,objective=o,quest=s.quest},s.target) == "objective"
            if not chosen or (match and not matched) or (match==matched and earlier(i,index)) then
                chosen, index, matched = o, i, match
            end
        end
    end
    return chosen, index, matched
end

-- RIFT identifies a personal quest with nil domain. A hand-tracked quest
-- takes priority over watching several. With no explicit track, selecting
-- an eligible NPC can start guidance for a unique watched goal. Keep the
-- same quest through the kill and handoff while it is still watched.
function taxi.personal(s,previous,turnedIn)
    local options={}
    for _,q in pairs(s.quests) do
        if q.id and q.name and not turnedIn[q.id] and q.domain==nil and not q.failed and (q.track or q.watch) then
            options[#options+1]=q
        end
    end
    table.sort(options,function(a,b)
        if a.name==b.name then return a.id<b.id end
        return a.name<b.name
    end)
    s.options=options
    -- Re-resolve the selected ID from the new journal. The button never
    -- stores a quest object between frames or modifies the game's watch list.
    for _,q in ipairs(options) do if q.id==s.choice then return q end end
    s.choice=nil
    local choice, priority, tied
    for _,q in ipairs(options) do
        local _,_,match = taxi.openObjective(s,q)
        local keep = previous and previous.watched==q.id
        local rank = q.track and (match and 4 or 3) or (match and not q.complete and 2) or (keep and 1)
        if rank and (not priority or rank>priority) then
            choice,priority,tied=q,rank,false
        elseif rank and rank==priority then tied=true end
    end
    if choice and not tied then
        if not choice.track then s.watched=choice.id end
        return choice
    end
end

-- Guide physical interactions using the client's verb and marker. Some
-- tasks have no exposed object or radius. Retain their full description
-- on the preceding line and never synthesize credit for getting close.
local cues={
    collect="Collect the marked items", gather="Gather the marked items",
    loot="Loot the required items", use="Use the indicated item or ability",
    sabotage="Sabotage the named object", recover="Recover the marked items",
    activate="Activate the marked object", light="Light the marked object",
    decorate="Decorate the named object", assemble="Assemble the named object",
    talk="Talk to the named NPC", speak="Speak to the named NPC",
    free="Free the marked captives", rescue="Rescue the marked captives",
    escort="Escort the group and stay close", follow="Follow the named guide",
    defend="Defend the marked area",
    protect="Protect the named objective", survive="Stay alive until the timer ends",
    travel="Travel to the next marker", go="Go to the next marker",
    move="Move to the named location", reach="Reach the named location",
    place="Place the quest tool at the indicated site", plant="Plant the quest item at the site",
    deploy="Deploy the quest tool at the indicated site",
    bring="Bring the items to the named NPC", ["return"]="Return to the named NPC"
}
function taxi.interaction(obj,mark)
    local text = taxi.label(obj)
    local verb = text:match("^%a+")
    local action=cues[verb] or "Follow the quest tracker"
    if taxi.smashOpen(text) then
        action=(text:find(" with ",1,true) or text:find(" using ",1,true))
            and "Use the specified quest tool" or "Smash open the named object"
    end
    if dousingSubject(obj) then action="Use the nearby water barrels" end
    if text:match("^learn about .+ from .+") then action=cues.talk end
    if mark and mark.radius and mark.radius>0 then
        if mark.distance>mark.radius then
            return string.format("Reach the marked area (%.0f to edge)",mark.distance-mark.radius)
        end
        return action.."    /    Inside marker radius"
    end
    return action
end
