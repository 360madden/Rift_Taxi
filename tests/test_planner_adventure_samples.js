/* Run node --test tests/test_planner_adventure_samples.js.
 * Invented positions and IDs exercise the same pure replay as the editor.
 * No local map files, game connection or route authority are needed. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
require("../rift_taxi/planner/adventure.js");
require("../rift_taxi/planner/adventure_samples.js");
const {build}=TaxiAdventureSamples;
const hubs={
  Freemarch:["Ark of the Ascended","King's Retreat","Kelari Refuge"],
  Gloamwood:["Gloamwood Pines","Silkweb Outpost","Gnarlwood Post"],
  Stonefield:["Camp Fergos","Granite Falls","Quarrystone Base Camp"],
  Silverwood:["Quicksilver College","Argent Glade","Marsh House"],
  "Scarwood Reach":["Kain's Command","Grove Keepers' House","Keenblade Barricade"],
  Stillmoor:["Phoenix Rise","Broken Vale","Wolfsbane"],
  Shimmersand:["Fortune's Shore","Nomad's Furnace","Khaliti Refuge"],
  "Ember Isle":["Talos Landing","Ember Watch","Atia"]
};
function data(){
  const places=Object.entries(hubs).flatMap(([zone,names],i)=>{
    const zoneId="area-"+i;
    return [{name:zone,zone,zoneId,kind:"zone",x:0,z:0,approximate:true},
      {name:names[1],zone,zoneId,kind:"portal",x:-1,z:-1},
      ...names.map((name,j)=>({name,zone,zoneId,kind:"questhub",x:i*500+j*80,z:40+i}))];
  });
  const points=["West trail","Approach","North bend","Guard post","Low road","East bend","Lookout"]
    .map((name,i)=>({name,xyz:[i*7,24+i/4,10-i]}));
  const mapId="telara-world",mapSha256="a".repeat(64);
  return {mapId,mapSha256,places,alternatingTriangles:true,
    initial:{name:"Silverwood patrol",zone:"Silverwood",mapId,mapSha256,points},
    model:{status:"arrived",surfaceModel:true,releasedAtEnd:true,gameInputSent:false}};
}
const replay=(s,d)=>TaxiAdventure.replay(JSON.parse(JSON.stringify(s.doc)),d.places);

test("first exercise uses the measured starter and retargets only after combat",()=>{
  const d=data(),before=JSON.stringify(d),[first]=build(d),rows=replay(first,d);
  assert.equal(first.zone,"Silverwood");
  assert.deepEqual(rows.map(r=>r.state),["target","target","combat","combat","target","target","complete"]);
  const p=d.initial.points;
  assert.deepEqual(rows[0].frame.xyz,p[0].xyz);
  assert.deepEqual(rows[0].target.xyz,p[3].xyz);
  assert.equal(rows[1].objective.done,1);
  assert.equal(rows[3].quest.objectives[0].complete,true);
  assert.equal(rows[3].quest.objectives[1].done,0);
  assert.deepEqual(rows[4].frame.xyz,p[2].xyz);
  assert.deepEqual(rows[4].target.xyz,p[6].xyz);
  assert.deepEqual(rows[6].frame.xyz,p[6].xyz);
  first.doc.frames[0].quest.objectives[0].markers[0].xyz[0]=-100;
  assert.deepEqual(first.doc.frames[1].quest.objectives[0].markers[0].xyz,p[3].xyz);
  assert.equal(JSON.stringify(d),before);
});

test("the island alternative keeps the original Atia exercise and stops at Farhall",()=>{
  const d=data();
  const zone="Ember Isle",p=d.places.find(p=>p.zone===zone&&p.kind==="questhub");
  d.islandSha256="f".repeat(64);d.links=[[]];
  assert.equal(build(d).length,9);
  d.places.push({...p,name:"Farhall",x:p.x+300});
  const samples=build(d),alt=samples.at(-1),original=samples.at(-2);
  assert.equal(samples.length,10);assert.equal(alt.alternate,true);
  assert.equal(original.itinerary[2].name,"Atia");
  assert.equal(alt.itinerary[2].name,"Farhall");
  assert.ok(replay(alt,d).every(r=>r.zone===zone));
  assert.ok(replay(original,d).some(r=>r.zone==="Freemarch"));
});

test("all eight group exercises use exact source hubs without fabricated ground",()=>{
  const d=data(),samples=build(d).slice(1),seen=new Set();
  assert.deepEqual(samples.map(s=>s.zone),Object.keys(hubs));
  for(const sample of samples){
    assert.match(sample.doc.name,/Synthetic/);
    assert.deepEqual(sample.itinerary.map(p=>p.name),hubs[sample.zone]);
    assert.ok(!("itinerary" in sample.doc));
    const rows=replay(sample,d);
    assert.equal(rows[0].zone,sample.zone);
    assert.equal(rows.at(-1).state,"complete");
    for(const row of rows){
      seen.add(row.state);
      if(row.state!=="target")assert.equal(row.target,null);
      const markers=row.quest.objectives.flatMap(o=>o.markers);
      for(const {zoneId,xyz} of [row.frame,...markers]){
        assert.equal(xyz[1],null);
        assert.ok(d.places.some(p=>p.zoneId===zoneId&&p.kind==="questhub"&&p.x===xyz[0]&&p.z===xyz[2]));
      }
    }
  }
  for(const state of ["combat","transition","stale","dead","instance"])assert.ok(seen.has(state));
  const trip=replay(samples.at(-1),d);
  assert.equal(trip.at(-3).state,"transition");
  assert.equal(trip.at(-2).zone,"Freemarch");
  assert.ok(trip.at(-2).target);
});

test("a stale, unsupported or imported starter never becomes a practice route",()=>{
  for(const change of [
    d=>d.initial.mapSha256="old",d=>d.initial.name="My route",d=>d.initial.points[3].xyz[1]=null,
    d=>d.model.status="blocked",d=>d.model.surfaceModel=false,d=>d.model.gameInputSent=true,
    d=>d.model.releasedAtEnd=false,d=>delete d.model,d=>delete d.initial
  ]){
    const d=data();change(d);
    assert.equal(build(d).length,8);
  }
  assert.deepEqual(build({}),[]);
  assert.deepEqual(build({...data(),mapId:"instance"}),[]);
});

test("missing, ambiguous or approximate hubs cannot be replaced by a portal or zone center",()=>{
  for(const change of [
    (d,p)=>d.places.push({...p}),(d,p)=>p.approximate=true,(d,p)=>p.x=Infinity,
    (d,p)=>p.mapId="other",(d,p)=>p.zoneId="unknown",
    (d,p)=>d.places.push({...p,zone:"unrelated"})
  ]){
    const d=data(),p=d.places.find(q=>q.kind==="questhub"&&q.name==="King's Retreat");
    change(d,p);
    const samples=build(d);
    assert.equal(samples.length,8);
    assert.ok(!samples.some(s=>s.zone==="Freemarch"));
    assert.ok(replay(samples.at(-1),d).every(row=>row.zone==="Ember Isle"));
  }
});
