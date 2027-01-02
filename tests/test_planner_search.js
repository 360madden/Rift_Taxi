/* Exercise the browser's find logic without the private map pack.
 * Run node --test tests/test_planner_search.js from the Taxi root. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
require("../rift_taxi/planner/search.js");

const visit=(name,x,action="travel")=>({name,xyz:[x,88,17],action,kind:action==="fight"?"hard_stop":"guide"});
const pins=[visit("Gate",2),visit("Ledge",3),visit("Depot",4,"fight"),visit("Ledge",3),visit("Gate",2)];
const places=[{name:"Ledge",x:13,z:15,kind:"village",zone:"Upper"},
              {name:"The Crossing",x:4,z:5,kind:"zone",approximate:true}];
const {groups,search}=plannerSearch(pins,places,new Map([[3,"Object crossing"]]));

test("return journeys preserve distinct, ordered visits to the same place",()=>{
  assert.deepEqual(search("ledge").map(p=>p.pointIndex),[1,3,undefined]);
  assert.deepEqual(search("LEDGE","waypoints").map(p=>p.pointIndex),[1,3]);
  assert.equal(search("point 4")[0].pointIndex,3);
  assert.equal(search("waypoint #4")[0].pointIndex,3);
  assert.equal(search("#4")[0].zone,"#4 · Travel");
  assert.equal(search("#5")[0].role,"Destination");
  assert.equal(search("1")[0].role,"Start");
  assert.equal(search("#0").length,0);
  assert.equal(search("#6").length,0);
});

test("filtering retains original indices and isolates fights and warnings",()=>{
  assert.deepEqual(groups.review.map(p=>p.pointIndex),[3]);
  assert.equal(search("cross","review")[0].name,"Ledge");
  assert.equal(search("#2","review").length,0);
  assert.equal(search("depot","fights")[0].pointIndex,2);
  assert.equal(search("#4","fights").length,0);
  assert.equal(search("fight")[0].name,"Depot");
  assert.equal(search("The crossing")[0].approximate,true);
  assert.equal(search("The crossing","waypoints").length,0);
  assert.equal(search("","fights").length,1);
});

test("all 500 waypoints can be addressed and bare numbers stay exact",()=>{
  const long=plannerSearch(Array.from({length:500},(_,i)=>visit("Leg "+(i+1),i)),[],new Map());
  assert.equal(long.search("","waypoints").length,500);
  assert.deepEqual(long.search("2").map(p=>p.pointIndex),[1]);
  assert.equal(long.search("#500")[0].pointIndex,499);
  assert.equal(long.search("#501").length,0);
});

test("only valid horizontal coordinate pairs outside route filters make a new location",()=>{
  for(const query of ["-42.5, 17","-42.5 17"]){
    const [point]=search(query);
    assert.deepEqual([point.x,point.z,point.pointIndex],[-42.5,17,undefined]);
    assert.deepEqual(search(query,"fights"),[]);
  }
  for(const query of ["4,","2e10 7","4,-1000001","0x22 3"])assert.deepEqual(search(query),[]);
});
