// An invented roadside camp on the level clearing of the offline
// rehearsal. Static carvings and canvas are batched by material. Only
// the hovering shard, radiance and small sparks vary with replay time.
// The objects are visual landmarks, never navigation or collision data.
import * as T from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {material} from './surfaces.js';

const {sin,cos,PI}=Math, tau=2*PI;
const vec=(...p)=>new T.Vector3(...p);

function part(root,geometry,mat,x=0,y=0,z=0) {
  const mesh=new T.Mesh(geometry,mat);
  mesh.position.set(x,y,z);
  mesh.castShadow=mesh.receiveShadow=true;
  root.add(mesh);
  return mesh;
}
function disc(root,mat,h,r,y,bottom=r,n=16) {
  return part(root,new T.CylinderGeometry(r,bottom,h,n),mat,0,y,0);
}
function strut(root,mat,a,b,r,tip=r,n=8) {
  const delta=b.clone().sub(a);
  const tube=part(root,new T.CylinderGeometry(tip,r,delta.length(),n),mat);
  tube.position.copy(a).lerp(b,.5);
  tube.quaternion.setFromUnitVectors(vec(0,1,0),delta.normalize());
  return tube;
}
function wire(root,mat,points,r) {
  const path=new T.CatmullRomCurve3(points);
  return part(root,new T.TubeGeometry(path,points.length*2,r,5),mat);
}

// Each face has a separate set of colours so its bevel catches the light
// differently. The off-centre ends give each splinter its own silhouette.
function shardGeometry() {
  const pos=[],tones=[];
  const cut=[[-1,.03,-.14],[-.51,.90,-.06],[.16,1,.02],[.64,.68,.11],[1,0,.33]];
  const colors=[0x243060,0x2054af,0x338df5,0x62eaff,0xe2ffff].map(c=>new T.Color(c));
  function vertex(row,i,shine) {
    const [y,r,d]=cut[row];
    const angle=tau*i/7;
    pos.push(r*sin(angle)+d,y,r*cos(angle));
    const c=colors[row].clone().multiplyScalar(shine);
    tones.push(c.r,c.g,c.b);
  }
  for(let i=0;i<7;i++) for(let j=0;j<4;j++){
    const k=(.46+.61*sin(7.83*i+1.2+j*.62)**2)*[.54,1.31,.81,1.05,.62,1.19,1.43][i];
    vertex(j,i,k);vertex(j,i+1,k*.73);vertex(j+1,i,k*1.22);
    vertex(j+1,i,k*1.16);vertex(j,i+1,k*.66);vertex(j+1,i+1,k*.91);
  }
  const geo=new T.BufferGeometry();
  geo.setAttribute('position',new T.Float32BufferAttribute(pos,3));
  geo.setAttribute('color',new T.Float32BufferAttribute(tones,3));
  geo.computeVertexNormals();
  return geo;
}

// The freestanding fins cradle a cluster of angled splinters around a
// floating core. Concentric beveled steps and brass inlay echo the ring.
function shrine(base,m) {
  const {stone,edge,bronze,shadow,ink,gem,crystal}=m;
  disc(base,stone,.54,1.93,-.17,2.03);
  disc(base,edge,.072,1.82,.126,1.93);
  disc(base,shadow,.076,1.76,.197);
  disc(base,stone,.155,1.56,.269,1.78);
  disc(base,bronze,.038,1.55,.35);
  disc(base,edge,.048,1.43,.38);
  disc(base,shadow,.026,1.31,.403);
  disc(base,ink,.022,1.12,.41);
  disc(base,stone,.135,1.053,.483,1.08);
  disc(base,bronze,.058,.913,.572,1.0);
  disc(base,shadow,.22,.76,.71,.87);
  disc(base,bronze,.05,.799,.814,.756);
  disc(base,ink,.04,.70,.851);
  disc(base,shadow,.056,.655,.863);
  for(let i=0;i<8;i++) {
    const a=tau*(i+.5)/8;
    const root=new T.Group();
    base.add(root);
    root.rotation.y=a;
    root.position.set(1.37*sin(a),.357,1.37*cos(a));
    const h=i%2?.73:1.02;
    disc(root,shadow,.157,.268,.078,.316,6);
    disc(root,bronze,.059,.244,.184,.271,6);
    disc(root,stone,h*.59,.185,.205+h*.286,.239,6);
    const cap=.211+h*.575;
    disc(root,bronze,.077,.221,cap,.187,6);
    disc(root,edge,.144,.256,cap+.095,.218,6);
    disc(root,bronze,.043,.236,cap+.176,.256,6);
    disc(root,shadow,.137,.151,cap+.268,.227,6);
    const glint=part(root,crystal,gem,0,cap+.411,0);
    glint.scale.set(.118,.276,.118);
    const jewel=part(root,new T.OctahedronGeometry(.10),ink,0,.167+cap*.41,.215);
    jewel.scale.set(.54,1.06,.46);
    for(const s of [-1,1]) {
      const x=s*.13;
      strut(root,bronze,vec(0,.24,.226),vec(x,cap-.049,.166),.016);
      wire(root,edge,[vec(x,.15,-.086),vec(x*.94,.38,-.35),
        vec(x*.79,h*.712,-.48),vec(0,h+.206,-.46)],.061);
    }
    const spire=part(root,crystal,gem,0,.69,-.755);
    spire.scale.set(.148,.49+.13*h,.16);
    spire.rotation.set(.44,2.41*i,.114);
  }
  for(let i=0;i<16;i++) {
    const a=tau*i/16;
    const mark=part(base,new T.BoxGeometry(.076,.023,.21),bronze,
      1.205*sin(a),.421,1.205*cos(a));
    mark.rotation.y=a;
  }
}

// A tensioned awning with curved eaves, contrasting hems and a raised
// ridge. The cross-sections are shared by the cloth, seams and supports.
function canopy(root,m) {
  const {canvas,bronze,timber,rope,shadow}=m;
  const cloth=new T.PlaneGeometry(1,1,40,36);
  const pos=cloth.attributes.position;
  const tones=[];
  function corner(u,v) {
    const span=Math.abs(u), end=Math.abs(v);
    const drop=.27*(1-v*v);
    const seam=.043*sin(9.41*v)**2*span;
    return vec(u*(2.13-.18*(1-v*v)),
      3.65-1.39*Math.sqrt(span)*(.69+.31*span)-drop+seam+.22*end**6,
      v*(2.49-.23*sin(PI*span)));
  }
  for(let i=0;i<pos.count;i++) {
    const u=pos.getX(i)*2,v=-pos.getY(i)*2;
    const point=corner(u,v);
    pos.setXYZ(i,...point.toArray());
    const hem=Math.abs(v)>.927||Math.abs(u)>.922;
    const dye=new T.Color(hem?0x916335:0xf5e4bb);
    dye.multiplyScalar(.946+.079*sin(v*37+u*5)+.08*cos(u*23+v*3));
    tones.push(...dye.toArray());
  }
  cloth.setAttribute('color',new T.Float32BufferAttribute(tones,3));
  cloth.computeVertexNormals();
  part(root,cloth,canvas);
  const girts=v=>Array.from({length:21},(_,i)=>corner((i-10)/10,v));
  for(const v of [-1,-.333,.333,1]){
    wire(root,rope,girts(v),.021);
  }
  for(const v of [-1,1]) {
    for(const u of [-1,0,1]) {
      const q=corner(u,v);
      const foot=vec(q.x*1.062,-1.48,q.z*1.021);
      strut(root,timber,foot,q,.069,.047);
      strut(root,bronze,q,vec(q.x,q.y+.264,q.z),.097,.004);
      strut(root,rope,q.clone().add(vec(0,-.09,0)),q,.071);
      if(u===0)continue;
      const peg=vec(q.x*1.37,-.78,q.z*1.33);
      strut(root,rope,q,peg,.016);
      strut(root,timber,peg,peg.clone().add(vec(.15*u,.97,.15*v)),.045,.035);
    }
    wire(root,rope,Array.from({length:17},(_,i)=>corner(v,(i-8)/8)),.029);
  }
  // Two strapped supply chests in the shade give a visual scale cue.
  for(const [x,z,angle] of [[.52,.37,.11],[.606,-.75,-.31]]) {
    const chest=new T.Group();
    root.add(chest);
    chest.position.set(x,0,z);
    chest.rotation.y=angle;
    part(chest,new T.BoxGeometry(1.24,.62,.78),timber,0,.26,0);
    for(const y of [.102,.481])part(chest,new T.BoxGeometry(1.28,.093,.817),shadow,0,y,0);
    for(const x of [-.52,.52])part(chest,new T.BoxGeometry(.078,.618,.84),bronze,x,.288,0);
  }
}

// Collapse rigid objects in camp-local space only once on course load.
// This keeps all the small inlays from becoming separate shadow draws.
function bake(group) {
  group.updateMatrixWorld(true);
  const inverse=group.matrixWorld.clone().invert();
  const sets=new Map();
  group.traverse(mesh=>{
    if(!mesh.isMesh)return;
    if(!sets.has(mesh.material))sets.set(mesh.material,[]);
    const src=mesh.geometry;
    const geo=src.index?src.toNonIndexed():src.clone();
    geo.deleteAttribute('uv');
    geo.applyMatrix4(new T.Matrix4().multiplyMatrices(inverse,mesh.matrixWorld));
    sets.get(mesh.material).push(geo);
  });
  group.clear();
  for(const [mat,list] of sets) {
    part(group,mergeGeometries(list),mat);
    list.forEach(g=>g.dispose());
  }
}

export function camp(scene,ground,rnd) {
  const base=new T.Group(), tent=new T.Group();
  scene.add(base);
  base.position.set(ground.postX,ground.height(ground.postX,-18),-18);
  base.add(tent);
  tent.position.set(ground.tentX-ground.postX,0,ground.tentZ+18);
  tent.rotation.y=-.13;
  const brass=new T.MeshStandardMaterial({color:0xb98c4c,metalness:.41,roughness:.48});
  const stone=material('masonry');
  const matte=color=>new T.MeshLambertMaterial({color});
  const crystal=shardGeometry();
  const gem=new T.MeshPhongMaterial({
    vertexColors:true,emissive:0x063683,specular:0xc6f8ff,shininess:25,flatShading:true
  });
  const m={bronze:brass,stone,edge:matte(0x99999a),shadow:matte(0x383749),
    rope:matte(0xc3a572),timber:matte(0x623e28),gem,crystal,
    canvas:new T.MeshLambertMaterial({side:T.DoubleSide,vertexColors:true}),
    ink:new T.MeshBasicMaterial({color:0x54dafa})};
  shrine(base,m);
  canopy(tent,m);
  bake(base);
  const core=part(base,crystal,gem,0,2.21,0);
  core.scale.set(.453,1.144,.458);
  // Camera-facing, depth-tested radiance avoids a screen-space halo
  // through pillars or the character. No additional image dependency.
  const glow=part(base,new T.PlaneGeometry(4.6,4.6),new T.ShaderMaterial({
    transparent:true,depthWrite:false,blending:T.AdditiveBlending,
    vertexShader:`
      varying vec2 uvGlow;
      void main() {
        uvGlow=uv*2.-1.;
        vec4 p=modelViewMatrix*vec4(0.,0.,0.,1.);
        gl_Position=projectionMatrix*(p+vec4(position.xy,.15,0.));
      }`,
    fragmentShader:`
      varying vec2 uvGlow;
      void main() {
        float d=dot(uvGlow,uvGlow);
        gl_FragColor=vec4(.061,.53,1.,.31*exp(-5.*d)+.5*exp(-26.*d));
      }`
  }),0,2,0);
  glow.castShadow=glow.receiveShadow=false;
  const bits=new T.InstancedMesh(new T.OctahedronGeometry(1,0),m.ink,36);
  const drift=Array.from({length:bits.count},()=>[rnd()*tau,rnd(),.45+rnd()*.61]);
  const tmp=new T.Object3D();
  base.add(bits);
  return time=>{
    core.rotation.y=time*.673;
    core.position.y=2.189+.089*sin(time*1.62);
    glow.position.y=core.position.y;
    drift.forEach(([a,t,r],i)=>{
      const u=(t+.36*time)%1,phase=a+time*.64;
      tmp.position.set(cos(phase)*r,1.04+u*2.47,sin(phase)*r);
      tmp.scale.setScalar(.026*sin(PI*u));
      tmp.updateMatrix();
      bits.setMatrixAt(i,tmp.matrix);
    });
    bits.instanceMatrix.needsUpdate=true;
  };
}
