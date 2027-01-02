/* Offline regression for expanding the map beyond the original 4096
 * features. Run node --test tests/test_planner_footprint_index.js.
 * Every polygon and height here is synthetic. No map files or browser.
 */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
for(const file of ["review","detour","long_detour","relocate"])
  require("../rift_taxi/planner/"+file+".js");

const flat=()=>10, route=(a,b)=>[a,b].map((x,i)=>({xyz:[x,10,0],autoY:true,
  kind:i?"destination":"guide",action:"travel",radius:null}));
const box=(x,z,kind="rock",w=.5)=>({name:kind,id:kind+"."+x+"."+z,kind,
  polygon:[[x-w,z-w],[x+w,z-w],[x+w,z+w],[x-w,z+w]]});
const forest=Array.from({length:17000},(_,i)=>box(i%100*5,400+5*Math.floor(i/100)));
const trunk=box(6,0,"trunk"), rock=box(12,0), large=[...forest,rock,trunk];

test("direction, bridge priority and placement work beyond the old feature limit",()=>{
  assert.equal(routeReview(route(0,20),large).legs[0].id,trunk.id);
  assert.equal(routeReview(route(20,0),large).legs[0].id,rock.id);
  assert.equal(routeReview(route(0,20),[...large,box(19,0,"bridge")]).legs[0].kind,"bridge");
  const find=placementReview(large);
  assert.equal(find(5,0,10),trunk);
  assert.equal(find(4.8,0,10),null);
  assert.equal(find(0,400,10),forest[0]);
});

test("distant trees do not exhaust local detour or relocation budgets",()=>{
  const a=[0,10,0];
  for(const [fn,x] of [[suggestDetour,20],[suggestLongDetour,118]]){
    const b=[x,10,0], via=fn(a,b,large,flat);
    assert.ok(via.points.length>0,via.reason);
    assert.deepEqual(via.points,fn(a,b,[rock,trunk],flat).points);
    assert.deepEqual(routeReview([a,...via.points,b].map(xyz=>({xyz})),large).legs,[]);
  }
  const moves=suggestRelocations(route(6,0),0,large,flat);
  assert.ok(moves.length);
  assert.deepEqual(moves,suggestRelocations(route(6,0),0,[trunk],flat));
});

test("shared edges, negative buckets, giant polygons and query order",()=>{
  const a=box(-32,32), b=box(-32,32,"tree",900), c=box(-35,32);
  const source=[c,b,a], near=TaxiFootprints.near;
  assert.deepEqual(near(source,[-31.5,32],[-31.5,32]),[b,a]);
  assert.deepEqual(near(source,[-32,32],[-34,32],.5),source);
  assert.deepEqual(near(source,[-1e6,-1e6],[1e6,1e6]),source);
  assert.deepEqual(near(source,[1000,1000],[1300,1000]),[]);
  assert.equal(near(source,[0,0],[0,0],-1),null);
});

test("invalid large layers cannot appear cleared or produce a suggestion",()=>{
  const corrupt=[...large,{...trunk,polygon:[[0,0],[1,0],[1,NaN]]}];
  assert.equal(TaxiFootprints.near(corrupt,[0,0],[1,0]),null);
  assert.equal(routeReview(route(0,20),corrupt).incomplete,true);
  for(const fn of [suggestDetour,suggestLongDetour])
    assert.deepEqual(fn([0,10,0],[20,10,0],corrupt,flat).points,[]);
});
