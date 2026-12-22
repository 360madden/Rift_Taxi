/* node --test tests/test_planner_atlas_scale.js
 * Synthetic XZ grids, immutable polygons and a recording canvas exercise
 * the same atlas and footprint code as the offline editor. Count visits
 * rather than timing a particular machine. No installed assets required.
 */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const source=name=>fs.readFileSync(path.join(__dirname,"../rift_taxi/planner",name+".js"),"utf8");
const atlas=source("atlas"),review=source("review");

function fixture(overrides={},index="shared"){
  const strokes=[],shades=[];
  const ctx=new Proxy({
    stroke(){strokes.push(this.strokeStyle)},
    createImageData(w,h){return {data:new Uint8ClampedArray(w*h*4)}},
    putImageData(img){shades.push(img.data)}
  },{get:(target,key)=>target[key]??(()=>{})});
  const canvas={getContext:()=>ctx,getBoundingClientRect:()=>({width:800,height:400})};
  const globals={window:{devicePixelRatio:1},document:{createElement:()=>({...canvas})},
    Image:class{},TaxiFootprints:index};
  const api=vm.runInNewContext((index==="shared"?review:"")+"\n"+atlas+
    "\n({createAtlas,atlasCandidates})",globals);
  const data={terrain:[],features:[],tiles:[],places:[],...overrides};
  // Mini skips the HUD. Explicitly enable picks and outlines on this canvas.
  const a=api.createAtlas(canvas,data,()=>{},{mini:true});
  a.layers.features=true;
  a.center(0,0,10);
  return {a,strokes,shades,draw:()=>a.draw({points:[]}),candidates:api.atlasCandidates};
}
const grid=(xMin,y,extra={})=>Object.freeze({xMin,zMin:0,step:256,rows:2,cols:2,
  heights:Object.freeze([y,y,y,y]),...extra});
const square=(kind,id,x,r=1)=>Object.freeze({id,kind,name:id,
  polygon:[[x-r,-r],[x+r,-r],[x+r,r],[x-r,r]]});

test("terrain bins keep only nearby candidates and preserve both sides of a shared corner",()=>{
  const {candidates}=fixture();
  const tiles=Array.from({length:1024},(_,i)=>{
    const xMin=256*(i%32-16),zMin=256*(Math.floor(i/32)-16);
    return {xMin,zMin,xMax:xMin+256,zMax:zMin+256,id:i};
  });
  const near=candidates(tiles,g=>g);
  assert.deepEqual(Array.from(near(0,0),g=>g.id),[495,496,527,528]);
  assert.equal(near(1,3),near(200,255)); // Same immutable bin, no per-sample copy.
  assert.equal(near(-10000,0).length,0);
  const huge=[{xMin:-1e6,xMax:1e6,zMin:-1e6,zMax:1e6}];
  assert.equal(candidates(huge,g=>g)(0,0),huge);
});

test("first available edge supplies Y while every touching water cutoff applies",()=>{
  const left=grid(0,850),east=grid(256,910,{waterReviewY:880});
  const {a}=fixture({terrain:[left,east],waterReviewY:820,alternatingTriangles:true});
  assert.equal(a.ground.precise(255.99,128),850);
  assert.equal(a.terrainHeight(256,128),850);
  assert.equal(a.ground(256,128),null);
  assert.ok(a.possibleWater(256,128));
  assert.equal(a.ground(256.01,128),910);
  const hole=grid(0,800,{invalidCells:[0],waterReviewY:880});
  const b=fixture({terrain:[hole,grid(256,880)]}).a;
  assert.equal(b.terrainHeight(256,256),880);
  assert.ok(b.possibleWater(256,256));
  assert.equal(b.terrainHeight(250,255),null);
  assert.equal(b.possibleWater(250,255),false);
  const c=fixture({terrain:[grid(0,820,{waterReviewY:700})],waterReviewY:820}).a;
  assert.ok(c.possibleWater(128,128));
  assert.equal(c.ground(128,128),null);
});

test("lake shading uses the local threshold without affecting an adjacent dry grid",()=>{
  const flat={xMin:0,zMin:0,cols:3,rows:3,step:1,heights:Array(9).fill(852)};
  const f=fixture({waterReviewY:820,terrain:[{...flat,waterReviewY:880},{...flat,xMin:2}]});
  f.a.layers.terrain=true;
  f.draw();
  assert.deepEqual([...f.shades[0].slice(16,20)],[28,90,140,132]);
  assert.notDeepEqual([...f.shades[1].slice(16,20)],[28,90,140,132]);
});

test("partial inventories override bounds and survey colors match half-open hover tiles",()=>{
  const f=fixture({provenance:{tileSize:2,bodyTilesXZ:[[0,0],[2,0],[4,0],["bad",0]],
    boundsOnlyTilesXZ:[[2,0],[4,0]],partialTilesXZ:[[4,0],[6,0],null]}});
  assert.deepEqual([-.01,0,1.99,2,4,7,8].map(x=>f.a.coverageAt(x,1)),
    [null,"objects","objects","bounds","partial","partial",null]);
  assert.equal(f.a.coverageAt(3,2),null);
  f.a.layers.coverage=true;
  f.draw();
  assert.deepEqual(f.strokes,["#79f2cf","#f2c278","#ffa46b","#ffa46b"]);
  assert.equal(f.a.ground(1,1),null);
});

test("15,000 remote polygons and imagery stay out of repeated pointer redraws",()=>{
  let remoteReads=0,imageChecks=0;
  const distant=Array.from({length:15000},(_,i)=>{
    const item=square("tree","far-"+i,1000+i*2);
    return Object.freeze({kind:item.kind,name:item.name,id:item.id,
      get polygon(){remoteReads++;return item.polygon}});
  });
  const features=Object.freeze([...distant,square("tree","crown",0,4),
    square("trunk","trunk",0),square("rock","next",65)]);
  const tiles=[{get xMax(){imageChecks++;return 1000},xMin:990,zMin:0,zMax:4,src:"far"}];
  const f=fixture({features,tiles});
  f.draw();
  assert.deepEqual(f.strokes,["#91d3a063","#ffc27bf2"]);
  assert.equal(remoteReads,15000);
  const before=imageChecks;
  for(let i=0;i<20;i++){
    assert.equal(f.a.feature(0,0).id,"trunk");
    assert.equal(f.a.feature(3,0).id,"crown");
    f.draw();
  }
  assert.equal(remoteReads,15000);
  assert.equal(imageChecks,before);
  f.a.pan(-650,0);
  f.strokes.length=0;
  f.draw();
  assert.deepEqual(f.strokes,["#eee7cf75"]);
  assert.ok(imageChecks>before);
  f.a.release();
  f.a.center(1000,0,10);
  f.draw();
  assert.equal(f.a.feature(1000,0).id,"far-0");
  assert.ok(remoteReads<15100);
});

test("standalone and refused indexes preserve picking order, bridge veto and edge hits",()=>{
  const features=[square("other","plant",0,4),square("rock","first",0,3),
    square("tree","second",0,3),square("trunk","lower",0),square("bridge","bridge",256)];
  for(const index of [null,{near:()=>null},"shared"]){
    const {a}=fixture({features,terrain:[grid(0,920)]},index);
    assert.equal(a.feature(3,0).id,"first");
    assert.equal(a.feature(0,0).id,"lower");
    assert.equal(a.feature(4,0),undefined);
    assert.equal(a.ground(255,0),null);
    assert.equal(a.ground(254,0),920);
    a.layers.features=false;
    assert.ok(a.isBridge(256,0));
    assert.equal(a.feature(0,0),undefined);
  }
});
