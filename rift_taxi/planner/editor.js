/* Standalone offline route authoring. The builder embeds source data and
 * scripts into one file. Standalone drafts use browser storage. The isolated
 * desktop host also keeps one local recovery draft and runs offline models.
 * X and Z are the map axes. Optional Y is height in the same source frame.
 */
(async () => {
  "use strict";
  const $=id=>document.getElementById(id);
  const each=(selector,fn)=>document.querySelectorAll(selector).forEach(fn);
  const data=await readPlannerData($("local-data"),$("running"));
  const desktop=typeof window.taxiRunOffline==="function";
  document.body.classList.toggle("desktop",desktop);
  const map=$("map"), modal=$("modal"), list=$("points");
  const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
  const plane=p=>[p.xyz[0],p.xyz[2]];
  const span=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
  const round=x=>+x.toFixed(4);
  const fmt=n=>n==null?"—":String(+n.toFixed(2));
  const display=n=>n>=10000?Math.round(n).toLocaleString("en-US"):n.toFixed(1);
  const number=(el,name)=>{
    const v=el.valueAsNumber;
    if(!Number.isFinite(v)||Math.abs(v)>1e6)throw Error("Enter a valid "+name+" coordinate.");
    return v;
  };
  const plural=(n,one,many=one+"s")=>n+" "+(n===1?one:many);
  const paths={
    world:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2C5 8 5 16 12 22C19 16 19 8 12 2",
    trace:"M3 16q4 9 8 1t5-4q1 2 5 0M4 12l1-4 7-6 3 3-7 6Z",
    more:"M5 11a1 1 0 1 0 .01 0M12 11a1 1 0 1 0 .01 0M19 11a1 1 0 1 0 .01 0",
    recent:"M3 11a9 9 0 1 1 2 7M3 4v7h7M12 7v5l4 3",
    help:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2 M12 17h.01",
    plus:"M5 12h14M12 5v14",minus:"M5 12h14",x:"M6 6l12 12M18 6 6 18",
    folder:"M2 19V5h7l3 3h9v3M2 19l3-8h17l-3 9H2Z",
    download:"M12 3v12M7 10l5 5 5-5M4 15v5h16v-5",
    pin:"M12 22S4 14 4 9a8 8 0 1 1 16 0c0 5-8 13-8 13ZM15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    pencil:"M4 16 17 3l4 4L8 20l-5 1ZM14 6l4 4", undo:"M9 5l-6 6 6 6M3 11h10q8 0 8 8",
    redo:"M15 5l6 6-6 6m6-6H11q-8 0-8 8",shield:"M12 2 4 5v6q0 7 8 11 8-4 8-11V5ZM8 12l3 3 5-6",
    chevron:"M9 5l7 7-7 7",layers:"M2 7l10-5 10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5",
    expand:"M3 10V3h7M14 3h7v7M21 14v7h-7M10 21H3v-7",
    route:"M8 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0M22 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0M8 18h8a3 3 0 0 0 0-6H8a3 3 0 0 1 0-6h8",
    cursor:"M4 3l16 9-7 1 4 7-3 2-4-8-4 5Z",stop:"M5 5h14v14H5Z",
    fight:"M3 3l4 1 12 13-2 2L4 7ZM15 20l5-5M18 18l4 4M14 8l3-4 4-1-1 4-4 4M9 15l-4 4M4 15l5 5M6 18l-4 4",
    pan:"M7 12V5a2 2 0 0 1 4 0v6-8a2 2 0 0 1 4 0v8-5a2 2 0 0 1 4 0v6-2a1.5 1.5 0 0 1 3 0v5a7 7 0 0 1-7 7h-3q-4 0-6-4l-4-6q1-3 5 0Z",
    fit:"M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
    search:"M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M16 16l6 6",
    crosshair:"M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M1 12h6m10 0h6M12 1v6m0 10v6",
    play:"M6 3l14 9-14 9Z",pause:"M7 4v16M17 4v16",restart:"M4 5v6h6M4 11a8 8 0 1 1 2 7",
    trash:"M3 6h18M9 6V3h6v3M5 6l2 15h10l2-15M10 10v7M14 10v7",
    up:"M5 14l7-7 7 7",down:"M5 10l7 7 7-7",flag:"M6 22V3h13l-3 5 3 5H6",start:"M7 4l12 8-12 8Z"
  };
  const icon=name=>'<svg class="glyph" aria-hidden="true" viewBox="0 0 24 24"><path d="'+paths[name]+'"/></svg>';
  each("[data-icon]",el=>{
    el.insertAdjacentHTML("afterbegin",icon(el.dataset.icon));
    if(!el.textContent.trim()&&el.title)el.setAttribute("aria-label",el.title);
  });
  function button(name,title,id){
    return '<button class="icon quiet small" id="'+id+'" title="'+title+'" aria-label="'+title+'">'+icon(name)+'</button>';
  }
  let toast;
  function notice(message){
    const box=$("notice");box.textContent=message;box.hidden=false;
    clearTimeout(toast);toast=setTimeout(()=>box.hidden=true,4200);
  }
  // Modal markup consists exclusively of fixed UI strings. Assign all plan
  // names, error messages and optional asset labels through text/value APIs.
  function dialog(title,html,submit,verb="Apply"){
    stopPlaying();
    modal.querySelector("h2").textContent=title;
    $("modal-content").innerHTML=html;
    $("modal-content").onkeydown=null;
    $("add-next").hidden=true;
    $("problem").textContent="";
    $("cancel").hidden=!submit;
    $("apply").textContent=submit?verb:"Done";
    $("apply").disabled=false;
    $("entry").onsubmit=e=>{
      e.preventDefault();
      try{if(submit)submit();modal.close()}
      catch(error){$("problem").textContent=error.message}
    };
    modal.showModal();
    const first=$("modal-content").querySelector("input,select");
    if(first){first.focus();if(first.type==="text")first.select()}
    else $("apply").focus();
  }
  $("close").onclick=$("cancel").onclick=()=>modal.close();
  const atlas=createAtlas(map,data,requestDraw);
  const directory=TaxiZones.index(data.places);
  const views=TaxiZones.surveyViews(directory,data);
  const placement=placementReview(data.features);
  function locationWarning(x,z,y){
    if(!Number.isFinite(x)||!Number.isFinite(z))return "";
    if(atlas.possibleWater(x,z))return "Possible water · Choose higher ground";
    const f=placement(x,z,y??atlas.ground(x,z));
    if(!f)return "";
    if(atlas.ground.onStrip(x,z)&&atlas.ground.stripProxy(f))
      return "Measured bridge · Run route to check clearance";
    if(f.kind==="bridge")return "Bridge · Check the deck height";
    return (f.kind==="trunk"?"Tree clearance":"Object clearance")+" · "+f.name;
  }
  let manualSpeed=false,mapOnly=false;
  $("speed").onchange=()=>{manualSpeed=true};
  const draftKey="riftTaxi.draft.1."+data.mapId+(data.initial?"."+data.model.planSha256:"");
  function blank(name="New route",zone="Telara",intent="travel"){
    return {schema:"taxi.route-plan/1",name,zone,intent,mapId:data.mapId,mapSha256:data.mapSha256,
      axisOrder:["x","y","z"],upAxis:"y",requiresFreshQualification:true,executionEligible:false,points:[]};
  }
  // In the editor the last guide/stop is also the current destination. Keep
  // its stop intention across appends. Files have one explicit destination.
  function imported(p,example=false){
    const copy=TaxiPlan.validate(p);
    if(copy.mapId!==data.mapId)throw Error("This route belongs to a different world map.");
    const end=copy.points.at(-1);
    // The file schema requires arrival at the final point. Preserve that
    // obligation if the file is extended, including an explicit Stop saved
    // as its destination. The user can change it to Travel in the sidebar.
    end.kind="hard_stop";
    for(const q of copy.points)q.autoY=example||q.xyz[1]===null;
    return copy;
  }
  function exported(p){
    // autoY is solely an editor control. A saved height is a fixed value.
    const points=p.points.map(({autoY,autoName,...row})=>row);
    if(points.length>1)points[points.length-1]={...points.at(-1),kind:"destination"};
    return {...p,points};
  }
  function verify(p){
    // Drafts may still lack a start or a destination. Pad a detached copy
    // so all real fields still pass through the same route schema checks.
    const test=exported(p);
    if(!test.points.length)test.points.push({name:"Start",kind:"guide",xyz:[0,null,0],action:"travel",radius:null});
    if(test.points.length===1){
      const x=test.points[0].xyz[0];
      test.points.push({name:"End",kind:"destination",xyz:[x<0?1:-1,null,0],action:"travel",radius:null});
    }
    TaxiPlan.validate(test);
    if(p.mapId!==data.mapId)throw Error("Route belongs to another map.");
    if(p.points.some(q=>("autoY" in q&&typeof q.autoY!=="boolean")||
        ("autoName" in q&&typeof q.autoName!=="boolean")||!["guide","hard_stop"].includes(q.kind)||
        (q.action==="fight"&&q.kind!=="hard_stop")))throw Error("Invalid waypoint type.");
    if(p.points[0]?.kind==="hard_stop")throw Error("Start with a travel point before a stop or fight.");
  }
  let plan=data.initial?imported(data.initial,!!data.examples):data.example?imported(data.example,true):blank(), selected=plan.points.length?0:-1;
  let mode=plan.points.length?"select":"draw",past=[],future=[],base=JSON.stringify(plan),draft=false;
  let review={legs:[],missingHeight:0}, warnings=new Set(), distances=[],length=0,altitudes=[];
  let terrain={legs:[]}, pointIssues=new Map();
  let hover=-1,mouse,drag,space=false,frame,player,playing=false,progress=0,hold=-1,lastTick;
  // Only the unmodified embedded plan owns the recorded controller trace.
  // Changing a fight radius, label or point detaches it until a full match.
  const models=new Map();
  function restoreExamples(){
    models.clear();
    if(data.crossing)models.set(TaxiPlan.stringify(data.crossing),data.crossingModel);
    if(data.model)models.set(TaxiPlan.stringify(data.initial||data.example),data.model);
  }
  restoreExamples();
  let model=data.model, deckReview=false;
  let comparison=data.singlePairModel?[data.model,data.singlePairModel]:[];
  const comparable=()=>comparison.includes(model);
  const treeDetour=trace=>trace.rejoins?.some(r=>r.preplanned&&r.reroute);
  const runName=trace=>comparison.some(treeDetour)?
    (treeDetour(trace)?"Tree detour":"Direct route"):comparison.some(run=>run.tightBends?.length)?
    (trace.tightBends?.length?"Tighter turns":"Standard turns"):(trace.repeated?"Repeated pairs":"One pair");
  function compareRuns(result){
    const other=result.standardModel||result.singlePairModel;
    comparison=other?[result.model,other]:[];
  }
  // Arrival and exhausting an encounter schedule are separate results.
  const incomplete=trace=>trace.status==="arrived" && trace.lateTrialIncomplete;
  const outcome=trace=>incomplete(trace)?"arrived · incomplete trial":
    trace.status==="arrived"&&!trace.surfaceModel?"Simulated arrival · terrain unchecked":trace.status;
  // A blocked model's target is the next mandatory stop. The worker can
  // independently identify a bad guide much earlier in the same span.
  function issueText(issue,brief=false){
    const name="#"+(issue.pointIndex+1)+" · "+plan.points[issue.pointIndex].name;
    const leg="Leg "+(issue.from+1)+" → "+(issue.to+1);
    if(issue.kind==="tree")return leg+" · "+(brief?"Tree":issue.name+" blocks the route");
    if(issue.kind==="object")return leg+" · "+issue.name+(brief?"":" blocks the route");
    if(issue.kind==="water")return leg+" · Possible water"+(brief?"":" · Walking surface unverified");
    if(issue.kind==="height")return brief?"#"+(issue.pointIndex+1)+" · Height mismatch":
      name+" · Saved Y "+fmt(issue.savedY)+" · Surface Y "+fmt(issue.surfaceY);
    if(issue.kind==="steep")return leg+" · "+fmt(issue.grade*100)+"% slope"+(brief?"":" exceeds 50%");
    if(issue.kind==="length")return leg+(brief?" · Too long":" · Split this stretch with a stop");
    return issue.atWaypoint?name+" · No mapped ground":leg+" · Surface unknown";
  }
  function focusIssue(issue){
    choose(issue.pointIndex);
    atlas.fit(plan.points.slice(issue.from,issue.to+1).map(plane));
    requestDraw();
  }
  function issueAction(issue){
    const a=plane(plan.points[issue.from]),b=plane(plan.points[issue.to]);
    if(issue.kind==="height"){
      // Only offer to replace an explicit height on unambiguous ground.
      // A projected bridge footprint must never snap to the river below.
      const y=atlas.ground(...plane(plan.points[issue.pointIndex]));
      if(y!==null&&Math.abs(y-issue.surfaceY)<.001)return "Use terrain height";
    }
    if(flaggedLegs().length)return "Find detours";
    if((["steep","tree","object"].includes(issue.kind)||issue.kind==="water"&&!issue.atWaypoint)&&
       span(a,b)>=1&&span(a,b)<=512&&
       !review.legs.some(w=>w.index===issue.from&&w.kind==="bridge"))return "Find detour";
    return "Edit leg";
  }
  $("fix-issue").onclick=()=>{
    if(running||!useModel||!model?.routeIssue)return;
    const issue=model.routeIssue,action=issueAction(issue);
    focusIssue(issue);
    if(action==="Use terrain height"){
      const p=plan.points[issue.pointIndex];
      change(()=>{p.xyz[1]=atlas.ground(...plane(p));p.autoY=true});
      notice("Terrain height applied · Run route to check it");
    }else{
      reset();useModel=false;updateModel();profile();updatePlayer();
      if(action==="Find detours")proposeAll();
      else if(action==="Find detour")propose();
      else notice(issue.kind==="length"?"Add a stop to split the route.":"Move the waypoint or drag the line onto supported terrain.");
    }
  };
  function stopExplanation(trace) {
    if(trace.routeIssue)return issueText(trace.routeIssue);
    if(trace.reason.startsWith("mapped obstacle tree ")){
      const tree=data.features.find(f=>f.id===trace.reason.slice("mapped obstacle tree ".length));
      return (tree?.name||"Tree")+" blocks the route. Move a guide or choose Find detour.";
    }
    const decision=trace.reserveRefusal;
    if(decision){
      // Use the actual rejected estimate, never the previous admission.
      return decision.current+" HP − "+decision.pulses+" × "+decision.loss+" damage = "+
        decision.reserve+" HP projected · "+decision.minimum+" HP required";
    }
    const reason={
      "last-stand-reinforced":"Further arrivals exceeded the defense limit",
      "last-stand-damage-rate":"Damage increased beyond the original estimate",
      "last-stand-no-progress":"Insufficient recent progress against the remaining attackers",
      "last-stand-expired":"Too little time to finish the fight and confirm a clear",
      "last-stand-reengaged":"Another attacker interrupted recovery",
      "last-stand-target":"The remaining targets could not be verified in reach",
      "last-stand-health":"Health fell outside the safe reserve",
      "outside-ground-support":"The path left the supported ground. Add a guide near this turn.",
      "missing-ground":"Ground height is unknown here. Move the route onto mapped terrain.",
      "possible-water":"Possible water underfoot. Move farther from the bank or use a checked bridge.",
      "unsupported terrain edge":"Part of the path extends beyond known ground. Move the route inward.",
      "bridge-near-ground-trail":"Too close to a bridge with no checked crossing. Give the outline more room.",
      "unsupported-surface":"The route crosses ground with no verified walking surface.",
      "unsupported movement sweep":"A movement step crossed unsupported terrain.",
      "excessive-sweep-grade":"The simulated path crossed a slope steeper than 50%. Widen the turn.",
      "disconnected or excessively steep elevation profile":"Check for a steep slope or a gap in the route.",
      "predicted-corridor-exit":"The turn would leave the route. Widen the bend.",
      "mapped obstacle rehearsal barrier":"No safe detour around the blocked section"
    };
    return reason[trace.reason]||trace.reason;
  }
  let useModel=!!data.initial&&!desktop;
  let currentKey, lastResultKey, lastTrial, running=false, editVersion=0, saving=null;
  // Typing does not commit a waypoint until blur (or leaving the entire
  // coordinate group). A worker reply must not repaint an in-progress edit.
  let inputVersion=0;
  // Hide a checked proposal on the first keystroke, before blur commits
  // the field. Keyboard activation must never apply a stale endpoint.
  const markTyping=()=>{inputVersion++;if(proposal)clearProposal()};
  $("detail").addEventListener("input",markTyping);
  $("draft-name").addEventListener("input",markTyping);
  function clearRun(){
    restoreExamples();lastResultKey=lastTrial=null;
    comparison=data.singlePairModel?[data.model,data.singlePairModel]:[];
  }
  const activeTest=()=>currentKey&&currentKey===lastResultKey?lastTrial:null;
  const duration=()=>useModel?model.elapsedSeconds*pace:length;
  function updateModel(){
    const match=!!model;
    if(!match)useModel=false;
    $("model").hidden=!match;
    $("model").setAttribute("aria-pressed",String(useModel));
    const status=$("model-status");status.hidden=!useModel||running;
    const issue=useModel&&model?.routeIssue;
    $("fix-issue").hidden=!issue||running;
    if(issue)$("fix-issue").textContent=issueAction(issue);
    $("clear-test").hidden=!desktop||!activeTest();
    if(desktop){
      $("result-bar").hidden=running;
      $("model").textContent=useModel?"Show plan":"Show run";
      // The bridge includes a surveyed rehearsal on first open. Let users
      // switch back to it after inspecting the plan, before their first run.
      $("model").hidden=!match||(!useModel&&currentKey!==lastResultKey&&model!==data.crossingModel);
      for(const id of ["clear-test","examples","open","zones"])$(id).disabled=running;
      $("run-offline").disabled=running||plan.points.length<2;
      $("test-block").disabled=running||mapOnly||!plan.points.some((p,i)=>i>0&&i<plan.points.length-1&&p.kind==="guide");
      $("run-offline").innerHTML=icon("play")+(mapOnly?"Preview trip":activeTest()?"Run test":"Run route");
      $("run-offline").title=mapOnly?"Follow the map outline without terrain or collision checks":"Run the route offline on mapped terrain";
      $("test-block").textContent=activeTest()?"Edit blockage":"Test blockage";
      $("save").disabled=!!saving||plan.points.length<2;
    }
    if(useModel){
      const detours=model.rejoins.filter(r=>r.reroute&&r.settledAt!==undefined).length;
      status.textContent=issue?"Blocked · "+issueText(issue,true)+" · View events":
        (comparable()?runName(model):"Simulation")+" · "+outcome(model)+" · "+model.settledStops.length+" / "+
        model.requiredStops.length+" stops · "+plural(model.simulatedActions.length,"strike")+
        (detours?" · "+plural(detours,"detour"):"")+" · View events";
      status.classList.toggle("warn",model.status!=="arrived"||incomplete(model)||!model.surfaceModel);
    }
    $("duration").textContent=clock(duration());
    $("duration-label").textContent=useModel?"Model time":"Travel time";
    $("play").disabled=$("scrub").disabled=!duration();
  }
  $("model").onclick=()=>{
    reset();useModel=!useModel;updateModel();profile();updatePlayer();
  };
  $("model-status").onclick=()=>{
    const method=model.surfaceModel?"Sampled terrain and static obstacles"+(deckReview?" including the bridge deck":""):"Interpolated waypoint heights";
    dialog("Taxi rehearsal",'<div id="compare-defense" hidden></div><div id="model-summary">'+
      '<p id="trial-result"></p><p id="trial-reason" hidden></p><p id="trial-stats"></p>'+
      '<details><summary>Run details</summary><p id="trial-details"></p></details></div>'+
      '<div id="event-filters"></div><div id="events"></div><p>'+method+'. Live clearance and combat outcomes remain unverified.</p>');
    // Compare traces recorded from the same route and encounter schedule.
    // Editing the plan still detaches both traces through the plan-key lookup.
    if(comparable()){
      const box=$("compare-defense");
      box.hidden=false;
      for(const trace of comparison){
        const button=document.createElement("button");button.type="button";
        button.setAttribute("aria-pressed",String(trace===model));
        button.textContent=runName(trace)+" · "+outcome(trace);
        button.onclick=()=>{
          if(model===trace)return;
          modal.close();models.set(currentKey,trace);
          render();$("model-status").click();
        };
        box.append(button);
      }
    }
    const turns=model.rejoins.reduce((n,r)=>n+(r.passedTurns?.length||0),0);
    const expected=model.rejoins.reduce((n,r)=>n+(r.turnExits?.length||0),0);
    $("trial-result").textContent=outcome(model)+" · "+fmt(model.elapsedSeconds)+" s · "+
      model.settledStops.length+"/"+model.requiredStops.length+" stops"+
      (expected?" · "+turns+"/"+expected+" switchbacks":"")+" · "+plural(model.resumes,"resume");
    const explanation=[];
    if(model.status!=="arrived")explanation.push(stopExplanation(model));
    if(model.pendingLateArrivals?.length)explanation.push(plural(model.pendingLateArrivals.length,"scheduled group still pending","scheduled groups still pending"));
    else if(incomplete(model))explanation.push(model.lastStands.length?
      "An arrival came after the original encounter ended":"No shield loss occurred");
    $("trial-reason").hidden=!explanation.length;
    $("trial-reason").textContent=explanation.join(" · ");
    $("trial-reason").title=model.reason;
    $("trial-stats").textContent=[
      model.tightBends?.length?"Tighter approach at "+model.tightBends.slice(0,6).map(i=>"#"+(i+1)).join(", ")+
        (model.tightBends.length>6?" and "+(model.tightBends.length-6)+" more":""):"",
      model.lastStands?.length?model.lastStands.filter(s=>s.clearedAt!==undefined).length+
        "/"+model.lastStands.length+" fights cleared after shield loss":"",
      model.reinforcements?.length?plural(model.reinforcements.length,"late group engaged","late groups engaged"):"",
      model.damagePerSecond?"Lowest HP "+model.minimumHealth+"%":"",
      model.repeated&&model.reinforcements.length?"Lowest accepted reserve "+
        Math.min(...model.reinforcements.map(g=>g.reserve))+"%":"",
      model.lateDamagePerSecond?model.extraDamage+" extra damage from reinforcements":""
    ].filter(Boolean).join(" · ");
    $("trial-details").textContent=model.reason+" · Scenario "+model.scenario+
      " · "+plural(model.recoveries,"recovery","recoveries")+" · Movement resumed "+model.resumes+"×"+
      (model.hostiles>1?" · "+plural(model.waves.length,"wave")+
        (model.waves.some(w=>w.count!==model.hostiles)?" · "+model.waves.reduce((n,w)=>n+w.count,0)+" attackers total":" of "+model.hostiles):"")+
      (model.lateDamagePerSecond?" · "+model.lateDamagePerSecond+" HP/s per surviving reinforcement":"")+
      (model.damagePerSecond?" · "+
        model.defenses.filter(d=>d.confirmedAt!==undefined).length+"/"+model.defenses.length+" simulated heals confirmed":"")+
      (model.prolonged?" · Longest hold "+fmt(Math.max(0,...model.holds.map(h=>h.seconds)))+" s":"")+
      (model.emergencies?.length?" · "+plural(model.emergencies.length,"backup shield request"):"")+
      (model.rejoins.some(r=>r.reroute)?" · "+plural(model.rejoins.filter(r=>r.reroute).length,"reroute"):"")+
      (model.rejoins.some(r=>r.advanceXZ>0&&!r.reroute)?" · "+plural(model.rejoins.filter(r=>r.advanceXZ>0&&!r.reroute).length,"forward rejoin"):"")+
      (model.unusedWaves.length?" · "+plural(model.unusedWaves.length,"unreached wave"):"")+
      (model.blockers.length?" · "+plural(model.blockers.length,"test obstacle"):"")+
      (model.displacements.length?" · "+plural(model.displacements.length,"knockback")+" · "+
        plural(model.rejoins.filter(r=>r.settledAt!==undefined).length,"completed return"):"")+
      (model.unusedDisplacements.length?" · "+model.unusedDisplacements.length+" unreached knockbacks":"")+
      (model.unusedAttacks.length?" · "+plural(model.unusedAttacks.length,"unreached ambush","unreached ambushes"):"");
    for(const event of model.events){
      const entry=document.createElement("button");entry.type="button";
      const strike=model.simulatedActions.find(a=>a.time===event.time&&event.state==="sweeping-strike");
      entry.textContent=fmt(event.time)+"s · "+(strike?
        "Sweeping Strike [4] · "+(strike.planned?plan.points[event.pointIndex].name:"Ambush")+
        (strike.targets?" · "+strike.attackers+" → "+strike.remaining+" hostiles":""):
        event.state==="wave"?(event.reason==="late-arrival"?"Reinforcements arrived":"Wave arrived")+" · "+plural(event.count,"attacker"):
        event.state==="reinforced"?(model.repeated?(model.lateHostiles===2?"Pair ":"Group ")+event.lateGroup+" · ":"")+"Fighting "+event.remaining+
          " after reinforcements · "+event.reserve+"% projected reserve":
        event.state==="recovery-request"?"Simulated heal requested · "+event.hp+"% HP":
        event.state==="recovery-confirmed"?"HP rose to "+event.hp+"%":
        event.state==="emergency"?"Backup shield · "+({"recovery-unconfirmed":"heal failed",
          "recovery-depleted":"heals exhausted","recovery-cooldown":"heal on cooldown"}[event.reason]||event.reason)+" · "+event.hp+"% HP":
        event.state==="stopped"?"Stopped · "+stopExplanation(model):
        event.state==="ambush"?"Ambushed on the detour after "+plural(event.turnsPassed,"turn"):
        event.state==="last-stand"?(event.reason==="emergency-expired"?"Shield expired":"Shield failed")+
          " · "+event.remaining+" left · "+event.hp+"% HP · "+event.reserve+"% projected reserve":
        event.state==="stand-clear"?"Clear after shield loss · "+event.hp+"% HP":
        event.state==="resting"?"Fight cleared · resting at "+event.hp+"% HP":
        event.state==="extended"?(event.restOnly?"Hold extended · rest only":"Hold extended · confirmed progress"):
        event.state==="displaced"?"Knocked off course":
        event.state==="switchback"?"Switchback "+event.turn+" of "+event.total+" complete":
        event.state==="detour-paused"?"Detour interrupted after "+event.turnsPassed+" of "+event.total+" turns":
        event.state==="detour-resumed"?"Detour resumed after "+event.turnsPassed+" of "+event.total+" turns":
        event.state==="rejoining"&&event.reroute?"Reroute · "+(event.switchbacks?plural(event.switchbacks,"switchback")+" · ":event.tight?"tight turn · ":"")+
          (event.bends?plural(event.bends,"bend")+" · ":"")+"rejoin "+fmt(event.advanceXZ)+" units ahead":
        event.state==="rejoining"&&event.advanceXZ>0?"Rejoin "+fmt(event.advanceXZ)+" units ahead":
        event.state==="rejoining"?(event.detour?"Detour around obstacle":"Returning to the interrupted route"):
        event.state==="rejoined"?"Back on route":
        event.state==="blocked"&&model.routeIssue?issueText(model.routeIssue):
        event.state+" · "+plan.points[event.pointIndex].name);
      if(strike)entry.style.color="#ffaf99";
      if(event.state==="recovery-confirmed")entry.style.color="var(--mint)";
      entry.dataset.state=event.state;
      if(["rejoining","rejoined","switchback","detour-resumed"].includes(event.state))entry.style.color="var(--mint)";
      entry.title=event.reason||event.state;
      entry.onclick=()=>{
        const zoom=["displaced","rejoining","rejoined"].includes(event.state)?80:event.state==="switchback"?22:7;
        modal.close();progress=event.time*pace;updatePlayer();
        if(event.state==="blocked"&&model.routeIssue){focusIssue(model.routeIssue);return}
        if(event.advanceXZ>0){
          const leg=model.rejoins.find(r=>r.time===event.time);
          if(leg.tight)atlas.fit(leg.guides.map(([x,,z])=>[x,z]));
          else{
            const [x,z]=plane(event),[u,,v]=leg.anchor;
            atlas.center((x+u)/2,(z+v)/2,Math.min(zoom,440/Math.max(1,Math.hypot(u-x,v-z))));
          }
        }else atlas.center(...plane(event),Math.max(zoom,atlas.scale()));
      };
      $("events").append(entry);
    }
    // Long patrols can contain hundreds of combat events. Keep returns
    // and the point where each hold crossed 12 seconds easy to find.
    const events=$("events"),filters=$("event-filters");
    if(model.events.length>12){
      for(const [name,states] of [["All",null],["Waves",["wave","reinforced"]],["Strikes",["sweeping-strike"]],
          [model.lateHostiles===2?"Late pairs":"Late groups",model.repeated?["reinforced","stand-clear","stopped"]:[]],
          ["Turns",model.rejoins.some(r=>r.turnExits?.length)?["rejoining","switchback","detour-paused","detour-resumed","rejoined","blocked","stopped"]:[]],
          ["Health",["recovery-request","recovery-confirmed","emergency","last-stand","reinforced","stand-clear","resting","stopped"]],
          ["Long holds",["extended"]],["Recovery",["displaced","rejoining","rejoined","blocked","stopped"]]]){
        if(states&&!model.events.some(e=>states.includes(e.state)))continue;
        const button=document.createElement("button");
        button.type="button";button.textContent=name;
        button.setAttribute("aria-pressed",String(!states));
        button.onclick=()=>{
          for(const other of filters.children)other.setAttribute("aria-pressed",String(other===button));
          for(const row of events.children)row.hidden=!!states&&!states.includes(row.dataset.state);
          events.scrollTop=0;
        };
        filters.append(button);
      }
    }
  };
  function snapshot(){return {plan:structuredClone(plan),selected}}
  function restore(s){plan=s.plan;selected=s.selected}
  const shelfKey=draftKey+".history";
  function savedDrafts(){
    try{
      const saved=JSON.parse(localStorage.getItem(shelfKey)||"[]");
      if(!Array.isArray(saved))return [];
      return saved.slice(0,12).filter(row=>{
        try{verify(row.plan);return Number.isFinite(row.time)}catch{return false}
      });
    }catch{return []}
  }
  function archive(p){
    if(!p.points.length)return;
    const key=JSON.stringify(p);
    const next=savedDrafts().filter(row=>JSON.stringify(row.plan)!==key);
    next.unshift({time:Date.now(),plan:p});
    localStorage.setItem(shelfKey,JSON.stringify(next.slice(0,12)));
  }
  $("recent").onclick=()=>{
    const rows=savedDrafts();
    dialog("Recent routes",'<p>Recent drafts on this browser. Save route downloads a separate file you can keep.</p><div id="recent-list"></div>');
    const container=$("recent-list");
    if(!rows.length)container.textContent="Your last 12 plans will appear here when you save or switch routes, if local storage is available.";
    for(const item of rows){
      const el=document.createElement("button"),name=document.createElement("span"),sub=document.createElement("span");
      el.type="button";name.textContent=item.plan.name;sub.className="dim";
      sub.textContent=item.plan.zone+" · "+plural(item.plan.points.length,"point")+" · "+new Date(item.time).toLocaleString();
      el.append(name,sub);container.append(el);
      el.onclick=()=>{modal.close();swap(item.plan,false)};
    }
  };
  // Desktop profiles are temporary. Keep the last unfinished plan, including
  // an isolated start, but never make switching to an example erase it.
  const desktopDrafts=desktop&&typeof window.taxiSaveDraft==="function";
  let ownsDraft=false;
  function writeDraft(raw){
    const version=editVersion;
    ownsDraft=raw!==null;
    window.taxiSaveDraft(raw).then(()=>{
      if(version===editVersion&&raw&&ownsDraft)$("save-state").textContent="Draft saved";
    }).catch(error=>{
      if(version!==editVersion)return;
      if(raw)$("save-state").textContent="Unsaved changes";
      const reason=error.message?.match(/Autosave busy\..*/)?.[0]||
        (raw?"Draft unavailable. Use Save route to keep a copy.":"Could not clear the local draft.");
      $("save-state").title=reason;notice(reason);
    });
  }
  function remember(){
    const dirty=base!==JSON.stringify(plan);
    let label=dirty?"Unsaved changes":(draft||(!desktop&&data.initial)?"Route file":"Example");
    if(desktopDrafts){
      $("save-state").removeAttribute("title");
      $("save-state").textContent=plan.points.length?label:"New route";
      if(dirty&&plan.points.length)writeDraft(JSON.stringify(snapshot()));
      else if(ownsDraft)writeDraft(null);
      return;
    }
    try{
      if(dirty||draft){
        localStorage.setItem(draftKey,JSON.stringify(snapshot()));
        if(dirty)label=desktop?"Unsaved changes":"Local draft";
      }else localStorage.removeItem(draftKey);
    }catch{if(dirty)label="Unsaved changes"}
    $("save-state").textContent=plan.points.length||dirty?label:"New route";
  }
  function readDraft(raw){
    if(typeof raw!=="string"||raw.length>1048576)throw Error("Invalid draft size.");
    const s=JSON.parse(raw);verify(s.plan);
    if(!Number.isInteger(s.selected)||s.selected< -1||s.selected>=s.plan.points.length)
      throw Error("Invalid draft selection.");
    return s;
  }
  function recover(){
    try{
      const raw=localStorage.getItem(draftKey);
      if(!raw)return true;
      const s=readDraft(raw);
      restore(s);draft=true;mode=plan.points.length?"select":"draw";
      return true;
    }catch{return false}
  }
  let failedEdit=false;
  // Only renumber names the editor assigned. An imported or typed name
  // stays exactly as authored, even if it resembles a default label.
  function labelNewPoints(route=plan){
    route.points.forEach((p,i)=>{
      if(!p.autoName)return;
      p.name=i===0?"Start":p.action==="fight"?"Fight "+(i+1):p.kind==="hard_stop"?"Stop "+(i+1):
        i===route.points.length-1?"Destination":"Waypoint "+(i+1);
    });
  }
  function change(fn,previous=snapshot(),raise=false){
    if(failedEdit)$("notice").hidden=true;
    failedEdit=false;
    try{
      fn();
      labelNewPoints();
      verify(plan);
      if(JSON.stringify(previous.plan)===JSON.stringify(plan)){requestDraw();return}
      $("notice").hidden=true;
      past.push(previous);if(past.length>60)past.shift();future=[];
      render(true);
    }catch(error){
      failedEdit=true;restore(previous);render();
      if(raise)throw error;
      notice(error.message);
    }
  }
  function history(from,to){
    if(!from.length||drag)return;
    to.push(snapshot());restore(from.pop());render(true);bringIntoView();
  }
  $("undo").onclick=()=>history(past,future);
  $("redo").onclick=()=>history(future,past);
  function swap(p,isFile,example=false,selection=p.points.length?0:-1){
    const old=snapshot();
    verify(p);
    try{archive(plan)}catch{
      if(plan.points.length&&JSON.stringify(plan)!==base&&
          !confirm("This browser cannot keep the previous draft. Switch routes anyway? Undo is available until you close the planner."))return false;
    }
    // End playback against the old route. Its target index cannot be
    // looked up in a new, possibly empty, waypoint list.
    reset();useModel=false;
    // The same coordinates can belong to either a saved trial or a bare
    // route. Opening another file must not silently resurrect a blockage.
    if(desktop)clearRun();
    ownsDraft=false;$("notice").hidden=true;
    plan=p;selected=selection;failedEdit=false;
    past.push(old);if(past.length>60)past.shift();future=[];
    base=isFile||example?JSON.stringify(plan):"";draft=isFile;
    setMode(p.points.length>=2?"select":"draw");render(true);
    if(p.points.length)fit();
    return true;
  }
  function bringIntoView(close=false){
    const point=plan.points[selected];if(!point)return;
    const [u,v]=atlas.screen(plane(point));
    if(close||u<35||v<75||u>map.clientWidth-70||v>map.clientHeight-50)
      atlas.center(...plane(point),close?Math.max(4,atlas.scale()):atlas.scale());
  }
  function choose(index,close=false){
    if(index<0||!plan.points[index])return;
    clearProposal();
    selected=index;stopPlaying();detail();bringIntoView(close);requestDraw();
  }
  function selectType(p){return p.action==="fight"?"fight":p.kind==="hard_stop"?"stop":"draw"}
  function typePoint(p,type){
    p.kind=type==="draw"?"guide":"hard_stop";
    p.action=type==="fight"?"fight":"travel";
    p.radius=type==="fight"?(p.radius??8):null;
  }
  function newPoint([x,z],type,y,name=""){
    const p={name:name.trim(),autoName:!name.trim(),
      xyz:[x,y===undefined?atlas.ground(x,z):y,z],autoY:y===undefined};
    typePoint(p,type);
    return p;
  }
  function add(xz,type,at=plan.points.length,y, name="",raise=false){
    if(plan.points.length>=500)throw Error("This route already has 500 points.");
    const p=newPoint(xz,type,y,name);
    change(()=>{plan.points.splice(at,0,p);selected=at},snapshot(),raise);
  }
  function remove(){
    if(!plan.points[selected])return;
    change(()=>{plan.points.splice(selected,1);selected=Math.min(selected,plan.points.length-1)});
  }
  function move(i,to){
    if(i===to||!plan.points[to])return;
    change(()=>{const p=plan.points.splice(i,1)[0];plan.points.splice(to,0,p);selected=to});
  }
  function highlight(){
    const focusInList=list.contains(document.activeElement);
    [...list.children].forEach((row,i)=>{
      row.classList.toggle("chosen",i===selected);
      row.setAttribute("aria-selected",i===selected);
      // The list has one Tab stop. Arrow keys move focus and selection
      // together, so Delete never acts on a different highlighted row.
      row.tabIndex=i===selected?0:-1;
    });
    const row=list.children[selected];
    if(row){
      if(focusInList&&document.activeElement!==row)row.focus({preventScroll:true});
      // Scroll only the list. Scrolling the whole page can hide the header
      // when the selected fight opens its additional radius field.
      const box=list.getBoundingClientRect(),r=row.getBoundingClientRect();
      if(r.top<box.top)list.scrollTop-=box.top-r.top;
      else if(r.bottom>box.bottom)list.scrollTop+=r.bottom-box.bottom;
    }
  }
  function waypoints(){
    const pts=plan.points;
    if(!pts.length){
      list.innerHTML='<div class="empty"><b>Click the map to start</b>Each click extends your route. Drag a marker to move it, or click the line to insert a waypoint.</div>';
      if(directory.places.length){
        const start=document.createElement("button");
        start.id="choose-places";start.innerHTML=icon("world")+"Choose places";start.onclick=()=>$("zones").click();
        list.firstElementChild.append(start);
      }
      return;
    }
    // A value edit commits on blur between pointerdown and click. Keep
    // each row alive so clicking another waypoint works on the first try.
    if(list.children.length!==pts.length||!list.firstElementChild?.classList.contains("way"))
      list.replaceChildren();
    let from=-1;
    pts.forEach((p,i)=>{
      const row=list.children[i]||document.createElement("div");
      const symbol=!i?"start":p.action==="fight"?"fight":i===pts.length-1?"end":p.kind==="hard_stop"?"stop":"";
      row.className="way";row.tabIndex=i===selected?0:-1;row.role="option";
      if(row.dataset.symbol!==symbol){
        row.dataset.symbol=symbol;
        row.innerHTML='<span class="grip" title="Drag to reorder">⋮⋮</span><span class="symbol '+symbol+'">'+
          (symbol?icon(symbol==="end"?"flag":symbol):String(i+1))+
          '</span><span class="point-name"></span><span class="dist"></span>';
      }
      row.querySelector(".point-name").textContent=p.name;
      row.classList.toggle("review-point",pointIssues.has(i));
      row.querySelector(".dist").textContent=i?display(distances[i])+" u":"0 u";
      row.setAttribute("aria-label",p.name+", "+(!i?"start":p.action==="fight"?"fight":i===pts.length-1?"destination":p.kind==="hard_stop"?"stop":"waypoint"));
      row.title=p.name+" · X "+fmt(p.xyz[0])+" · Y "+fmt(p.xyz[1])+" · Z "+fmt(p.xyz[2])+
        (i?"\n"+fmt(distances[i]-distances[i-1])+" units from previous point":"")+
        (pointIssues.has(i)?"\n"+pointIssues.get(i):"")+"\nDouble-click to zoom here.";
      row.onclick=()=>choose(i);row.ondblclick=()=>choose(i,true);
      row.onkeydown=e=>{
        if(e.key==="Enter"){choose(i,true);e.preventDefault()}
        const page=Math.max(1,Math.floor(list.clientHeight/row.offsetHeight)-1);
        const next={Home:0,End:pts.length-1,PageUp:i-page,PageDown:i+page,ArrowUp:i-1,ArrowDown:i+1}[e.key];
        if(Number.isInteger(next)){
          e.preventDefault();choose(clamp(next,0,pts.length-1));
        }
      };
      row.draggable=true;
      row.ondragstart=e=>{from=i;e.dataTransfer.setData("text/plain",i);e.dataTransfer.effectAllowed="move"};
      row.ondragover=e=>{
        if(from<0||from===i)return;
        e.preventDefault();
        row.classList.add("drop");row.classList.toggle("after",from<i);
      };
      row.ondragleave=()=>row.classList.remove("drop","after");
      row.ondrop=e=>{if(from>=0){e.preventDefault();row.classList.remove("drop","after");move(from,i)}};
      row.ondragend=()=>{from=-1;each(".drop",r=>r.classList.remove("drop","after"))};
      if(!row.parentElement)list.append(row);
    });
  }
  const numField=(id,label,required=true)=>'<label>'+label+'<input type="number" step="any" min="-1000000" max="1000000" id="'+id+'"'+(required?" required":"")+'></label>';
  const textField=(id,label)=>'<label>'+label+'<input id="'+id+'" type="text" maxlength="100" autocomplete="off"></label>';
  const coords=prefix=>'<div class="field-row">'+numField(prefix+"x","X")+numField(prefix+"y","Y · height",false)+numField(prefix+"z","Z")+'</div>';
  const types=id=>'<label>Action<select id="'+id+'"><option value="draw">Travel</option><option value="stop">Stop</option><option value="fight">Fight</option></select></label>';
  const actions='<div id="action" role="group" aria-label="Waypoint action">'+
    [["draw","route","Travel"],["stop","stop","Stop"],["fight","fight","Fight"]].map(([key,glyph,name])=>
      '<button type="button" data-action="'+key+'">'+icon(glyph)+name+'</button>').join("")+'</div>';
  function detail(){
    const box=$("detail"),p=plan.points[selected];if(!p){box.replaceChildren();return}
    const role=!selected?"Start":selected===plan.points.length-1?"Destination":"Waypoint "+(selected+1);
    const fight=p.action==="fight";
    // Keep the controls alive while tabbing or clicking between coordinates.
    // Replacing the DOM on blur otherwise drops the pending focus or click.
    const layout=role+"-"+fight;
    if(!box.childElementCount||box.dataset.layout!==layout)box.innerHTML='<div class="editorhead"><h3>'+role+'</h3><div class="spacer"></div>'+
      button("crosshair","Center on point","center")+button("up","Move earlier","earlier")+
      button("down","Move later","later")+'<button id="remove" title="Delete waypoint" class="quiet">'+icon("trash")+'Delete</button></div>'+
      '<input type="text" id="point-name" aria-label="Waypoint name" title="Waypoint name" autocomplete="off" maxlength="100">'+
      (selected?actions:"")+
      (fight?'<div class="radius-row"><label for="radius">Fight radius</label>'+
        '<input type="range" min="1" max="50" step=".5" id="radius-drag" aria-label="Adjust fight radius">'+
        '<input type="number" id="radius" step="any" min="1" max="50"><span>u</span></div>':'')+
      coords("p")+'<div class="auto-row"><label class="auto-height"><input type="checkbox" id="auto-y"><span></span></label>'+
      '<button id="suggest" title="Suggest guides around mapped obstacles on the leg ending here">Find detour</button></div>';
    box.dataset.layout=layout;
    $("auto-y").checked=p.autoY??p.xyz[1]===null;
    $("auto-y").nextElementSibling.textContent=atlas.possibleWater(...plane(p))?"Possible water":"Terrain height";
    $("auto-y").title="When enabled, moving the point updates Y where ground is known. Uncheck to keep the height fixed.";
    $("suggest").hidden=!selected||!data.terrain.length;
    $("suggest").onclick=propose;
    $("auto-y").onchange=e=>change(()=>{
      p.autoY=e.target.checked;
      if(p.autoY)p.xyz[1]=atlas.ground(...plane(p));
    });
    $("point-name").value=p.name;
    each("#action button",el=>{
      el.setAttribute("aria-pressed",String(el.dataset.action===selectType(p)));
      el.onclick=()=>change(()=>typePoint(p,el.dataset.action));
    });
    $("earlier").disabled=!selected;$("later").disabled=selected===plan.points.length-1;
    $("center").onclick=()=>bringIntoView(true);
    $("remove").onclick=remove;
    $("earlier").onclick=()=>move(selected,selected-1);$("later").onclick=()=>move(selected,selected+1);
    if(fight){
      $("radius").value=p.radius;
      $("radius").onchange=e=>change(()=>p.radius=e.target.valueAsNumber);
      // Preview the circle while dragging. Store just one undo entry for
      // the committed radius and leave the route unchanged on cancellation.
      const slider=$("radius-drag");
      slider.value=p.radius;
      slider.oninput=()=>{stopPlaying();$("radius").value=slider.value;requestDraw()};
      slider.onchange=()=>change(()=>p.radius=slider.valueAsNumber);
      slider.onpointercancel=()=>{slider.value=$("radius").value=p.radius;requestDraw()};
    }
    $("point-name").onchange=e=>change(()=>{p.name=e.target.value.trim();p.autoName=!p.name});
    // Commit X/Y/Z as a single edit. A valid move around a right angle
    // can overlap a neighbor in either intermediate state. Preserve the
    // full precision of fields that the user left at the displayed value.
    const fields=[$("px"),$("py"),$("pz")];
    const shown=p.xyz.map(value=>value===null?"":String(round(value)));
    const changed=(el,j)=>el.validity.badInput||el.value!==shown[j];
    fields.forEach((el,j)=>{
      el.value=shown[j];
      el.title=p.xyz[j]==null?"Height unknown. Enter a measured height if available.":String(p.xyz[j]);
      if(j===1)el.placeholder="Unknown";
      el.onblur=e=>{
        if(fields.includes(e.relatedTarget)||!fields.some(changed))return;
        change(()=>{
          const manualHeight=changed(fields[1],1);
          p.xyz=fields.map((field,k)=>{
            if(!changed(field,k))return p.xyz[k];
            // Incomplete numbers such as "871e" also report an empty
            // value. Only an intentional blank clears a known height.
            if(k===1&&!field.value&&!field.validity.badInput)return null;
            return number(field,"XYZ"[k]);
          });
          if(manualHeight)p.autoY=false;
          else if(p.autoY)p.xyz[1]=atlas.ground(...plane(p));
        });
      };
    });
    box.onkeydown=e=>{
      if(!e.target.matches("input"))return;
      if(e.key==="Escape"&&fields.includes(e.target)){
        e.stopPropagation();fields.forEach((field,k)=>field.value=shown[k]);e.target.blur();
      }else if(e.key==="Enter")e.target.blur();
    };
    highlight();
  }
  // A suggested path is drawn separately. Only accepting inserts points,
  // with the authored endpoints and fight actions retained as-is.
  let proposal=null;
  function clearProposal(){
    proposal=null;$("proposal").hidden=true;requestDraw();
  }
  function checkedTrace(result){
    const trace=result?.model;
    if(!trace?.releasedAtEnd||trace.executionEligible!==false||trace.gameInputSent!==false)
      throw Error("Invalid offline result.");
    if((trace.treeSha256??null)!==(data.treeSha256??null))
      throw Error("The tree map changed. Reopen the planner before running.");
    if((trace.boundsSha256??null)!==(data.boundsSha256??null))
      throw Error("The obstacle map changed. Reopen the planner before running.");
    if((trace.adventureSha256??null)!==(data.adventureSha256??null)||
       (trace.regionSha256??null)!==(data.regionSha256??null)||
       (trace.linkSha256??null)!==(data.linkSha256??null)||
       (trace.hubSha256??null)!==(data.hubSha256??null)||
       (trace.passageSha256??null)!==(data.passageSha256??null)||
       (trace.passageOutlineSha256??null)!==(data.passageOutlineSha256??null)||
       (trace.landmarkSha256??null)!==(data.landmarkSha256??null)||
       (trace.landmarkOutlineSha256??null)!==(data.landmarkOutlineSha256??null)||
       (trace.obsidianSha256??null)!==(data.obsidianSha256??null)||
       (trace.eastSha256??null)!==(data.eastSha256??null)||
       (trace.approachSha256??null)!==(data.approachSha256??null)||
       (trace.islandSha256??null)!==(data.islandSha256??null)||
       (trace.islandOutlineSha256??null)!==(data.islandOutlineSha256??null)||
       (trace.seamTrunksSha256??null)!==(data.seamTrunksSha256??null)||
       (trace.landmarkSeamTrunksSha256??null)!==(data.landmarkSeamTrunksSha256??null)||
       (trace.islandSeamTrunksSha256??null)!==(data.islandSeamTrunksSha256??null)||
       (trace.linkOutlineSha256??null)!==(data.linkOutlineSha256??null)||
       (trace.hubOutlineSha256??null)!==(data.hubOutlineSha256??null)||
       (trace.outlineSha256??null)!==(data.outlineSha256??null))
      throw Error("The zone survey changed. Reopen the planner before running.");
    if((trace.waterReviewY??null)!==(data.waterReviewY??null))
      throw Error("The walking map changed. Reopen the planner before running.");
    return trace;
  }
  function detourShape(i,points,move=null){
    if((!move&&!points.length)||plan.points.length+points.length>500)return null;
    const guides=points.map((xyz,j)=>({name:"Detour "+i+"."+(j+1),xyz,autoY:true,
      kind:"guide",action:"travel",radius:null}));
    const at=index=>move?.index===index?{...plan.points[index],xyz:move.xyz}:plan.points[index];
    const via=[at(i-1),...guides,at(i)],line=via.map(plane);
    const crossings=routeReview(via,data.features,atlas.ground);
    if(crossings.incomplete||crossings.legs.length||terrainReview(via,atlas.ground).legs.length)return null;
    const added=line.slice(1).reduce((sum,p,j)=>sum+span(line[j],p),0)-span(line[0],line.at(-1));
    return {i,guides,line,added,move};
  }
  // Never move a stop, a fixed-height point or a combat zone. A freehand
  // destination is a travel guide in draft form. Mark it as a destination
  // on the detached list so the geometry helper can check the route roles.
  function* nearbyShapes(i){
    if(!desktop||activeTest()||plan.points.at(-1)?.kind!=="guide")return;
    const detached=plan.points.slice();
    detached[detached.length-1]={...detached.at(-1),kind:"destination"};
    for(const index of [i-1,i]){
      for(const xyz of suggestRelocations(detached,index,data.features,atlas.ground)){
        const move={index,xyz,old:plane(plan.points[index])};
        const start=index===i-1?xyz:plan.points[i-1].xyz,end=index===i?xyz:plan.points[i].xyz;
        const next=suggestDetour(start,end,data.features,atlas.ground);
        if(!next.direct&&!next.points.length)continue;
        const shape=detourShape(i,next.points,move);
        if(shape)yield shape;
      }
    }
  }
  function applyShape(route,shape){
    // Write the endpoint before inserting guides, while its index still
    // matches the original route. One acceptance means one undo step.
    if(shape.move)route.points[shape.move.index].xyz=shape.move.xyz.slice();
    // Inserting from the end preserves indices of earlier authored legs.
    for(const part of shape.batch?.slice().reverse()||[shape]){
      route.points.splice(part.i,0,...part.guides);
    }
  }
  function describeDetour({guides,added,move,batch}){
    const label=$("detour-summary");
    if(batch){
      label.textContent=plural(batch.length,"detour")+" · "+plural(guides.length,"guide")+" · +"+fmt(added)+" u";
      label.title="All original waypoints and actions stay in order";
    }else if(move){
      const [x,,z]=move.xyz;
      label.textContent="Move "+(move.index?"destination":"start")+" "+fmt(span(move.old,[x,z]))+" u · "+
        (guides.length?plural(guides.length,"guide"):"Direct path");
      label.title="New X "+fmt(x)+" · Z "+fmt(z);
    }else{
      label.textContent=plural(guides.length,"guide")+" · +"+fmt(added)+" units"+(desktop?"":" · Map estimate");
      label.title="";
    }
  }
  function frameProposal(){
    if(!proposal)return;
    const view=()=>[...atlas.location(),atlas.scale()];
    // Refit a changed candidate into the free part of the canvas. A pan
    // or zoom while the worker is checking it belongs to the user.
    if(proposal.view?.some((n,i)=>view()[i]!==n))return;
    const top=$("tools").offsetTop+$("tools").offsetHeight+23,bottom=$("proposal").offsetTop-23;
    const bounds=proposal.move?[...proposal.line,proposal.move.old]:proposal.line;
    const z=bounds.map(p=>p[1]);
    atlas.fit(bounds);
    const height=atlas.scale()*(Math.max(...z)-Math.min(...z));
    atlas.zoom(Math.min(.82,Math.max(24,bottom-top)/Math.max(1,height)));
    atlas.pan(0,(top+bottom-map.clientHeight)/2);
    proposal.view=view();
  }
  // Rehearse the exact tentative route, including stops and fights, before
  // adding anything to the user's plan or undo history. A clear polyline
  // can still produce a blocked steering step at a sloped bend.
  async function checkDetour(pending){
    const check=$("detour-check"),accept=$("accept-detour");
    const version=editVersion,typing=inputVersion;
    const current=()=>proposal===pending&&version===editVersion&&typing===inputVersion&&!drag;
    const simulate=async shape=>{
      const candidate=structuredClone(plan);
      applyShape(candidate,shape);
      labelNewPoints(candidate);
      if(candidate.mapSha256!==data.mapSha256||candidate.points.some(p=>p.xyz[1]===null))
        throw Error("Finish mapping the route first.");
      const key=TaxiPlan.stringify(exported(candidate));
      const result=await window.taxiRunOffline(key),trace=checkedTrace(result);
      const complete=trace.status==="arrived"&&!incomplete(trace)&&
        trace.requiredStops.length===trace.settledStops.length&&
        trace.requiredStops.every((stop,i)=>stop===trace.settledStops[i]);
      return {key,result,trace,complete};
    };
    check.dataset.state="pending";check.textContent="Checking the route…";accept.disabled=true;
    let passed=false;
    try{
      running=true;updateModel();
      const primary=await simulate(pending);
      if(!current())return;
      let winner=primary;
      const {routeIssue:issue,reason,status}=primary.trace,i=pending.i;
      // An early success with many tight corners can conceal a much
      // simpler path. Compare at most one grid shortcut, only inside the
      // proposed leg. Keep the first arrival unless every check improves
      // or holds, including the rehearsal with all its original fights.
      if(primary.complete&&!pending.batch&&!pending.move&&!pending.long&&pending.guides.length>=3&&
         primary.trace.tightBends?.filter(j=>j>=i&&j<i+pending.guides.length).length>=2){
        const points=suggestLongDetour(plan.points[i-1].xyz,plan.points[i].xyz,data.features,atlas.ground).points;
        const simpler=points.length<pending.guides.length&&detourShape(i,points);
        if(simpler&&simpler.added<=pending.added){
          check.textContent="Comparing a shorter path…";
          const alternative=await simulate(simpler);
          if(!current())return;
          if(alternative.complete&&alternative.trace.elapsedSeconds<primary.trace.elapsedSeconds&&
             alternative.trace.rejoins.length<=primary.trace.rejoins.length&&
             alternative.trace.minimumHealth>=primary.trace.minimumHealth){
            winner=alternative;Object.assign(pending,simpler);describeDetour(pending);
          }
        }
      }
      // Retry a motion refusal or a slope in the inserted section.
      // An unrelated bad height or a combat stop needs a different remedy.
      if(!pending.batch&&status==="blocked"&&(issue?issue.kind==="steep"&&issue.from>=i-1&&issue.to<=i+pending.guides.length:
        ["outside-ground-support","excessive-sweep-grade","predicted-corridor-exit",
         "unsupported movement sweep","unsupported terrain edge","possible-water","bridge-near-ground-trail",
         "no-heading-progress"].includes(reason)||reason.startsWith("mapped obstacle "))){
        const variants=function*(){
          // Give the nearest alternative endpoint priority. The second
          // pass through the local planner can make the turn wider.
          const start=pending.move?.index===i-1?pending.move.xyz:plan.points[i-1].xyz;
          const end=pending.move?.index===i?pending.move.xyz:plan.points[i].xyz;
          const first=pending.guides.map(p=>p.xyz);
          const alt=alternateDetours(start,end,data.features,atlas.ground,first);
          for(const points of alt){
            const shape=detourShape(i,points,pending.move);
            if(shape)yield shape;
          }
          if(pending.move){
            yield* pending.more;
          }else if(!pending.long){
            const points=suggestLongDetour(start,end,data.features,atlas.ground).points;
            if(points.length&&![first,...alt].some(p=>JSON.stringify(p)===JSON.stringify(points))){
              const shape=detourShape(i,points);
              if(shape)yield shape;
            }
          }
        };
        for(const shape of variants()){
          check.textContent="Checking another path…";
          const alternative=await simulate(shape);
          if(!current())return;
          if(alternative.complete){
            winner=alternative;Object.assign(pending,shape);describeDetour(pending);break;
          }
        }
      }
      const {key,result,trace}=winner;
      passed=winner.complete;
      if(passed){
        pending.checked={key,result};
        check.textContent=(winner!==primary?"Alternate path · arrived":treeDetour(trace)?
          "Tree detour · arrived":trace.tightBends?.length?
          "Tighter turns · arrived":"Simulation arrived")+" · "+fmt(trace.elapsedSeconds)+" s";
      }else{
        check.textContent=issue?"Blocked near #"+(issue.pointIndex+1)+" on the proposed route":
          "Route still blocked · "+stopExplanation(trace);
      }
    }catch{
      if(proposal===pending)check.textContent="Simulation unavailable · Map estimate only";
    }finally{
      running=false;updateModel();
      if(proposal===pending&&!current())clearProposal();
      if(proposal===pending){
        check.dataset.state=passed?"pass":"warn";
        // A relocation changes where a journey begins or ends. With no
        // complete rehearsal, leave the original endpoint untouched.
        accept.textContent=pending.batch?"Use detours":pending.move?(pending.move.index?"Move destination":"Move start"):
          passed?"Use detour":"Keep as draft";
        accept.disabled=!!(pending.move||pending.batch)&&!passed;frameProposal();requestDraw();
      }
    }
  }
  function findGuides(a,b){
    let long=span(plane(a),plane(b))>64;
    let result=(long?suggestLongDetour:suggestDetour)(a.xyz,b.xyz,data.features,atlas.ground);
    if(!long&&!result.points.length&&!result.endpoint&&!result.direct){
      long=true;result=suggestLongDetour(a.xyz,b.xyz,data.features,atlas.ground);
    }
    return {...result,long};
  }
  function flaggedLegs(){
    if(!desktop||mapOnly||activeTest()||model?.status==="arrived"||
       review.legs.some(w=>w.kind==="bridge")||warnings.size<2||warnings.size>8)return [];
    const legs=[...warnings].map(from=>from+1).sort((a,b)=>a-b);
    return legs.every(i=>{
      const a=plane(plan.points[i-1]),b=plane(plan.points[i]);
      const length=span(a,b);
      return length>=1&&length<=512&&atlas.ground(...a)!==null&&atlas.ground(...b)!==null;
    })?legs:[];
  }
  // Stage all affected legs together. A single proposed detour can be
  // impossible to validate when the following exit is also blocked.
  // Yield between searches so an edit or Cancel can abandon the work.
  async function proposeAll(){
    if(running)return;
    const legs=flaggedLegs();
    if(!legs.length)return;
    setMode("select");reset();useModel=false;profile();updatePlayer();$("notice").hidden=true;
    const pending={line:plan.points.map(plane),batch:[],guides:[],added:0,i:legs.at(-1)};
    proposal=pending;
    const check=$("detour-check");
    $("proposal").hidden=false;$("accept-detour").disabled=true;$("accept-detour").textContent="Use detours";
    $("detour-summary").textContent="Checking "+plural(legs.length,"leg");
    check.dataset.state="pending";
    running=true;updateModel();
    try{
      for(const i of legs){
        check.textContent="Leg "+i+" → "+(i+1);
        await new Promise(requestAnimationFrame);
        if(proposal!==pending||drag)return;
        const result=findGuides(plan.points[i-1],plan.points[i]);
        const part=detourShape(i,result.points);
        if(!part||plan.points.length+pending.guides.length+part.guides.length>500){
          choose(i);
          notice("Check leg "+i+" → "+(i+1)+". No combined change applied.");return;
        }
        pending.batch.push(part);pending.guides.push(...part.guides);pending.added+=part.added;
      }
      const staged={points:plan.points.slice()};
      applyShape(staged,pending);
      pending.line=staged.points.map(plane);
      describeDetour(pending);frameProposal();requestDraw();
    }catch{
      clearProposal();notice("Could not prepare all detours. Your route is unchanged.");return;
    }finally{
      running=false;updateModel();
      if(proposal===pending&&drag)clearProposal();
    }
    if(proposal===pending)await checkDetour(pending);
  }
  function propose(){
    if(running)return;
    $("notice").hidden=true;
    setMode("select");reset();useModel=false;updateModel();profile();updatePlayer();
    const i=selected,a=plan.points[i-1],b=plan.points[i];
    if(!a||!b)return;
    if(review.legs.some(w=>w.index===i-1&&w.kind==="bridge")){
      notice("Bridge crossing needs a verified deck surface. No terrain detour applied.");return;
    }
    if([a,b].some(p=>atlas.ground(...plane(p))===null)){
      notice([a,b].some(p=>atlas.possibleWater(...plane(p)))?"Possible water at an endpoint. Choose higher ground.":
        "No local terrain at an endpoint. Choose two points on covered ground.");return;
    }
    const result=findGuides(a,b);
    if(!result.points.length&&!result.endpoint){notice(result.reason);return}
    if(plan.points.length+result.points.length>500){notice("Detour exceeds the 500-point limit.");return}
    if(result.endpoint){
      const more=nearbyShapes(i);
      const first=more.next().value;
      if(!first){notice(result.reason);return}
      proposal={...first,more};
    }else{
      proposal=detourShape(i,result.points);
      if(proposal)proposal.long=result.long;
    }
    if(!proposal){
      notice("No detour passed the available terrain and footprint checks.");return;
    }
    describeDetour(proposal);
    $("accept-detour").textContent="Use detour";$("accept-detour").disabled=false;
    $("detour-check").textContent="";
    $("proposal").hidden=false;
    if(desktop)checkDetour(proposal);
    frameProposal();
  }
  $("decline-detour").onclick=clearProposal;
  $("accept-detour").onclick=()=>{
    if(!proposal||running||(proposal.move||proposal.batch)&&!proposal.checked)return;
    const {i,guides,checked,move}=proposal;
    change(()=>{applyShape(plan,proposal);selected=move?.index===0?0:i+guides.length});
    // Offer Show run immediately, without interrupting continued editing
    // or replaying a trace that belongs to another route or stress test.
    if(checked&&checked.key===currentKey&&!lastTrial){
      clearRun();lastResultKey=currentKey;models.set(currentKey,checked.result.model);
      compareRuns(checked.result);render();
    }
  };
  function drawNotes(){
    const problems=new Set([...warnings,...terrain.legs.map(w=>w.index)]).size;
    $("checks").classList.toggle("warn",!!problems||!!review.incomplete||plan.mapSha256!==data.mapSha256);
    $("check-label").textContent=plan.mapSha256!==data.mapSha256?"Map revision differs":
      review.incomplete?"Partial obstacle review":
      !plan.points.length?"Route notes":problems?plural(problems,"leg")+" to review":
      review.missingHeight?plural(review.missingHeight,"unknown height"):
      "Route notes · "+plural(plan.points.filter(p=>p.kind==="hard_stop").length,"planned stop");
  }
  $("checks").onclick=()=>{
    dialog("Route notes",'<div id="items"></div><p>Amber dashes mark uncertain terrain, object crossings or slopes over 50%. Projections can span open space or a different floor. The map covers only part of the world.</p>'+
      '<p>Travel time assumes 6 units per second and excludes stops. Each fight is a planned pause with a radius. Online use needs fresh position, clearance, and combat checks.</p>');
    const parent=$("items");
    const multiple=flaggedLegs();
    if(multiple.length&&!running){
      const all=document.createElement("button");
      all.id="fix-all";all.type="button";all.className="primary";
      all.textContent="Find detours for "+plural(multiple.length,"leg");
      all.onclick=()=>{modal.close();proposeAll()};
      parent.append(all);
    }
    function item(text,fn){
      const el=document.createElement(fn?"button":"p");el.textContent=text;
      if(fn){el.type="button";el.onclick=()=>{modal.close();fn()}}
      parent.append(el);
    }
    item((plan.intent==="travel_and_defend"?"Travel and defend":"Travel")+" · "+plural(plan.points.length,"point")+
        " · "+plural(plan.points.filter(p=>p.kind==="hard_stop").length,"planned stop"));
    if(plan.mapSha256!==data.mapSha256)item("This file references different map data. Compare positions before reuse.");
    if(length){
      const portion=Math.min(100,Math.floor(100*terrain.knownXZ/length+1e-7));
      item("Terrain sampled on "+portion+"% of the route"+(terrain.maxGrade===null?".":" · Rise "+
        fmt(terrain.uphill)+" · Fall "+fmt(terrain.downhill)+" · Peak grade "+fmt(terrain.maxGrade*100)+"%"));
    }
    if(review.missingHeight)item(plural(review.missingHeight,"point")+" with unknown height. On a bridge, ground height can be far below the deck.");
    if(terrain.legs.some(w=>w.water))item("Possible water at or below Y "+data.waterReviewY+
      (data.terrain.some(g=>g.waterReviewY>data.waterReviewY)?" or a higher local lake level":"")+
      ". Walking requires higher ground or a supported deck. Swimming is not modeled.");
    if(model?.routeIssue)item(issueText(model.routeIssue),()=>focusIssue(model.routeIssue));
    if(deckReview)item("Modeled across the bridge using deck triangles and static collision checks. Moving objects remain uncertain.");
    if(review.incomplete)item("Some legs exceed the obstacle review limit. Check shorter sections separately.");
    else if(!deckReview&&!review.legs.length)item(plan.points.length<2?"Add at least two points to save a route.":"No marked footprint crossings found. Unmapped hazards may remain.");
    const notes=new Map();
    function legNote(i,reason){
      if(!notes.has(i))notes.set(i,[]);
      notes.get(i).push(reason);
    }
    for(const w of review.legs)legNote(w.index,(w.name||w.kind)+(w.kind==="bridge"?" · check deck height":""));
    for(const w of terrain.legs){
      if(w.kind!=="steep")legNote(w.index,w.water?"Possible water":w.kind==="unknown"?"Terrain unknown":"Partial terrain");
      if(w.maxGrade>.5)legNote(w.index,"Steep · "+fmt(w.maxGrade*100)+"% grade");
    }
    for(const [i,issues] of [...notes].sort(([a],[b])=>a-b)){
      item("Leg "+(i+1)+" → "+(i+2)+" · "+issues.join(" · "),()=>{
        choose(i+1);atlas.fit(plan.points.slice(i,i+2).map(plane));
      });
    }
  };
  function profileHeight(x,z){
    if(!deckReview||atlas.ground.onStrip(x,z)||!atlas.isBridge(x,z))return atlas.ground(x,z);
    const floor=atlas.terrainHeight(x,z),deck=atlas.deckHeight(x,z);
    return floor===null||deck===null?floor:Math.max(floor,deck);
  }
  function showZones(pts){
    const bar=$("route-zones"),{visits}=directory.summary(pts);
    bar.replaceChildren();bar.hidden=visits.length<2;
    if(bar.hidden)return;
    visits.forEach(({zone,index},i)=>{
      const b=document.createElement("button");
      b.type="button";b.textContent=zone;b.title="Show "+zone+" from waypoint "+(index+1);
      b.onclick=()=>{
        choose(index);
        const group=pts.slice(index,visits[i+1]?.index);
        if(group.length===1)atlas.center(...plane(pts[index]),.6);
        else atlas.fit(group.map(plane));
      };
      bar.append(b);
    });
  }
  function render(changed=false){
    clearProposal();reset();
    if(changed)editVersion++;
    const pts=plan.points;
    $("title").textContent=$("title").title=plan.name;
    $("title").classList.toggle("long-name",plan.name.length>19);
    const naming=desktop&&plan.name==="New route"&&!draft;
    $("title").hidden=naming;
    $("draft-name").hidden=!naming;
    if(document.activeElement!==$("draft-name"))$("draft-name").value="";
    $("defend").checked=plan.intent==="travel_and_defend";
    $("zone").textContent=plan.zone;$("zone").title="Edit route · "+(plan.intent==="travel"?"Travel":"Travel and defend");
    document.title=plan.name+" · RiftTaxi";
    $("undo").disabled=!past.length;$("redo").disabled=!future.length;
    $("count").textContent=pts.length;
    $("save").disabled=$("play").disabled=$("scrub").disabled=pts.length<2;
    $("fit").disabled=!pts.length;
    $("add-coord").disabled=pts.length>=500;
    distances=[];length=0;
    pts.forEach((p,i)=>{if(i)length+=span(plane(pts[i-1]),plane(p));distances.push(length)});
    $("distance").textContent=display(length)+" u";$("duration").textContent=clock(length);
    showZones(pts);
    if(!manualSpeed)$("speed").value=length>4500?"128":length>1200?"32":desktop?"2":"1";
    $("fights").textContent=pts.filter(p=>p.action==="fight").length;
    currentKey=pts.length>1?TaxiPlan.stringify(exported(plan)):null;
    model=currentKey?models.get(currentKey):null;
    review=routeReview(pts,data.features,atlas.ground);
    // The first projected object on a leg can differ from the object
    // actually hit by the actor. Check the reported body independently.
    // A single outgoing leg is unambiguous even with a lateral contact.
    if(model?.status==="blocked"&&!model.routeIssue&&model.reason.startsWith("mapped obstacle ")){
      const label=model.reason.slice("mapped obstacle ".length),start=model.settledStops.at(-1)??0;
      const end=model.requiredStops[model.settledStops.length];
      const tree=label.startsWith("tree "),prefix=label.slice(5)+"#trunk-";
      const shapes=data.features.filter(f=>tree?f.id?.startsWith(prefix):f.name===label);
      const matches=routeReview(pts,shapes).legs.filter(w=>w.index>=start&&w.index<end);
      const from=end===start+1?start:matches.length===1?matches[0].index:null;
      if(shapes.length&&from!==null){
        model.routeIssue={kind:tree?"tree":"object",pointIndex:from+1,from,to:from+1,name:shapes[0].name};
      }
    }
    // Before a run, broad footprints are still useful warnings. After a
    // successful simulation only the exact deck and platform placements
    // checked on the strip can replace their own projected warnings.
    const deckNote=w=>w.kind==="bridge"||atlas.ground.stripProxy(w)&&
      atlas.ground.onStrip(...plane(pts[w.index]))&&atlas.ground.onStrip(...plane(pts[w.index+1]));
    deckReview=!!model?.surfaceModel&&model.status==="arrived"&&review.legs.some(deckNote);
    if(deckReview)review.legs=review.legs.filter(w=>!deckNote(w));
    terrain=terrainReview(pts,profileHeight,atlas.possibleWater);
    warnings=new Set([...review.legs,...terrain.legs].map(w=>w.index));
    mapOnly=pts.length>=2&&!model&&(pts.some(p=>p.xyz[1]===null)||directory.isOutline(pts));
    // Use the arrival waypoint for leg warnings, just like Route notes.
    // An unknown waypoint height is more specific than a partial leg.
    pointIssues=new Map();
    for(const w of terrain.legs)pointIssues.set(w.index+1,w.water?"Possible water":w.maxGrade>.5?"Steep slope":
      w.kind==="unknown"?"Unknown terrain":"Partial terrain");
    for(const w of review.legs)pointIssues.set(w.index+1,w.kind==="bridge"?"Bridge height":w.id.includes("#trunk-")?"Tree crossing":"Object crossing");
    pts.forEach((p,i)=>{
      const message=locationWarning(...plane(p),p.xyz[1]);
      if(message&&!atlas.isBridge(...plane(p)))pointIssues.set(i,message);
      else if(p.xyz[1]===null)pointIssues.set(i,"Unknown height");
    });
    if(model?.routeIssue){
      const issue=model.routeIssue;
      warnings.add(issue.from);
      pointIssues.set(issue.pointIndex,issueText(issue,true));
    }
    waypoints();detail();drawNotes();updateModel();sampleElevations();profile();updatePlayer();requestDraw();hint();
    if(changed)remember();
  }
  // Simulate distance along the drawn polyline only. Heights are annotations
  // and never steer an actor. A long animation frame cannot skip a hard stop.
  const pace=6;
  function traceAt(seconds){
    // Use the most recent modeled observation, including stationary holds.
    // Yaw is measured from +Z toward -X. Screen Z increases downward.
    let lo=0,hi=model.samples.length;
    while(lo<hi){
      const mid=(lo+hi)>>1;
      if(model.samples[mid].time<=seconds+1e-8)lo=mid+1;else hi=mid;
    }
    const s=model.samples[Math.max(0,lo-1)];
    if(!s)return null;
    const hit=model.simulatedActions.some(a=>a.time<=seconds+1e-8&&seconds-a.time<.75);
    return {sampleIndex:Math.max(0,lo-1),xy:plane(s),angle:Math.PI/2+s.yaw*Math.PI/180,i:s.pointIndex,state:s.state,
      health:s.health,hit,combat:s.combat,remaining:s.hostilesLeft,held:s.heldSeconds,
      defense:s.defense,emergency:s.emergency,lastStand:s.lastStand,reinforced:s.reinforced,restOnly:s.restOnly,showHealth:model.damagePerSecond>0,
      turnsPassed:s.turnsPassed,lateGroup:s.lateGroup,
      anchor:s.returnTo?[s.returnTo[0],s.returnTo[2]]:s.turnsPassed!==undefined?plane({xyz:model.rejoins[s.returnIndex].anchor}):null,
      correction:model.rejoins[s.returnIndex]};
  }
  function clock(d){
    const t=Math.round(d/pace);
    return (t>=3600?Math.floor(t/3600)+":":"")+String(Math.floor(t/60)%60).padStart(2,"0")+":"+String(t%60).padStart(2,"0");
  }
  function at(d){
    let i=1;
    while(i<distances.length-1&&distances[i]<d)i++;
    const [x,z]=plane(plan.points[i-1]),[u,v]=plane(plan.points[i]);
    const f=clamp((d-distances[i-1])/(distances[i]-distances[i-1]),0,1);
    return {xy:[x+(u-x)*f,z+(v-z)*f],angle:Math.atan2(v-z,u-x),i};
  }
  function sampleElevations(){
    altitudes=[];
    if(!length)return;
    const count=clamp(Math.ceil(length*2),50,1100);
    for(let k=0;k<=count;k++){
      const [a,b]=at(length*k/count).xy;
      altitudes.push(profileHeight(a,b));
    }
  }
  function profile(){
    const el=$("elevation"),w=el.clientWidth,h=el.clientHeight,ratio=clamp(devicePixelRatio,1,2);
    el.width=w*ratio;el.height=h*ratio;
    const ctx=el.getContext("2d");ctx.scale(ratio,ratio);
    if(useModel){
      // The model's scrubber represents actual sample times. A distance
      // profile would incorrectly collapse each stationary encounter.
      $("elev-info").textContent="Simulated · "+model.scenario+" · "+fmt(model.elapsedSeconds)+" s";
      const colors={moving:"#63d5ba",aligning:"#95c5ff",settled:"#ffd69c",holding:"#ff8877",
        quiet:"#b0ed9f",stopped:"#ff8877",blocked:"#ff8877"};
      model.samples.forEach((s,i)=>{
        const x=s.time*w/(model.elapsedSeconds||1),end=model.samples[i+1]?.time??model.elapsedSeconds;
        ctx.fillStyle=colors[s.state]||"#86a1a8";
        ctx.fillRect(x,s.state==="moving"?h*.4:5,Math.max(1,end*w/(model.elapsedSeconds||1)-x+.4),s.state==="moving"?h*.2:h-10);
      });
      if(model.damagePerSecond&&model.samples.length){
        // HP is measured on the same clock as the release and steering trace.
        ctx.beginPath();
        for(const s of model.samples){
          ctx.lineTo(s.time*w/(model.elapsedSeconds||1),4+(100-s.health)*(h-8)/100);
        }
        ctx.lineWidth=3;ctx.strokeStyle="#102120";ctx.stroke();
        ctx.lineWidth=1.5;ctx.strokeStyle="#fff4ca";ctx.stroke();
        $("elev-info").textContent="Simulated HP · Lowest "+model.minimumHealth+"% · "+fmt(model.elapsedSeconds)+" s";
      }
      return;
    }
    const values=altitudes.filter(Number.isFinite);
    const low=Math.min(...values),high=Math.max(...values);
    $("elev-info").textContent=values.length?
      (values.length<altitudes.length?"Partial terrain":"Terrain")+" · Y "+fmt(low)+"–"+fmt(high)+
      (terrain.maxGrade!==null?" · "+fmt(terrain.maxGrade*100)+"% max grade":""):"No terrain samples";
    ctx.fillStyle="#405159";ctx.fillRect(0,h-4,w,1);
    let previous=null;
    altitudes.forEach((a,i)=>{
      const u=i*w/(altitudes.length-1),v=h-5-(a-low)/Math.max(1,high-low)*(h-12);
      if(a===null){previous=null;return}
      if(previous){
        ctx.beginPath();ctx.moveTo(...previous);ctx.lineTo(u,v);
        ctx.strokeStyle="#74cdb6";ctx.lineWidth=1.6;ctx.stroke();
        ctx.lineTo(u,h-4);ctx.lineTo(previous[0],h-4);ctx.closePath();ctx.fillStyle="#4ebda65c";ctx.fill();
      }
      previous=[u,v];
    });
    if(length)distances.forEach((d,i)=>{
      const p=plan.points[i],stop=p.kind==="hard_stop";
      ctx.fillStyle=stop?(p.action==="fight"?"#ff8e7b":"#ffcb78"):"#c5ded79c";
      ctx.fillRect(d/length*(w-3),stop?1:h-10,stop?3:2,stop?h-1:9);
    });
  }
  function updatePlayer(){
    const total=duration();
    $("timer").textContent=clock(progress)+" / "+clock(total);
    $("scrub").value=total?Math.round(progress/total*10000):0;
    const atEnd=total&&progress>=total;
    if(playing)$("draw-help").hidden=true;
    else hint();
    const position=useModel?traceAt(progress/pace):length&&(progress>0||playing||hold>=0)?at(progress):null;
    player=position||null;
    const caption=playing?"Pause":hold>=0&&!atEnd?"Continue":atEnd?"Replay":progress?"Resume":useModel?"Play trace":"Preview";
    if($("play").textContent!==caption)$("play").innerHTML=icon(playing?"pause":"play")+caption;
    $("rewind").disabled=!progress&&!playing;
    const p=plan.points[hold];
    $("play-info").textContent=useModel?(!position||!total||atEnd?outcome(model)+" · "+
      (model.status==="arrived"?plan.points.at(-1).name:stopExplanation(model)):
      (position.defense==="requested"?"Simulated heal requested":position.defense==="confirmed"?"Health restored":
        position.reinforced?"Shield down · "+(model.repeated?(model.lateHostiles===2?"pair ":"group ")+position.lateGroup:
          "+"+plural(position.reinforced,"attacker")):position.restOnly?"Resting after combat":
        position.lastStand?"Shield down":position.emergency?"Backup shield test":position.hit?"Sweeping Strike [4]":
        position.combat?"Combat":position.correction?.reroute?"Rerouting":
        position.anchor?"Rejoining route":position.state==="holding"?"Recovering":"Taxi · "+position.state)+
      (position.remaining===undefined?"":" · "+position.remaining+" left")+
      (position.held===undefined?"":" · Hold "+fmt(position.held)+" s")+
      (position.turnsPassed!==undefined?" · "+position.turnsPassed+"/"+position.correction.switchbacks+" turns":
        position.correction?.advanceXZ>0?" · "+fmt(position.correction.advanceXZ)+" units ahead":"")+
      " · "+position.health+"% HP · "+plan.points[position.i].name):
      p?(p.action==="fight"?"Fight area · "+p.radius+" u · ":"Required stop · ")+p.name+(atEnd?" · End of preview":""):
      atEnd?"End of preview · "+plan.points.at(-1).name:
      position?(playing?"Moving to ":"Paused before ")+plan.points[position.i].name+" · "+fmt(progress)+" u":
      "Offline preview · 6 units/s · Stops excluded from time";
    if(!useModel&&length&&terrain.legs.some(w=>w.kind==="unknown"||w.kind==="partial")){
      $("play-info").textContent="Map preview only · "+(position?
        atEnd?"End of outline":$("play-info").textContent:terrain.legs.some(w=>w.water)?"Possible water":"Terrain incomplete");
    }else if(mapOnly&&!useModel){
      $("play-info").textContent="Map preview only · "+(position?
        atEnd?"End of outline":$("play-info").textContent:"Missing terrain heights");
    }
    if(desktop&&mapOnly&&!useModel){
      const label=playing?"Pause trip":"Preview trip";
      if($("run-offline").textContent!==label)$("run-offline").innerHTML=icon(playing?"pause":"play")+label;
    }
    if(position){
      const [u,v]=atlas.screen(position.xy);
      if(u<26||v<75||u>map.clientWidth-66||v>map.clientHeight-40)atlas.center(...position.xy);
    }
    requestDraw();
  }
  function stopPlaying(){if(playing){playing=false;updatePlayer()}}
  function reset(){playing=false;hold=-1;progress=0;player=null}
  function tick(timestamp){
    if(!playing)return;
    const next=Math.min(duration(),progress+clamp((timestamp-lastTick)/1000,0,.25)*pace*Number($("speed").value));
    lastTick=timestamp;
    hold=useModel?-1:distances.findIndex((d,i)=>d>progress&&d<=next&&plan.points[i].kind==="hard_stop");
    progress=hold>=0?distances[hold]:next;
    if(hold>=0||progress>=duration())playing=false;
    updatePlayer();
  }
  $("play").onclick=()=>{
    if(playing){stopPlaying();return}
    if(progress>=duration())reset();
    playing=true;hold=-1;lastTick=performance.now();updatePlayer();
  };
  $("rewind").onclick=()=>{reset();updatePlayer();fit()};
  $("scrub").oninput=e=>{
    playing=false;hold=-1;progress=duration()*(+e.target.value/10000);updatePlayer();
  };
  document.addEventListener("visibilitychange",()=>{if(document.hidden)stopPlaying()});
  // Canvas interactions are transactions. A cancelled drag restores the
  // original geometry and a completed drag creates exactly one undo step.
  function requestDraw(){
    if(frame)return;
    frame=requestAnimationFrame(t=>{
      frame=null;
      if(playing)tick(t);
      const insertion=mouse&&!drag&&!space&&!playing&&hover<0&&mode!=="pan"&&mode!=="trace"&&!radiusAt(mouse)?
        segment(mouse)?.projected:null;
      const points=plan.points;
      const radius=$("radius-drag");
      let preview=radius&&(radius.matches(":active")||drag?.radius&&drag.moved)?points.map((p,i)=>
        i===selected?{...p,radius:radius.valueAsNumber}:p):points;
      // A line drag previews the extra waypoint without publishing it to
      // history, drafts, the sidebar or the running simulation until drop.
      const bending=drag?.moved&&drag.bend;
      if(bending){
        preview=points.slice();
        preview.splice(bending.i,0,newPoint(atlas.world(mouse).map(round),bending.type));
      }
      const editing=bending||drag?.moved&&drag.i>=0, replay=useModel&&!editing;
      atlas.draw({points:preview,selected:bending?bending.i:selected,hover,drag,mode:space?"pan":mode,mouse,
        player:editing?null:player,warnings:editing?null:warnings,insertion,
        trace:replay?model.samples:null,blockers:replay?model.blockers:[],suggestion:proposal?.line,relocation:proposal?.move});
      pointerText();
    });
  }
  function pointerText(){
    const [x,z]=mouse?atlas.world(mouse):atlas.location();
    const placing=mouse&&!space&&!playing&&(!drag?hover<0&&mode!=="pan"&&mode!=="select":
      drag.moved&&(drag.i>=0||drag.bend||drag.stroke));
    const message=placing?locationWarning(x,z):"";
    const tip=$("placement-tip");
    tip.hidden=!message;
    if(message){
      $("tooltip").hidden=true;
      tip.textContent=message;
      tip.style.left=clamp(mouse[0]+14,4,map.clientWidth-tip.offsetWidth-4)+"px";
      tip.style.top=clamp(mouse[1]-tip.offsetHeight-12,4,map.clientHeight-tip.offsetHeight-4)+"px";
    }
    const coverage=atlas.layers.coverage&&atlas.coverageAt(x,z);
    const scope=coverage&&({bounds:"Bounds only",objects:"Object survey",partial:"Partial objects"})[coverage];
    $("coords").textContent="X "+fmt(x)+"   Z "+fmt(z)+(atlas.possibleWater(x,z)?"   Possible water":"   Y "+fmt(atlas.ground(x,z)))+
      (scope?"   ·   "+scope:"");
    if(atlas.layers.deck){
      const y=atlas.deckHeight(x,z),p=data.deck.center[9];
      const floor=y===null?atlas.terrainHeight(p[0],p[2]):atlas.terrainHeight(x,z);
      $("deck-measure").textContent=(y===null?"Crest":"Deck")+" Y "+fmt(y??p[1])+" · Ground Y "+fmt(floor);
    }
  }
  function fit(){atlas.fit(plan.points.map(plane))}
  function hint(){
    const count=plan.points.length;
    const drawing=!space&&!playing&&(["draw","fight","stop","trace"].includes(mode)||count<2&&mode==="select");
    $("draw-help").hidden=!drawing;
    $("finish-drawing").hidden=count<2;
    $("draw-prompt").textContent=mode==="trace"?"Drag to trace a path":!count?"Click the map to set your start":
      mode==="fight"?"Click the map or a marker to add a fight":
      mode==="stop"?"Click the map or a marker to add a stop":
      count===1?"Click again to set a destination":"Click to extend · Drag points to move";
    $("hint").textContent=space||mode==="pan"?"Drag the map · Scroll to zoom":"";
  }
  $("finish-drawing").onclick=()=>{setMode("select");map.focus({preventScroll:true})};
  function setMode(next){
    clearProposal();stopPlaying();mode=next;
    if(next!=="select"&&next!=="pan"&&useModel){
      reset();useModel=false;updateModel();profile();updatePlayer();
    }
    each("[data-mode]",el=>el.setAttribute("aria-pressed",String(el.dataset.mode===mode)));
    hint();cursor();requestDraw();
  }
  function cursor(near=false){
    if(drag?.radius){map.style.cursor=drag.radius.cursor;return}
    map.style.cursor=space||mode==="pan"?(drag?"grabbing":"grab"):mode==="trace"?"crosshair":hover>=0?"move":
      mode==="select"&&plan.points.length>=2?(near?"copy":"grab"):"crosshair";
  }
  // Keep the same visibility rules as the canvas. A drag captures the
  // original grip, even if another side of the circle becomes more visible.
  function radiusAt(pos){
    if(space||mode==="pan"||mode==="trace"||player||useModel)return null;
    const handle=atlas.radiusHandle(plan.points,selected);
    return handle?.hit(pos)?handle:null;
  }
  function pixel(e){
    const box=map.getBoundingClientRect();return [e.clientX-box.left,e.clientY-box.top];
  }
  function segment(pos){
    let best=9,result=null;
    for(let i=1;i<plan.points.length;i++){
      const a=atlas.screen(plane(plan.points[i-1])),b=atlas.screen(plane(plan.points[i]));
      const dx=b[0]-a[0],dz=b[1]-a[1],t=((pos[0]-a[0])*dx+(pos[1]-a[1])*dz)/(dx*dx+dz*dz);
      if(!(t>0&&t<1))continue;
      const projected=[a[0]+t*dx,a[1]+t*dz],gap=span(projected,pos);
      if(gap<best){best=gap;result={i,projected}}
    }
    return result;
  }
  function tooltip(){
    const el=$("tooltip");el.hidden=true;
    if(!mouse||drag||space||mode==="pan"||mode==="trace")return;
    const p=plan.points[hover],grip=!p&&radiusAt(mouse),near=!p&&!grip&&segment(mouse);
    let text="";
    if(p)text=p.name+(p.action==="fight"?" · Fight within "+p.radius+" u":"")+"\nX "+fmt(p.xyz[0])+"   Y "+fmt(p.xyz[1])+"   Z "+fmt(p.xyz[2]);
    else if(grip)text="Drag to resize fight area · "+plan.points[selected].radius+" u";
    else if(near)text="Click to insert "+(mode==="fight"?"a fight":mode==="stop"?"a stop":"a point")+" · Drag to bend the route";
    else{
      const [x,z]=atlas.world(mouse);
      const mark=atlas.reviewAt(mouse);
      const f=atlas.scale()>.7&&atlas.feature(x,z);
      if(mark)text=mark.name+" · Extent unknown\nX "+fmt(mark.xyz[0])+"   Z "+fmt(mark.xyz[2]);
      else if(atlas.ground.onStrip(x,z)&&atlas.ground(x,z)!==null)
        text="Obsidian Bridge · Measured strip\nSurface Y "+fmt(atlas.ground(x,z))+" · Ground Y "+fmt(atlas.terrainHeight(x,z));
      else if(f)text=f.name+(f.kind==="bridge"?" · Check deck height":f.kind==="trunk"?" · Near ground":
        f.kind==="tree"?" · Full tree outline":f.kind==="bound"?" · Conservative bounds":"");
    }
    if(grip)map.style.cursor=grip.cursor;else cursor(near);
    if(!text)return;
    el.textContent=text;el.hidden=false;
    el.style.left=clamp(mouse[0]+18,5,map.clientWidth-el.offsetWidth-6)+"px";
    el.style.top=clamp(mouse[1]-el.offsetHeight-12,5,map.clientHeight-el.offsetHeight-6)+"px";
  }
  // Freehand mode appends only travel points. Simplification uses screen
  // distance converted at the current zoom, with the two ends retained.
  // Reject overlong strokes atomically instead of truncating a path.
  function addStroke(d){
    if(d.overflow){notice("Trace too long. Draw this path in shorter sections.");return}
    if(!d.moved){notice("Drag across the map to trace a path.");return}
    const last=plan.points.at(-1),stroke=d.stroke;
    if(last&&span(atlas.screen(plane(last)),stroke[0])<14)stroke[0]=atlas.screen(plane(last));
    const coords=simplifyStroke(stroke,2.6).map(p=>atlas.world(p).map(round));
    let previous=last&&plane(last);
    const extra=[];
    for(const [x,z] of coords){
      if(previous&&span(previous,[x,z])<.0001)continue;
      const i=plan.points.length+extra.length;
      extra.push({name:i?"Guide "+(i+1):"Start",autoName:true,kind:"guide",xyz:[x,atlas.ground(x,z),z],
        action:"travel",radius:null,autoY:true});
      previous=[x,z];
    }
    if(!extra.length)return;
    if(plan.points.length+extra.length>500){notice("Too many bends for one route. Trace a shorter section.");return}
    change(()=>{plan.points.push(...extra);selected=plan.points.length-1});
  }
  map.onpointerdown=e=>{
    if(drag||e.button>1)return;
    e.preventDefault();map.focus({preventScroll:true});stopPlaying();
    const pos=pixel(e),pan=space||mode==="pan"||e.button===1;
    const trace=!pan&&mode==="trace";
    const i=pan||trace?-1:atlas.hit(pos,plan.points,selected);
    drag={id:e.pointerId,origin:pos,last:pos,i,pan,previous:snapshot(),moved:false};
    if(i<0&&!pan&&!trace)drag.radius=radiusAt(pos);
    // Hit-test the original press. The pointer will normally be clear
    // of the line by the time the drag passes the movement threshold.
    if(i<0&&!pan&&!trace&&!drag.radius&&plan.points.length<500){
      const near=segment(pos);
      if(near)drag.bend={i:near.i,type:mode==="select"?"draw":mode};
    }
    if(trace)drag.stroke=[pos];
    map.setPointerCapture(e.pointerId);$("tooltip").hidden=true;
    if(i>=0){clearProposal();selected=i;detail()}
    hover=i;cursor();requestDraw();
  };
  map.onpointermove=e=>{
    mouse=pixel(e);
    if(drag){
      if(drag.id!==e.pointerId)return;
      if(span(mouse,drag.origin)>3)drag.moved=true;
      if(!drag.moved)return;
      if(drag.stroke){
        if(drag.stroke.length>=4095)drag.overflow=true;
        else if(span(mouse,drag.stroke.at(-1))>=1.5)
          drag.stroke.push([clamp(mouse[0],0,map.clientWidth),clamp(mouse[1],0,map.clientHeight)]);
      }else if(drag.radius){
        // Preview using the same slider and text readout. Keep the plan
        // untouched until release so one gesture makes a single undo step.
        if(proposal)clearProposal();
        $("radius-drag").value=$("radius").value=drag.radius.radius(mouse,drag.origin);
      }else if(drag.bend){
        if(proposal)clearProposal();
        map.style.cursor="grabbing";
      }else if(drag.i>=0){
        const [x,z]=atlas.world(mouse).map(round);
        const p=plan.points[drag.i];
        p.xyz=[x,p.autoY?atlas.ground(x,z):p.xyz[1],z];
      }else{
        atlas.pan(mouse[0]-drag.last[0],mouse[1]-drag.last[1]);
        map.style.cursor="grabbing";
      }
      drag.last=mouse;
    }else{
      hover=atlas.hit(mouse,plan.points,selected);tooltip();
    }
    requestDraw();
  };
  function cancelDrag(){
    if(!drag)return;
    const saved=drag;drag=null;
    if(map.hasPointerCapture(saved.id))map.releasePointerCapture(saved.id);
    restore(saved.previous);hover=-1;render();cursor();
  }
  map.onpointercancel=map.onlostpointercapture=cancelDrag;
  map.onpointerup=e=>{
    if(!drag||e.pointerId!==drag.id)return;
    if((drag.i>=0||drag.bend||drag.radius)&&drag.moved){
      const [u,v]=pixel(e);
      if(u<0||v<0||u>=map.clientWidth||v>=map.clientHeight){
        mouse=null;cancelDrag();notice("Move cancelled. Drop the marker inside the map.");return;
      }
    }
    const d=drag;drag=null;
    map.releasePointerCapture(e.pointerId);
    mouse=pixel(e);cursor();
    if(d.radius){
      if(d.moved){
        const value=d.radius.radius(mouse,d.origin);
        $("radius-drag").value=$("radius").value=value;
        change(()=>plan.points[selected].radius=value,d.previous);
      }
    }else if(d.stroke){
      d.stroke.push([clamp(mouse[0],0,map.clientWidth),clamp(mouse[1],0,map.clientHeight)]);
      addStroke(d);
    }else if(d.moved){
      if(d.bend)add(atlas.world(mouse).map(round),d.bend.type,d.bend.i);
      else if(d.i>=0)change(()=>{},d.previous);
    }else if(!d.pan){
      if(d.i>=0){
        if(!d.i&&(mode==="fight"||mode==="stop"))notice("The start is for travel. Choose another waypoint.");
        else if(d.i>0&&(mode==="fight"||mode==="stop"))change(()=>typePoint(plan.points[d.i],mode));
        else choose(d.i);
      }else{
        const near=segment(mouse);
        // A blank plan and a lone start both need another click even if
        // Delete, Undo or Escape put the toolbar in Edit mode.
        if(mode==="select"&&plan.points.length<2)setMode("draw");
        if(mode!=="select"||near){
          const [x,z]=atlas.world(near?near.projected:mouse).map(round);
          try{add([x,z],!plan.points.length||mode==="select"?"draw":mode,near?.i)}
          catch(error){notice(error.message)}
        }
      }
    }
    hover=atlas.hit(mouse,plan.points,selected);requestDraw();
  };
  map.onpointerleave=()=>{if(!drag){mouse=null;hover=-1;$("tooltip").hidden=true;requestDraw()}};
  map.oncontextmenu=e=>{e.preventDefault();cancelDrag();setMode("select")};
  map.addEventListener("wheel",e=>{
    e.preventDefault();
    if(drag)return;
    mouse=pixel(e);$("tooltip").hidden=true;
    atlas.zoom(Math.exp(-clamp(e.deltaY*(e.deltaMode===1?18:1),-350,350)*.0022),mouse);
    hover=atlas.hit(mouse,plan.points,selected);
  },{passive:false});
  each("[data-mode]",el=>el.onclick=()=>setMode(el.dataset.mode));
  $("zoom-in").onclick=()=>atlas.zoom(1.5);$("zoom-out").onclick=()=>atlas.zoom(1/1.5);
  $("fit").onclick=fit;
  $("layers").onclick=()=>{
    $("layerpanel").hidden=!$("layerpanel").hidden;
    $("layers").classList.toggle("active",!$("layerpanel").hidden);
  };
  function closeLayers(){$("layerpanel").hidden=true;$("layers").classList.remove("active")}
  document.addEventListener("pointerdown",e=>{if(!e.target.closest("#layers,#layerpanel"))closeLayers()});
  $("review-layer").hidden=!data.reviewMarkers?.length;
  each("[data-layer]",el=>{
    const key=el.dataset.layer;
    const available={imagery:data.tiles.length,crisp:data.tiles.length,terrain:data.terrain.length,contours:data.terrain.length,
      coverage:data.terrain.length,reference:data.reference,features:data.features.length,
      markers:data.reviewMarkers?.length,grid:true,labels:true}[key];
    if(!available){el.checked=false;atlas.layers[key]=false;el.disabled=true;el.parentElement.classList.add("unavailable")}
    el.onchange=()=>{
      atlas.layers[key]=el.checked;
      if(key==="coverage")$("coverage-legend").hidden=!el.checked;
      if(key==="markers"&&el.checked)notice("Unverified locations · Hover over a marker for details");
      requestDraw();
    };
  });
  $("coverage-legend").children[1].hidden=!data.provenance?.bodyTilesXZ?.length;
  $("coverage-legend").children[2].hidden=!data.provenance?.boundsOnlyTilesXZ?.length;
  $("partial-key").hidden=!data.provenance?.partialTilesXZ?.length;
  $("survey-zone").hidden=!views.size;
  for(const name of views.keys())$("survey-zone").append(new Option(name,name));
  $("hide-coverage").onclick=()=>$("coverage").click();
  $("survey-extent").hidden=!data.terrain.length;
  function viewSurvey(name){
    closeLayers();stopPlaying();
    if(!$("coverage").checked)$("coverage").click();
    $("survey-zone").value=views.has(name)?name:"";
    atlas.fit(views.get(name)??data.terrain.flatMap(g=>[[g.xMin,g.zMin],[g.xMin+(g.cols-1)*g.step,g.zMin+(g.rows-1)*g.step]]));
    requestDraw();
  }
  $("survey-extent").onclick=()=>viewSurvey("");
  $("survey-zone").onchange=()=>viewSurvey($("survey-zone").value);
  $("atlas-extent").onclick=()=>{closeLayers();atlas.extent()};
  $("inspect-bridge").hidden=!data.deck;
  $("load-crossing").hidden=!data.crossing;
  $("load-crossing").onclick=()=>{
    closeLayers();
    if(swap(imported(data.crossing),false,true)){
      useModel=true;updateModel();profile();updatePlayer();requestDraw();
      notice("Bridge crossing loaded · Undo restores the previous route");
    }
  };
  $("inspect-bridge").onclick=()=>{
    closeLayers();setMode("select");
    const points=data.deck.center;
    atlas.layers.deck=true;$("deck-info").hidden=false;
    atlas.fit(points.map(([x,,z])=>[x,z]));
    const heights=points.map(p=>p[1]),lo=Math.min(...heights),hi=Math.max(...heights);
    const graph=points.map(([x,y],i)=>[5+230*(x-points[0][0])/(points.at(-1)[0]-points[0][0]),
      33-(y-lo)*29/(hi-lo)].join(",")).join(" ");
    $("deck-profile").innerHTML='<svg viewBox="0 0 240 38" aria-hidden="true"><polygon points="5,37 '+
      graph+' 235,37" fill="#537caf54"/><polyline points="'+graph+'" fill="none" stroke="#acdcff" stroke-width="2"/></svg>';
  };
  $("deck-close").onclick=()=>{atlas.layers.deck=false;$("deck-info").hidden=true;requestDraw()};
  $("example").hidden=!data.example;
  $("example").onclick=()=>{closeLayers();if(swap(imported(data.example,true),false,true))notice("Watch example loaded · Undo restores the previous route")};
  $("add-coord").onclick=()=>{
    const append=()=>{
      const x=number($("add-x"),"X"),z=number($("add-z"),"Z");
      const y=$("add-y").value?number($("add-y"),"Y"):undefined;
      add([x,z],$("add-type").value,plan.points.length,y,$("add-name").value,true);bringIntoView();
    };
    dialog("Add a waypoint",coords("add-")+
      '<p id="coordinate-hint" role="status">Paste an X, Z pair into X. Leave Y blank for terrain height or enter it for a bridge.</p>'+
      textField("add-name","Name (optional)")+types("add-type"),append,"Add point");
    const [x,z]=atlas.location();$("add-x").value=round(x);$("add-z").value=round(z);
    const tip=$("coordinate-hint"),normal=tip.textContent;
    function hintAtPoint(){
      const message=locationWarning($("add-x").valueAsNumber,$("add-z").valueAsNumber,
        $("add-y").value?$("add-y").valueAsNumber:undefined);
      tip.classList.toggle("alert",!!message);tip.textContent=message||normal;
    }
    for(const id of ["add-x","add-z","add-y"])$(id).oninput=hintAtPoint;
    hintAtPoint();
    $("add-x").select();
    $("add-x").onpaste=e=>{
      // Only intercept a full horizontal pair, leaving single numbers
      // and regular keyboard editing to the browser.
      const parts=e.clipboardData?.getData("text/plain").trim().split(/\s*,\s*|\s+/);
      if(parts?.length!==2||!parts.every(n=>/^-?(?:\d+(?:\.\d+)?|\.\d+)$/.test(n)))return;
      e.preventDefault();
      $("add-x").value=parts[0];$("add-z").value=parts[1];
      hintAtPoint();
    };
    const next=$("add-next"),action=$("add-type");
    function prepare(){
      action.disabled=!plan.points.length;
      action.value=plan.points.length&&["stop","fight"].includes(mode)?mode:"draw";
      next.hidden=plan.points.length>=499;
    }
    prepare();
    next.onclick=()=>{
      if(!$("entry").reportValidity())return;
      try{append()}catch(error){$("problem").textContent=error.message;return}
      // One undo entry per waypoint. Explicit heights, names and combat
      // actions must not leak into the next entry by accident.
      for(const id of ["add-name","add-x","add-y","add-z"])$(id).value="";
      $("problem").textContent="";prepare();hintAtPoint();
      modal.querySelector("h2").textContent="Add waypoint "+(plan.points.length+1);
      $("add-x").focus();
    };
    $("modal-content").onkeydown=e=>{
      if(e.shiftKey&&e.key==="Enter"&&!next.hidden){
        e.preventDefault();next.click();
      }
    };
  };
  function settings(create){
    dialog(create?"New route":"Route details",textField("route-name","Route name")+textField("route-zone","Area or zone")+
      '<label>Travel intent<select id="intent"><option value="travel">Travel</option><option value="travel_and_defend">Travel and defend</option></select></label>'+
      '<p>Use Fight to mark planned encounters. Defensive intent is saved for later use. Preview only moves a marker.</p>'+
      (create&&plan.points.length?'<p>Save a route file to keep your current plan. Undo also restores it during this session.</p>':''),()=>{
      const name=$("route-name").value.trim(),zone=$("route-zone").value.trim(),intent=$("intent").value;
      if(create)swap(blank(name,zone,intent),false);
      else change(()=>{Object.assign(plan,{name,zone,intent})},snapshot(),true);
    },create?"Start drawing":"Apply");
    $("route-name").value=create?"New route":plan.name;$("route-zone").value=plan.zone;
    $("intent").value=create?"travel":plan.intent;
    $("route-name").select();
  }
  $("new").onclick=()=>settings(true);
  $("rename").onclick=$("zone").onclick=$("title").onclick=()=>settings(false);
  $("draft-name").onchange=e=>{
    const name=e.target.value.trim();
    if(name)change(()=>{plan.name=name});
    else e.target.value="";
  };
  $("draft-name").onkeydown=e=>{
    if(e.key==="Escape")e.target.value="";
    if(e.key==="Enter"||e.key==="Escape"){e.preventDefault();e.target.blur()}
  };
  $("defend").onchange=()=>change(()=>{plan.intent=$("defend").checked?"travel_and_defend":"travel"});
  // Return legs keep existing actions exactly once. A mirrored return adds
  // only guides, so a previously planned fight is never doubled implicitly.
  $("actions").onclick=()=>{
    const pts=plan.points,last=pts.at(-1),n=pts.length;
    dialog("Route tools",'<p>Each change can be undone. Check the direction of slopes and crossings after editing.</p>');
    function option(id,title,description,disabled,fn){
      const el=document.createElement("button"),desc=document.createElement("span");
      el.id=id;el.className="operation";el.type="button";el.disabled=disabled;
      el.textContent=title;desc.className="dim";desc.textContent=description;el.append(desc);
      el.onclick=()=>{modal.close();change(fn);fit()};
      $("modal-content").append(el);
    }
    const duplicate=p=>({...structuredClone(p),kind:"guide",action:"travel",radius:null});
    option("reverse","Reverse route",last?.action==="fight"?"Move the final fight off the destination before reversing.":
      "Switch the start and destination. Keep intermediate stops and fights.",n<2||last.action==="fight",()=>{
      pts.reverse();pts[0].kind="guide";pts.at(-1).kind="hard_stop";selected=0;
    });
    option("return","Retrace route","Add the same path back as travel points. Keep each existing encounter once.",n<2||2*n-1>500,()=>{
      const back=pts.slice(0,-1).reverse().map(duplicate);
      last.kind="hard_stop";pts.push(...back);selected=pts.length-1;
    });
    option("loop","Close loop","Draw a direct return leg to your starting point.",n<2||n===500||span(plane(last),plane(pts[0]))<1e-5,()=>{
      const end=duplicate(pts[0]);end.name="Return to start";pts.push(end);selected=n;
    });
    const trial=document.createElement("button");
    trial.id="blocked-trial";trial.type="button";trial.className="operation";
    trial.innerHTML='Test a blocked section<span class="dim">Preview a closure and rehearse late reinforcements offline.</span>';
    trial.disabled=!pts.some((p,i)=>i>0&&i<n-1&&p.kind==="guide");
    trial.onclick=()=>{modal.close();openTest()};
    $("modal-content").append(trial);
  };
  function openTest(){
    try{
      if(running)throw Error("Wait for this run to finish.");
      if(!data.alternatingTriangles||plan.mapSha256!==data.mapSha256)
        throw Error("Use the matching terrain map to test blocked sections.");
      const copy=TaxiPlan.parse(TaxiPlan.stringify(exported(plan)));
      showBlockedTrial(copy,selected,dialog,downloadPlan,notice,desktop?runOffline:null,activeTest());
    }catch(error){notice(error.message)}
  }
  // The desktop host runs one bounded copy of the actual planner. No
  // result is allowed to replace a newer edit, even after an undo.
  async function runOffline(trial=null,raw=null,open=false) {
    if(!desktop)return;
    if(running){notice("Wait for this run to finish.");return}
    if(failedEdit&&!open){failedEdit=false;notice("Edit rejected. Check the restored waypoint before running.");return}
    const version=editVersion, inputAtStart=inputVersion;
    try{
      const route=open?TaxiPlan.validate(trial.plan):TaxiPlan.parse(TaxiPlan.stringify(exported(plan)));
      if(route.mapSha256!==data.mapSha256||route.mapId!==data.mapId)
        throw Error("Open a route saved with this terrain map.");
      if(!open){
        const missing=route.points.findIndex(p=>p.xyz[1]===null);
        if(missing>=0){
          choose(missing,true);
          throw Error("Waypoint "+(missing+1)+" needs a height. Move it onto mapped ground or enter Y.");
        }
      }
      running=true;stopPlaying();updateModel();$("notice").hidden=true;$("running").hidden=false;
      const result=await window.taxiRunOffline(raw??(trial?JSON.stringify(trial):currentKey));
      if(version!==editVersion||inputAtStart!==inputVersion||drag||modal.open){
        notice("The route changed. Run again to use your latest edits.");return;
      }
      const trace=checkedTrace(result);
      if(open&&!swap(imported(route,!raw),!!raw,!raw))return;
      clearRun();
      lastResultKey=currentKey;lastTrial=trial;
      models.set(currentKey,trace);
      compareRuns(result);
      setMode("select");useModel=true;render();fit();
      if(trace.status==="arrived"&&trace.elapsedSeconds>0)$("play").click();
      else{
        // Put a rejected run at its exact failing position. Let the user
        // scrub back or replay from the beginning without losing the draft.
        progress=duration();updatePlayer();
        if(trace.routeIssue)focusIssue(trace.routeIssue);
        notice(stopExplanation(trace));
      }
    }catch(error){notice(error.message)}
    finally{running=false;$("running").hidden=true;updateModel()}
  }
  if(desktop){
    $("save").classList.remove("primary");
    $("test-block").hidden=$("run-offline").hidden=$("examples").hidden=false;
    $("speed").value="2";
    $("test-block").onclick=openTest;
    $("run-offline").onclick=()=>mapOnly?$("play").click():runOffline(activeTest());
    $("clear-test").onclick=()=>{
      if(running)return;
      clearRun();
      useModel=false;render();notice("Test removed. Your route is unchanged.");
    };
    $("new").onclick=()=>swap(blank("New route",plan.zone),false);
    $("examples").onclick=()=>{
      dialog("Example routes",'<p>Choose a route to edit or run. Undo takes you back to your previous route.</p>');
      function example(label,info,load){
        const row=document.createElement("button"),sub=document.createElement("span");
        row.type="button";row.className="operation example-row";row.textContent=label;sub.className="dim";
        sub.textContent=info;row.append(sub);$("modal-content").append(row);
        row.onclick=()=>{modal.close();load()};
      }
      if(data.initial)example(data.initial.name,"Seven waypoints and a fight stop",()=>swap(imported(data.initial,true),false,true));
      if(data.journey)example(data.journey.name,"Two zones · Cross the river and resume after a fight",
        ()=>swap(imported(data.journey,true),false,true));
      if(data.treeSha256)example("Tree detour","Watch the automatic detours between two waypoints",()=>{
        const demo=blank("Tree detour","Sanctum");
        demo.points=[newPoint([7423,2978],"draw",undefined,"Approach"),newPoint([7423,3002],"draw",undefined,"Far side")];
        if(swap(demo,false,true,1))runOffline();
      });
      if(data.treeSha256)example("Forest fight","Repair both the approach and exit without moving the fight",()=>{
        const demo=blank("Forest fight","Sanctum","travel_and_defend");
        demo.points=[newPoint([7423,2978],"draw",undefined,"Approach"),newPoint([7423,3002],"fight",undefined,"Clearing"),
          newPoint([7423,3014],"draw",undefined,"Exit")];
        if(swap(demo,false,true,1))runOffline();
      });
      if(data.boundsSha256&&data.treeSha256)example("Long ridge detour","Find a walking path around a steep 424-unit leg",()=>{
        const demo=blank("Long ridge detour","Silverwood");
        demo.points=[newPoint([6920,2822],"draw",undefined,"Upper ridge"),newPoint([7090,3210],"draw",undefined,"Lower trail")];
        if(swap(demo,false,true,1))runOffline();
      });
      for(const trial of data.examples||[])example(trial.plan.name,trial.additionalSections?
        "Two blockages with a fight between them · Run test":"Eight switchbacks and four late pairs per fight · Run test",
        ()=>runOffline(trial,null,true));
      if(data.crossing)example("Guardian Bridge","Cross the surveyed deck",()=>$("load-crossing").click());
      if(directory.presets.length)example("World routes","Plan a trip through multiple zones",()=>trips("routes"));
      if(directory.places.length)example("Instant Adventures","Replay changing objectives and combat",()=>trips("adventure"));
    };
  }
  $("open").onclick=async()=>{
    if(!desktop||!window.taxiListRoutes){$("file").click();return}
    dialog("Open a route",'<button id="browse" type="button">Browse files…</button>'+
      '<div id="recent-list"><p>Loading saved routes…</p></div>');
    $("browse").onclick=()=>{modal.close();$("file").click()};
    const box=$("recent-list");
    try{
      const [rows,rawDraft]=await Promise.all([window.taxiListRoutes(),
        desktopDrafts?window.taxiLastDraft().catch(()=>null):null]);
      if(!box.isConnected)return;
      box.replaceChildren();
      if(rawDraft){
        try{
          const saved=readDraft(rawDraft);
          if(JSON.stringify(saved.plan)!==JSON.stringify(plan)){
            const row=document.createElement("button"),sub=document.createElement("span");
            row.id="resume-draft";row.type="button";row.textContent=saved.plan.name;
            sub.className="dim";sub.textContent="Resume draft · "+plural(saved.plan.points.length,"waypoint");
            row.append(sub);box.append(row);
            row.onclick=()=>{modal.close();swap(saved.plan,false,false,saved.selected)};
          }
        }catch{/* A damaged draft must not hide valid saved routes. */}
      }
      if(!rows.length&&!box.childElementCount)box.textContent="Routes you save here will appear in this list.";
      for(const {name,time} of rows){
        const row=document.createElement("button"),label=document.createElement("span"),sub=document.createElement("span");
        label.textContent=name.replace(/\.(?:route|trial)\.json$/i,"");
        sub.className="dim";sub.textContent=(/\.trial\.json$/i.test(name)?"Test with route":"Route")+" · "+new Date(time).toLocaleString();
        row.type="button";row.append(label,sub);box.append(row);
        row.onclick=async()=>{
          row.disabled=true;
          try{
            const raw=await window.taxiReadSaved(name);
            if(!modal.open||!box.isConnected)return;
            modal.close();await openText(raw);
          }catch(error){
            if(modal.open&&box.isConnected)$("problem").textContent=error.message;
            else notice(error.message);
          }finally{row.disabled=false}
        };
      }
    }catch(error){box.textContent=error.message}
  };
  function trips(section="places",capture=null){
    if(running)return;
    closeLayers();cancelDrag();
    TaxiTrips.open({data,directory,dialog,icon,current:plan,newPoint,imported,section,capture,views,viewSurvey,locationWarning,
      practice:desktop?async(plan,mode,credited,player)=>{
        const request=credited===undefined?{schema:"taxi.adventure-practice/1",plan,mode}:
          {schema:"taxi.quest-practice/1",plan,mode,credited};
        if(player)request.player=player;
        const result=await window.taxiRunOffline(JSON.stringify(request));
        const trace=checkedTrace(result);
        if(trace.schema!=="taxi.practice-result/1"||trace.mode!==mode)throw Error("Unexpected practice result.");
        if(trace.player?.character!==player?.character||trace.player?.strikeSeconds!==player?.strikeSeconds)
          throw Error("Practice result belongs to a different character or strike interval.");
        if(credited!==undefined&&(trace.quest?.id!==mode||trace.credited!==credited))
          throw Error("Unexpected quest progress.");
        return trace;
      }:null,
      commit({name,zone,points,extend,original}){
        if(extend){
          change(()=>{
            plan.points.push(...points);
            const summary=directory.summary(plan.points);
            if(summary.zones.length>1)plan.zone=summary.label;
            selected=plan.points.length-1;
          },snapshot(),true);
          fit();return true;
        }
        return swap(original||{...blank(name,zone),points},false);
      }});
  }
  $("zones").hidden=!directory.places.length;
  $("zones").onclick=()=>trips();
  async function openText(raw){
    const doc=JSON.parse(raw);
    if(doc?.schema==="taxi.adventure/1"){
      TaxiPlan.uniqueKeys(raw,10);
      TaxiAdventure.replay(doc,data.places);
      return trips("adventure",doc);
    }
    if(desktop){
      // Forward the original bytes for strict duplicate-key and nested
      // route checks. Never install an imported test before validation.
      if(doc?.schema==="taxi.blocked-trial/1")return runOffline(doc,raw,true);
    }
    const p=imported(TaxiPlan.parse(raw));
    if(!swap(p,true))return;
    if(p.mapSha256!==data.mapSha256)notice("Map revision differs · Check the route notes");
    else if(!desktop)notice("Route opened · Saved heights stay fixed. The destination stays a stop if extended.");
  }
  async function openFile(f){
    if(!f)return;
    stopPlaying();cancelDrag();
    try{
      if(f.size>(desktop?2097152:1048576))throw Error("File exceeds the local size limit.");
      const raw=new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer());
      await openText(raw);
    }catch(error){notice("Could not open file. "+error.message)}
  }
  $("file").onchange=e=>{const f=e.target.files[0];e.target.value="";openFile(f)};
  // Intercept actual file drops so the browser does not navigate away from
  // the current draft. Keep text-based waypoint reordering independent.
  window.addEventListener("dragover",e=>{
    if(e.dataTransfer?.types.includes("Files")){e.preventDefault();e.dataTransfer.dropEffect="copy"}
  });
  window.addEventListener("drop",e=>{
    if(!e.dataTransfer?.types.includes("Files"))return;
    e.preventDefault();
    if(modal.open)return;
    if(e.dataTransfer.files.length!==1){notice("Drop one saved route at a time.");return}
    openFile(e.dataTransfer.files[0]);
  });
  function downloadPlan(text,extension){
    if(desktop&&saving)throw Error("A save is still in progress.");
    const link=document.createElement("a");
    link.download=plan.name.replace(/[^\p{L}\p{N} ._-]/gu,"_").slice(0,90)+extension;
    link.href=URL.createObjectURL(new Blob([text],{type:"application/json"}));
    if(desktop){
      saving={name:link.download,route:extension===".route.json",version:editVersion};
      $("save").disabled=true;
    }
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),60000);
    return link.download;
  }
  if(desktop)window.addEventListener("taxi-download",({detail})=>{
    if(!saving||saving.name!==detail.requested)return;
    const saved=saving;saving=null;
    $("save").disabled=plan.points.length<2;
    const button=$("save-trial");
    if(button&&!saved.route)button.textContent=detail.error?"Retry save":"Test saved · Open to reload";
    if(detail.error){
      if(modal.open)$("problem").textContent=detail.error;
      else notice(detail.error);
      return;
    }
    if(saved.route&&saved.version===editVersion){
      try{archive(plan)}catch{}
      draft=true;base=JSON.stringify(plan);remember();
      $("save-state").textContent="Saved";
      $("save-state").title=detail.path;
    }
    notice("Saved "+detail.path.split(/[\\/]/).at(-1)+" · Find it in Open");
  });
  $("save").onclick=()=>{
    if(failedEdit){failedEdit=false;notice("Edit rejected. Check the restored point before saving again.");return}
    try{
      const text=TaxiPlan.stringify(exported(plan));
      const filename=downloadPlan(text,".route.json");
      if(desktop)return;
      try{archive(plan)}catch{/* File downloads work without draft storage. */}
      draft=true;base=JSON.stringify(plan);remember();notice("Route download requested · "+filename);
    }catch(error){notice(error.message)}
  };
  $("find").title="Find waypoints, places or coordinates (Ctrl+F)";
  $("find").setAttribute("aria-label",$("find").title);
  $("find").onclick=()=>{
    const {search,groups}=plannerSearch(plan.points,data.places,pointIssues);
    function locate(p,index=p.pointIndex){
      if(index!==undefined){
        choose(index);
        // Enter closes the modal after submit. Restore focus to the chosen
        // row once the dialog has released its focus trap.
        queueMicrotask(()=>list.children[index]?.focus({preventScroll:true}));
      }
      atlas.center(p.x,p.z,p.kind==="zone"?.48:p.kind==="point"?Math.max(6,atlas.scale()):2.3);
      notice(p.name+(p.approximate?" · Approximate area":" · X "+fmt(p.x)+"   Z "+fmt(p.z)));
    }
    let scope="all",found=[],active=-1;
    dialog("Find",'<input type="text" id="query" aria-label="Find by name, waypoint number or coordinates" autocomplete="off" placeholder="Name, waypoint # or X, Z" aria-controls="matches">'+
      '<div id="find-filters" role="group" aria-label="Search in"></div><div id="matches"></div>'+
      '<p id="find-tip">↑ ↓ to select · Enter to go · + to append</p><span id="find-selection" class="sr-only" role="status"></span>',()=>{
        if(found[active])locate(found[active]);
      },"Go to");
    const query=$("query"),results=$("matches");
    for(const [key,label] of [["all","All"],["waypoints","Waypoints"],["fights","Fights"],["review","Review"]]){
      if(key!=="all"&&!groups[key].length)continue;
      const tab=document.createElement("button");
      tab.type="button";tab.dataset.scope=key;
      tab.textContent=label+(key==="all"?"":" "+groups[key].length);
      tab.onclick=()=>{scope=key;refresh();query.focus()};
      $("find-filters").append(tab);
    }
    $("find-filters").hidden=!groups.waypoints.length;
    function select(index){
      if(!found.length)return;
      results.children[active]?.classList.remove("active");
      active=clamp(index,0,found.length-1);
      const row=results.children[active],p=found[active];
      row.classList.add("active");
      row.scrollIntoView({block:"nearest"});
      $("find-selection").textContent=p.name+" "+p.zone+", "+(active+1)+" of "+found.length;
    }
    function refresh(){
      each("#find-filters button",el=>el.setAttribute("aria-pressed",String(el.dataset.scope===scope)));
      query.placeholder=scope==="all"?"Name, waypoint # or X, Z":"Waypoint name or #";
      const matches=search(query.value,scope);
      // All 500 authored waypoints remain reachable. Bound even a broad
      // world search and let the user narrow it with the Waypoints filter.
      found=matches.slice(0,500);active=-1;
      results.replaceChildren();results.scrollTop=0;$("problem").textContent="";
      $("apply").disabled=!found.length;
      if(!found.length){
        results.textContent=scope==="all"?"No matches. Try a name, #2 or X, Z.":"No matching waypoints in this group.";
        $("find-selection").textContent=results.textContent;
      }
      for(const p of found){
        const el=document.createElement("button"),name=document.createElement("span"),desc=document.createElement("span");
        el.type="button";name.textContent=p.name;desc.className="dim";
        desc.textContent=p.kind==="zone"?"Zone":p.zone+(p.kind==="point"?"":" · "+p.kind);
        if(p.issue){desc.textContent+=" · "+p.issue;desc.classList.add("issue")}
        el.append(name,desc);el.onclick=()=>{modal.close();locate(p)};
        const row=document.createElement("div");row.append(el);
        if(!p.approximate&&p.kind!=="zone"&&plan.points.length<500&&
            (!plan.points.length||span(plane(plan.points.at(-1)),[p.x,p.z])>=1e-5)){
          const append=document.createElement("button");append.type="button";append.innerHTML=icon("plus");
          append.title="Append "+p.name;append.setAttribute("aria-label",append.title);
          append.onclick=()=>{
            try{
              const type=plan.points.length&&["fight","stop"].includes(mode)?mode:"draw";
              add([p.x,p.z],type,plan.points.length,TaxiZones.placementHeight(p),p.name,true);
              modal.close();locate(p,selected);
            }catch(e){$("problem").textContent=e.message}
          };
          row.append(append);
        }
        results.append(row);
      }
      select(0);
    }
    query.onkeydown=e=>{
      if(e.key!=="ArrowUp"&&e.key!=="ArrowDown")return;
      e.preventDefault();select(active+(e.key==="ArrowUp"?-1:1));
    };
    query.oninput=refresh;refresh();
  };
  $("help").onclick=()=>dialog("Plan a journey",
    '<ul><li><b>Zones</b> (G) opens places, longer routes and Instant Adventure replays. Map previews skip terrain and combat checks.</li>'+
    '<li><b>Find</b> a place, waypoint number (such as #4) or X, Z pair with Ctrl+F. Choose Fights or Review to narrow the list.</li>'+
    '<li><b>Add points</b> places waypoints on click. Click a line to insert a point or drag it to create a bend. Drag markers to move them. <b>Trace</b> follows a freehand stroke. Drag empty space to pan and scroll to zoom.</li>'+
    '<li>Use <b>Stop</b> or <b>Fight</b> on the map or a marker. Select a fight, then drag the arrow on its circle or the radius slider. <b>Auto-defend</b> covers ambushes during travel.</li>'+
    '<li>Select a row to edit its name or coordinates. Double-click to zoom. Reorder by dragging rows or using the arrows.</li>'+
    '<li><b>Preview</b> follows straight legs and pauses at stops. Amber dashes mark possible crossings or steep slopes. A blank Y means height is unknown.</li>'+
    '<li>For a leg up to 512 units, select its end and use <b>Find detour</b>. Review any proposed move of the start or destination before accepting.</li>'+
    (desktop?'<li><b>Run route</b> checks terrain and plays the result. <b>Test blockage</b> adds obstacles and optional ambushes. Save routes and tests separately, then select <b>Open</b> to find them.</li>':
    '<li><b>Save route</b> downloads a portable JSON file. Use Open or drop the file onto the planner. Browser drafts may be cleared.</li>')+'</ul>'+
    '<p>V Edit · D Draw · T Trace · S Stop · F Fight · H Pan · 0 Fit · Delete removes a point · Ctrl+Z Undo · Ctrl+S Save</p>');
  document.addEventListener("keydown",e=>{
    if(modal.open)return;
    const k=e.key.toLowerCase(),ctrl=e.ctrlKey||e.metaKey;
    if(e.target.matches("input,select,textarea")&&!(ctrl&&(k==="s"||k==="f")))return;
    if(k==="escape"){cancelDrag();closeLayers();setMode("select");return}
    if(drag||e.altKey)return;
    if(k===" "&&!e.target.closest("button")){e.preventDefault();space=true;cursor();hint();requestDraw();return}
    const action=ctrl?({z:e.shiftKey?"redo":"undo",y:"redo",s:"save",o:"open",f:"find"})[k]:
      ({"?":"help","0":"fit","g":"zones","+":"zoom-in","=":"zoom-in","-":"zoom-out",delete:"remove"})[k];
    if(action&&$(action)&&!$(action).hidden){
      e.preventDefault();
      if((k==="s"||k==="f")&&ctrl&&e.target.matches("input"))e.target.blur();
      $(action).click();return;
    }
    if(!ctrl){
      const next=({v:"select",d:"draw",t:"trace",s:"stop",f:"fight",h:"pan"})[k];
      if(next)setMode(next);
    }
  });
  function releasePan(){space=false;cursor();hint();requestDraw()}
  document.addEventListener("keyup",e=>{if(e.key===" ")releasePan()});
  window.addEventListener("blur",()=>{cancelDrag();releasePan();stopPlaying()});
  new ResizeObserver(()=>{atlas.resize();frameProposal();profile();highlight();requestDraw()}).observe(map);
  list.role="listbox";list.setAttribute("aria-label","Route points");
  async function start(){
    let recovered=true;
    if(desktopDrafts){
      try{
        const raw=await window.taxiLastDraft();
        if(raw){
          // Only a route is recoverable. Recompute any terrain, obstacle
          // and combat results on demand, just like reopening a route.
          const saved=readDraft(raw);
          if(saved.plan.points.length){
            restore(saved);base="";mode=plan.points.length>=2?"select":"draw";
            notice("Draft restored · Use Save route to keep a copy");
          }
        }
      }catch{recovered=false}
    }else recovered=recover();
    setMode(mode);render();
    if(recovered)remember();else notice("Draft storage unavailable. Save routes as files to keep them.");
    if(plan.points.length){
      fit();
      if(!data.initial&&!draft&&data.example)atlas.zoom(.36);
    }else atlas.extent();
    window.taxiReady=true;
  }
  start();
})();
