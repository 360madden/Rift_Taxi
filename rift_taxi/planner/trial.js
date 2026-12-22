/*
 * Select a blocked span on a detached offline plan. This dialog never
 * mutates the draft or marks it saved. The Python rehearsal loader checks
 * every guide, derives the actual barrier and validates the mapped terrain.
 */
// Mirror the geometric limits in blocked_trial.py for immediate feedback.
// The local reader independently rebuilds the barrier from validated points.
function blockedTrialRanges(points) {
  "use strict";
  const path=points.map(({xyz:[x,,z]})=>[x,z]);
  const gap=([x,z],[u,v])=>Math.hypot(x-u,z-v);
  const interior=i=>i>0 && i<points.length-1 && points[i].kind==="guide";
  const stops=path.filter((_,i)=>!interior(i));
  const safe=path.map((p,i)=>interior(i) && stops.every(s=>gap(p,s)>=3));
  function room(a,b){
    const d=gap(a,b), dx=(b[0]-a[0])/d, dz=(b[1]-a[1])/d;
    let result=d;
    for(const [x,z] of stops){
      const forward=(x-a[0])*dx+(z-a[1])*dz;
      const side=Math.abs((x-a[0])*dz-(z-a[1])*dx);
      if(forward>0 && side<3)result=Math.min(result,forward-Math.sqrt(9-side*side));
    }
    return Math.max(0,result);
  }
  function extend(i,dir){
    const line=[];
    let remaining=6;
    for(;path[i+dir] && remaining>1e-9;i+=dir){
      const a=path[i], b=path[i+dir], length=gap(a,b), step=Math.min(remaining,room(a,b));
      if(step<=1e-9)break;
      if(step<length){
        line.push(a.map((v,j)=>v+(b[j]-v)*step/length));break;
      }
      line.push(b);remaining-=step;
    }
    return line;
  }
  function section(a,b){
    const line=[...extend(a,-1).reverse(),...path.slice(a,b+1),...extend(b,1)];
    let length=0, disks=1;
    for(let i=1;i<line.length;i++){
      const d=gap(line[i-1],line[i]);length+=d;disks+=Math.ceil(d);
    }
    return {line,length,disks};
  }
  function ends(a,budget=512){
    const indices=[];
    for(let i=a;safe[i];i++){
      if(i>a && room(path[i-1],path[i])+1e-9<gap(path[i-1],path[i]))break;
      if(section(a,i).disks<=budget)indices.push(i);
    }
    return indices;
  }
  const starts=path.map((_,i)=>i).filter(i=>safe[i]);
  // Keep the picker near the selected waypoint. Prefer the next guide on a tie.
  function nearest(i){
    return starts.reduce((best,k)=>Math.abs(k-i)<=Math.abs(best-i)?k:best,starts[0]);
  }
  // Mark the actual guides rather than the extended ends of the barrier.
  // Merge overlapping labels at overview scale.
  function markers(a,b,xy){
    const [x,y]=xy(path[a]), [u,v]=xy(path[b]);
    if(a===b)return [[String(a+1),x,y]];
    if(Math.abs(x-u)<80 && Math.abs(y-v)<54)return [[(a+1)+"–"+(b+1),(x+u)/2,(y+v)/2]];
    return [[String(a+1),x,y],[String(b+1),u,v]];
  }
  function next(ranges){
    const after=ranges.length?ranges.at(-1).b:0;
    const budget=512-ranges.reduce((n,r)=>n+r.disks,0);
    const choices=ranges.length>=8 || budget<=0?[]:starts.filter(i=>i>after && section(i,i).disks<=budget);
    return {budget,choices};
  }
  return {path,interior,starts,ends,section,next,nearest,markers};
}

function showBlockedTrial(plan, selected, dialog, download, notice, run, previous) {
  "use strict";
  const points = plan.points, end = points.length - 1;
  const {path,interior,starts,ends,section,next,nearest,markers}=blockedTrialRanges(points);
  const label=i=>(i+1)+" · "+points[i].name;
  const brief=i=>label(i).replace(/^(.{22}).+$/u,"$1…");
  if (!starts.length) return notice("Choose a guide at least 3 units from the start and every required stop.");
  const missing=points.findIndex(p => p.xyz[1] === null);
  if (missing>=0) return notice("Set the height of "+brief(missing)+" before testing.");
  const defending = plan.intent === "travel_and_defend";
  const first = nearest(selected);
  const saved=[];
  const $ = id => document.getElementById(id);
  function documentForTest(){
    const {a,b}=current();
    if (!choices.includes(a) || !ends(a,budget).includes(b))
      throw Error("Keep the selection between required stops.");
    const [primary,...more]=[...saved,{a,b}].map(r=>({firstGuide:r.a+1,lastGuide:r.b+1}));
    const trial={schema:"taxi.blocked-trial/1",plan,...primary,mode:$("trial-mode").value};
    if (more.length) trial.additionalSections=more;
    if (trial.mode!=="travel" && $("trial-pressure").checked) trial.extraDamage=true;
    return trial;
  }
  dialog("Test a blocked section",
    '<p id="trial-help">Orange marks the blockage. Mint dots mark the start and required stops.</p>'+
    '<div class="trial-range"><label>First guide<select id="trial-first"></select></label>'+
    '<label>Last guide<select id="trial-last"></select></label></div>'+
    '<canvas id="trial-preview" width="880" height="310" aria-label="Selected guides in orange, planned route in blue"></canvas>'+
    '<p id="trial-caption" role="status"></p>'+
    '<div class="trial-buttons"><button id="trial-add" type="button">+ Add another section</button>'+
    '<button id="trial-back" type="button">Remove last</button></div>'+
    '<label>During the detour<select id="trial-mode"></select></label>'+
    '<label class="trial-pressure"><input type="checkbox" id="trial-pressure"> Add 1 HP/s of damage per surviving reinforcement</label>'+
    '<p id="trial-about"></p>'+
    (run?'<button type="button" class="quiet" id="save-trial">Save test with route</button>':
      '<p>Open the downloaded <b>.trial.json</b> in <b>Rehearse a route</b> on LEGION to run the offline test.</p>'),
    () => {
      const trial=documentForTest();
      if(run)return run(trial);
      download(JSON.stringify(trial),".trial.json");
      notice("Trial downloaded · Choose it in Rehearse a route.");
    }, run?"Run test":"Download trial");
  if(run)$("save-trial").onclick=()=>{
    download(JSON.stringify(documentForTest()),".trial.json");
    $("save-trial").textContent="Saving test…";
  };
  const from=$("trial-first"), to=$("trial-last"), mode=$("trial-mode");
  const add=$("trial-add"), back=$("trial-back");
  const help=$("trial-help"), legend=help.textContent;
  const modes=[
    ["travel","No ambush","Keep planned stops. Check the detour without surprise attacks."],
    ["failed","Failed shield · two late pairs","Five damage per second. Two pairs arrive after shield loss."],
    ["expired","Expired shield · two late pairs","Seven damage per second. Two pairs arrive after protection expires."],
    ["three","Failed shield · three late pairs","Five damage per second. Three pairs arrive one second apart."],
    ["four","Failed shield · four late pairs","Five damage per second. Compare four late pairs with the one-pair limit."],
    ["mixed","Failed shield · solo and paired attackers","Four late groups alternate between one attacker and two."]
  ];
  for (const [key,title] of modes) {
    if (defending || key==="travel") mode.add(new Option(title,key));
  }
  mode.value=previous?.mode || (defending?"four":"travel");
  $("trial-pressure").checked=!!previous?.extraDamage;
  mode.onchange=()=>{
    $("trial-pressure").parentElement.hidden=mode.value==="travel";
    $("trial-about").textContent=defending?modes.find(c=>c[0]===mode.value)[2]:
      "For ambushes, turn on Auto-defend next to the zone.";
  };
  mode.onchange();

  // Use the same XZ orientation as the map. Limit choices to the current
  // mandatory span so a blocked section can never erase a required stop.
  function current() {
    const a=Number(from.value), b=Number(to.value);
    return {a,b,...section(a,b)};
  }
  function preview() {
    const cv=$("trial-preview"), ctx=cv.getContext("2d");
    const parts=[...saved,current()];
    const xx=path.map(p=>p[0]), zz=path.map(p=>p[1]);
    const xmin=Math.min(...xx), zmin=Math.min(...zz);
    const w=Math.max(...xx)-xmin, h=Math.max(...zz)-zmin;
    const scale=Math.min(800/Math.max(w,.01),240/Math.max(h,.01));
    const xy=([x,z])=>[cv.width/2+(x-xmin-w/2)*scale,cv.height/2+(z-zmin-h/2)*scale];
    ctx.clearRect(0,0,cv.width,cv.height);
    ctx.lineJoin=ctx.lineCap="round";
    function stroke(route,color,width) {
      ctx.beginPath();ctx.moveTo(...xy(route[0]));
      for (const point of route.slice(1)) ctx.lineTo(...xy(point));
      ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();
    }
    function dot(point,color,size) {
      ctx.beginPath();ctx.arc(...xy(point),size,0,2*Math.PI);ctx.fillStyle=color;ctx.fill();
    }
    stroke(path,"#74ced9",5);
    const active=parts.at(-1), {a,b}=active;
    for (const part of parts) stroke(part.line,part===active?"#ffc573":"#bf955e",10);
    for (let i=0;i<=end;i++) if(!interior(i)) dot(path[i],"#8dffe4",9);
    ctx.font="bold 27px system-ui";ctx.textAlign="center";ctx.textBaseline="middle";
    for (const [text,x,y] of markers(a,b,xy)){
      const width=Math.max(48,ctx.measureText(text).width+20);
      const cx=Math.max(width/2+4,Math.min(cv.width-width/2-4,x));
      ctx.beginPath();ctx.roundRect(cx-width/2,y-24,width,48,24);
      ctx.fillStyle="#ffc573";ctx.fill();
      ctx.lineWidth=4;ctx.strokeStyle="#101a20";ctx.stroke();
      ctx.fillStyle="#101a20";ctx.fillText(text,cx,y);
    }
    from.title=label(a);to.title=label(b);
    cv.setAttribute("aria-label",a===b?"Blocked at "+label(a):"Blocked section from "+label(a)+" to "+label(b));
    const names=parts.map(({a,b})=>a===b?a+1:(a+1)+"–"+(b+1)).join(", ");
    const disks=parts.reduce((n,p)=>n+p.disks,0);
    $("trial-caption").textContent=(parts.length===1 && parts[0].a===parts[0].b?"Guide ":"Guides ")+
      names+" · "+parts.reduce((n,p)=>n+p.length,0).toFixed(1)+" units blocked · "+disks+"/512 obstacles";
    add.disabled=!next(parts).choices.length;
    back.disabled=!saved.length;
  }
  let budget,choices;
  function populate(a,b) {
    help.textContent=legend;
    ({budget,choices}=next(saved));
    from.replaceChildren();
    for(const i of choices) from.add(new Option(label(i),i));
    from.value=String(a??choices[0]);
    changeStart(b);
  }
  function changeStart(b) {
    to.replaceChildren();
    for(const i of ends(Number(from.value),budget)) to.add(new Option(label(i),i));
    if(b===undefined)to.selectedIndex=to.length-1;
    else to.value=String(b);
    preview();
  }
  add.onclick=()=>{
    saved.push(current());populate();from.focus();
  };
  back.onclick=()=>{
    const {a,b}=saved.pop();populate(a,b);from.focus();
  };
  from.onchange=()=>{help.textContent=legend;changeStart()};
  to.onchange=preview;
  // Reopen a test exactly as run. Never carry ranges across a route edit.
  if(previous){
    const ranges=[previous,...(previous.additionalSections||[])];
    const last=ranges.pop();
    for(const r of ranges){
      const a=r.firstGuide-1,b=r.lastGuide-1;
      saved.push({a,b,...section(a,b)});
    }
    populate(last.firstGuide-1,last.lastGuide-1);
  }else {
    populate(first);
    if(selected>0 && selected<=end && selected!==first){
      const reason=interior(selected)?"is too close to the start or a stop":"must stay clear";
      help.textContent=brief(selected)+" "+reason+". The selection starts at guide "+(first+1)+".";
    }
  }
}
