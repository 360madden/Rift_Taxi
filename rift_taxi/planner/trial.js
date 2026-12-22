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
  function ends(a){
    const indices=[];
    for(let i=a;safe[i];i++){
      if(i>a && room(path[i-1],path[i])+1e-9<gap(path[i-1],path[i]))break;
      if(section(a,i).disks<=512)indices.push(i);
    }
    return indices;
  }
  return {path,interior,starts:path.map((_,i)=>i).filter(i=>safe[i]),ends,section};
}

function showBlockedTrial(plan, selected, dialog, download, notice) {
  "use strict";
  const points = plan.points, end = points.length - 1;
  const {path,interior,starts,ends,section}=blockedTrialRanges(points);
  if (!starts.length) return notice("Choose a guide at least 3 units from the start and every required stop.");
  if (points.some(p => p.xyz[1] === null))
    return notice("Set all waypoint heights before testing a blocked section.");
  const defending = plan.intent === "travel_and_defend";
  const first = starts.includes(selected) ? selected : starts[0];
  const $ = id => document.getElementById(id);
  dialog("Test a blocked section",
    '<p>Choose consecutive guides. The test keeps 3 units clear around the start and required stops.</p>'+
    '<div class="trial-range"><label>First guide<select id="trial-first"></select></label>'+
    '<label>Last guide<select id="trial-last"></select></label></div>'+
    '<canvas id="trial-preview" width="880" height="310" aria-label="Selected guides in orange, planned route in blue"></canvas>'+
    '<p id="trial-caption" role="status"></p>'+
    '<label>During the detour<select id="trial-mode"></select></label>'+
    '<label class="trial-pressure"><input type="checkbox" id="trial-pressure"> Add 1 HP/s of damage per surviving reinforcement</label>'+
    '<p id="trial-about"></p>'+
    '<p>Open the downloaded <b>.trial.json</b> in <b>Rehearse a route</b> on LEGION to run the offline test.</p>',
    () => {
      const firstGuide=Number($("trial-first").value)+1, lastGuide=Number($("trial-last").value)+1;
      if (!starts.includes(firstGuide-1) || !ends(firstGuide-1).includes(lastGuide-1)) {
        throw Error("Keep the selection between required stops.");
      }
      const trial={schema:"taxi.blocked-trial/1",plan,firstGuide,lastGuide,mode:$("trial-mode").value};
      if (trial.mode!=="travel" && $("trial-pressure").checked) trial.extraDamage=true;
      download(JSON.stringify(trial), ".trial.json");
      notice("Trial downloaded · Choose it in Rehearse a route.");
    }, "Download trial");
  const from=$("trial-first"), to=$("trial-last"), mode=$("trial-mode");
  const label=i=>(i+1)+" · "+points[i].name;
  for (const i of starts) from.add(new Option(label(i),i));
  from.value=String(first);
  const choices=[
    ["travel","No ambush","Keep planned stops. Check the detour without surprise attacks."],
    ["failed","Failed shield · two late pairs","Five damage per second. Two pairs arrive after shield loss."],
    ["expired","Expired shield · two late pairs","Seven damage per second. Two pairs arrive after protection expires."],
    ["three","Failed shield · three late pairs","Five damage per second. Three pairs arrive one second apart."],
    ["four","Failed shield · four late pairs","Five damage per second. Compare four late pairs with the one-pair limit."],
    ["mixed","Failed shield · solo and paired attackers","Four late groups alternate between one attacker and two."]
  ];
  for (const [key,title] of choices) {
    if (defending || key==="travel") mode.add(new Option(title,key));
  }
  mode.value=defending?"four":"travel";
  mode.onchange=()=>{
    $("trial-pressure").parentElement.hidden=mode.value==="travel";
    $("trial-about").textContent=defending?choices.find(c=>c[0]===mode.value)[2]:
      "For ambushes, choose Travel and defend in the route details.";
  };
  mode.onchange();

  // Use the same XZ orientation as the map. Limit choices to the current
  // mandatory span so a blocked section can never erase a required stop.
  function preview() {
    const a=Number(from.value), b=Number(to.value);
    const cv=$("trial-preview"), ctx=cv.getContext("2d");
    const {line,length,disks}=section(a,b);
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
    stroke(line,"#ffc573",10);
    for (let i=0;i<=end;i++) if(!interior(i)) dot(path[i],"#8dffe4",9);
    dot(line[0],"#ffc573",12);dot(line.at(-1),"#ffc573",12);
    $("trial-caption").textContent=(a===b?"Guide "+(a+1):"Guides "+(a+1)+"–"+(b+1))+
      " · "+length.toFixed(1)+" units blocked · "+disks+" test obstacles";
  }
  from.onchange=()=>{
    to.replaceChildren();
    for(const i of ends(Number(from.value))) to.add(new Option(label(i),i));
    to.selectedIndex=to.length-1;
    preview();
  };
  from.onchange();
  to.onchange=preview;
}
