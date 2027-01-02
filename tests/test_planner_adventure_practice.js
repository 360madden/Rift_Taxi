/* Offline playback must not lose credit, selection or strike observations
 * while compressing a long walk. Use a minimal dialog stub, no browser,
 * game, worker or private map. Run node --test tests/test_planner_adventure_practice.js. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
require("../rift_taxi/planner/adventure_practice.js");

test("long searches keep attack, release and group changes in the right order",()=>{
  const frames=Array.from({length:600},(_,i)=>({index:i,state:"search",action:"move",task:"scouts"}));
  frames[101].action="select";
  frames[102].state="approach";
  frames[103].action="release";
  frames[104].action="attack";
  frames[105].action="clear";
  frames[105].update="group";
  frames[106].task="leader";
  const highlights=TaxiPractice.highlights(frames);
  assert.ok(highlights.length<50);
  assert.deepEqual(highlights.slice(0,1),[frames[0]]);
  assert.equal(highlights.at(-1),frames.at(-1));
  assert.deepEqual(highlights.filter(e=>e.index>=101&&e.index<=106),frames.slice(101,107));
  assert.match(TaxiPractice.describe(frames[105]),/Group finished/);
});
test("a simulated defeat is distinct from task credit",()=>{
  assert.match(TaxiPractice.describe({action:"attack",strikes:2,health:0},"Scout"),/Defeated/);
  assert.match(TaxiPractice.describe({update:"kill",task:"leader"}),/Finding the captain/);
  assert.match(TaxiPractice.describe({state:"complete"},null,{kills:2,strikes:6,groupCredits:1}),/1 group credit/);
});

test("a moving credit, chase, detour and rejoin survive travel compression",()=>{
  const frames=Array.from({length:600},(_,index)=>({index,state:"search",action:"move",
    task:"scouts",phase:"trail",detour:false}));
  frames[101].phase="scan";
  for(let i=102;i<=105;i++)frames[i].phase="chase";
  frames[103].detour=true;
  frames[104].detour=true;
  frames[105].update="group";
  frames[106].phase="rejoin";
  const kept=TaxiPractice.highlights(frames);
  assert.ok(kept.length<50);
  assert.deepEqual(kept.filter(e=>e.index>=101&&e.index<=107),frames.slice(101,108));
  assert.match(TaxiPractice.describe(frames[105]),/Group finished.*pursuit/i);
  assert.match(TaxiPractice.describe(frames[106]),/Rejoining/);
});

// Disconnected nodes allow synchronous seeking without a timer. Track
// rendered objective rows to test both forward and backward progress.
function dialog(t){
  const node=()=>({dataset:{},classList:{toggle(){}},children:[],
    append(child){this.children.push(child)},replaceChildren(){this.children=[]},remove(){}});
  const nodes={};
  global.document={getElementById:id=>nodes[id]??=node(),createElement:node};
  t.after(()=>{delete global.document});
  return nodes;
}

// The route and walked path deliberately diverge, and a target can leave
// sight while its ID is still in the decision log.
test("pursuit seeks show only observed movement and current mob positions",t=>{
  const nodes=dialog(t);
  const path=[[0,0,0],[2,0,4],[3,0,5],[4,0,6],[20,0,0]],route=[[0,0,0],[10,0,0],[20,0,0]];
  const step={time:1,counts:[1,0,0],task:"scouts",state:"approach",phase:"chase",
    action:"move",target:"second",visible:["second"]};
  const events=[
    {...step,index:0,phase:"scan",state:"search",waypoint:[2,0,3],target:null,positions:{}},
    {...step,index:1,positions:{second:[5,4,4]},detour:true},
    {...step,index:2,positions:{second:[7,4,4]}},
    // The scout is still alive when the group finishes. The map must
    // switch attention to the captain, even if the scout remains in sight.
    {...step,index:3,positions:{second:[8,4,4]},update:"group",task:"leader",counts:[2,0,0]},
    {...step,index:3,positions:{},state:"awaiting-progress",action:"wait",target:"boss",
      waypoint:[10,0,0],task:"leader",counts:[2,0,0]},
    {...step,index:4,positions:{},target:null,state:"complete",action:"wait",counts:[2,1,1]}
  ];
  const result={mode:"pursuit-group",events,path,route,markers:[0,1,2],
    mobs:[{id:"second",name:"Scout 2"},{id:"boss",name:"Captain"}],
    status:"complete",blockers:[[2,1,1]],kills:2,strikes:5};
  let trail,pins,overlay;
  const preview=(points,marks,bounds,warn,layer)=>{trail=points;pins=marks;overlay=layer};
  const replay=TaxiPractice.show({result,preview,icon:()=>"",zone:"Test"});
  const pin=type=>pins.find(p=>p.type===type)?.xy;
  assert.deepEqual(pin("goal"),[2,3]);
  assert.equal(pins.length,2); // A listed ID without a position has no pin.
  assert.match(nodes["trip-details"].textContent,/Group pursuit/);
  nodes["adventure-next"].onclick();
  assert.deepEqual(trail.map(p=>p.xyz),path.slice(0,2));
  assert.deepEqual(pin("actor"),[2,4]);
  assert.deepEqual(pin("battle"),[5,4]);
  assert.deepEqual(overlay,{route,blockers:result.blockers});
  assert.match(nodes["trip-safety"].textContent,/detour.*Scout 2.*5\.0 u/i);
  nodes["adventure-next"].onclick();
  assert.deepEqual(pin("battle"),[7,4]);
  nodes["adventure-next"].onclick();
  assert.equal(pin("battle"),undefined);
  assert.ok(pins.some(p=>p.label==="Scout 2"&&!p.type));
  assert.deepEqual(pin("goal"),[10,0]); // Captain marker indexes the original route.
  assert.equal(nodes["trip-title"].textContent,"Defeat the captain");
  nodes["adventure-prev"].onclick();
  assert.deepEqual(pin("battle"),[7,4]);
  nodes["adventure-seek"].value="4";
  nodes["adventure-seek"].oninput();
  assert.deepEqual(pins.map(p=>p.label),["You"]); // The defeated captain is gone.
  nodes["practice-end"].onclick();
  assert.deepEqual(trail.map(p=>p.xyz),path);
  assert.equal(nodes["trip-title"].textContent,"Adventure complete");
  replay.dispose();
  assert.deepEqual(trail,[]);
});

test("regular kill credit advances the objective before the CPU reaches its destination",t=>{
  const nodes=dialog(t);
  const quest={id:"wolves",name:"Thin the pack",objectives:[
    {id:"pack",name:"Defeat wolves",label:"Wolves",total:3},
    {id:"alpha",name:"Defeat the alpha",label:"Alpha",total:1}
  ]};
  const path=[[0,0,0],[3,0,0],[9,0,0]],route=[path[0],path[2]];
  const frame={index:0,time:0,task:"pack",counts:[2,0],state:"search",phase:"scan",action:"move",
    positions:{},waypoint:path[1]};
  // Progress was already 2/3 on entry. Only two new kills belong in
  // the result. A defeated mob alone does not advance either counter.
  const events=[
    frame,
    {...frame,action:"attack",target:"second",strikes:2,health:0,positions:{second:[2,0,1]}},
    {...frame,action:"clear",update:"kill",task:"alpha",counts:[3,0]},
    {...frame,action:"clear",update:"kill",task:null,counts:[3,1],phase:"rejoin",waypoint:path[0]},
    {...frame,index:1,task:null,counts:[3,1],phase:"trail",state:"travel",waypoint:null},
    {...frame,index:2,task:null,counts:[3,1],phase:"trail",state:"complete",action:"wait",waypoint:null}
  ];
  const result={mode:quest.id,quest,events,path,route,mobs:[{id:"second",name:"Wolf"}],
    status:"complete",kills:2,strikes:5};
  let pins;
  const restarts=[];
  const replay=TaxiPractice.show({result,preview:(_,marks)=>{pins=marks},icon:()=>"",zone:"Test",
    onRestart:credit=>restarts.push(credit)});
  const progress=()=>nodes["objective-progress"].children.map(row=>[row.textContent,row.className]);
  const next=()=>nodes["adventure-next"].onclick();
  assert.match(nodes["trip-details"].textContent,/Thin the pack/);
  assert.match(nodes["trip-safety"].textContent,/Searching for Wolves/);
  next();
  assert.deepEqual(progress(),[["Wolves 2/3","active"],["Alpha 0/1",""]]);
  assert.match(nodes["trip-safety"].textContent,/Wolf.*Defeated/);
  // A defeat is still pending. Only the next observed journal row
  // supplies the third kill to a new run.
  assert.equal(nodes["practice-restart"]?.textContent,"Restart at 2/4");
  nodes["practice-restart"].onclick();
  next();
  nodes["practice-restart"].onclick();
  assert.deepEqual(restarts,[2,3]);
  assert.equal(nodes["trip-title"].textContent,"Defeat the alpha");
  assert.deepEqual(progress(),[["Wolves 3/3","done"],["Alpha 0/1","active"]]);
  next();
  assert.equal(nodes["trip-title"].textContent,"Continuing route");
  assert.match(nodes["trip-safety"].textContent,/Kill credited.*All objectives complete/);
  assert.ok(pins.some(p=>p.label==="Rejoin"));
  next();
  assert.ok(pins.some(p=>p.label==="Destination"));
  assert.equal(nodes["trip-safety"].textContent,"Continuing to the destination");
  next();
  assert.equal(nodes["trip-title"].textContent,"Quest complete");
  assert.deepEqual(progress(),[["Wolves 3/3","done"],["Alpha 1/1","done"]]);
  assert.equal(nodes["trip-safety"].textContent,"2 kills · 5 strikes · Reached destination");
  assert.equal(nodes["practice-restart"].textContent,"Restart at 4/4");
  nodes["adventure-seek"].value="0";
  nodes["adventure-seek"].oninput();
  assert.deepEqual(progress(),[["Wolves 2/3","active"],["Alpha 0/1",""]]);
  assert.equal(nodes["practice-restart"].textContent,"Restart at 2/4");
  replay.dispose();
});

test("a completed patrol opens a new journal and the beacon needs interaction credit",t=>{
  const nodes=dialog(t);
  const route=[[0,900,0],[2,900,0],[5,900,0]];
  const frame={index:1,phase:"trail",time:1,task:null,state:"complete",action:"wait",target:null,
    positions:{},questId:"signal",counts:[2,0],waypoint:route[2]};
  const events=[
    {...frame,index:0,questId:"practice-patrol",counts:[2,1,1],update:"regroup"},
    {...frame,state:"interacting",task:"supplies",action:"interact",counts:[0,0],objectId:"cache-1",waypoint:route[1]},
    {...frame,state:"travel",task:"supplies",action:"move",counts:[1,0],update:"interaction"},
    {...frame,state:"travel",task:"beacon",action:"move",update:"group"},
    {...frame,index:2,state:"interacting",task:"beacon",action:"interact",objectId:"beacon"},
    {...frame,index:2,state:"awaiting-progress",task:"beacon"},
    {...frame,index:2,counts:[2,1],update:"interaction"}
  ];
  const result={mode:"chain-group",events,path:route,route,mobs:[],status:"complete",groupCredits:2,
    interactions:2,kills:2,strikes:5,completedQuests:["practice-patrol","signal"]};
  let pins;
  const replay=TaxiPractice.show({result,preview:(_,marks)=>{pins=marks},icon:()=>"",zone:"Test"});
  const progress=()=>nodes["objective-progress"].children.map(row=>row.textContent);
  const next=()=>nodes["adventure-next"].onclick();
  assert.equal(nodes["trip-title"].textContent,"Patrol complete");
  assert.deepEqual(progress(),["Scouts 2/2","Captain 1/1","Regroup 1/1"]);
  next();
  assert.match(nodes["trip-details"].textContent,/2\/2.*Signal for help/);
  assert.match(nodes["trip-safety"].textContent,/Collecting/);
  assert.deepEqual(progress(),["Supplies 0/2","Beacon 0/1"]);
  next();next();
  assert.match(nodes["trip-safety"].textContent,/Group.*supplies/);
  assert.ok(pins.some(p=>p.label==="Beacon"));
  next();
  assert.match(nodes["trip-safety"].textContent,/Lighting/);
  next();
  assert.deepEqual(progress(),["Supplies 2/2","Beacon 0/1"]);
  assert.match(nodes["trip-safety"].textContent,/Waiting for objective credit/);
  next();
  assert.equal(nodes["trip-title"].textContent,"Adventure complete");
  assert.match(nodes["trip-safety"].textContent,/2 quests.*2 group credits/);
  assert.deepEqual(progress(),["Supplies 2/2","Beacon 1/1"]);
  nodes["adventure-seek"].value="0";nodes["adventure-seek"].oninput();
  assert.equal(nodes["trip-title"].textContent,"Patrol complete");
  replay.dispose();
});

test("already credited quest follows the route without hunt markers or invented kills",t=>{
  const nodes=dialog(t);
  const quest={id:"raiders",name:"Road raiders",objectives:[
    {id:"band",label:"Raiders",name:"Defeat raiders",total:2},
    {id:"chief",label:"Chief",name:"Defeat the chief",total:1}
  ]};
  // A fully credited journal has no search sites. The only goal on
  // this trace is the route endpoint, even on the first observation.
  const path=[[0,0,0],[3,0,0]];
  const step={index:0,time:0,task:null,counts:[2,1],state:"travel",phase:"trail",action:"move",positions:{}};
  const events=[step,{...step,index:1,time:1,state:"complete",action:"wait"}];
  const result={quest,mode:quest.id,credited:3,path,route:path,events,markers:[],mobs:[],
    player:{character:"River@West",strikeSeconds:1.5},
    kills:0,strikes:0,status:"complete"};
  let pins;
  const replay=TaxiPractice.show({result,preview:(_,marks)=>{pins=marks},icon:()=>"",zone:"Test"});
  assert.deepEqual(pins.map(p=>p.label),["River","Destination"]);
  assert.match(nodes["trip-details"].textContent,/River@West/);
  assert.deepEqual(nodes["objective-progress"].children.map(row=>row.textContent),["Raiders 2/2","Chief 1/1"]);
  nodes["practice-end"].onclick();
  assert.equal(nodes["trip-safety"].textContent,"0 kills · 0 strikes · Reached destination");
  replay.dispose();
});
