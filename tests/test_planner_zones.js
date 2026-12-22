/* Run node --test tests/test_planner_zones.js from the Taxi root.
 * These coordinates are synthetic. No map pack or game is needed. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
require("../rift_taxi/planner/zones.js");

const pin=(zone,name,x,z,kind="questhub")=>Object.freeze({zone,name,x,z,kind});
const point=(x,z,y=null)=>({xyz:[x,y,z],name:"Renamed point"});

test("both adventure legs require one checked three-hub pair in the original order",()=>{
  const hubs=["Bank","Hill","Camp"].map((name,i)=>pin("North",name,i*30,2));
  const item={zone:"North",itinerary:hubs.map(p=>({name:p.name,xyz:[p.x,null,p.z]}))};
  const points=["Bank approach (2.0 away)","Hill","Camp"].map((name,i)=>({
    ...point(i*30,i?2:4,5),name,kind:i<2?"guide":"destination",action:"travel"
  }));
  const path={zone:"North",points};
  const encounter={...path,points:points.map((p,i)=>i===1?{...p,kind:"hard_stop",action:"fight"}:p)};
  const first={...path,points:points.slice(0,2)},second={...path,points:points.slice(1)};
  const check=(paths,variant=encounter,sample=item)=>{
    const a=TaxiZones.trailAccess(TaxiZones.index(hubs),paths);
    return a.rehearsal(sample,new Map([[path,variant]]));
  };
  assert.equal(check([first,second]),undefined);
  assert.equal(check([path]),path);
  assert.equal(check([path],path),undefined);
  assert.equal(check([path],encounter,{...item,external:true}),undefined);
  assert.equal(check([path],encounter,{...item,itinerary:item.itinerary.slice().reverse()}),undefined);
  const shifted=structuredClone(encounter);shifted.points[1].xyz[1]+=1;
  assert.equal(check([path],shifted),undefined);
  const wrong=structuredClone(item);wrong.itinerary[1].name="Another objective";
  assert.equal(check([path],encounter,wrong),undefined);
});

test("choose a verified arrival, distinguish local trailheads, preserve both directions",()=>{
  const camp=pin("West","Camp",0,0),gate=pin("East","Gate",130,0);
  const portal=pin("East","Gate",136,0,"portal");
  const directory=TaxiZones.index([camp,gate,portal,pin("West","Gate",132,0)]);
  const hub={...point(0,0,10),name:"Camp"};
  const approach={...point(130,6,10),name:"Gate approach (6.0 away)"};
  const anonymous={...point(170,1,10),name:"Gate trailhead"};
  const leg=(zone,...points)=>({zone,points});
  const out=leg("West → East",hub,approach);
  const back=leg("East → West",approach,hub);
  const local=leg("East",anonymous,approach);
  const access=TaxiZones.trailAccess(directory,[local,out,back]);
  assert.equal(access.nearest(portal),undefined);
  assert.equal(access.nearest(gate).trail,out);
  assert.equal(access.nearest(gate).end.offset,6);
  assert.equal(access.between(gate,camp).trail,back);
  assert.equal(access.between(camp,gate).trail,out);
  assert.equal(access.nearest(camp).end.offset,0);
  assert.equal(access.resolve(point(130,0),"East"),gate); // built-in practice
  assert.equal(access.resolve(point(130,0),"West"),null);
  assert.equal(access.resolve(point(130,0)),null); // unknown label
  assert.equal(access.resolve({...point(130,0),name:"Gate"}),gate);
  const closer=leg("East",anonymous,{...approach,xyz:[130,10,3],name:"Gate approach (3.0 away)"});
  const revised=TaxiZones.trailAccess(directory,[out,closer]);
  assert.equal(revised.nearest(gate).trail,closer);
  assert.equal(revised.between(camp,gate).trail,out);
  assert.equal(revised.between(gate,camp),undefined);
  assert.equal(revised.between(undefined,gate),undefined);
});

test("only unambiguous named endpoints with measured, bounded XZ offsets count",()=>{
  const target=pin("North","Gate",0,0),directory=TaxiZones.index([target]);
  const route=(name,x=3,z=4,y=1)=>({zone:"North",points:[point(42,2,1),{name,xyz:[x,y,z]}]});
  const invalid=[route("Gate"),route("Gate approach (4.9 away)"),route("Gate nearby trail (5.0 away)"),
    route("Gate approach (25.0 away)",25,0),route("Gate nearby trail (97.0 away)",97,0),
    route("Gate trailhead"),route("Gate",0,0,null),route("Other",0,0)];
  assert.equal(TaxiZones.trailAccess(directory,invalid).nearest(target),undefined);
  const rounded=route("Gate nearby trail (39.8 away)",39.843,0);
  assert.equal(TaxiZones.trailAccess(directory,[rounded]).nearest(target).trail,rounded);
  const ambiguous=TaxiZones.index([target,pin("North","Gate",1,0)]);
  assert.equal(TaxiZones.trailAccess(ambiguous,[rounded]).nearest(target),undefined);
});

test("exterior arrivals require the specific outdoor marker, not a dungeon or its namesake",()=>{
  const town=pin("North","Camp",0,0);
  const west=pin("North","Castle",20,1,"other"),east=pin("North","Castle",30,1,"other");
  const dungeon=pin("North","Castle",30,2,"dungeon");
  const directory=TaxiZones.index([west,east,dungeon,town]);
  const plan=label=>({zone:"North",points:[{...point(0,0,2),name:"Camp"},{...point(31,1,2),name:label}]});
  const trail=plan("Castle (30, 1) exterior approach (1.0 away)");
  const access=TaxiZones.trailAccess(directory,[plan("Castle exterior approach (1.0 away)"),trail]);
  assert.equal(access.label(east),"Castle (30, 1)");
  assert.equal(access.nearest(west),undefined);
  assert.equal(access.nearest(dungeon),undefined);
  assert.equal(access.between(town,east).trail,trail);
  assert.equal(access.resolve({...point(30,1),name:"Castle (30, 1)"}),east);
  assert.equal(access.resolve(point(30,1),"North"),null); // never an adventure hub
});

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
