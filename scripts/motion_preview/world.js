// A small original meadow, shared by both cameras. The paired tracks
// supply only relative grade and trail alignment. Nothing in this file
// reads a map or supplies physics, controls or data back to Taxi.
import * as T from 'three';

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const mix = (a, b, f) => a + (b - a) * f;
const sq = x => x * x;
const color = n => new T.Color(n);

// A repeatable scene also makes time scrubbing and screenshots comparable.
function randomSource(seed) {
  return () => {
    seed = (1664525 * seed + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

// A column of trail samples per unit of forward travel. This is a
// display approximation near the runner, with invented hills beyond it.
function meadow({tracks, range}) {
  const start = -19, end = Math.ceil(range) + 40, columns = [];
  for (let f = start; f <= end; ++f) {
    const lines = tracks.map(({rows}) => {
      let best = Infinity, point;
      for (const p of rows) {
        const diff = Math.abs(-p[3]-f);
        if (diff < best) { best = diff; point = p; }
      }
      return {x:point[1], y:point[2]};
    });
    const [a,b] = lines.sort((i,j) => i.x-j.x);
    const t = clamp((f + Math.min(...tracks.map(t => t.rows.at(-1)[3]))) / 20, 0, 1);
    const mid = (a.x+b.x) / 2 * (1-t) + t * 2.5*Math.sin(f*.2);
    columns.push([mid, 2.1 + (b.x-a.x)*.52*(1-t), a.x, a.y, b.x, b.y]);
  }
  const line = (f, i=0) => {
    const pos = clamp(f, start, end-.001)-start, row = Math.floor(pos);
    return mix(columns[row][i], columns[row+1][i], pos-row);
  };
  const height = (x,z) => {
    const f = -z, dist = Math.abs(x-line(f));
    const a = line(f,2), b = line(f,4);
    const t = clamp((x-a+.4)/(b-a+.8),0,1);
    const grade = mix(line(f,3), line(f,5), t);
    const rugged = clamp((dist - line(f,1) + .3)*.102,0,1);
    const hill = (2.1 + Math.sin(x*.239 - z*.071)*1.73 + Math.cos(z*.26+x*.083)*1.1
                    + Math.sin(x*.39+z*.35)*.4 + Math.cos(x*.57)*.38);
    const far = Math.max(0,dist-14) * (.28+.17*Math.sin(z*.19+x*.072));
    return grade + (hill*rugged*rugged) + far + .035*Math.sin(x*1.1+z*.9);
  };
  const edge = (x,z) => Math.abs(x-line(-z))-line(-z,1)+.25*Math.sin(z*1.4+x);
  return {height, edge, line, end, start};
}

function landscape(scene, ground, rand) {
  const {start,end,height,edge} = ground;
  const nx = 154, nz = (end-start)*2;
  const geo = new T.PlaneGeometry(77, end-start, nx, nz);
  geo.rotateX(-Math.PI/2);
  const p = geo.getAttribute('position'), colors = [];
  for (let i=0; i<p.count; i++) {
    const x = p.getX(i), z = p.getZ(i)-(start+end)/2, y = height(x,z);
    p.setXYZ(i,x,y,z);
    const meadow = color(0x749345).lerp(color(0xa7b848),
      .46+.28*Math.sin(x*1.49-z*.6)+.20*Math.cos(z*1.24+x*.1));
    const path = color(0xab815a).lerp(color(0xd2af74),.4+.25*Math.cos(x*2+z*.41)+rand()*.26);
    const distance = edge(x,z);
    const fade = clamp(.7+distance*.4+rand()*.32,0,1);
    const c = path.lerp(meadow,fade).multiplyScalar(.78+rand()*.22);
    colors.push(c.r,c.g,c.b);
  }
  geo.setAttribute('color',new T.Float32BufferAttribute(colors,3));
  geo.computeVertexNormals();
  const floor = new T.Mesh(geo,new T.MeshStandardMaterial({vertexColors:true,roughness:1}));
  floor.receiveShadow = true;
  scene.add(floor);
}

// Each mesh family costs one draw call, even for thousands of tufts.
// Instance matrices include the world transform. The static world is
// shared for both passes and rebuilt only on a course change.
function forest(scene, terrain, rand, range) {
  const {line,edge,height} = terrain;
  const base = new T.Object3D(), groups = new Map();
  const shapes = {
    wood: new T.CylinderGeometry(.75,1,1,7),
    boulder: new T.DodecahedronGeometry(1),
    leaf: new T.IcosahedronGeometry(1,0),
    bush: new T.IcosahedronGeometry(1,1),
    needle: new T.ConeGeometry(1,1,9),
    board: new T.BoxGeometry(),
    sprig: new T.ConeGeometry(1,1,3),
  };
  function add(shape, tint, x,y,z, a,b,c, pitch=0, yaw=0, roll=0) {
    base.position.set(x,y,z);
    base.rotation.set(pitch,yaw,roll);
    base.scale.set(a,b,c);
    base.updateMatrix();
    if (!groups.has(shape)) groups.set(shape,[]);
    groups.get(shape).push([base.matrix.clone(),color(tint)]);
  }
  const choose = list => list[Math.floor(rand()*list.length)];
  const grass = [0x6b922a,0x759941,0x98ad2d,0x97bc42,0xb9b73a,0x608939,0xb3c253];
  const stone = [0x8d8f83,0x6c7876,0x70787c,0x858a83,0xb0a28a];
  const birch = [0x639044,0x688f2c,0xa9b63d,0x94a83c,0x608b3d];
  const pine = [0x22514b,0x256153,0x30705b,0x448462];
  const bark = [0x754d36,0x5b3b2b,0x674733];
  const fall = [0xd6a437,0xe19a2c,0xc06328,0xeebc45];

  for (let i=0; i<500; i++) {
    const z = 14-rand()*(range+46), side=rand()<.5?-1:1;
    const x = line(-z)+side*(8.7+rand()*24);
    if (edge(x,z) < 6 || (z>-5 && edge(x,z)<10)) continue;
    const y = height(x,z), h = 3+rand()*8;
    const trunk = choose(bark);
    if (rand()<.51) {
      add('wood',trunk,x,y+h*.25-.45,z,h*.026,h*.64,h*.026);
      for (let j=0; j<4; j++) {
        const w = h*(.24-.035*j);
        add('needle',pine[j],x,y+h*(.41+.145*j),z,w,h*.44,w,0,rand()*6.28);
      }
    } else {
      const tone = rand()<.27?fall:birch;
      add('wood',trunk,x,y+h*.24-.3,z,h*.036,h*.70,h*.036,.07,0,.04);
      for (let j=0; j<6; j++) {
        const theta = j*2.4;
        const r = j===5?0:h*(.11+.09*rand());
        const dy = h*(.66+.04*j);
        const tx = x+r*Math.cos(theta), tz = z+r*Math.sin(theta);
        add('wood',trunk,(x+tx)*.5,y+dy*.83,(z+tz)*.5,h*.015,dy*.43,h*.015,
            Math.sin(theta)*.52,0,-Math.cos(theta)*.52);
        add('bush',choose(tone),tx,y+dy,tz,h*.24,h*(.15+rand()*.09),h*.24,rand()*.1,theta,.2*rand());
      }
    }
  }
  // Groups of weathered rocks and shrubs leave a wide clear camera path.
  for (let i=0;i<540;i++) {
    const z = 10-rand()*(range+37), x = line(-z)+(rand()-.5)*43;
    if (edge(x,z)<1.8) continue;
    const h = height(x,z), size = (.23+rand()**2*2.1)*clamp((edge(x,z)-1)*.19,.12,1);
    const rock = rand()<.58;
    add(rock?'boulder':'leaf',choose(rock?stone:birch),x,h+size*.17,z,
        size,size*(.65+rand()*.41),size*.94,.22,rand()*3,.12);
  }
  for (let i=0;i<12600;i++) {
    const z = 7-rand()*(range+15), x = line(-z)+(rand()-.5)*24, r = edge(x,z);
    const y = height(x,z), a = rand(), w = .022 + a*.055;
    if (r < -.78) {
      if (rand()<.15) add('boulder',choose([0x9b805b,0xc5ac85,0xc8b58d]),x,y+.009,z,
                         w*1.6,w*.36,w*1.1,0,rand()*6);
      continue;
    }
    const h = (.09 + a*.24)*clamp(r+1,.3,1);
    const tint = choose(grass);
    add('sprig',tint,x,y+h*.4,z,w,h,w,0,rand()*3,(rand()-.5)*.95);
    if (i%3===0) {
      add('sprig',choose(grass),x+.06,y+h*.33,z+.02,w*.73,h*.87,w*.71,.17,0,-.59);
      add('sprig',choose(grass),x-.06,y+h*.3,z-.04,w*.64,h*.8,w,.1,0,.55);
    }
    if (r>.05 && rand()<.07) {
      add('leaf',choose([0xffdf85,0xfff4d8,0xc185ee,0xffb05b]),x,y+h,z,.056,.06,.06);
    }
  }
  // Low roadside rails give the side camera a fixed speed reference.
  for (const sign of [-1,1]) {
    let last = null;
    for (let f=5;f<range+7;f+=3) {
      if ((Math.floor((f+sign*5)/16)%2)===1) { last=null; continue; }
      const x = line(f)+sign*(line(f,1)+3.3), y = height(x,-f);
      add('board',0x76523c,x,y+.49,-f,.19,1.28,.17,.036,.03,-.08);
      add('board',0xe5b969,x,y+1.04,-f,.21,.09,.2);
      if (last) {
        const midX=(x+last.x)/2, midY=(y+last.y)/2;
        for (const v of [.4,.85]) add('board',0x9b7252,midX,midY+v,-f+1.5,.11,.13,
          Math.hypot(x-last.x,y-last.y,3)+.05,Math.atan2(y-last.y,3),Math.atan2(last.x-x,3));
      }
      last={x,y};
    }
  }
  // A distant gateway is an original landmark for orientation.
  const gate = range+2;
  const y = height(0,-gate);
  for (const s of [-1,1]) {
    add('board',0x7b838a,s*4,y+3,-gate,2,7,2.5);
    for (const h of [.4,5.9]) {
      add('board',0xb5ad91,s*4,y+h,-gate,2.6,.6,3);
    }
    add('needle',0x334457,s*4,y+7.4,-gate,2.1,3.2,2.1,0,.3);
    add('board',0x176b72,s*4,y+4,-gate+1.34,.98,3.1,.04);
    add('board',0xecca79,s*4,y+4.45,-gate+1.38,.49,.49,.03,0,0,.785);
  }
  add('board',0x9b978a,0,y+5.85,-gate,8.8,1.1,1.7);
  add('board',0xb9b18d,0,y+6.38,-gate,9.4,.25,2.3);

  // Distant irregular ridges, partially snow capped.
  for (let i=0;i<75;i++) {
    const a=Math.PI*2*i/75, r=69+rand()*24;
    const x=Math.sin(a)*r, z=Math.cos(a)*r-range*.46;
    const h=12+rand()*25, w=10+rand()*17;
    add('needle',choose([0x768aa6,0x698794,0x8a98a8]),x,h*.5-4,z,w,h,w*.87,.05,a);
    if (h>23) add('needle',0xf2f3e9,x,h*.88-3.8,z,w*.255,h*.25,w*.222,.05,a);
  }
  for (const [name, list] of groups) {
    const mat = new T.MeshLambertMaterial();
    const obj = new T.InstancedMesh(shapes[name],mat,list.length);
    list.forEach(([m,c],i) => { obj.setMatrixAt(i,m); obj.setColorAt(i,c); });
    obj.castShadow = name!=='sprig' && name!=='leaf';
    obj.receiveShadow = true;
    scene.add(obj);
  }
}

function atmosphere(scene) {
  scene.background = color(0xaddbeb);
  scene.fog = new T.FogExp2(0xc9e0ea,.017);
  const sky = new T.Mesh(new T.SphereGeometry(185,32,24),new T.ShaderMaterial({
    side:T.BackSide, depthWrite:false,
    vertexShader: `
      varying vec3 dir;
      void main() {
        dir=(modelMatrix*vec4(position,1.)).xyz-cameraPosition;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader: `
      varying vec3 dir;
      void main() {
        vec3 n=normalize(dir);
        vec3 c=mix(vec3(.93,.89,.74),vec3(.115,.51,.86),smoothstep(-.06,.54,n.y));
        c+=vec3(.35,.24,.09)*pow(max(dot(n,normalize(vec3(-.55,.34,-.85))),0.),13.);
        gl_FragColor=vec4(c,1.);
        #include <colorspace_fragment>
      }`
  }));
  sky.renderOrder = -5;
  scene.add(sky);
  const sun = new T.DirectionalLight(0xffe4bc,2.25);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024,1024);
  sun.shadow.normalBias=.031;
  sun.shadow.bias=-.00026;
  Object.assign(sun.shadow.camera,{left:-13,right:13,top:13,bottom:-13,near:.5,far:70});
  sun.shadow.camera.updateProjectionMatrix();
  scene.add(sun, sun.target, new T.HemisphereLight(0xe2f3ff,0xd6ad84,1.7));
  return (x,y,z) => {
    sun.position.set(x-13,y+21,z-9);
    sun.target.position.set(x,y,z);
  };
}

export function createWorld(course, seed) {
  const scene = new T.Scene();
  const rnd = randomSource(seed);
  const terrain = meadow(course);
  landscape(scene,terrain,rnd);
  forest(scene,terrain,rnd,course.range);
  const illuminate = atmosphere(scene);
  return {scene,terrain,illuminate};
}

export function dispose(scene) {
  const used = new Set();
  scene.traverse(mesh => {
    if (mesh.isInstancedMesh) mesh.dispose();
    if (mesh.shadow) mesh.shadow.dispose();
    for (const part of [mesh.geometry,mesh.material]) {
      if (part && !used.has(part)) {
        part.dispose();
        used.add(part);
      }
    }
  });
}
