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

const edges=vm.runInNewContext(core+"\nblockerEdges");
const tau=2*Math.PI;
const sweep=arcs=>arcs.reduce((n,[a,b])=>n+b-a,0);

test("only exposed circle arcs survive overlaps, nesting, duplicates and wraparound",()=>{
  const disks=[[0,0,1],[1,0,1],[0,0,.25],[1,0,1],[3,0,1],[5.01,0,1]];
  const arcs=edges(disks);
  for(const i of [0,1])assert.ok(Math.abs(sweep(arcs[i])-tau*2/3)<1e-10);
  assert.equal(arcs[0].length,1);
  assert.equal(arcs[1].length,2);
  assert.equal(sweep(arcs[2])+sweep(arcs[3]),0);
  for(const i of [4,5])assert.equal(sweep(arcs[i]),tau);
});

test("a bent chain with mixed radii leaves internal openings and exposed tips intact",()=>{
  const disks=[[0,0,1],[1,0,.75],[2,0,.8],[2,1,.75],[2,2,.8],[1,2,.7],[0,2,.8],[0,1,.65]];
  const arcs=edges(disks);
  disks.forEach(([x,z,r],i)=>{
    for(let k=0;k<360;k++){
      const a=(k+.3)*tau/360,u=x+r*Math.cos(a),v=z+r*Math.sin(a);
      const covered=disks.some(([p,q,s],j)=>i!==j&&Math.hypot(p-u,q-v)<s);
      assert.equal(arcs[i].some(([start,end])=>start<=a&&a<=end),!covered);
    }
  });
});

// A small drawing recorder checks geometry and paint order without requiring
// private maps or Chromium. Methods unused by these assertions are no-ops.
function recording(){
  let path=[];
  const fills=[],strokes=[],labels=[];
  const context=new Proxy({
    beginPath(){path=[]},
    arc(...args){path.push(["arc",...args])},
    moveTo(...args){path.push(["move",...args])},
    lineTo(...args){path.push(["line",...args])},
    fill(){fills.push({color:this.fillStyle,path})},
    stroke(){strokes.push({color:this.strokeStyle,path})},
    fillText(...args){labels.push(args)}
  },{get:(target,key)=>target[key]||(()=>{})});
  const canvas={getBoundingClientRect:()=>({width:960,height:540}),getContext:()=>context};
  const globals={window:{devicePixelRatio:1},document:{getElementById:()=>({style:{}})}};
  const create=vm.runInNewContext(core+"\ncreateAtlas",globals);
  const a=create(canvas,{terrain:[],features:[],tiles:[],places:[]},()=>{});
  a.layers.grid=false;a.center(0,0,10);
  return {a,fills,strokes,labels};
}

test("replay fills exact disks once and credits only observations through the playhead",()=>{
  const {a,fills,strokes,labels}=recording();
  const points=[-12,0,12].map(x=>({xyz:[x,0,0]}));
  const trace=[-12,-11,-4,-3,1,12].map((x,i)=>({xyz:[x,0,1],displaced:i===2}));
  a.draw({points,trace,blockers:[[0,0,.7],[1,0,.7],[2,0,.15]],
    player:{sampleIndex:3,xy:[-3,1],angle:0,anchor:[1,0]},selected:0});
  const barrier=fills.filter(f=>f.path.filter(p=>p[0]==="arc").length===3);
  assert.equal(barrier.length,1);
  assert.deepEqual(barrier[0].path.filter(p=>p[0]==="arc").map(p=>p[3]),[7,7,1.5]);
  const observed=strokes.find(s=>s.path.length===4&&s.path[0][1]===360);
  assert.deepEqual(observed.path,[["move",360,280],["line",370,280],["move",440,280],["line",450,280]]);
  assert.ok(!labels.some(([text])=>text==="2"));
});

test("editing keeps numbered guides and centers the plus exactly on the proposed insertion",()=>{
  const {a,fills,strokes,labels}=recording();
  const points=[-12,0,12].map(x=>({xyz:[x,0,0]}));
  a.draw({points,insertion:[530,270]});
  assert.ok(labels.some(([text])=>text==="2"));
  assert.ok(fills.some(({path})=>path[0]?.[0]==="arc"&&path[0][1]===530&&path[0][2]===270));
  assert.deepEqual(strokes.slice(-4,-2).map(s=>s.path),[
    [["move",526,270],["line",534,270]],[["move",530,266],["line",530,274]]
  ]);
});

test("combat and return labels stay inside the viewport when the actor is near an edge",()=>{
  for(const xy of [[-47,-24],[47,25]]){
    const {a,labels}=recording();
    a.draw({points:[],trace:[{xyz:[0,0,0]}],blockers:[[0,0,.5]],
      player:{xy,angle:0,sampleIndex:0,hit:true,remaining:2,anchor:[-xy[0],-10],correction:{advanceXZ:4}}});
    assert.equal(labels.length,3);
    for(const [,x,y] of labels)assert.ok(x>=60&&x<=900&&y>12&&y<528);
  }
});
