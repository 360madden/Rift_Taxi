/* Private IA history viewer. All input comes from the bounded JSON block.
 * Render text literally, never insert HTML from receipts. Coordinates use
 * X and Z on the map and Y for height. No game commands, storage, file
 * access, remote fonts, map services or requests of any kind.
 */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const data = JSON.parse($("evidence").textContent);
  const {totals, runs, events, surveys=[], stages=[]} = data;
  const sections=["attempts","journal","surveys","stages"];
  const states = {stopped:"Stopped", transfer_only:"Transfer only", event_only:"Group event",
    replayed:"Replay passed", matched_steps:"Steps matched", matched_trip:"Trip matched"};
  const reasons = {completion:"Completion event", no_interaction:"No interaction target",
    stationary_facing:"Stationary facing", course_feedback:"Unreliable course feedback", grade:"Unsafe grade or fall",
    speed:"Unexpected speed", hover:"Hover unconfirmed", settling:"Movement did not settle", lost_zero:"Lost zero start",
    travel_prompt:"Travel prompt missing", travel_changed:"Travel prompt changed", travel_button:"Button unconfirmed",
    release_unconfirmed:"Release unconfirmed", foreground:"Window lost focus", deadline:"Time limit",
    target:"Target unavailable", stale:"Stale observation", no_progress:"No progress", other:"Other stop"};
  const labels = {route:"Player", departure:"Departure", landing:"Landing", admission:"Admission", finish:"Finish",
    stop:"Stop", objective:"Objective unit", nearby:"Nearby", attacker:"Attacker", assist:"Assist",
    interaction:"Interaction target", marker:"Area", verified_use:"Matched use", progress:"Counter change",
    hit:"Hit change", first:"First sample", last:"Last sample", lost:"Lost zero", action:"Before action",
    none:"No destination", history:"Earlier observer", saved:"At save", interruption:"Emergency stop",
    observed:"Observer", confirmed:"At group event", startObserver:"First survey sample", endObserver:"Last survey sample",
    observer:"Hint observer", selected:"Selected hint", missing_zone:"Missing zone", sample:"Scan sample",
    harvest:"Harvest clue", prop:"Prop clue",
    mapLead:"Historical lead", mapSight:"Distant sighting"};
  const colors = {harvest:"#b8ea77", prop:"#e6a4ff", route:"#7ce5cc", marker:"#f4c768", objective:"#81bfef", nearby:"#cccde0", attacker:"#ff887b",
    mapLead:"#e2bcff", mapSight:"#9adaff", observed:"#7ce5cc", confirmed:"#f0a4de", history:"#80bde8", saved:"#7ce5cc", interruption:"#ff887b", selected:"#edb6ff", missing_zone:"#ffb26c",
    startObserver:"#b4ea7a", endObserver:"#f2aeec", observer:"#8eeaff", sample:"#dbd5ff", assist:"#d3a7fa", interaction:"#c0ea70", verified_use:"#eeff97", progress:"#8eeaff", hit:"#fec9c6"};
  const yes = v => v == null ? "—" : v ? "Yes" : "No";
  const fmt = (v,n=2) => v == null ? "—" : Number(v).toFixed(n);
  const t = v => v == null ? "—" : fmt(v)+" s";
  const coords = p => p ? p.map(x => fmt(x)).join(" / ") : "—";
  const counter = (a,b) => a == null || b == null ? "—" : a+" / "+b;
  const when = sec => sec == null ? "Unknown date" : new Date(sec*1000).toISOString().slice(0,19).replace("T"," ")+" UTC";
  const words = x => (x || "").replaceAll("_"," ");
  const label = x => labels[x] || words(x);
  const title = c => c.name || (c.review==="transfer_only" ? "Transfer attempt" : "Unlabelled adventure");
  // A group can finish despite a personal denial. Zero recorded damage
  // cannot distinguish missed combat from a successful noncombat task.
  const hitLabels={direct:"Objective hits",other:"Unmatched hits only",none:"No hits recorded",legacy:"Hit type unknown"};
  const hitType=c=>!c.hits?"none":c.objectiveHits==null?"legacy":c.objectiveHits?"direct":"other";
  const stop = c => reasons[c.reason] || words(c.reason);
  const instruction = s => s?.label?.replaceAll("#/#","").trim();
  const group = r => colors[r] ? r : "route";
  const item = (tag, text, cn) => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (cn) el.className=cn;
    return el;
  };
  function button(text, handle, cn) {
    const el = item("button", text, cn);
    el.type="button"; el.onclick=handle;
    return el;
  }
  function options(el, choices) {
    el.replaceChildren(...choices.map(([k,v]) => new Option(v,String(k))));
  }
  function facts(el, entries) {
    el.replaceChildren();
    for (const [k,v] of entries) {
      const row = item("div");
      row.append(item("dt",k),item("dd",v ?? "—"));
      el.append(row);
    }
  }
  function metrics(el, entries, head=false) {
    el.replaceChildren();
    for (const [name,value] of entries) {
      const row = item("div"), parts = [item("span",name), item("b",value ?? "—")];
      row.append(...(head?parts.reverse():parts));
      el.append(row);
    }
  }

  // IDs refer to local import order. Never conflate two adventures
  // because their displayed titles happen to match.
  let isJournal=false, isSurvey=false, isStage=false, current=null, activeList=[], places=[], zone=null, tab="", page=0;
  let elapsed=0, focus=null, zoom=false, hidden=new Set(), chosen=null;
  function chooseMode(mode, id=null, sceneIndex=null) {
    isJournal=mode==="journal";
    isSurvey=mode==="surveys";
    isStage=mode==="stages";
    current=null;
    for (const k of sections) $(k).setAttribute("aria-pressed",mode===k);
    $("search").value="";
    $("search").placeholder=isSurvey?"Quest, place or NPC":isStage?"Quest, zone or NPC":"Search title, case or quest ID";
    const choices = isStage ? [["","All recorded stages"],["objective","Objective targeted"],["direct","Objective hits recorded"],
      ["attacker","Attacker targeted"],["assist","Assist targeted"],["confirmed","Group event recorded"],
      ["unit","Unit position saved"],["map","Map comparison"],["sighting","Distant sighting"],
      ["nomarker","No marker saved"],["shared","Marker in several observer zones"]]
      : isSurvey ? [["","All survey saves"],["missing","Names without a zone"],
      ["multi","Multiple areas"],["selected","Selected hints"],["health","Combat or zero health"],
      ...Object.entries(outcomes).filter(([k])=>surveys.some(r=>r.stages.some(s=>s.search===k)))]
      : isJournal ? [["","All journal events"],["linked","Linked to a case"],["unlinked","Unlinked events"],
          ...Object.entries(hitLabels).filter(([k])=>events.some(e=>hitType(e)===k))]
      : [["","All outcomes"],...Object.entries(states).filter(([k])=>runs.some(r=>r.review===k))
        .map(([k,v])=>[k,v+" ("+runs.filter(r=>r.review===k).length+")"]),
        ...Array.from(new Set(runs.filter(r=>!r.event).map(r=>r.reason))).map(k=>["."+k,
          (reasons[k] || words(k))+" ("+runs.filter(r=>r.reason===k).length+")"])];
    options($("filter"),choices);
    refresh(id,sceneIndex);
  }
  function refresh(id=null,sceneIndex=null) {
    const filter=$("filter").value, query=$("search").value.trim().toLowerCase();
    const list=isStage ? stages : isSurvey ? surveys : isJournal ? events : runs;
    activeList=list.filter(c=>{
      if (isStage) {
        if (filter==="shared") {
          if (!c.sharedMarkers.length) return false;
        } else if (filter==="nomarker" ? c.points.some(p=>p.marker) : filter && !c.points.some(p=>
          filter==="direct"?p.objectiveHits>0:filter==="unit"?p.unit:filter==="map"?p.map:
          filter==="sighting"?p.map?.sighting:p.role===filter||p.kind===filter)) return false;
        return !query || [c.name,c.label,c.quest,c.zone,c.public_id,"#"+c.id,...c.points.flatMap(p=>[p.name,p.map?.sighting?.name])]
          .join(" ").toLowerCase().includes(query);
      }
      if (isSurvey) return c.stages.length ? c.stages.some(s=>matchesScene(c,s))
        : !filter && ("#"+c.id+" "+(c.stop || "")).includes(query);
      const fields=[title(c), "#"+c.id, c.quest, c.zone, c.questTag, c.zoneTag, stop(c), c.firstStage?.label,
                    ...((c.stages || []).map(s=>s.label))];
      if (query && !fields.join(" ").toLowerCase().includes(query)) return false;
      if (!filter) return true;
      if (isJournal) return filter in hitLabels ? hitType(c)===filter : !!c.attempt===(filter==="linked");
      return filter.startsWith(".") ? c.reason===filter.slice(1) : c.review===filter;
    });
    $("listlabel").textContent=activeList.length+" of "+list.length+" in this copy";
    const target=activeList.find(c=>c.id===(id ?? current?.id)) || activeList[0];
    const view=$("visits");
    view.replaceChildren();
    for (const c of activeList) {
      const el=button("",()=>select(c),"visit");
      el.dataset.id=c.id;
      const name=item("b");
      const scene=isSurvey ? c.stages.find(s=>matchesScene(c,s)) : null;
      name.append(item("span","#"+c.id,"serial"),document.createTextNode(isSurvey
        ? (scene?sceneName(scene):"No saved stage") : title(c)));
      let extra;
      if (isStage) extra=c.samples+" sample"+(c.samples===1?"":"s")+" · "+c.zone;
      else if (isSurvey) extra=[scene?.region || scene?.context?.region, outcomes[scene?.search] || words(c.stop),
        c.copies>1?"Record "+c.study:""].filter(Boolean).join(" · ");
      else if (isJournal) extra=(c.attempt ? "Case "+c.attempt : "Unlinked")+" · "+hitLabels[hitType(c)];
      else extra=c.event ? states[c.review]+" · "+(c.observed.objectiveHits ?? "—")+" objective hits" : stop(c);
      el.append(name,item("span",extra)); view.append(el);
    }
    $("case").hidden=!target; $("blank").hidden=!!target;
    $("blankNote").textContent=list.length ? "Try another filter or clear the search." : "No evidence of this type was included in this copy.";
    if (target) {
      select(target,sceneIndex);
      const chosen=view.querySelector('[aria-current="true"]');
      if (chosen) {
        view.scrollTop=chosen.offsetTop-view.firstElementChild.offsetTop;
        view.scrollLeft=chosen.offsetLeft-view.firstElementChild.offsetLeft;
      }
    } else current=null;
  }
  function related(c) {
    const box=$("related");
    box.replaceChildren();
    if (isStage) {
      const linkedStages=new Set();
      for (const {otherStage:id,otherPoint} of c.sharedMarkers) {
        const peer=stages.find(stage=>stage.id===id);
        if (!peer?.points.some(p=>p.id===otherPoint)) {
          box.append(item("span","Stage #"+id+" · Point #"+otherPoint+" lies outside this export"));
        } else if (!linkedStages.has(id)) {
          box.append(button("Compare stage #"+id,()=>chooseMode("stages",id)));
          linkedStages.add(id);
        }
      }
      for (const r of surveys) r.stages.forEach((s,i)=>{
        if (sameSource(c,r,s)) {
          const suffix=r.stages.length>1?" · Scene "+(i+1):"";
          box.append(button("Open survey #"+r.id+suffix,()=>chooseMode("surveys",r.id,i)));
        }
      });
      return;
    }
    if (isSurvey) {
      const scene=c.stages[Number($("scene").value)];
      if (scene) for (const stage of stages) if (sameSource(stage,c,scene))
        box.append(button("Open stage #"+stage.id,()=>chooseMode("stages",stage.id)));
      const copies=surveys.filter(other=>other.id!==c.id && other.study===c.study);
      if (copies.length) box.append(item("span","Other saves of this record in this copy"));
      for (const r of copies) box.append(button("Save #"+r.id,()=>chooseMode("surveys",r.id)));
      return;
    }
    const linked=isJournal?c.attempt:c.journalEvent;
    if (linked) box.append(button((isJournal?"Open case #":"Open event #")+linked,()=>chooseMode(isJournal?"attempts":"journal",linked)));
    if (c.quest && c.zone) {
      const list=(isJournal?events:runs).filter(i=>i.id!==c.id && i.quest===c.quest && i.zone===c.zone);
      if (list.length) {
        box.append(item("span","Same quest and zone in this copy"));
        for(const i of list) box.append(button("#"+i.id+" · "+(isJournal?t(i.observedSeconds):stop(i)),()=>chooseMode(isJournal?"journal":"attempts",i.id)));
      }
    }
  }

  // Correlate only exact stages from the same saved bytes. Missing
  // sources on a paged export never justify a looser title match.
  function sameSource(stage,book,scene) {
    return ["quest","zone","slot","label","total"].every(k=>stage[k]===scene[k])
      && stage.surveySaves.includes(book.id);
  }

  function caseInfo(c) {
    const {observed:o,stats:s,stages,travel:tr,replay:r,sourceCounts:counts}=c;
    const first=stages[0], last=stages.at(-1), mark=stages.find(s=>s.firstMarker)?.firstMarker;
    $("eyebrow").textContent="Case "+c.id+"   ·   "+(c.build?"Build "+c.build:"Build unknown")+
      (c.utc?"   ·   "+when(c.utc):"");
    $("name").textContent=title(c);
    $("review").textContent=states[c.review];
    $("review").className=c.review.startsWith("matched")?"good":c.event?"":"warn";
    $("subtitle").textContent=stages.map(instruction).filter(Boolean).join("  /  ") ||
      (stages.length ? "Objective wording unavailable" : "No field observations");
    if (c.review==="transfer_only") {
      metrics($("stats"),[["Departure",counter(tr.departureDone,tr.departureTotal)],["Clicked",yes(tr.clicked)],
        ["Arrival",yes(tr.arrived)],["Landing",counter(tr.landingDone,tr.landingTotal)],["Field frames",0]]);
    } else {
      metrics($("stats"),[["Last observed",counter(last?.last,last?.total)],["Player hits",o.playerHits],
        ["Objective hits",o.objectiveHits],["Interactions",s.interactions],["Field time",t(c.seconds)]]);
    }
    $("finding").textContent=stop(c);
    const findings=[];
    if (c.review==="transfer_only") {
      findings.push("Travel ended before the field trial began.");
      if (!tr.arrived) findings.push("No landing was confirmed.");
      if (tr.lostZero) findings.push("The first recorded loss of zero was "+counter(tr.lostZero.done,tr.lostZero.total)+".");
    } else if (c.event) {
      if (c.review==="event_only") findings.push("The group quest ended. Full replay did not pass.");
      else if (c.review==="replayed") findings.push("Replay passed. The saved evidence does not establish all steps from a fresh start.");
      else if (c.review==="matched_steps") findings.push("All counted steps matched on replay. Full transfer evidence is absent.");
      else findings.push("The trip and all counted steps matched on replay. Physical play still needs independent evidence.");
      if (o.objectiveHits===0 && s.interactions===0) findings.push("No objective hits were observed.");
    } else {
      if (c.reason==="no_interaction" && !counts.interaction)
        findings.push("No interaction target appeared in "+c.frames+" frames.");
      if (last?.last>first?.done && first?.done!=null && first===last && o.objectiveHits===0 && s.interactions===0)
        findings.push("The group counter advanced without a recorded objective hit or interaction.");
      if (s.lateQuestEvent) findings.push("A later group event was excluded.");
      if (!findings.length) findings.push("The trial stopped before an in-run completion was confirmed.");
    }
    if (s.actions!=null && s.actions!==c.actions.length) findings.push("The saved action total differs from the release trace.");
    if (["playerHits","objectiveHits"].some(k=>s[k]!=null && o[k]!=null && s[k]!==o[k]))
      findings.push("The saved hit summary differs from the frame counters.");
    $("summary").textContent=findings.join(" ");
    const lines=[];
    if (first) lines.push(["Opening count",counter(first.done,first.total)]);
    if (tr) lines.push(["Travel release",tr.attempted?yes(tr.released):"No attempt"]);
    if (tr?.arrived) lines.push(["Landing count",counter(tr.landingDone,tr.landingTotal)]);
    if (c.frames) {
      lines.push(["Field release",yes(s.released)],["Observed travel",fmt(s.observedTravel)]);
      if (mark) lines.push(["Area XZ distance",fmt(mark.horizontal)],["Height change",mark.vertical==null?"—":(mark.vertical>0?"+":"")+fmt(mark.vertical)],["Area radius",mark.radius]);
      if (counts.marker) lines.push(["Area frames",counts.marker]);
      if (counts.attacker) lines.push(["Attacker frames",counts.attacker]);
      if (counts.objective) lines.push(["Objective units",o.distinctObjectiveTargets]);
      if (r.killStepsWithHits!=null) lines.push(["Kill steps on replay",counter(r.killStepsWithHits,r.firstTotal)]);
      if (r.interactionStepsMatched!=null) lines.push(["Use steps on replay",counter(r.interactionStepsMatched,r.interactionStepTotal)]);
    }
    facts($("facts"),lines);
    const info=[["Quest",c.quest],["Zone",c.zone],["Quest tag",c.questTag],["Zone tag",c.zoneTag],
      ["Logged frames",c.frames],["Reported actions",s.actions],["Released actions in trace",c.actions.length],
      ["Minimum health",c.minimumHealth==null?"—":c.minimumHealth+"%"],["First objective unit",t(c.firstSeen.objective)],
      ["First interaction target",t(c.firstSeen.interaction)],["On-disk add-on",c.development.addonOnDisk],
      ["Requested fresh start",yes(c.development.freshRequested)],["Policy digest",c.development.policySHA256]];
    if (s.playerHits!=null) info.push(["Player hits in original summary",s.playerHits],["Objective hits in original summary",s.objectiveHits]);
    for(const stage of stages) info.push(["Stage "+stage.index+" · "+(instruction(stage)||"Tag "+stage.tag),
        counter(stage.done,stage.total)+" → "+counter(stage.last,stage.total)]);
    facts($("meta"),info);
    places=c.locations.slice();
    if (tr?.lostZero) places.push({...tr.lostZero,role:"lost"});
    for (const p of c.progress) places.push({...p,role:"progress",xyz:p.feet,zoneTag:c.zoneTag});
    for (const h of c.hitChanges) places.push({...h,role:"hit",xyz:h.feet,zoneTag:c.zoneTag});
  }

  function journalInfo(c) {
    $("eyebrow").textContent="Journal event "+c.id+"   ·   "+when(c.serverTime);
    $("name").textContent=title(c);
    $("review").textContent="Group event"; $("review").className="";
    $("subtitle").textContent=c.lastStage?.label || c.firstStage?.label || "No objective stage saved";
    metrics($("stats"),[["Observed time",t(c.observedSeconds)],["Player hits",c.hits],["Objective hits",c.objectiveHits],
      ["Damage",c.damage],["Objective damage",c.objectiveDamage]]);
    $("finding").textContent=c.attempt?"Linked to case "+c.attempt:"No field link";
    const evidence={direct:"At least one hit matched an objective target.",
      other:"Taxi could not match any recorded hit to the objective.",
      none:"A noncombat contribution can have zero hits.",
      legacy:"This journal has no breakdown by target."};
    $("summary").textContent=evidence[hitType(c)]+" Personal credit remains unverified.";
    facts($("facts"),[["First count",counter(c.firstStage?.done,c.firstStage?.total)],
      ["Last count",counter(c.lastStage?.done,c.lastStage?.total)],["Event position",c.finishFeet?"Saved":"Unknown"],
      ["Hit evidence",hitLabels[hitType(c)]],
      ["Add-on",c.addonVersion]]);
    facts($("meta"),[["Quest",c.quest],["Zone",c.zone],["First instruction",c.firstStage?.label],
      ["Last instruction",c.lastStage?.label],["UTC",when(c.serverTime)]]);
    places=[];
    for (const [role,s] of [["first",c.firstStage],["last",c.lastStage]]) {
      if (!s) continue;
      function add(k,xyz,radius=null) { if (xyz) places.push({role:k,xyz,stage:role,zoneTag:c.zone,radius}); }
      add(role,s.feet); add("marker",s.marker?.slice(0,3),s.marker?.[3]);
      if (s.unit) add(s.unit.role,s.unit.xyz);
    }
    if (c.finishFeet) places.push({role:"finish",xyz:c.finishFeet,zoneTag:c.zone});
  }

  // Each survey is one source snapshot. Its retained scenes, unit ring
  // and much later journal save can have independent positions and clocks.
  const outcomes={no_subject:"No search subject",no_rows:"No rows returned",
    observed_match:"Subject observed",name_variant:"Name variant",variant_unchecked:"Variant unchecked",
    unverified_zone:"Zone unverified",selection_hint:"Selected hint",no_named_units:"No usable names",
    harvest_hint:"Possible harvest object",prop_hint:"Possible prop",
    no_candidate:"No match in sample",inconclusive:"Inconclusive"};
  const meters=v=>v==null?"—":fmt(v)+" m";
  const sceneName=s=>s.questName || s.context?.name || instruction(s) || s.quest;
  // A scene has one optional, private object sample. Keep the marker
  // and independent unit-zone status attached through map and search.
  const objects=s=>s?.prop || s?.harvest;
  // Preserve the saved indicator order used by earlier change rows.
  // Keep additional entry, late and hint markers even after a transfer.
  function circles(s) {
    const result=[...(s?.context?.areas || [])];
    for (const a of [...(s?.entryAreas || []),s?.marker,s?.observer?.last?.marker,
      ...(s?.examples || []).map(e=>e.marker),...(objects(s)?.examples || []).map(e=>e.marker)]) {
      if (a && !result.some(v=>v.every((x,i)=>x===a[i]))) result.push(a);
    }
    return result;
  }
  function matchesScene(c,s) {
    const filter=$("filter").value, query=$("search").value.trim().toLowerCase(), ctx=s.context;
    const health=!!c.interruption || ctx?.observer.health===0;
    const by={missing:s.detail?.namedNoZone>0,multi:circles(s).length>1,selected:s.selection?.hints>0,health};
    if (filter && !(by[filter] || filter===s.search)) return false;
    return !query || ["#"+c.id,s.quest,s.zone,s.public_id,s.label,ctx?.name,ctx?.region,
      ctx?.observer.location,s.region,s.questName,s.observer?.first.place,s.observer?.last?.place,s.search,outcomes[s.search],c.stop,...s.examples.map(p=>p.name),
      ...(objects(s)?.examples || []).map(p=>p.name),...c.samples.map(p=>p.name)].join(" ").toLowerCase().includes(query);
  }
  function areaOrder(c) {
    // A later approach can encounter the second indicator first. Reuse
    // numbers only when all available same-source sets agree exactly.
    // Otherwise give centers local labels without implying list order.
    const orders=c.points.filter(p=>p.map && !p.map.limited).map(p=>p.map.areas);
    for (const r of surveys) for (const scene of r.stages) {
      if ((scene.context || scene.entryAreas) && sameSource(c,r,scene)) orders.push(circles(scene));
    }
    if (!orders.length || orders.some(v=>JSON.stringify(v)!==JSON.stringify(orders[0]))) return [];
    return orders[0].map(v=>JSON.stringify(v));
  }

  function stageInfo(c) {
    const rows=c.points;
    $("eyebrow").textContent="Stage "+c.id+"   ·   "+c.zone+"   ·   Slot "+JSON.stringify(c.slot);
    $("name").textContent=c.name;
    $("review").textContent="Journal positions"; $("review").className="";
    $("subtitle").textContent=instruction(c);
    places=[];
    const markers=new Map(), order=areaOrder(c);
    const targets=new Set(), counts=[];
    function addCircle(m) {
      if (!m) return null;
      const k=JSON.stringify(m);
      if (!markers.has(k)) {
        const i=order.indexOf(k);
        const number=i>=0 && i===order.lastIndexOf(k) ? i+1 : "M"+(markers.size+1);
        markers.set(k,{role:"marker",xyz:m.slice(0,3),zoneTag:c.zone,radius:m[3],
          area:number,subject:String(number)});
      }
      return markers.get(k).area;
    }
    for (const p of rows) {
      // The same marker can recur as a different target becomes nearest.
      // Keep every observer sample and only one dot per full circle.
      for (const circle of p.map?.areas || []) addCircle(circle);
      addCircle(p.marker);
      const area=addCircle(p.map?.marker || p.marker);
      if (p.name) targets.add(p.name);
      if (p.done!=null) counts.push(p.done);
      const fields={zoneTag:c.zone,point:p.id,area,done:p.done,total:c.total,hits:p.hits,
        direct:p.objectiveHits,classification:p.role,target:p.name};
      if (p.feet) places.push({...fields,role:p.kind,xyz:p.feet,advice:p.map});
      if (p.unit) places.push({...fields,role:p.unit.role,xyz:p.unit.xyz});
      // A prior location and a fresh distant sighting have distinct
      // layers and neither is evidence of the unit targeted on this row.
      const lead=p.map?.lead, sight=p.map?.sighting;
      if (lead) places.push({zoneTag:c.zone,point:p.id,area,role:"mapLead",xyz:lead.xyz,subject:lead.source});
      if (sight) places.push({zoneTag:c.zone,point:p.id,area:addCircle(sight.marker),role:"mapSight",
        xyz:sight.xyz,subject:sight.name,range:sight.distance});
    }
    const suggested=rows.findLast(p=>p.map);
    if (suggested) markers.get(JSON.stringify(suggested.map.marker)).suggested=true;
    places.push(...markers.values());
    const units=rows.filter(p=>p.unit).length, direct=rows.filter(p=>p.objectiveHits>0).length;
    const sightings=rows.filter(p=>p.map?.sighting).length;
    metrics($("stats"),[["Samples in view",rows.length],["Journal saves",c.sources],
      ["Area centers",markers.size],sightings?["Distant sightings",sightings]:["Target names",targets.size],
      [sightings?"Target positions":"Unit positions",units]]);
    $("finding").textContent=suggested?"Area comparison":units?"Unit positions recorded":"Observer positions";
    const summary=["Observer points mark where the player stood."];
    const latestMap=suggested?.map;
    if (latestMap) {
      const ground={inside:"The observer was inside the circle.",high:"The sampled entry was over 24 m higher.",
        low:"The sampled entry was over 24 m lower.",band:"The terrain overlaps the height budget.",
        unknown:"The terrain check was inconclusive."};
      summary.push("Sample #"+suggested.id+" favoured area "+latestMap.choice+"/"+latestMap.count+
        " with "+meters(latestMap.edge)+" to the edge.",ground[latestMap.ground]);
      if (latestMap.limited) summary.push("Some circles could not be saved.");
      if (latestMap.reference) summary.push("Historical reports cover this area.");
      if (rows.some(p=>p.map?.lead)) summary.push("Historical leads are earlier locations.");
      if (sightings) summary.push("Distant sightings came from the same zone as the observer.");
    }
    const caution=$("stageCaution");
    caution.hidden=!markers.size;
    caution.className=c.sharedMarkers.length?"shared":"";
    caution.textContent=c.sharedMarkers.length
      ? "The same marker appears in another observer zone in one save. It may have appeared before travel. Check the other stage before using this location."
      : "The zone of the marker is unverified. It may have appeared before travel.";
    if (targets.size && !units && !sightings) summary.push("Target names have no recorded NPC coordinates here.");
    if (c.sources>1) summary.push("These saves can cover separate visits.");
    if (rows.length<c.samples) summary.push("Showing "+rows.length+" of "+c.samples+" samples.");
    $("summary").textContent=summary.join(" ");
    const low=Math.min(...counts), high=Math.max(...counts);
    const range=counts.length?(low===high?low:low+"–"+high)+" of "+(c.total??"—"):null;
    facts($("facts"),[["Observed counts",range],["Objective target rows",rows.filter(p=>p.role==="objective").length],
      ["Attacker rows",rows.filter(p=>p.role==="attacker").length],["Rows with objective hits",
       rows.some(p=>p.objectiveHits!=null)?direct:null],["Confirmation rows",rows.filter(p=>p.kind==="confirmed").length]]);
    facts($("meta"),[["Quest",c.quest],["Public prefix",c.public_id],["Observer zone",c.zone],
      ...c.sharedMarkers.map(m=>["Area "+markers.get(JSON.stringify(m.marker)).area+" also seen from",
        m.otherZone+" · Stage "+m.otherStage+" · Point "+m.otherPoint]),
      ["Objective key",JSON.stringify(c.slot)],["Samples in archive",c.samples],
      ["Older positions",c.beforePoint?"--stage "+c.id+" --before-point "+c.beforePoint:null]]);
  }

  // Compare the shapes of completed snapshots, never the identities of
  // their members. A comparison often revisits the same keys as its
  // baseline. Group equal outcomes within each lane instead of summing
  // those visits into an apparent population.
  function rosterFacts(s,lines) {
    if (!s.roster) return lines.push(["Roster counts","unavailable"]);
    if (!s.roster.length) return lines.push(["Roster","No list attempts"]);
    for (const [kind,title] of [["baseline","Baseline"],["comparison","Comparison"]]) {
      const results=new Map();
      for (const r of s.roster) {
        if (r.kind!==kind) continue;
        const n=r.player+r.strings+r.numeric+r.other;
        const text=r.state==="partial" ? "partial · "+n+" visited" : r.shape || r.state;
        results.set(text,(results.get(text) || 0)+1);
      }
      for (const [text,n] of results) lines.push([title,n+" × "+text]);
    }
    if (s.rosterLimited) lines.push(["Roster limit","Only the first 12 attempts"]);
  }

  function surveyInfo(c,index) {
    const k=c.cost, scenes=c.stages, ring=c.samples;
    // Scene slots can wrap. Preserve source slot order without claiming
    // it is chronological. The raw unit ring has a separate cursor.
    const choices=scenes.map((s,i)=>[i,"Scene "+(i+1)+" · "+sceneName(s)]);
    if (ring.length) choices.push([scenes.length,"Scan samples · "+ring.length]);
    const i=index ?? Math.max(0,scenes.findIndex(s=>matchesScene(c,s)));
    const s=scenes[i], ctx=s?.context, saved=ctx?.observer, info=s?.indicator;
    options($("scene"),choices);
    $("scene").value=String(i); $("scene").hidden=choices.length<2;
    $("eyebrow").textContent=["Survey save "+c.id,"Record "+c.study,s?.region||ctx?.region,
      s?.observer?.first.place || saved?.location]
      .filter(Boolean).join("   ·   ");
    $("name").textContent=s?sceneName(s):ring.length?"Retained scan samples":"No stage recorded";
    $("review").textContent=outcomes[s?.search] || words(c.stop) || "Legacy study";
    $("review").className=c.interruption || saved?.health===0 ? "warn":"";
    $("subtitle").textContent=s ? instruction(s) : "Independent samples from this survey";
    metrics($("stats"),[["Elapsed",t(k.elapsed)],["Unit lists",k.lists],["Sweeps",s?.sweeps],
      ["Rows",s?.rows ?? k.rows],["Usable names",s?.named]]);
    const interruptions={combat:"Combat interruption",player_down:"Player down",health_loss:"Health loss"};
    $("finding").textContent=c.interruption ? interruptions[c.stop]
      : saved?.health===0?"Zero health at save":objects(s)?.hints?outcomes[s.search]
      :s?.detail?.namedNoZone?"Missing unit zone"
      : outcomes[s?.search] || "Survey evidence";
    const notes=[];
    if (c.interruption) notes.push("The observer stopped after "+t(k.elapsed)+".");
    if (saved?.health===0) notes.push("The character had zero health at save time. This alone cannot date a death.");
    if (s?.detail?.namedNoZone) {
      const n=s.detail.namedNoZone;
      notes.push(n+" named "+(n===1?"reply lacked":"replies lacked")+" a zone."+
        (s.unzoned?" The survey counted "+(s.unzoned.limitedIDs?"at least ":"")+s.unzoned.distinctIDs+
          (s.unzoned.distinctIDs===1?" distinct ID.":" distinct IDs."):""));
    }
    if (s?.selection?.hints) notes.push("Selected hints are separate from unit list results.");
    const clues=objects(s), category=s?.prop?"prop":"harvest";
    if (clues?.hints) notes.push("A neutral object matched the "+category+" name inside a highlight. Its use and credit remain unverified.");
    if (s?.zoneRetry?.confirmed) notes.push("A fresh detail supplied a matching zone. Earlier omissions remain unknown.");
    if (s?.roster?.some(r=>r.numeric || r.other))
      notes.push("The scanner queues only string keys other than the observer’s own. It counts other key types separately.");
    if (s?.areasLimited) notes.push("The entry marker list is incomplete. The nearest center was recorded separately.");
    if (info?.changed) notes.push("The nearest marker changed during this scene.");
    if (s?.search==="observed_match") notes.push("A sampled name matched. Interaction and objective credit remain unverified.");
    else if (s) notes.push("The scan cannot establish that this area was empty.");
    else notes.push("Rows are retained separately from scenes. The two lists can wrap at different times.");
    $("summary").textContent=notes.join(" ");
    const areas=circles(s);
    const number=m=>m?areas.findIndex(a=>a.every((v,j)=>v===m[j]))+1||null:null;
    const areaNo=number(s?.marker);
    const lines=[["Stop",words(c.stop) || "Legacy"],["Saved count",counter(ctx?.done,s?.total)]];
    if (s) rosterFacts(s,lines);
    if (c.zoneEvents!=null) lines.push(["Zone events supported",yes(c.zoneEvents)]);
    if (s?.zoneRetry) lines.push(["Zone confirmed / queued",counter(s.zoneRetry.confirmed,s.zoneRetry.queued)]);
    if (clues) lines.push(["Extra IDs / hover checks",counter(clues.hover,clues.checks)],
      ["Zoned / "+category+" clues",counter(clues.zoned,clues.hints)]);
    if (clues?.bound!=null) lines.push(["Cursor IDs",counter(clues.bound,clues.checks)],
      ["On unit list",clues.listed],["No ID",clues.checks-clues.bound-clues.lookupErrors],
      ["Lookup errors",clues.lookupErrors]);
    if (s?.observer) {
      const {first,last,samples}=s.observer;
      lines.push(["Observer samples",samples],["First / last",t(first.elapsedMs/1000)+" / "+(last?t(last.elapsedMs/1000):"—")]);
    }
    if (s) lines.push(["First marker",areaNo ? "Area "+areaNo+" of "+areas.length : null],
      ["Horizontal distance",meters(info?.horizontal)],["Height difference",meters(info?.dy)]);
    if (s?.unzoned) lines.push(["Projected inside",s.unzoned.inside],["Name hints",s.unzoned.hints]);
    if (s?.selection) lines.push(["Listed / checks",counter(s.selection.listed,s.selection.checks)],
      ["Same name / requests",counter(s.selection.sameName,s.selection.requests)]);
    if (saved) lines.push(["Health at save",counter(saved.health,saved.healthMax)]);
    if (c.interruption?.previousHealth!=null)
      lines.push(["Previous health",counter(c.interruption.previousHealth,c.interruption.healthMax)]);
    if (c.interruption) lines.push(["Health at stop",counter(c.interruption.health,c.interruption.healthMax)]);
    facts($("facts"),lines);
    const timing=c.slice_targets?"p95 "+yes(c.slice_targets.p95)+" · p99 "+yes(c.slice_targets.p99):"Unresolved";
    facts($("meta"),[["Add-on",c.addonVersion],["Quest",s?.quest],["Public prefix",s?.public_id],["Zone",s?.zone],
      ["Objective slot",s?JSON.stringify(s.slot):null],["Search",s?.search],["Same book",c.copies+" save(s)"],
      ["Detail batches",k.batches],["Timed slices",k.timed],["Slice targets",timing],["Events supported",yes(c.events_supported)],
      ["Errors",k.errors],["Overflows",k.overflows],["Saved clock",t(c.savedAt)],["Journal SHA-256",c.sourceSHA256]]);

    // Project an unzoned unit only on its observer's map. Preserve the
    // uncertainty in the legend, the selected row and the coordinate bar.
    places=[];
    function point(role,xyz,subject,props={},zoneTag=s?.zone) {
      if (xyz && zoneTag) places.push({role,xyz,subject,zoneTag,...props});
    }
    if (s) {
      areas.forEach((a,i)=>point("marker",a.slice(0,3),String(i+1),{radius:a[3],area:i+1}));
      for (const p of ctx?.history || [])
        point("history",p.xyz,null,{area:p.area,done:p.done,total:s.total,hits:p.hits,direct:p.objectiveHits});
      if (s.observer) for (const [role,p] of [["startObserver",s.observer.first],["endObserver",s.observer.last]]) {
        if (p) point(role,p.xyz,p.place,{area:number(p.marker),elapsedMs:p.elapsedMs,ageMs:p.ageMs,
          done:p.done,total:s.total,hp:counter(p.health,p.healthMax)});
      }
      point("saved",saved?.xyz,null,{done:ctx?.done,total:s.total,hp:counter(saved?.health,saved?.healthMax)});
      for (const ex of clues?.examples || []) {
        point("observer",ex.observer,null);
        point(category,ex.xyz,ex.name+(ex.hover?" · mouseover":"")+(ex.zoneKnown?" · zone matched":" · zone unknown"),
          {area:number(ex.marker)});
      }
      for (const ex of s.examples) {
        point("observer",ex.observer,null);
        const status=ex.zone?"":" · zone unknown";
        point(ex.role,ex.xyz,ex.name+status);
      }
    } else {
      for (const p of ring) {
        point("sample",p.xyz,[p.name,words(p.reason)].filter(Boolean).join(" · "),{},p.zone);
        if (p.marker) point("marker",p.marker.slice(0,3),null,{radius:p.marker[3]},p.zone);
      }
    }
    if (c.interruption) point("interruption",c.interruption.xyz,null,{},c.interruption.zone);
    if (s && areas.length && (ctx || s.observer)) compareAreas(s,areas);
  }

  // The save and the first marker can be minutes apart. Recompute
  // every distance at the same origin, even when two radii overlap.
  function compareAreas(s,areas) {
    const ctx=s.context, select=$("origin");
    const origins=[["first","First survey sample",s.observer?.first.xyz],["last","Last survey sample",s.observer?.last?.xyz],
      ["saved","Saved position",ctx?.observer.xyz]].filter(v=>v[2]);
    options(select,origins);
    select.hidden=origins.length<2;
    $("comparisonTitle").textContent=select.hidden && origins.length ? "Areas from the "+origins[0][1].toLowerCase() : "Area distances";
    function measure() {
      const here=origins.find(v=>v[0]===select.value)?.[2];
      const head=item("thead"), body=item("tbody"), columns=item("tr");
      for (const h of ["Area","Projection","XZ","Height","Radius","Earlier"]) columns.append(item("th",h));
      head.append(columns);
      areas.forEach(([x,y,z,radius],i)=>{
        const tr=item("tr"), td=item("td"), marker=places[i];
        const key=ctx?.areaKeys[i] ?? (!ctx?s.entryKeys?.[i]:null);
        const pick=button("#"+(i+1),()=>inspect(marker),"pick");
        pick.title=key==null?"Locate area":"Locate indicator "+JSON.stringify(key)+" on the map";
        td.append(pick);
        const xz=here?Math.hypot(x-here[0],z-here[2]):null;
        const deltaY=y!=null && here?y-here[1]:null;
        const status=xz==null||!radius?"—":xz<=radius?"Inside":"Outside";
        tr.append(td,item("td",status,status.toLowerCase()),item("td",meters(xz)),item("td",meters(deltaY)),
          item("td",meters(radius)),item("td",ctx?.areaReview[i]?.historySamples ?? "—"));
        body.append(tr);
      });
      $("areas").replaceChildren(head,body);
    }
    // A comparison can share a map with later saves. Highlight the
    // observer actually used for the measurement, including a return
    // from another zone. An interruption still takes priority on open.
    function originPoint() {
      const role={first:"startObserver",last:"endObserver",saved:"saved"}[select.value];
      return places.find(p=>p.role===role);
    }
    select.onchange=()=>{
      measure();
      const p=originPoint();
      if (!p) return;
      focus=chosen=p; zone=p.zoneTag; zoom=false;
      hidden.delete(group(p.role)); layers(); table(true);
    };
    if (s.observer && !current.interruption) focus=originPoint() || null;
    measure();
    $("comparison").hidden=false;
  }

  // A single map always belongs to one zone. Never draw the teleport
  // leg, connect a NPC to the player route or infer unknown height.
  function select(c,index=null) {
    current=c; elapsed=c.seconds || 0; zoom=false; focus=null; chosen=null;
    for (const node of $("visits").children) node.setAttribute("aria-current",Number(node.dataset.id)===c.id);
    $("scene").hidden=true; $("comparison").hidden=true; $("stageCaution").hidden=true;
    $("surveyNote").hidden=!isSurvey; $("routeNote").hidden=isSurvey||isStage; $("stageNote").hidden=!isStage;
    if (isStage) stageInfo(c); else if (isSurvey) surveyInfo(c,index); else if (isJournal) journalInfo(c); else caseInfo(c);
    related(c);
    const ids=Array.from(new Set(places.map(p=>p.zoneTag)));
    zone=ids.includes(c.zoneTag) ? c.zoneTag : ids[0];
    options($("zone"),ids.map(z=>[z,isSurvey?z:z===c.zoneTag?"Field zone":places.some(p=>p.zoneTag===z&&p.role==="departure")?"Departure zone":"Other zone"]));
    $("zone").hidden=ids.length<2;
    $("timebox").hidden=isStage || isSurvey || isJournal || !c.seconds;
    $("seek").max=String(elapsed); $("seek").value=String(elapsed);
    hidden=new Set(["hit"]);
    const keys=isStage||isSurvey||isJournal?["positions"]:["positions","actions","progress","hits"];
    const counts=[places.length,c.actions?.length,c.progress?.length,c.hitChanges?.length];
    $("tabs").replaceChildren(...keys.map((k,i)=>button(
      ["Positions","Actions","Progress","Hits"][i]+"  "+counts[i],()=>chooseTab(k))));
    chooseTab("positions"); layers();
  }

  function layers() {
    $("zone").value=String(zone);
    const keys=Array.from(new Set(places.filter(p=>p.zoneTag===zone).map(p=>group(p.role))));
    $("layers").replaceChildren();
    for (const key of keys) {
      const control=item("input");
      control.type="checkbox"; control.checked=!hidden.has(key);
      control.style.accentColor={route:"#006857",marker:"#a2660c",attacker:"#b74535",progress:"#087b94",
        objective:"#175eac",interaction:"#668b1b",hit:"#a43a5e"}[key] || "#567282";
      control.onchange=()=>{
        if (control.checked) hidden.delete(key); else hidden.add(key);
        if (focus && hidden.has(group(focus.role))) focus=null;
        draw();
      };
      const option=item("label");
      option.append(control,document.createTextNode(label(key)));
      $("layers").append(option);
    }
    $("fit").hidden=keys.length<2 || !(isSurvey?keys.some(k=>["saved","startObserver"].includes(k)):keys.includes("route"));
    $("fit").textContent=zoom?"Fit area":isSurvey?"Focus observer":isJournal?"Focus player":"Focus route";
    draw();
  }
  function describe(p) {
    const role=label(p.role)+(p.subject!=null?" "+p.subject:"");
    const extra=[p.t!=null?t(p.t):"",p.radius!=null?"r "+p.radius:"",p.samples>1?p.samples+" frames":""].filter(Boolean);
    if (p.advice) extra.push("Edge "+meters(p.advice.edge),"Ground "+p.advice.ground);
    if (p.range!=null) extra.push("Range "+meters(p.range));
    if (p.elapsedMs!=null) extra.push(t(p.elapsedMs/1000),"sample age "+p.ageMs+" ms");
    $("location").textContent=[role,"XYZ  "+coords(p.xyz),...extra].join("   ·   ");
  }
  const svgNS="http://www.w3.org/2000/svg";
  function shape(root,kind,attrs,txt) {
    const el=document.createElementNS(svgNS,kind);
    for (const [k,v] of Object.entries(attrs)) el.setAttribute(k,String(v));
    if (txt!=null) el.textContent=txt;
    root.append(el); return el;
  }
  function nice(v) {
    const mag=10**Math.floor(Math.log10(v));
    return [1,2,5,10].find(n=>n*mag>=v)*mag;
  }
  function clock() {
    if (isJournal || !current?.seconds) return;
    $("seek").value=elapsed;
    $("time").textContent=t(elapsed);
    const last=current.actions.filter(a=>a.t<=elapsed).at(-1);
    const step=current.stages.filter(s=>s.start<=elapsed).at(-1);
    const counterAt=current.progress.filter(p=>p.stage===step?.index && p.t<=elapsed).at(-1);
    const parts=["Field clock",counter(counterAt?counterAt.done:step?.done,step?.total)];
    if (last) parts.push("Last release "+words(last.action)+" at "+t(last.t));
    $("instant").textContent=parts.join("   ·   ");
    $("previous").disabled=!current.actions.some(a=>a.t<elapsed);
    $("next").disabled=!current.actions.some(a=>a.t>elapsed);
    $("end").disabled=elapsed>=current.seconds;
  }
  function draw() {
    if (!current || $("case").hidden) return;
    clock();
    const svg=$("map"), w=svg.clientWidth, h=svg.clientHeight;
    if (!w || !h) return;
    svg.replaceChildren();
    svg.setAttribute("viewBox","0 0 "+w+" "+h);
    const all=places.filter(p=>p.zoneTag===zone && !hidden.has(group(p.role)));
    const shown=all.filter(p=>p.role==="verified_use" ? elapsed>=current.seconds : p.t==null || p.t<=elapsed);
    if (focus && focus.zoneTag===zone && !shown.includes(focus)) shown.push(focus);
    $("emptyMap").hidden=shown.length>0;
    if (!shown.length) {
      $("emptyMap").textContent=places.length?"No visible points at this time":"No coordinates saved for this event";
      $("location").textContent="No position inferred"; return;
    }
    // Keep the bounds stable as the field clock changes. Focus shows a
    // local view around the player's route, even on a stationary attempt.
    const fit=zoom ? all.filter(p=>isSurvey ? ["saved","observer","startObserver","endObserver",
      "selected","missing_zone","harvest","prop"].includes(p.role) : group(p.role)==="route" && p.role!=="departure") : all;
    let x0=Infinity,x1=-Infinity,z0=Infinity,z1=-Infinity;
    for (const p of fit.length?fit:shown) {
      const [x,,z]=p.xyz, r=p.role==="marker"?(p.radius||0):0;
      x0=Math.min(x0,x-r); x1=Math.max(x1,x+r); z0=Math.min(z0,z-r); z1=Math.max(z1,z+r);
    }
    const mx=(x0+x1)/2, mz=(z0+z1)/2;
    const scale=Math.min((Math.max(120,w)-88)/Math.max(12,x1-x0),(h-72)/Math.max(12,z1-z0));
    const X=x=>w/2+(x-mx)*scale, Z=z=>h/2+(z-mz)*scale;
    const at=p=>[X(p.xyz[0]),Z(p.xyz[2])], step=nice(80/scale);
    const minX=mx-w/2/scale, minZ=mz-h/2/scale;
    const grid=shape(svg,"g",{stroke:"#2d4951","stroke-width":1});
    for (let i=0;i<Math.ceil(w/(step*scale))+1;i++) {
      const x=(Math.ceil(minX/step)+i)*step, a=X(x);
      shape(grid,"line",{x1:a,y1:0,x2:a,y2:h});
      if (a>33 && a<w-22) shape(svg,"text",{x:a,y:15,"text-anchor":"middle"},x.toFixed(0));
    }
    for (let i=0;i<Math.ceil(h/(step*scale))+1;i++) {
      const z=(Math.ceil(minZ/step)+i)*step, b=Z(z);
      shape(grid,"line",{x1:0,y1:b,x2:w,y2:b});
      if (b>26 && b<h-18) shape(svg,"text",{x:6,y:b-4},z.toFixed(0));
    }
    shape(svg,"text",{x:7,y:15},"X →");
    shape(svg,"text",{x:7,y:h-9},"Z ↓");
    const span=step*scale;
    shape(svg,"path",{d:"M"+(w-14-span)+" "+(h-15)+"v5h"+span+"v-5",stroke:"#bcdad8",fill:"none"});
    shape(svg,"text",{x:w-14-span/2,y:h-20,"text-anchor":"middle"},step+(isSurvey||isStage?" m XZ":" XZ"));
    // Use a single circle per marker area, even after a temporary
    // defender replaced the same marker for several publications.
    const rings=new Set();
    for (const p of shown) if (p.role==="marker" && p.radius) {
      const [x,y]=at(p), k=[x,y,p.radius].join(",");
      if (rings.has(k)) continue;
      const ring=shape(svg,"circle",{cx:x,cy:y,r:p.radius*scale,fill:"#f2bf50","fill-opacity":p.suggested ? .18 : .09,
        stroke:colors.marker,"stroke-width":p.suggested?2.5:1.5,"stroke-dasharray":p.suggested?"11 3":"6 4"});
      if (p.suggested) ring.setAttribute("data-suggested","1");
      rings.add(k);
    }
    const route=shown.filter(p=>["admission","route","finish","stop"].includes(p.role));
    if (route.length>1) {
      const points=route.map(p=>at(p).join(",")).join(" ");
      for (const [width,stroke] of [[6,"#103038"],[3,colors.route]])
        shape(svg,"polyline",{points,fill:"none",stroke,"stroke-width":width,"stroke-linejoin":"round","stroke-linecap":"round"});
    }
    const latest=shown.findLast(p=>p.role==="observed"||p.role==="confirmed")||shown.find(p=>p.role==="interruption")||shown.find(p=>p.role==="endObserver")||shown.find(p=>p.role==="startObserver")||shown.find(p=>p.role==="saved")
      ||route.at(-1)||shown.filter(p=>group(p.role)==="route").at(-1)||shown.at(-1);
    const include=(a,b)=>a>=0 && a<=w && b>=0 && b<=h;
    const rendered=new Set(), dots=shape(svg,"g",{});
    for (const p of [...shown].reverse()) {
      const [x,y]=at(p), g=group(p.role), key=g+","+Math.round(x)+","+Math.round(y);
      if (!include(x,y) || rendered.has(key)) continue;
      rendered.add(key);
      const r=g==="route"&&p.role==="route"?2:g==="marker"?6:g==="progress"?5:4;
      const fill=colors[g] || colors.route;
      const attrs={fill,stroke:"#162f36","stroke-width":r>2?1.3:0,"data-hit":1};
      const d=g==="marker"||g==="progress"
        ? shape(dots,"rect",{x:x-r,y:y-r,width:r*2,height:r*2,transform:"rotate(45 "+x+" "+y+")",...attrs})
        : shape(dots,"circle",{cx:x,cy:y,r,...attrs});
      const hit=shape(dots,"circle",{cx:x,cy:y,r:Math.max(r,5),fill:"transparent","data-hit":1});
      for (const el of [d,hit]) {
        el.onpointerenter=()=>describe(p);
        el.onclick=()=>{ focus=p; draw(); };
      }
    }
    const highlight=focus||latest;
    const [px,py]=at(highlight);
    shape(svg,"circle",{cx:px,cy:py,r:9,fill:"none",stroke:"white","stroke-width":1.7,"pointer-events":"none"});
    const titles=[];
    function caption(p, text) {
      if (!p) return;
      const [x,y]=at(p);
      if (!include(x,y) || titles.some(([a,b])=>Math.abs(x-a)<97 && Math.abs(y-b)<36)) return;
      titles.push([x,y]);
      const left=x>w-103;
      shape(svg,"text",{x:x+(left?-10:10),y:y+(y>36?-12:22),class:"tag","text-anchor":left?"end":"start"},text);
    }
    const suggested=shown.find(p=>p.suggested);
    if (suggested && !focus) caption(suggested,"Area "+suggested.area);
    caption(highlight,highlight.role==="marker" && highlight.area ? "Area "+highlight.area : label(highlight.role));
    if (isSurvey || isStage) for (const p of shown) if (p.role==="marker" && p.area) caption(p,"Area "+p.area);
    if (route.length>1) caption(route[0],"Start");
    if (!isSurvey && !isStage) caption(shown.find(p=>p.role==="marker"),"Area center");
    for (const k of ["interaction","objective","attacker","verified_use"]) caption(shown.find(p=>p.role===k),label(k));
    describe(highlight);
    svg.onpointerleave=()=>describe(highlight);
  }

  // The table remains a complete local trace while the clock changes.
  // A row button seeks to its observation, preserving a role even when
  // several events occurred at precisely the same coordinate.
  function chooseTab(kind) {
    tab=kind; page=0; chosen=null;
    const names=["positions","actions","progress","hits"];
    [...$("tabs").children].forEach((el,i)=>el.setAttribute("aria-pressed",kind===names[i]));
    const roles=Array.from(new Set(rows().map(r=>r.role)));
    options($("role"),[["","All roles"],...roles.map(k=>[k,label(k)])]);
    $("role").hidden=roles.length<2;
    table();
  }
  function rows() {
    return {positions:places,actions:current.actions,progress:current.progress,hits:current.hitChanges}[tab];
  }
  function inspect(row) {
    chosen=row;
    if (row.t!=null) elapsed=row.t;
    // The player may have moved by the time an action was released.
    // Mark the proposal separately without modifying the walking line.
    focus=tab==="positions" ? row : {...row,xyz:row.feet,zoneTag:current.zoneTag,
      role:tab==="actions"?"action":tab==="hits"?"hit":"progress"};
    zone=focus.zoneTag; zoom=false; hidden.delete(group(focus.role));
    layers(); table(true);
    $("location").scrollIntoView({block:"nearest"});
  }
  function table(keep=false) {
    const filter=$("role").value, all=rows().filter(r=>!filter || r.role===filter);
    const perPage=60, first=page*perPage, body=item("tbody"), head=item("thead"), headings=item("tr");
    const cols={positions:["Location","Role","X","Y","Z","Radius","Samples","Last seen"],
      actions:["Release","Action","Source","Player X / Y / Z","Destination X / Y / Z","Held"],
      progress:["Observed","Source","Before","After","Player X / Y / Z"],
      hits:["Observed","Source","Hits added","Objective hits added","Player X / Y / Z"]};
    if (isStage) cols.positions=["Point","Role","X","Y","Z","Area","Radius","Count","Hits","Objective hits","Target role","Target name"];
    if (isSurvey) cols.positions=["Point","Role","X","Y","Z","Area","Radius","Count","Hits","Objective hits",
      "Elapsed","Age","Health"];
    for(const text of cols[tab]) headings.append(item("th",text));
    head.append(headings);
    const last=Math.min(all.length,first+perPage);
    for (const row of all.slice(first,last)) {
      const tr=item("tr"), td=item("td");
      if (row===chosen) tr.className="highlight";
      const name=row.t==null ? label(typeof row.stage==="string"?row.stage:row.role) : t(row.t);
      const pointName=isStage?(row.point?"#"+row.point:"Area "+row.area):isSurvey?"#"+(places.indexOf(row)+1):name;
      const pick=button(pointName,()=>inspect(row),"pick");
      pick.title="Find on map"; td.append(pick); tr.append(td);
      const role=label(row.role)+(row.subject?" "+row.subject:"");
      let cells;
      if (isSurvey || isStage) {
        cells=[role,...row.xyz.map(x=>fmt(x,3)),row.area,row.radius,counter(row.done,row.total),row.hits,row.direct];
        if (isStage) cells.push(row.classification?label(row.classification):null,row.target);
        if (isSurvey) cells.push(row.elapsedMs==null?null:t(row.elapsedMs/1000),
          row.ageMs==null?null:row.ageMs+" ms",row.hp);
      }
      else if (tab==="positions") cells=[role,...row.xyz.map(x=>fmt(x,3)),row.radius,row.samples,t(row.last)];
      else if (tab==="actions") cells=[words(row.action)+(row.running?" while moving":""),role,coords(row.feet),coords(row.point),t(row.duration)];
      else if (tab==="progress") cells=[role,counter(row.before,row.total),counter(row.done,row.total),coords(row.feet)];
      else cells=[role,row.hits,row.objectiveHits,coords(row.feet)];
      cells.forEach(v=>tr.append(item("td",v ?? "—")));
      body.append(tr);
    }
    const box=$("table");
    box.replaceChildren(head,body);
    if (!keep) box.parentElement.scrollTop=0;
    const nav=$("page");
    nav.replaceChildren(item("span",all.length ? (first+1)+"–"+last+" of "+all.length+(isSurvey||isStage?" · Select a point to locate it.":" · Select a row time to locate it.") : "No matching observations."));
    if (all.length>perPage) {
      const back=button("Previous",()=>{page--;table();}), next=button("Next",()=>{page++;table();});
      back.disabled=page===0; next.disabled=last>=all.length;
      nav.append(back,next);
    }
  }
  function seek(to) {
    if (to==null || isJournal || !current.seconds) return;
    elapsed=to; focus=null;
    if (zone!==current.zoneTag) { zone=current.zoneTag; layers(); }
    else draw();
    if (chosen) {chosen=null;table(true);}
  }
  $("search").oninput=()=>refresh();
  $("filter").onchange=()=>refresh();
  for (const k of sections) $(k).onclick=()=>chooseMode(k);
  $("scene").onchange=()=>select(current,Number($("scene").value));
  $("fit").onclick=()=>{zoom=!zoom;focus=null;layers();};
  $("zone").onchange=()=>{
    zone=places.find(p=>String(p.zoneTag)===$("zone").value).zoneTag;
    focus=null;zoom=false;layers();
  };
  $("previous").onclick=()=>seek(current.actions.filter(a=>a.t<elapsed).at(-1)?.t);
  $("next").onclick=()=>seek(current.actions.find(a=>a.t>elapsed)?.t);
  $("seek").oninput=e=>seek(Number(e.target.value));
  $("end").onclick=()=>seek(current.seconds);
  $("role").onchange=()=>{page=0;table();};
  metrics($("metrics"),[["Attempts",totals.attempts],["Events",totals.journalEvents],
    ["Surveys",totals.surveyRecords ?? 0],["Linked",totals.linkedEvents],["Matched trips",totals.matchedTrips]],true);
  const first=data.selectedStage ? "stages" : data.selectedSurvey ? "surveys" : runs.length ? "attempts"
    : events.length ? "journal" : surveys.length ? "surveys" : stages.length ? "stages" : "attempts";
  chooseMode(first, data.selectedStage ?? data.selectedSurvey ?? data.selected);
  new ResizeObserver(()=>draw()).observe($("chart"));
})();
