// Development-only geometry checks. Run `npm test` from motion_preview.
// No browser, graphics device, network, game or recorded samples needed.
// Use the actual skin and world matrices, not a mock of the leg solver.
import assert from 'node:assert/strict';
import * as T from 'three';
import {runner} from './runner.js';
import {heightSampler} from './terrain.js';
import {trajectory,follow} from './playback.js';

// Crossing the +/- pi boundary and lingering in place must retain the
// pause without a reverse spin. Only the camera moves to clear scenery.
const paused=trajectory({rows:[[0,0,0,0,3.1],[1,0,0,0,-3.1],[2,0,0,6,-3.1]]});
const still=paused.sample(.5);
assert.equal(still.s,0);
assert.ok(Math.abs(still.h-Math.PI)<1e-9);
assert.equal(paused.byDistance(3).z,3);
const camera=new T.PerspectiveCamera();
const settings={view:'chase',aspect:1.78,rotate:0,zoom:1,split:false};
const free={height:()=>0,obstacles:[]};
follow(camera,paused,.5,free,still,settings);
const normal=camera.position.clone();
assert.ok(normal.z<-10);
const blocked={...free,obstacles:[{x:0,z:-7,radius:1.9,top:3.5}]};
follow(camera,paused,.5,blocked,still,settings);
assert.ok(camera.position.z>=-5.1 && camera.position.z<-3.5,'clear the obstruction');
follow(camera,paused,.5,free,still,settings);
assert.deepEqual(camera.position,normal);
assert.deepEqual(paused.sample(.5),still);

// An irregular grid with a deliberately high fourth corner gives
// different answers for bilinear and triangle interpolation. Use ray
// hits against the rendered geometry to check both sides of the join.
const grid=new T.PlaneGeometry(1,1,2,1);
const xyz=grid.attributes.position;
[0,1,4,1,5,-1].forEach((v,i)=>xyz.setXYZ(i,[-2,1,8][i%3],v,i<3?-4:1));
const groundMesh=new T.Mesh(grid,new T.MeshBasicMaterial());
const floor=heightSampler(xyz,2,1);
for(let i=0;i<=50;i++) for(let j=0;j<=20;j++) {
  const x=i/5-2, z=j/4-4;
  const ray=new T.Raycaster(new T.Vector3(x,10,z),new T.Vector3(0,-1,0));
  const hit=ray.intersectObject(groundMesh)[0];
  assert.ok(hit && Math.abs(hit.point.y-floor(x,z))<1e-7,'contact off visible ground');
}
assert.equal(floor(-200,20),1);
assert.equal(floor(200,-20),4);

const scene=new T.Scene(), pose=runner(scene);
const bone=name=>scene.getObjectByName(name);
const locate=name=>bone(name).getWorldPosition(new T.Vector3());
const feet=['left ','right '];
const meshes=[];
scene.traverse(o=>{ if (o.isSkinnedMesh) meshes.push(o); });
assert.ok(meshes.length>=5,'missing skinned clothing');
const rig=meshes[0].skeleton;
assert.equal(rig.bones.length,17);
for(const mesh of meshes) {
  assert.equal(mesh.skeleton,rig);
  const {skinIndex,skinWeight}=mesh.geometry.attributes;
  assert.equal(skinWeight.count,mesh.geometry.attributes.position.count);
  for(let i=0;i<skinWeight.count;i++) {
    const weights=new T.Vector4().fromBufferAttribute(skinWeight,i).toArray();
    assert.ok(weights.every(w=>w>=0 && w<=1));
    assert.ok(Math.abs(weights.reduce((v,w)=>v+w)-1)<1e-6);
    for(const b of new T.Vector4().fromBufferAttribute(skinIndex,i).toArray())
      assert.ok(rig.bones[b],'missing skin target');
  }
}

// Analytic length-parametrized line or circular bend, including grades.
// Each planted boot must remain above the original point on the ground
// even when the runner has turned away by the end of a contact.
function checkRun(speed,grade,bend) {
  function byDistance(s) {
    const h=bend*s;
    return {s,h,x:bend?(1-Math.cos(h))/bend:0,z:bend?-Math.sin(h)/bend:-s};
  }
  const path={byDistance,sample:t=>byDistance(t*speed)};
  const land={height:(x,z)=>-grade*z};
  const step=3.79, contact=.244;
  const anchors=[null,null];
  let slip=0,vertical=0,plants=0;
  for(let i=0;i<900;i++) {
    const t=1+i/240;
    const {s}=pose(path,t,land);
    scene.updateMatrixWorld(true);
    for(const [index,id] of feet.entries()) {
      const hip=locate(id+'thigh'), knee=locate(id+'shin'), boot=locate(id+'boot');
      assert.ok(Math.abs(hip.distanceTo(knee)-.48)<1e-8);
      assert.ok(Math.abs(knee.distanceTo(boot)-.47)<1e-8);
      if((s/step+contact/2+index/2)%1>contact) {
        anchors[index]=null;
        continue;
      }
      if(!anchors[index]) {anchors[index]=boot;plants++;}
      slip=Math.max(slip,boot.distanceTo(anchors[index]));
      vertical=Math.max(vertical,Math.abs(boot.y-land.height(boot.x,boot.z)-.124));
    }
  }
  assert.ok(plants>=9);
  // Rewind after jumping between poses as a user can do on the timeline.
  function snapshot(t) {
    pose(path,t,land);
    scene.updateMatrixWorld(true);
    return rig.bones.map(b=>b.matrixWorld.toArray());
  }
  const before=snapshot(2.89);
  snapshot(3.707);
  assert.deepEqual(snapshot(2.89),before);
  assert.ok(slip<.001 && vertical<.001,JSON.stringify({speed,grade,bend,slip,vertical}));
  return plants;
}

let count=0;
for(const args of [[6.4,0,0],[7.8,.2,0],[4.9,-.2,0],[6.4,.16,.34],[7.8,-.12,-.41]])
  count+=checkRun(...args);
console.log('Verified skin weights, fixed leg lengths, repeatable seeking and',count,'foot plants.');
