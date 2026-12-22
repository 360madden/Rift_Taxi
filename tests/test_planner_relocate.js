/* Run node --test tests/test_planner_relocate.js. All geometry and
 * positions here are synthetic. No client or private map is required. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
for(const name of ["relocate","detour","terrain","review"])require("../rift_taxi/planner/"+name+".js");

const flat=()=>0;
const box=(kind,x,z,w=.4,h=w)=>({kind,name:kind,id:kind+"."+x+"."+z,
  polygon:[[x-w,z-h],[x+w,z-h],[x+w,z+h],[x-w,z+h]]});
const trunk=box("trunk",0,0);
const route=(a=0,b=20,ground=flat)=>[a,b].map((x,i)=>({
  xyz:[x,ground(x,0),0],autoY:true,kind:i?"destination":"guide",action:"travel",radius:null
}));
const range=(a,b)=>Math.hypot(a[0]-b[0],a[2]-b[2]);

test("an unrelated underground structure does not disqualify a surveyed tree landing",()=>{
  const tunnel={...box("bound",0,0,26),ymin:-25,ymax:-5};
  const ground=Object.assign(()=>0,{surveyed:true,precise:flat});
  assert.equal(suggestRelocations(route(),0,[trunk,tunnel],flat).length,0);
  assert.equal(suggestRelocations(route(),0,[trunk,tunnel],ground).length,4);
  assert.equal(suggestRelocations(route(),0,[trunk,{...tunnel,ymax:.1}],ground).length,0);
});

test("suggest nearby alternatives at either end without changing any route or feature",()=>{
  const features=[trunk,box("tree",0,0,12)];
  const ground=(x,z)=>10+x/4+z/8;
  for(const i of [0,1]){
    const points=i?route(20,0,ground):route(0,20,ground);
    const before=JSON.stringify([points,features]);
    const result=suggestRelocations(points,i,features,ground);
    assert.equal(result.length,4);
    assert.deepEqual(result,suggestRelocations(points,i,features,ground));
    for(const [j,p] of result.entries()){
      const [x,y,z]=p;
      assert.equal(y,ground(x,z));
      assert.ok(Math.hypot(x,z)<=4);
      assert.ok(Math.hypot(Math.max(0,Math.abs(x)-.4),Math.max(0,Math.abs(z)-.4))>.6);
      assert.ok(result.slice(0,j).every(q=>range(q,p)>=.75&&range(q,points[i].xyz)<=range(p,points[i].xyz)));
    }
    result[0][1]=123;
    assert.equal(JSON.stringify([points,features]),before);
  }
});

test("endpoints require plain travel, an editable height and a measured trunk",()=>{
  const cases=[[],[box("tree",0,0)],[box("rock",0,0)],[box("trunk",1.1,0)],
    [trunk,box("building",0,0)],[trunk,box("trunk",20,0)],
    [trunk,{...box("other",0,0),name:"Fence panel"}],
    [trunk,box("bridge",10.182,0,.001,3)]];
  for(const features of cases)assert.deepEqual(suggestRelocations(route(),0,features,flat),[]);
  assert.deepEqual(suggestRelocations(route(),1,[trunk],flat),[]);
  for(const change of [
    p=>p[0].autoY=false,p=>delete p[0].autoY,p=>p[0].xyz[1]=2,p=>p[1].xyz[1]=null,
    p=>p[1].action="fight",p=>p[1].radius=2,p=>p[1].xyz[0]=65,
    p=>p.splice(1,0,{...p[0],kind:"hard_stop",xyz:[10,0,0]})
  ]){
    const p=route();change(p);
    assert.deepEqual(suggestRelocations(p,0,[trunk],flat),[]);
  }
  const p=route(-10,10);
  p.splice(1,0,route()[0]);
  assert.deepEqual(suggestRelocations(p,1,[trunk],flat),[]);
});

test("reject missing support and excessive local grades in both directions",()=>{
  for(const sign of [-1,1]){
    const limit=(x,z)=>sign*Math.hypot(x,z)*.5;
    assert.ok(suggestRelocations(route(0,20,limit),0,[trunk],limit).length);
    const steep=(x,z)=>sign*Math.hypot(x,z)*.501;
    assert.deepEqual(suggestRelocations(route(0,20,steep),0,[trunk],steep),[]);
  }
  // A valid center and landing do not fill an intervening terrain gap.
  // Separate exact queries prevent rounded samples concealing steep cuts.
  const missing=(x,z)=>Math.abs(Math.hypot(x,z)-.5)<.16?null:0;
  const spike=Object.assign(()=>0,{precise:(x,z)=>Math.abs(Math.hypot(x,z)-.5)<.16?1:0});
  for(const ground of [()=>null,missing,spike])
    assert.deepEqual(suggestRelocations(route(),0,[trunk],ground),[]);
});

test("keep alternatives on the near side of a neighboring fence",()=>{
  const fence={...box("other",1.3,0,.01,8),name:"Fence wall"};
  const result=suggestRelocations(route(),0,[trunk,fence],flat);
  assert.ok(result.length);
  for(const [x] of result)assert.ok(x<1.3-.61);
});

test("one nearby alternative can still need a detour around another tree",()=>{
  const points=route(),features=[trunk,box("trunk",10,0,1.5)];
  const [p]=suggestRelocations(points,0,features,flat);
  const q=points[1].xyz;
  const via=suggestDetour(p,q,features,flat).points;
  assert.ok(via.length>0);
  const line=[p,...via,q].map(xyz=>({xyz}));
  assert.deepEqual(routeReview(line,features).legs,[]);
  assert.deepEqual(terrainReview(line,flat).legs,[]);
});

test("malformed or oversized geometry cannot masquerade as empty space",()=>{
  for(const f of [undefined,{kind:"trunk",polygon:[]},
    {...trunk,polygon:[[0,0],[1,1],[NaN,0]]},{...trunk,polygon:new Array(24001)}]){
    assert.deepEqual(suggestRelocations(route(),0,[trunk,f],flat),[]);
  }
  assert.deepEqual(suggestRelocations(route(),0,Array(4097).fill(trunk),flat),[]);
});
