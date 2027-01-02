// A rolling upland built around the two relative movement profiles. The
// grade along a run is informed by its positions. All surrounding land,
// objects and distant mountains are original visual geometry only.
import * as T from 'three';
import {mergeVertices} from 'three/addons/utils/BufferGeometryUtils.js';
import {material,foliage} from './surfaces.js';
import {camp} from './waystation.js';
import {valley,heightSampler} from './terrain.js';
export {prepareSurfaces} from './surfaces.js';

const {sin,cos,PI}=Math, TAU=PI*2;
function randomSource(seed) {
  return () => {
    seed=(1664525*seed+1013904223)>>>0;
    return seed/4294967296;
  };
}

function hillside(scene,land) {
  // Denser triangles near the feet and gravel. Far vertices cover the
  // mountain skyline without paying that density over the entire valley.
  const {height,road,edge,range}=land;
  const nx=216, nz=Math.ceil(range*2.4)+172;
  const geo=new T.PlaneGeometry(1,1,nx,nz);
  const pos=geo.attributes.position, uv=geo.attributes.uv, tones=[];
  function axis(n,inside) {
    const v=Math.abs(n), extra=Math.max(0,v-inside);
    return Math.sign(n)*(v*.355+extra*extra*.036);
  }
  for(let i=0;i<pos.count;i++) {
    const x=axis(i%(nx+1)-nx*.5,51);
    const z=axis(Math.floor(i/(nx+1))-nz*.5,nz*.5-56)-range*.5;
    const y=height(x,z);
    pos.setXYZ(i,x,y,z);
    uv.setXY(i,edge(x,z),road(x,z));
    const shade=.87+.105*sin(.39*x+.15*z)+.084*cos(.22*x-.18*z);
    tones.push(shade,shade*.972,shade*.94);
  }
  geo.setAttribute('color',new T.Float32BufferAttribute(tones,3));
  geo.computeVertexNormals();
  const slope=new T.Mesh(geo,material('slope'));
  slope.receiveShadow=true;
  scene.add(slope);
  land.height=heightSampler(pos,nx,nz);
}

// Batch repeated meshes and limit shadow work on distant trees. Instance
// matrices live in world space. No scene objects persist across courses.
class Instances {
  constructor(scene,geometry,shader,cast=true,receive=true) {
    this.scene=scene;
    this.geometry=geometry;
    this.shader=shader;
    this.cast=cast;
    this.receive=receive;
    this.items=[];
    this.tmp=new T.Object3D();
  }
  add(x,y,z,w,h,d,shade,rx=0,ry=0,rz=0) {
    const o=this.tmp;
    o.position.set(x,y,z);
    o.rotation.set(rx,ry,rz,'YXZ');
    o.scale.set(w,h,d);
    o.updateMatrix();
    this.items.push([o.matrix.clone(),new T.Color(shade)]);
  }
  finish() {
    if(!this.items.length) return;
    const batch=new T.InstancedMesh(this.geometry,this.shader,this.items.length);
    this.items.forEach(([m,c],i)=>{batch.setMatrixAt(i,m);batch.setColorAt(i,c)});
    batch.castShadow=this.cast;
    batch.receiveShadow=this.receive;
    this.scene.add(batch);
    return batch;
  }
}

// Displace a welded mesh rather than moving unrelated face vertices,
// preserving shared edges as the sides are worn into a blocky outcrop.
function cragGeometry(seed,lod=2) {
  const source=new T.IcosahedronGeometry(1,lod);
  source.deleteAttribute('uv');
  source.deleteAttribute('normal');
  const geo=mergeVertices(source);
  source.dispose();
  const pos=geo.attributes.position;
  const facet=n=>Math.sign(n)*Math.pow(Math.abs(n),.69);
  for(let i=0;i<pos.count;i++) {
    const [x,y,z]=[pos.getX(i),pos.getY(i),pos.getZ(i)];
    const n=1+.085*sin(x*11+y*6+z*15+seed)+.056*cos(x*25-19*z+seed);
    pos.setXYZ(i,(facet(x)*n+.18*y)*(1-.14*y),
      facet(y)*n+.074*sin(14*x-z*16+seed),facet(z)*n*(1-.18*y));
  }
  geo.computeVertexNormals();
  return geo;
}
function boulders(scene,land,rnd) {
  const {range,line,edge,height}=land;
  const sets=[1,2,3].map(k=>new Instances(scene,cragGeometry(17*k,k),material('stone')));
  const tint=()=>new T.Color(.8,.82,.84).multiplyScalar(.65+.48*rnd());
  for(const s of [-1,1]) {
    // Large strata slope toward the valley, with irregular broken crowns.
    for(let f=-21; f<range+57; f+=2.4+rnd()*5.4) {
      const offset=24.5+7*sin(.106*f+s)+rnd()*8;
      // Leave a generous turning circle and a gap for the roadside
      // awning. Avoiding overlap here also keeps the opening shot clear.
      const r=3.7+4.2*rnd(),radius=r*1.58;
      const margin=land.extent(s,f,radius+3)+radius+(f<13?11.8:9.1);
      const x=s*Math.max(offset,margin,s>0&&f>7&&f<34?land.tentX+12:0);
      const y=height(x,-f);
      land.obstacles.push({x,z:-f,radius,top:y+r*1.74});
      sets[2].add(x,y-.35,-f,r,r*(.84+.78*rnd()),r*1.41,tint(),.13-.26*rnd(),rnd()*.29,-s*.21);
    }
    for(let i=0;i<130;i++) {
      const f=-13+(range+58)*rnd();
      let x=line(f)+s*(5.8+19*rnd());
      const size=.2+Math.pow(rnd(),2)*2.2;
      if(edge(x,-f)<3 || (f<9 && Math.abs(x)<14) ||
          land.clearing(x,-f)<3+size)continue;
      // Keep the normal side-camera corridor open on either track.
      if(size>.55) {
        const clearance=6.12+land.extent(s,f,size*1.42+2.2)+size*1.42;
        x=s*Math.max(clearance,s*x);
      }
      const y=height(x,-f);
      if(size>.55)land.obstacles.push({x,z:-f,radius:size*1.42,top:y+size*.91});
      sets[1].add(x,y-size*.17,-f,size*1.18,size*.71,size,tint(),.26,rnd()*TAU,.24*rnd());
    }
  }
  for(let j=0;j<2200;j++) {
    const z=9-rnd()*(range+26), x=line(-z)+(rnd()-.5)*17;
    const a=edge(x,z), w=.02+.083*rnd()**3;
    if(a < -.15 || a > .3 && rnd() < .52) continue;
    sets[0].add(x,height(x,z)-.012,z,w*1.23,w*.49,w,tint(),.21,rnd()*TAU,.21);
  }
  sets.forEach(g=>g.finish());
}

function orchard(scene,land,rnd) {
  const {height,line,range}=land;
  const trunk=new Instances(scene,new T.CylinderGeometry(.64,1,1,10),material('oak'));
  const arm=new Instances(scene,new T.CylinderGeometry(.49,1,1,6),material('oak'));
  const leafMesh=new T.PlaneGeometry(1,1,3,3);
  const pos=leafMesh.attributes.position;
  for(let i=0;i<pos.count;i++) {
    // Shallow arched fans around each branch have an under- and upper side.
    const x=pos.getX(i), y=pos.getY(i);
    pos.setZ(i,.091-.38*x*x-.22*y*y);
  }
  leafMesh.computeVertexNormals();
  const sprays=new Instances(scene,leafMesh,foliage());
  const horizon=new Instances(scene,leafMesh,foliage(),false,false);
  const pale=0xd1c8b5;
  const vector=(...a)=>new T.Vector3(...a);
  const up=vector(0,1,0);
  function branch(group,a,b,r) {
    const dir=b.clone().sub(a), midpoint=a.clone().lerp(b,.51);
    const obj=group.tmp;
    obj.scale.set(r,dir.length()*1.14,r);
    obj.position.copy(midpoint);
    obj.quaternion.setFromUnitVectors(up,dir.normalize());
    obj.updateMatrix();
    group.items.push([obj.matrix.clone(),new T.Color(pale)]);
  }
  function fan(group,pos,size,az,brightness) {
    const c=new T.Color(.87,1,.86).multiplyScalar(brightness);
    group.add(pos.x,pos.y,pos.z,size*1.11,size,size,c,.25+rnd()*1.24,az,-.84+rnd()*1.68);
  }
  function tree(x,z,h,far=false) {
    const y=height(x,z);
    const root=vector(x,y-.55,z), girth=h*(far ? .047:.064);
    if(!far)land.obstacles.push({x,z,radius:1.8*girth,top:y+h*.76});
    const mid=vector(x+.066*h,y+h*.28,z-.047*h), fork=vector(x-.022*h,y+h*.59,z-.084*h);
    branch(trunk,root,mid,girth);
    branch(trunk,mid,fork,girth*.72);
    if(!far) {
      for(let i=0;i<7;i++) {
        const a=TAU*i/7, d=h*.115;
        const foot=vector(x+d*cos(a),0,z+d*sin(a));
        foot.y=height(foot.x,foot.z)-.173;
        branch(arm,mid.clone().lerp(root,.53),foot,girth*.54);
      }
    }
    const arms=far?5:9;
    for(let i=0;i<arms;i++) {
      const a=i*2.4+.31*rnd(), u=cos(a), v=sin(a);
      const top=i===0;
      const radius=top ? .085:.14+.21*rnd();
      const origin=mid.clone().lerp(fork,top?1:.2+.8*rnd());
      const tip=vector(x+u*radius*h,y+h*(top ? .971:.655+.216*rnd()),z+v*radius*h);
      const knuckle=origin.clone().lerp(tip,.57);
      knuckle.y-=h*.089;
      knuckle.x+=v*h*.063;
      branch(arm,origin,knuckle,girth*.49);
      branch(arm,knuckle,tip,girth*.289);
      if(!far) {
        const side=tip.clone().add(vector(.117*h*v,-.111*h,-.12*h*u));
        branch(arm,knuckle,side,girth*.18);
        fan(sprays,side,h*.31,a,.73);
      }
      for(let j=0;j<(far?4:8);j++) {
        const angle=j*2.4+a, d=h*rnd()*.135;
        const loc=tip.clone().add(vector(d*sin(angle),h*(rnd()-.53)*.142,d*cos(angle)));
        fan(far?horizon:sprays,loc,h*(far ? .60:.32+rnd()*.142),angle,(.55+rnd()*.49)*(top?1.24:1));
      }
    }
  }
  // Keep room around the origin as the initial facing can be nearly
  // perpendicular to the road. The camera must be able to follow it.
  for(const side of [-1,1]) {
    for(let z=16;z>-range-30;z-=11+rnd()*16) {
      const f=-z, x=line(f)+side*((f<8?16:10)+12*rnd());
      if(land.clearing(x,z)>4.6)tree(x,z,8.2+6.9*rnd());
    }
    for(let i=0;i<47;i++) {
      const z=20-rnd()*(range+100);
      tree(side*(31+rnd()*45),z,6+10*rnd(),true);
    }
  }
  for(let i=0;i<20;i++)tree((rnd()-.5)*69,-range-29-rnd()*29,8+rnd()*7,true);
  // Low gorse clusters break up the transition into the open grass.
  for(let i=0;i<240;i++){
    const f=-9+rnd()*(range+36), x=line(f)+(rnd()-.5)*38;
    if(land.edge(x,-f)<3.4 || land.clearing(x,-f)<3.35 || f<8 && Math.abs(x)<11)continue;
    const y=height(x,-f);
    const sz=.7+1.64*rnd();
    for(let j=0;j<7;j++) fan(sprays,vector(x,y+sz*.16,-f),sz,j*2.4,.69+.24*rnd());
  }
  [trunk,arm,sprays,horizon].forEach(set=>set.finish());
}
function pasture(scene,land,rnd) {
  const {height,edge,line,range}=land;
  // Tapered bent blades share a single geometry. Diffuse variation down
  // each blade keeps the base in the shadow of its neighbours.
  const vertices=[], tones=[];
  for(let i=0;i<6;i++) {
    const angle=i*2.4, x=.19*cos(angle), z=.19*sin(angle), h=.49+.51*rnd();
    const w=.053+.048*rnd(), dx=sin(angle)*w, dz=cos(angle)*w;
    vertices.push(x-dx,-.12,z+dz,x+dx,-.12,z-dz,x*3,h,z*3);
    tones.push(.39,.4,.3,.41,.46,.34,1.3,1.22,.77);
  }
  const geo=new T.BufferGeometry();
  geo.setAttribute('position',new T.Float32BufferAttribute(vertices,3));
  geo.setAttribute('color',new T.Float32BufferAttribute(tones,3));
  geo.computeVertexNormals();
  const m=new T.MeshLambertMaterial({vertexColors:true,side:T.DoubleSide});
  const grass=new Instances(scene,geo,m,false);
  const flower=new Instances(scene,new T.IcosahedronGeometry(1,0),new T.MeshLambertMaterial(),false);
  for(let i=0;i<15600;i++){
    const f=-16+rnd()*(range+35),x=line(f)+(rnd()-.5)*37;
    const margin=edge(x,-f);
    if(margin<-.36 || land.clearing(x,-f)<1.8 || margin<.35 && rnd()<.7) continue;
    const g=.52+.29*cos(x*.47+f*.76)+.26*sin(x*2.1+f*.44);
    const h=.065+.325*rnd()**1.4*g;
    const y=height(x,-f);
    const c=new T.Color(0x617133).lerp(new T.Color(0xc2aa54),rnd()*.71);
    grass.add(x,y,-f,.185,h,.18,c,0,rnd()*TAU);
    if(rnd()<.025 && g>.6) flower.add(x,y+h*.67,-f,.033,.022,.03,
      [0xe3c277,0xd8d4e8,0xad85bd,0xefc65c][i%4]);
  }
  grass.finish();
  flower.finish();
}

function sky(scene) {
  scene.background=new T.Color(0xafd0ed);
  scene.fog=new T.FogExp2(0xa0b1c8,.0119);
  const dome=new T.Mesh(new T.SphereGeometry(224,32,16),new T.ShaderMaterial({
    side:T.BackSide,depthWrite:false,
    vertexShader:`
      varying vec3 bearing;
      void main(){
        bearing=(modelMatrix*vec4(position,1.)).xyz-cameraPosition;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      varying vec3 bearing;
      float hashSky(vec2 v){
        vec3 q=fract(vec3(v.xyx)*vec3(.1031,.1099,.0927));
        q+=dot(q,q.zyx+33.33);
        return fract((q.x+q.y)*q.z);
      }
      float wisps(vec2 p) {
        vec2 i=floor(p),u=fract(p);u=u*u*(3.-2.*u);
        return mix(mix(hashSky(i),hashSky(i+vec2(1.,0.)),u.x),
                   mix(hashSky(i+vec2(0.,1.)),hashSky(i+vec2(1.)),u.x),u.y);
      }
      void main() {
        vec3 n=normalize(bearing);
        vec2 p=n.xz/(max(.0,n.y)+.17);
        float haze=wisps(p*2.)*.47+wisps(p*4.3)*.29+wisps(p*9.1)*.15+wisps(p*21.)*.09;
        vec3 c=mix(vec3(.52,.624,.74),vec3(.125,.276,.47),smoothstep(-.05,.52,n.y));
        c=mix(c,vec3(.89,.868,.82),smoothstep(.5,.87,haze)*.61*smoothstep(.0,.26,n.y));
        float sun=max(dot(n,normalize(vec3(-.59,.49,-.745))),0.);
        c+=vec3(.62,.54,.34)*pow(sun,11.)+vec3(.89,.84,.75)*pow(sun,422.);
        gl_FragColor=vec4(c,1.);
        #include <colorspace_fragment>
      }`
  }));
  dome.renderOrder=-4;
  scene.add(dome);
  const sun=new T.DirectionalLight(0xffeaca,2.35);
  sun.castShadow=true;
  sun.shadow.mapSize.set(1536,1536);
  sun.shadow.normalBias=.021;
  sun.shadow.bias=-.00021;
  Object.assign(sun.shadow.camera,{left:-16,right:16,top:16,bottom:-16,near:.5,far:86});
  sun.shadow.camera.updateProjectionMatrix();
  scene.add(sun,sun.target,new T.HemisphereLight(0xe1eeff,0xcfb385,1.51));
  const bounce=new T.DirectionalLight(0xc3d9ff,.67);
  bounce.position.set(4,2,7);
  scene.add(bounce);
  return (x,y,z)=>{
    // Center the detailed shadow region on the subject and the view ahead.
    sun.position.set(x-21,y+30,z-17);
    sun.target.position.set(x,y,z-4);
  };
}

export function createWorld(course,seed) {
  const scene=new T.Scene(), rnd=randomSource(seed), terrain=valley(course);
  hillside(scene,terrain);
  boulders(scene,terrain,rnd);
  orchard(scene,terrain,rnd);
  pasture(scene,terrain,rnd);
  const light=sky(scene);
  const shimmer=camp(scene,terrain,rnd);
  return {scene,terrain,illuminate(x,y,z,sec){
    light(x,y,z);
    shimmer(sec);
  }};
}

export function dispose(scene) {
  const used = new Set();
  scene.traverse(mesh => {
    if (mesh.isInstancedMesh) mesh.dispose();
    if (mesh.skeleton && !used.has(mesh.skeleton)) {
      mesh.skeleton.dispose();
      used.add(mesh.skeleton);
    }
    if (mesh.shadow) mesh.shadow.dispose();
    for (const part of [mesh.geometry,mesh.material]) {
      if (part && !used.has(part)) {
        part.dispose();
        used.add(part);
      }
    }
  });
}
