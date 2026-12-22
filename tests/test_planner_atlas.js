/* Run node --test tests/test_planner_atlas.js. A tiny invented grid and
 * canvas isolate map math. No DOM, real map or image files are required. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const core=fs.readFileSync(path.join(__dirname,"../rift_taxi/planner/atlas.js"),"utf8");

function atlas(overrides={}){
  const data={
    terrain:[{rows:2,cols:3,xMin:0,zMin:0,step:2,heights:[0,4,6,2,10,18]}],
    features:[],tiles:[],places:[],...overrides
  };
  const canvas={getBoundingClientRect:()=>({width:960,height:540}),getContext:()=>({})};
  const create=vm.runInNewContext(core+"\ncreateAtlas",{window:{devicePixelRatio:1}});
  return create(canvas,data,()=>{});
}

test("alternate diagonals change center heights only for verified triangle layouts",()=>{
  const generic=atlas(),mapped=atlas({alternatingTriangles:true});
  assert.equal(generic.ground(1,1),4);
  assert.equal(mapped.ground(1,1),5); // halfway from top left 0 to bottom right 10
  assert.equal(mapped.ground(3,1),8); // halfway from top right 6 to bottom left 10
  assert.equal(mapped.ground(.5,1.5),3.5);
  assert.equal(mapped.ground(2,2),10);
  assert.equal(mapped.ground(4,2),18);
  assert.equal(mapped.ground(-.01,0),null);
});

test("a cell without both source triangles stays blank even with four heights",()=>{
  const g={rows:2,cols:3,xMin:0,zMin:0,step:2,heights:[1,1,1,1,1,1],invalidCells:[1]};
  const a=atlas({terrain:[g],alternatingTriangles:true});
  assert.equal(a.ground(1,1),1);
  assert.equal(a.ground(3,1),null);
  assert.equal(a.ground(4,2),null);
});

test("bridge interior, vertices and edges never borrow the ground beneath them",()=>{
  const a=atlas({features:[{kind:"bridge",polygon:[[.5,.5],[1,.5],[1,1],[.5,1]]}]});
  for(const q of [[.5,.5],[.5,.7],[1,1],[.7,1],[.8,.8]]){
    assert.equal(a.isBridge(...q),true);
    assert.equal(a.ground(...q),null);
  }
  assert.ok(Number.isFinite(a.ground(1.1,.8)));
});

test("map X goes right, Z goes down and the point under a zoom stays fixed",()=>{
  const a=atlas();a.center(100,200,4);
  const anchor=[751,432],p=a.world(anchor);
  assert.ok(p[0]>100&&p[1]>200);
  a.zoom(2.2,anchor);
  assert.ok(Math.hypot(...a.screen(p).map((v,i)=>v-anchor[i]))<1e-8);
  a.pan(-10,14);
  const moved=a.screen(p);
  assert.ok(Math.abs(moved[0]-741)<1e-8&&Math.abs(moved[1]-446)<1e-8);
});

test("a raw deck projection stays separate from both routing and terrain height",()=>{
  const a=atlas({features:[{kind:"bridge",polygon:[[0,0],[2,0],[2,2],[0,2]]}],
    deck:{triangles:[[[0,20,0],[2,21,0],[0,22,2]]]}});
  assert.equal(a.deckHeight(.5,.5),20.75);
  assert.equal(a.deckHeight(2,2),null);
  assert.equal(a.deckHeight(2,0),21);
  assert.equal(a.terrainHeight(1,1),4);
  for(const visible of [true,false]){
    a.layers.deck=visible;
    assert.equal(a.ground(.5,.5),null);
    assert.equal(a.ground(2,2),null);
  }
});
