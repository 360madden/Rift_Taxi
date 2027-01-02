/* Run node --test tests/test_planner_adventure.js from the Taxi root.
 * All records are synthetic. No map, addon, clock or game is required. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
require("../rift_taxi/planner/adventure.js");

const places=[{zoneId:"w",zone:"West"},{zoneId:"e",zone:"East"}];
const marker=(id,x,zoneId="w")=>({id,xyz:[x,null,0],zoneId});
const objective=(id,markers,extra={})=>({id,name:"Inspect the relic",done:0,total:2,complete:false,markers,...extra});
const quest=(objectives,extra={})=>({id:"q",name:"A journey",domain:"instant",complete:false,failed:false,objectives,...extra});
const task=(...markers)=>quest([objective("a",markers)]);
const active=task(marker("near",9),marker("far",18));
const frame=(time,extra={})=>({time,zoneId:"w",xyz:[0,20,0],alive:true,instance:false,combat:false,quest:active,...extra});
const doc=frames=>({schema:"taxi.adventure/1",mapId:"telara-world",name:"Trial",frames});
const replay=(frames,source=places)=>TaxiAdventure.replay(doc(frames),source);

test("stick to a still active indicator but read its newest position and progress",()=>{
  const first=marker("first",3),other=marker("other",6),moved=marker("first",18);
  const early=objective("a",[first]),late=objective("b",[other]);
  const frames=[frame(0,{quest:quest([early,late])}),
    frame(1,{quest:quest([late,objective("a",[moved],{done:1})])}),
    frame(2,{quest:quest([objective("a",[moved],{done:2}),late])}),
    frame(3,{quest:quest([early,{...late,complete:true}])}),
    frame(4,{quest:task(marker("new",11))})];
  const before=JSON.stringify(frames),rows=replay(frames);
  assert.deepEqual(rows.map(r=>r.target.id),["first","first","other","first","new"]);
  assert.equal(rows[1].target,moved);
  assert.equal(rows[1].objective.done,1);
  assert.equal(rows[1].zone,"West");
  assert.equal(rows[1].frame,frames[1]);
  assert.equal(JSON.stringify(frames),before);
});

test("reused marker IDs cannot stick across quests, objectives or a missing snapshot",()=>{
  const near=marker("new",1),old=marker("near",9);
  const changed=quest([objective("a",[old,near])],{id:"different"});
  const rows=replay([frame(0),frame(1,{quest:changed}),frame(2),
    frame(3,{quest:quest([objective("b",[old,near])])}),frame(4),
    frame(5,{quest:null}),frame(6,{quest:task(old,near)})]);
  assert.deepEqual(rows.map(r=>r.target?.id),["near","new","near","new","near",undefined,"new"]);
});

test("rank active indicators across all tasks from the actor's current XZ",()=>{
  const closest={id:"close",zoneId:"w",xyz:[51,13,61]};
  const q=quest([objective("far",[marker("m",5)]),
    objective("local",[marker("other",4),closest]),
    objective("done",[{...closest,id:"met",xyz:[50,20,60]}],{done:3,total:3})]);
  const r=replay([frame(0,{quest:q,xyz:[50,null,60]})])[0];
  assert.equal(r.target,closest);
  assert.equal(r.objective.id,"local");
});

test("combat suspends targeting and clears old intent until a fresh snapshot",()=>{
  const updated=task(marker("group",12));
  const rows=replay([frame(0),frame(1,{combat:true}),frame(2,{combat:true,quest:updated}),
    frame(3,{quest:null}),frame(4,{quest:updated})]);
  assert.deepEqual(rows.map(r=>r.state),["target","combat","combat","waiting","target"]);
  assert.deepEqual(rows.map(r=>r.target?.id),["near",undefined,undefined,undefined,"group"]);
  assert.equal(rows[2].quest,updated);
  assert.equal(rows[2].objective,null);
});

test("death, instance and discontinuity require confirmation in the new context",()=>{
  const east={zoneId:"e",quest:task(marker("near",9),marker("local",21,"e"))};
  const rows=replay([frame(0),frame(1,{alive:false}),frame(2),frame(3),
    frame(4,{instance:true}),frame(5),frame(6),frame(7,east),frame(8,east),
    frame(9,{...east,xyz:[900,20,0]}),frame(10,{...east,xyz:[900,20,0]})]);
  assert.deepEqual(rows.map(r=>r.state),["target","dead","transition","target",
    "instance","transition","target","transition","target","transition","target"]);
  for(const r of rows)if(r.state!=="target")assert.equal(r.target,null);
  assert.equal(rows[8].target.id,"local");
  assert.equal(rows[8].zone,"East");
});

test("stale or out-of-order frames cannot advance the clock or preserve a target",()=>{
  const fresh=task(marker("near",9),marker("new",1));
  const rows=replay([frame(1),frame(1),frame(.5),frame(.7),frame(2,{quest:fresh}),frame(9),frame(10)]);
  assert.deepEqual(rows.map(r=>r.state),["target","stale","stale","stale","target","stale","target"]);
  assert.equal(rows[4].target.id,"new");
  for(const r of rows)if(r.state==="stale")assert.equal(r.target,null);
});

test("wrong worlds, unknown zones and ID collisions cannot be rescued by matching XZ",()=>{
  const same=marker("elsewhere",0,"e");
  assert.equal(replay([frame(0,{quest:task(same)})])[0].target,null);
  assert.equal(replay([frame(0,{quest:task(same,marker("ok",24))})])[0].target.id,"ok");
  for(const source of [[],[...places,{zoneId:"w",zone:"Elsewhere"}],
                       [...places,{zoneId:"w",zone:"West",mapId:"not-telara"}]]){
    const [row]=replay([frame(0)],source);
    assert.equal(row.state,"unknown-zone");
    assert.equal(row.zone,null);
    assert.equal(row.target,null);
  }
  assert.equal(replay([frame(0,{zoneId:null})])[0].state,"unknown-zone");
  assert.throws(()=>TaxiAdventure.replay({...doc([frame(0)]),mapId:"other"},places));
});

test("the objective name never supplies a combat, interaction or travel action",()=>{
  const empty=quest([objective("a",[],{name:"Attack this target and collect loot"})]);
  const rows=replay([frame(0,{quest:empty}),frame(1,{quest:{...active,domain:"zone"}}),
    frame(2,{quest:{...active,failed:true}}),frame(3,{quest:{...active,complete:true}}),
    frame(4,{quest:quest([objective("a",[marker("m",4)],{total:0})])})]);
  assert.deepEqual(rows.map(r=>r.state),["waiting","waiting","failed","complete","target"]);
  rows.forEach(r=>assert.deepEqual(Object.keys(r).sort(),["frame","objective","quest","reason","state","target","zone"]));
  for(const r of rows.slice(0,-1))assert.equal(r.target,null);
});

test("require complete inert, bounded snapshots with unambiguous identifiers",()=>{
  const m=marker("m",1),o=objective("a",[m]);
  for(const bad of [frame(NaN),frame(0,{xyz:[0,null,Infinity]}),frame(0,{combat:1}),
                    frame(0,{alive:undefined}),frame(0,{command:"go"}),frame(0,{quest:quest([o,o])}),
                    frame(0,{quest:task(m,m)}),frame(0,{quest:quest([{...o,done:-1}])}),
                    frame(0,{quest:task({...m,id:""})}),frame(0,{quest:task({...m,xyz:[null,3,2]})}),
                    frame(0,{quest:quest(new Array(33).fill(o))}),frame(0,{quest:task(...new Array(129).fill(m))})]){
    assert.throws(()=>replay([frame(0),bad]));
  }
  assert.throws(()=>replay([]));
  assert.throws(()=>replay(new Array(2001).fill(frame(0))));
  assert.throws(()=>replay(new Array(1)));
  let reads=0;
  const hostile={...frame(0),get alive(){reads++;return true}};
  assert.throws(()=>replay([hostile]));
  assert.equal(reads,0);
  assert.throws(()=>TaxiAdventure.replay({...doc([frame(0)]),executionEligible:true},places));
});

test("a shared indicator needs one position, even across objectives",()=>{
  const m=marker("shared",12),first=objective("one",[m]);
  const q=quest([first,objective("two",[{...m}])]);
  assert.equal(replay([frame(0,{quest:q})])[0].target,m);
  q.objectives[1].markers[0].zoneId="e";
  assert.throws(()=>replay([frame(0,{quest:q})]),/conflicting marker/);
});

test("enforce the combined replay limit independently of individual array sizes",()=>{
  const q=task(...Array.from({length:99},(_,i)=>marker("m"+i,i)));
  const frames=Array.from({length:201},(_,i)=>frame(i,{quest:q,combat:true}));
  assert.equal(replay(frames.slice(0,200)).length,200);
  assert.throws(()=>replay(frames),/Too many/);
});
