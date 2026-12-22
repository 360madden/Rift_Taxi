/* Run node --test tests/test_planner_zones.js from the Taxi root.
 * These coordinates are synthetic. No map pack or game is needed. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
require("../rift_taxi/planner/zones.js");

const pin=(zone,name,x,z,kind="questhub")=>Object.freeze({zone,name,x,z,kind});
const point=(x,z,y=null)=>({xyz:[x,y,z],name:"Renamed point"});

test("survey shortcuts frame covered pins and do not manufacture a city landing",()=>{
  const rows=[pin("West","Village",102,101),pin("West","Distant",1000,800),
    pin("East","Edge",104,104,"portal"),pin("South","Out",104.01,104),
    pin("Unmapped","Estimated",101,101,"zone")];
  const directory=TaxiZones.index(rows);
  const data={terrain:[{xMin:100,zMin:100,step:2,rows:3,cols:3}]};
  assert.equal(TaxiZones.surveyViews(directory,data).size,0);
  const views=TaxiZones.surveyViews(directory,{...data,survey:{tiles:1}});
  assert.deepEqual([...views.keys()],["East","West"]);
  assert.deepEqual(views.get("West"),[[52,51],[152,151]]);
  assert.equal(directory.summary([point(104,104)]).missing,1);
});

test("a city portal without floor data stays distinct from a surveyed quest hub",()=>{
  const zoneId="z487C9102D2EA79BE";
  assert.equal(TaxiZones.placementHeight({zoneId,kind:"portal",x:7460,z:3050}),null);
  assert.equal(TaxiZones.placementHeight({zoneId,kind:"portalworld",x:7455,z:3060}),null);
  assert.equal(TaxiZones.placementHeight({zoneId,kind:"questhub",x:7385,z:3050}),undefined);
  assert.equal(TaxiZones.placementHeight({zoneId:"different",kind:"portal",x:7460,z:3050}),undefined);
});

test("directory sorts real pins without mutating the pack or using centers",()=>{
  const gate=pin("West","Gate",3,4),portal=pin("West","Gate",4,5,"portal");
  const camp=pin("West","Camp",0,0),east=pin("East","Gate",1,2);
  const rows=Object.freeze([gate,portal,camp,east,pin("West","Center",2,2,"zone"),
    {...pin("East","Estimate",7,0),approximate:true}]);
  const directory=TaxiZones.index(rows);
  assert.deepEqual(directory.zones,[
    {name:"East",places:[east]}, {name:"West",places:[camp,portal,gate]}
  ]);
  assert.deepEqual(directory.places,[east,camp,portal,gate]);
  assert.equal(directory.at(3,4),gate);
  assert.equal(directory.at(2,2),null);
  assert.equal(directory.at(7,0),null);
  assert.equal(directory.at(3.000001,4),null);
  assert.equal(directory.at("3",4),null);
});

test("exact markers identify a zone only when the source agrees",()=>{
  const west=pin("West","Gate",1,1),east=pin("East","Gate",1,1);
  const other=pin("West","Tower",2,2);
  const d=TaxiZones.index([west,east,{...west,name:"Camp"},other,{...other,kind:"portal"}]);
  assert.equal(d.at(1,1),null);
  assert.equal(d.at(2,2).zone,"West");
  // A waypoint title alone does not confer a zone, even at a shared pin.
  const r=d.summary([{...point(1,1),name:"Gate"},point(1.001,1)]);
  assert.deepEqual(r.zones,[]);
  assert.equal(r.label,"");
});

test("travel through unmarked guides retains the zone sequence and full distance",()=>{
  const d=TaxiZones.index([pin("A","Start",0,0),pin("A","East Gate",6,8),
    pin("B","Far side",9,12),pin("C","Lake",12,16)]);
  const path=[point(0,0,1),point(3,4,300),point(6,8),point(9,12),point(12,16,40)];
  assert.deepEqual(d.summary(path),{
    visits:[{zone:"A",index:0},{zone:"B",index:3},{zone:"C",index:4}],
    zones:["A","B","C"],label:"3 zones",distance:20,missing:2
  });
  assert.equal(d.summary(path.slice(0,3)).label,"A");
  assert.equal(d.summary(path.slice(0,4)).label,"A → B");
  const back=d.summary([...path.slice(0,4),point(6,8)]);
  assert.deepEqual(back.visits,[{zone:"A",index:0},{zone:"B",index:3},{zone:"A",index:4}]);
  assert.deepEqual(back.zones,["A","B"]);
  assert.equal(back.label,"2 zones");
  // The line crosses the B marker but contains no authored point there.
  assert.deepEqual(d.summary([path[0],path[4]]).zones,["A","C"]);
});

test("island outline uses named hubs only and never bridges a missing marker",()=>{
  const hubs=["Talos Landing","Farhall","Ember Watch","Atia","Fort Zarnost"]
    .map((name,i)=>pin("Ember Isle",name,i,i+1));
  const noise=[pin("Elsewhere","Farhall",9,8),pin("Ember Isle","Farhall",10,10,"portal"),
    {...hubs[1],approximate:true}];
  const [trip]=TaxiZones.index([...noise,...hubs]).presets;
  assert.equal(trip.name,"Ember Isle circuit");
  assert.deepEqual(trip.places,[...hubs,hubs[0]]);
  const directory=TaxiZones.index(hubs);
  const lifted=trip.places.map(p=>point(p.x,p.z,100));
  assert.ok(directory.isOutline(lifted));
  assert.ok(directory.isOutline([...lifted].reverse()));
  assert.equal(directory.isOutline([...lifted.slice(0,2),point(3,8,15),...lifted.slice(2)]),false);
  assert.equal(directory.isOutline(lifted.map((p,i)=>i===1?{...p,action:"fight"}:p)),false);
  trip.places.forEach(p=>assert.ok(hubs.includes(p)));
  for(const rows of [hubs.filter(p=>p!==hubs[1]),[...hubs,{...hubs[1],x:42}],
                     [hubs[0],{...hubs[1],x:0,z:1},...hubs.slice(2)],
                     [...hubs,pin("Other","Camp",1,2)]]){
    assert.deepEqual(TaxiZones.index([...rows,...noise]).presets,[]);
  }
});

test("a full route retains late visits after hundreds of travel guides",()=>{
  const d=TaxiZones.index([pin("East","Gate",0,2),pin("West","Cliff",499,2)]);
  const points=Array.from({length:500},(_,i)=>point(i,2));
  const summary=d.summary(points);
  assert.deepEqual(summary.visits,[{zone:"East",index:0},{zone:"West",index:499}]);
  assert.equal(summary.distance,499);
  assert.equal(summary.missing,500);
});

test("an empty bundle still supports manual plotting",()=>{
  const d=TaxiZones.index([]);
  assert.deepEqual(d.zones,[]);
  assert.deepEqual(d.places,[]);
  assert.deepEqual(d.presets,[]);
  assert.deepEqual(d.summary([]),{visits:[],zones:[],label:"",distance:0,missing:0});
  assert.equal(d.summary([point(3,4),point(0,0)]).distance,5);
});
