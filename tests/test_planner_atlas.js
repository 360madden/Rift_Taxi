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

test("uncertain markers declutter in screen space without changing ground or solids",()=>{
  const tree={name:"Unverified tree",kind:"tree",xyz:[1,55,1]};
  const water={name:"Possible water",kind:"water",xyz:[2,77,1]};
  const a=atlas({reviewMarkers:[tree,water]});
  a.center(1,1,10);
  assert.equal(a.reviewAt([480,270]),null);
  a.layers.markers=true;
  assert.equal(a.reviewAt([480,270]),tree);
  assert.equal(a.reviewAt([490,270]),null); // hidden neighbor must not have a tooltip
  assert.equal(a.ground(1,1),4);
  assert.ok(!a.feature(1,1));
  a.zoom(2);
  assert.equal(a.reviewAt([500,270]),water);
  a.pan(-20,0);
  assert.equal(a.reviewAt([480,270]),water);
  assert.equal(a.reviewAt([500,270]),null);
  a.layers.markers=false;
  assert.equal(a.reviewAt([480,270]),null);
});

test("local water review keeps the bed visible but unavailable for walking",()=>{
  const a=atlas({alternatingTriangles:true,waterReviewY:5});
  assert.equal(a.ground(1,1),null);
  assert.equal(a.ground.precise(1,1),null);
  assert.equal(a.terrainHeight(1,1),5);
  assert.ok(a.possibleWater(1,1));
  assert.ok(!a.possibleWater(-2,2));
  assert.equal(a.ground(3,1),8);
});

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
  assert.equal(a.ground.precise(3,1),null);
  assert.equal(a.ground.precise(4,2),null);
});

test("detours sample unrounded slopes while the public waypoint height stays at four places",()=>{
  const g={rows:2,cols:2,xMin:0,zMin:0,step:2,heights:[0,1,0,1]};
  for(const alternatingTriangles of [true,false]){
    const a=atlas({terrain:[g],alternatingTriangles});
    // A 50% incline rises exactly half the run. Rounding before computing
    // grade would turn this short segment into an apparent >50% slope.
    const x=.24691,z=.72;
    assert.ok(Math.abs(a.ground.precise(x,z)-x/2)<1e-12);
    assert.equal(a.ground(x,z),.1235);
    assert.equal(a.terrainHeight(x,z),.1235);
    assert.equal(a.ground.precise(-.001,z),null);
    assert.equal(a.ground.precise(0,0),0);
  }
});

test("a qualified deck strip uses its measured top only inside full-width rows",()=>{
  const grid={xMin:0,zMin:0,rows:3,cols:3,step:2,heights:Array(9).fill(1)};
  const polygon=[[0,0],[4,0],[4,4],[0,4]],bridge={kind:"bridge",id:"crossing",polygon};
  const strip={z:0,step:.25,rows:Array.from({length:16},()=>[1,3]),proxies:["crossing"],
    triangles:[[[0,4,0],[0,5,4],[4,5,4]],[[0,4,0],[4,5,4],[4,4,0]]],guide:[[2,1],[2,3]]};
  const data={terrain:[grid],obsidian:strip,waterReviewY:2,features:[bridge]};
  const a=atlas(data);
  assert.equal(a.ground(2,2),4.5);assert.equal(a.terrainHeight(2,2),1);
  assert.equal(a.ground(1.4,2),null);assert.equal(a.ground(1.41,2),4.5);
  assert.equal(a.ground(2,.2),null);
  assert.equal(atlas({...data,features:[bridge,{...bridge,id:"other"}]}).ground(2,2),null);
  assert.equal(atlas({...data,terrain:[]}).ground(2,2),null);
  assert.equal(atlas({...data,terrain:[{...grid,heights:Array(9).fill(7)}]}).ground(2,2),7);
  strip.rows[8]=[1.7,3];
  assert.equal(a.ground(2,1.8),null);
});

test("bridge interior, vertices and edges never borrow the ground beneath them",()=>{
  const a=atlas({features:[{kind:"bridge",polygon:[[.5,.5],[1,.5],[1,1],[.5,1]]}]});
  for(const q of [[.5,.5],[.5,.7],[1,1],[.7,1],[.8,.8]]){
    assert.equal(a.isBridge(...q),true);
    assert.equal(a.ground(...q),null);
    assert.equal(a.ground.precise(...q),null);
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
function recording(proposal={},data={},options={}){
  let path=[];
  const fills=[],strokes=[],labels=[],images=[],hud=[],shades=[],blocks=[];
  const context=new Proxy({
    beginPath(){path=[]},
    arc(...args){path.push(["arc",...args])},
    rect(...args){path.push(["rect",...args])},
    moveTo(...args){path.push(["move",...args])},
    lineTo(...args){path.push(["line",...args])},
    fill(rule){fills.push({color:this.fillStyle,path,rule})},
    stroke(){strokes.push({color:this.strokeStyle,path,width:this.lineWidth})},
    createImageData(w,h){return {data:new Uint8ClampedArray(4*w*h)}},
    measureText(text){return {width:text.length*7}},
    fillText(...args){labels.push(args)}
  },{get:(target,key)=>target[key]||(()=>{})});
  const canvas={getBoundingClientRect:()=>({width:960,height:540}),getContext:()=>context};
  const globals={window:{devicePixelRatio:1},
    Image:class{constructor(){images.push(this)}},
    Float32Array:class extends Float32Array{constructor(items){super(items);blocks.push(this.length)}},
    document:{
      getElementById(id){hud.push(id);return id==="proposal"?proposal:{style:{}}},
      createElement(kind){shades.push(kind);return {...canvas}}
    }};
  const create=vm.runInNewContext(core+"\ncreateAtlas",globals);
  const a=create(canvas,{terrain:[],features:[],tiles:[],places:[],...data},()=>{},options);
  a.layers.grid=false;a.center(0,0,10);
  return {a,fills,strokes,labels,images,hud,shades,blocks};
}

test("terrain shading skips contours until enabled and only builds visible blocks",()=>{
  const g=Object.freeze({xMin:0,zMin:0,step:2,cols:130,rows:3,
    heights:Array.from({length:390},(_,i)=>i%2?4:0)});
  const {a,shades,blocks,strokes}=recording({},{terrain:[g],alternatingTriangles:true});
  const paint=()=>a.draw({points:[]});
  paint();paint();
  assert.equal(shades.length,1);assert.equal(blocks.length,0);
  a.layers.contours=true;a.center(0,0,.1);paint();
  assert.equal(blocks.length,0);
  a.center(0,0,10);paint();paint();
  assert.equal(blocks.length,1);
  // The first row has a real cut at x=1 even though shading needs
  // neighbors on the far side of the border.
  const lines=strokes.find(s=>s.color==="#f8e5b54a"&&s.path.length);
  assert.ok(lines.path.some(([,x,y])=>x===490&&y===270));
  a.center(140,0,10);paint();
  assert.equal(blocks.length,3);
  a.center(0,0,10);paint();
  assert.equal(blocks.length,3);
  a.release();paint();
  assert.equal(blocks.length,4);assert.equal(shades.length,2);
});

test("contour and shade stores bound both retained bytes and empty entries",()=>{
  const bounded=vm.runInNewContext(core+"\natlasCache"),cache=bounded(10,3);
  const load=(key,size)=>cache.get(key,()=>new Uint8Array(size));
  const a=load("a",5),b=load("b",4);
  assert.equal(load("a",5),a);
  load("c",3);
  assert.equal(load("a",5),a);
  assert.notEqual(load("b",4),b);
  assert.notEqual(load("huge",11),load("huge",11));
  cache.clear();
  const empty=load("one",0);
  for(const key of ["two","three","four"])load(key,0);
  assert.notEqual(load("one",0),empty);
});

test("optional coverage distinguishes exact terrain cells, holes and separate body tiles",()=>{
  const g={rows:2,cols:5,xMin:0,zMin:0,step:2,heights:[1,1,1,1,null,1,1,1,1,1],invalidCells:[1]};
  const unknown={...g,zMin:2,invalidCells:[0,1,2,3]};
  const {a,fills,strokes}=recording({},{terrain:[g,unknown],
    provenance:{bodyTilesXZ:[[0,0],[100,100],["bad",0]],tileSize:2}});
  a.layers.terrain=false;
  assert.equal(a.layers.coverage,false);
  a.draw({points:[]});assert.equal(fills.length,0);
  a.layers.coverage=true;a.draw({points:[]});
  assert.equal(fills[0].rule,"evenodd");
  assert.deepEqual(fills[0].path,[["rect",480,270,80,20],["rect",500,270,20,20],["rect",540,270,20,20]]);
  assert.deepEqual(fills[1].path,[["rect",480,270,20,20]]);
  assert.deepEqual(strokes.map(s=>s.color),["#72beff","#79f2cf"]);
  assert.equal(a.ground(3,1),null);assert.equal(a.ground(7,1),null);
});

test("small trunk footprints draw and pick above the crown in either source order",()=>{
  const box=(kind,r)=>({kind,polygon:[[-r,-r],[r,-r],[r,r],[-r,r]]});
  const tree=box("tree",2),trunk=box("trunk",.15);
  for(const features of [[tree,trunk],[trunk,tree]]){
    const {a,strokes}=recording({},{features});
    a.draw({points:[]});
    assert.deepEqual(strokes.map(s=>s.color),["#91d3a063","#ffc27bf2"]);
    assert.ok(strokes[1].width>strokes[0].width);
    assert.equal(a.feature(0,0).kind,"trunk");
    assert.equal(a.feature(1,0).kind,"tree");
    a.layers.features=false;assert.equal(a.feature(0,0),undefined);
  }
});

test("tree preview distinguishes the obstructed chord from the checked path around a trunk",()=>{
  const features=["tree","trunk"].map((kind,i)=>{
    const r=i ? .15 : 2;
    return {kind,polygon:[[-r,-r],[r,-r],[r,r],[-r,r]]};
  });
  const {a,strokes}=recording({},{features},{mini:true});
  const route=[[-2,0],[0,1],[2,0]],points=route.map(([x,z])=>({xyz:[x,0,z]}));
  a.layers.treeSample=true;a.fit(route);a.draw({points});
  const scale=a.screen([1,0])[0]-a.screen([0,0])[0];
  assert.ok(scale>15);
  assert.ok(strokes.some(s=>s.color==="#ffc27bf2"));
  assert.ok(!strokes.some(s=>s.color==="#91d3a063"));
  assert.equal(strokes.find(s=>s.color==="#ffaf76").path.length,2);
  assert.equal(strokes.find(s=>s.color==="#ff995466").width,.7*scale);
  assert.equal(strokes.find(s=>s.color==="#8cffdb").path.length,3);
  strokes.length=0;a.draw({points:[points[0],{xyz:[0,0,2]}]});
  assert.ok(Math.abs(strokes.find(s=>s.color==="#ff995466").width-.7*scale*Math.SQRT2)<1e-8);
  strokes.length=0;a.layers.treeSample=false;a.fit(route);a.draw({points});
  assert.ok(!strokes.some(s=>s.color==="#ffaf76"||s.color==="#ffc27bf2"));
});

test("the pursuit preview layers the original trail and boulder beneath walked motion",()=>{
  const {a,strokes,fills,hud}=recording({},{},{mini:true});
  const points=[{xyz:[0,1,0]},{xyz:[3,1,4]}];
  // The fixture is centered at (0,0), 10 pixels per unit. The boulder is
  // beside the route. Its radius must use the same scale as both paths.
  a.draw({points,pursuit:{route:[[0,1,0],[7,1,0]],blockers:[[3,2,1.5]]}});
  const lines=strokes.filter(s=>s.path.some(([kind])=>kind==="line"));
  assert.deepEqual(lines[0].path.at(-1),["line",550,270]);
  assert.deepEqual(lines.at(-1).path.at(-1),["line",510,310]);
  assert.ok(fills.some(f=>f.path.some(([kind,x,y,r])=>kind==="arc"&&x===510&&y===290&&r===15)));
  assert.deepEqual(hud,[]);
});

test("mini trip canvas leaves the editor HUD alone and releases pending image callbacks",()=>{
  const tiles=Array.from({length:800},(_,i)=>({xMin:i-400,xMax:i-399,zMin:0,zMax:1,src:"tile"+i}));
  const overview={xMin:-400,xMax:400,zMin:0,zMax:1,src:"overview"};
  const {a,images,labels,fills,hud}=recording({},{tiles,overview},{mini:true});
  a.layers.grid=a.layers.labels=true;
  a.center(0,0,1);
  const paint=()=>a.draw({points:fightRoute(),selected:1});
  paint();
  assert.deepEqual(images.map(t=>t.src),["overview"]);
  assert.equal(fills.filter(f=>f.path[0]?.[0]==="arc").length,2);
  assert.equal(labels.length,0);assert.equal(hud.length,0);
  assert.equal(typeof images[0].onload,"function");
  a.release();assert.equal(images[0].onload,null);
  paint();assert.equal(images.length,2);

  // An older pack has no overview. Repeated pans still cap active tiles.
  const old=recording({},{tiles},{mini:true});
  old.a.center(0,0,1);old.a.draw({points:[]});
  assert.equal(old.images.length,380);
  old.a.center(250,0,1);old.a.draw({points:[]});
  assert.equal(old.images.filter(t=>t.onload).length,380);
  old.a.release();assert.ok(old.images.every(t=>t.onload===null));
});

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

const fightRoute=()=>[-12,0,12].map(x=>x?{xyz:[x,0,0]}:
  {xyz:[x,12,0],kind:"hard_stop",name:"Gate",action:"fight",radius:8});

test("endpoint captions face away from vertical guide lines in either direction",()=>{
  for(const sign of [1,-1]){
    const {a,labels}=recording();
    const suggestion=[[0,-12*sign],[0,-9*sign],[4,1*sign],[0,9*sign],[0,12*sign]];
    const points=[suggestion[0],suggestion.at(-1)].map(([x,z])=>({xyz:[x,0,z]}));
    a.draw({points,suggestion});
    const [,x,y]=labels.find(([label])=>label==="Start");
    const [,ex,ey]=labels.find(([label])=>label==="End");
    assert.equal(x,480);assert.equal(ex,480);
    assert.ok((270-y)*sign>145&&(ey-270)*sign>145);
  }
});

test("end flags avoid nearby proposals, the result panel and map edges",()=>{
  const {a,labels}=recording({offsetTop:416,offsetHeight:70,offsetWidth:390});
  const points=[{xyz:[0,0,-12]},{xyz:[0,0,12]}];
  // The banner blocks the preferred position below. A detour guide on
  // the left rules out the first side position too.
  a.draw({points,suggestion:[[0,-12],[-5,3],[-5,12],[0,12]]});
  const [,x,y]=labels.find(([label])=>label==="End");
  assert.ok(x>520&&y+12<416);
  const edge=recording();
  edge.a.draw({points:[{xyz:[-47,0,-18]},{xyz:[-47,0,20]}]});
  assert.equal(edge.labels.length,2);
  for(const [,x,y] of edge.labels)assert.ok(x>=30&&x<=930&&y>=87&&y<529);
});

test("prefer an unlabeled marker over covering a route at a crowded edge",()=>{
  const {a,labels,fills}=recording();
  // The top toolbar, left map edge and a diagonal route rule out all
  // positions immediately adjacent to this start. The icon still draws.
  a.draw({points:[{xyz:[-47,0,-18]},{xyz:[47,0,20]}]});
  assert.ok(!labels.some(([name])=>name==="Start"));
  assert.ok(fills.some(({path})=>path.some(([kind,x,y])=>kind==="arc"&&x===10&&y===90)));
});

test("the selected fight has a dedicated target on its ring, clear of marker and leg hits",()=>{
  const {a}=recording(),points=fightRoute();
  const h=a.radiusHandle(points,1);
  assert.equal(a.radiusHandle(points,0),null);
  assert.equal(a.radiusHandle(points,-1),null);
  assert.equal(h.cursor,"nwse-resize");
  const [x,y]=h.xy;
  assert.ok(x>480&&y>270);
  assert.ok(Math.abs(Math.hypot(x-480,y-270)-80)<1e-8);
  assert.equal(a.hit(h.xy,points,1),-1);
  assert.equal(h.hit([x+8,y]),true);
  assert.equal(h.hit([x+13,y]),false);
  assert.equal(h.hit([480,270]),false);
  const [wx,wz]=a.world(h.xy);
  points.push({xyz:[wx,0,wz]});
  assert.equal(a.radiusHandle(points,1).hit(h.xy),false);
  points.pop();points[2].xyz=[20,0,20];
  assert.equal(a.radiusHandle(points,1).hit(h.xy),false);
});

test("radius uses the original grab offset and scale, snaps to half units and never edits the plan",()=>{
  const {a}=recording(),points=fightRoute(),h=a.radiusHandle(points,1);
  const grip=[h.xy[0]+6,h.xy[1]-3];
  const move=r=>[480+r*Math.SQRT1_2*10+6,270+r*Math.SQRT1_2*10-3];
  assert.equal(h.radius(grip,grip),8);
  assert.equal(h.radius(move(5.26),grip),5.5);
  assert.equal(h.radius(move(0),grip),1);
  assert.equal(h.radius(move(55),grip),50);
  assert.equal(points[1].radius,8);
  a.center(0,0,5);
  assert.equal(h.radius(move(9.9),grip),10);
  const zoomed=a.radiusHandle(points,1);
  assert.ok(Math.abs(Math.hypot(zoomed.xy[0]-480,zoomed.xy[1]-270)-40)<1e-8);
});

test("radius handle hides on undersized, clipped or crowded rings",()=>{
  const {a}=recording(),points=fightRoute();
  a.center(0,0,.45);
  assert.equal(a.radiusHandle(points,1),null);
  a.center(0,0,96);
  assert.equal(a.radiusHandle(points,1),null);
  a.center(0,0,10);
  for(let i=0;i<8;i++){
    const angle=i*Math.PI/4;
    points.push({xyz:[8*Math.cos(angle),0,8*Math.sin(angle)]});
  }
  assert.equal(a.radiusHandle(points,1),null);
});

test("paint and hit agree during editing, including live drag and replay suppression",()=>{
  const {a,fills,labels}=recording(),points=fightRoute(),h=a.radiusHandle(points,1);
  const frame={points,selected:1,mode:"select"};
  const hasHandle=([x,y])=>fills.some(({path})=>path.some(([kind,u,v])=>
    kind==="arc"&&Math.hypot(x-u,y-v)<1e-6));
  for(const extra of [{mode:"pan"},{mode:"trace"},{trace:[{xyz:[0,0,0]}]},
    {player:{xy:[0,0],angle:0}}]){
    a.draw({...frame,...extra});
    assert.equal(hasHandle(h.xy),false);
  }
  a.draw(frame);
  assert.equal(hasHandle(h.xy),true);
  const mouse=[480,365],preview=fightRoute();
  preview[1].radius=h.radius(mouse,h.xy);
  a.draw({...frame,points:preview,drag:{radius:h,origin:h.xy,moved:true},mouse});
  assert.equal(hasHandle(mouse),true);
  assert.ok(labels.some(([text])=>text==="9.5 u"));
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
