/* Run node --test tests/test_planner_long_detour.js from the Taxi root.
 * Exercises the editor's real map and grade reviews with synthetic terrain.
 * No private files, browser or game are required.
 */
"use strict";
const test=require("node:test"), assert=require("node:assert/strict");
require("../rift_taxi/planner/review.js");
require("../rift_taxi/planner/terrain.js");
require("../rift_taxi/planner/long_detour.js");

const {suggestLongDetour,routeReview,terrainReview}=globalThis;
const start=[0,10,0], end=[420,10,0], flat=()=>10;
const box=(kind,x0,x1,z0,z1,name=kind)=>({id:name,name,kind,
  polygon:[[x0,z0],[x1,z0],[x1,z1],[x0,z1]]});

function check(a,b,features,ground){
  const before=structuredClone({a,b,features});
  const result=suggestLongDetour(a,b,features,ground);
  assert.deepEqual({a,b,features},before);
  assert.ok(result.points.length>0&&result.points.length<=64,result.reason);
  const points=[a,...result.points,b];
  for(const [x,y,z] of result.points)assert.equal(y,ground(x,z));
  const via=points.map(xyz=>({xyz}));
  assert.deepEqual(routeReview(via,features).legs,[]);
  assert.deepEqual(terrainReview(via,ground).legs,[]);
  let length=0;
  for(let i=1;i<points.length;i++){
    const [x,,z]=points[i-1],[u,,v]=points[i];
    const d=Math.hypot(x-u,z-v);
    assert.ok(d>=1e-5);
    length+=d;
  }
  const span=Math.hypot(b[0]-a[0],b[2]-a[2]);
  assert.ok(length<=Math.min(2*span+64,span+256));
  return points;
}

test("weave past staggered trees, seam bodies, buildings and bridges on a long leg",()=>{
  const walls=[box("trunk",30,34,-90,9),box("bound",87,90,-11,90),
    box("rock",130,131,-90,8),box("building",202,204,-9,90),
    box("bridge",276,300,-90,10),box("other",340,340.01,-13,90,"Fence post")];
  const path=check(start,end,walls,flat);
  assert.ok(path.some(p=>p[2]>10)&&path.some(p=>p[2]<-13));
  assert.deepEqual(check(start,end,walls,flat),path);
  check(end,start,walls,flat);
  check(start,[512,10,0],walls,flat);
});

test("a clear leg needs no extra guides, even under a high canopy",()=>{
  const crown=box("tree",180,200,-15,15);
  for(const [a,b,ground] of [[start,end,flat],[[0,0,0],[512,256,0],x=>x/2]]){
    const r=suggestLongDetour(a,b,[crown],ground);
    assert.deepEqual(r.points,[]);
    assert.match(r.reason,/already clear/);
  }
});

test("short fallback routes can go around a wide log without cutting a thin wall",()=>{
  const log=box("trunk",8,15,-18.5,18.5);
  const wall=box("bound",0,24,18.6,40);
  const path=check(start,[24,10,0],[log,wall],flat);
  assert.ok(path.some(p=>p[2]<-18.5));
});

test("precise cuts find a short 80% triangle hidden between half-unit probes",()=>{
  const a=[0,10,.2],b=[120,10.16,.2];
  const precise=(x,z)=>10+.8*Math.max(0,Math.min(z,x+z-4));
  const ground=(x,z)=>+precise(x,z).toFixed(4);
  ground.precise=precise;
  assert.equal(terrainReview([{xyz:a},{xyz:b}],ground).legs.length,0);
  const path=check(a,b,[],ground);
  for(let i=1;i<path.length;i++){
    const [x,,z]=path[i-1],[u,,v]=path[i];
    const n=4096, step=Math.hypot(u-x,v-z)/n;
    let old=precise(x,z);
    for(let j=1;j<=n;j++){
      const y=precise(x+(u-x)*j/n,z+(v-z)*j/n);
      assert.ok(Math.abs(y-old)<=step*.5+1e-10);
      old=y;
    }
  }
});

test("a tiny corner of an unknown terrain cell cannot disappear in compression",()=>{
  // Direct X+0.02 clips this cell for 0.02 horizontal units. Its grid
  // intersections are easier to miss than a full cell on either side.
  const a=[0,10,.02],b=[182,10,182.02];
  const ground=(x,z)=>x>=2&&x<4&&z>=4&&z<6?null:10;
  const path=check(a,b,[],ground);
  for(let i=1;i<path.length;i++){
    const [x,,z]=path[i-1],[u,,v]=path[i];
    for(let j=0;j<=20000;j++)assert.equal(ground(x+(u-x)*j/20000,z+(v-z)*j/20000),10);
  }
});

test("unreachable terrain and walls terminate within one bounded search",()=>{
  const wall=box("bridge",200,200.001,-200,200);
  for(const [features,sample] of [[[wall],flat],[[],x=>x>=202&&x<204?null:10]]){
    let calls=0;
    const ground=(x,z)=>{calls++;return sample(x,z)};
    ground.precise=ground;
    const answer=suggestLongDetour(start,end,features,ground);
    assert.deepEqual(answer.points,[]);
    assert.ok(calls>0&&calls<=96000);
    assert.doesNotMatch(answer.reason,/already clear/);
  }
});

test("invalid geometry, unresolved heights and buried endpoints never generate a route",()=>{
  const fail=()=>assert.fail("invalid input must not query terrain");
  for(const a of [[0,null,0],[0,10,NaN],new Array(3),[0,10],end,[999999,10,0]]){
    assert.deepEqual(suggestLongDetour(a,end,[],fail).points,[]);
  }
  const cover=box("bound",-500,500,-500,500);
  for(const features of [Array(4097).fill(cover),Array(4096).fill(cover),
    [{kind:"trunk",polygon:[]}],[{kind:"rock",polygon:[[1,1],[1,2],[NaN,1]]}]]){
    assert.deepEqual(suggestLongDetour(start,end,features,fail).points,[]);
  }
  assert.deepEqual(suggestLongDetour([0,10.2,0],end,[],flat).points,[]);
  assert.deepEqual(suggestLongDetour(start,end,[cover],flat).points,[]);
});
