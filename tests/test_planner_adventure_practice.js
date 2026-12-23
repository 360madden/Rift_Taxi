/* Offline playback must not lose credit, selection or strike observations
 * while compressing a long walk. No DOM or private map required. */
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

// A small stand-in for the existing dialog lets us seek backwards without
// waiting for a timer. The route and walked path deliberately diverge, and
// a target can leave sight while its ID is still in the decision log.
test("pursuit seeks show only observed movement and current mob positions",t=>{
  const node=()=>({dataset:{},classList:{toggle(){}},append(){},replaceChildren(){},remove(){}});
  const nodes={};
  global.document={getElementById:id=>nodes[id]??=node(),createElement:node};
  t.after(()=>{delete global.document});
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
