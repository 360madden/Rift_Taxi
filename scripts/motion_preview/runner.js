// Original articulated runner. Facing is local -Z and length units are
// approximately metres. This is a visual diagnostic only. The position
// samples do not contain animation, bone transforms or game body yaw.
import * as T from 'three';

const {sin, cos, PI} = Math, tau = 2*PI;
const vec = (...p) => new T.Vector3(...p);
const clamp = (x,l=0,h=1) => Math.min(h,Math.max(l,x));
const mix = (a,b,u) => a+(b-a)*u;
const smooth = u => u*u*(3-2*u);
const down = vec(0,-1,0);

function joint(parent, x=0, y=0, z=0) {
  const o = new T.Group();
  parent.add(o);
  o.position.set(x,y,z);
  return o;
}
function mesh(parent, shape, material, x,y,z) {
  const obj=new T.Mesh(shape,material);
  obj.position.set(x,y,z);
  obj.receiveShadow=true;
  obj.castShadow=true;
  parent.add(obj);
  return obj;
}

function outfit() {
  const geometric = new T.SphereGeometry(1,16,11);
  const palette = {
    shirt:0x203546, coat:0x176264, mantle:0x217e80, band:0x6cd5c6,
    leather:0x653927, boot:0x3f2a25, trim:0xe3b365, lining:0x95562a,
    sole:0x1a2230, skin:0xc48963, steel:0x6c8c9d, iron:0x334658,
    hair:0x302127, plume:0xe87439, cream:0xffe8b1,
  };
  const mats = {};
  for (const [name,color] of Object.entries(palette)) {
    const metal=['trim','steel','iron'].includes(name);
    mats[name]=new T.MeshStandardMaterial({color,metalness:metal ? .42 : 0,roughness:metal ? .36 : .82});
  }
  function oval(parent, shade, p, size) {
    const o=mesh(parent,geometric,mats[shade],...p);
    o.scale.set(...size);
    return o;
  }
  // Elliptical tapered rings. The profile starts at the lower end.
  function cut(parent, shade, p, profile, depth=1) {
    const pts=profile.map(([r,y])=>new T.Vector2(r,y));
    const o=mesh(parent,new T.LatheGeometry(pts,16),mats[shade],...p);
    o.scale.z=depth;
    return o;
  }
  function band(parent, shade, top, bottom, r1, r2=r1, depth=1) {
    const n=mesh(parent,new T.CylinderGeometry(r1,r2,top-bottom,16),mats[shade],0,(top+bottom)/2,0);
    n.scale.z=depth;
    return n;
  }
  function block(parent, shade, p, size, rotate=0) {
    const n=mesh(parent,new T.BoxGeometry(...size),mats[shade],...p);
    n.rotation.z=rotate;
    return n;
  }
  return {oval,cut,band,block,mats};
}

function torso(pelvis, art) {
  const {oval,cut,band,block,mats}=art;
  const chest = joint(pelvis);
  // Tunic over close-fitting trousers, crossed straps, belt and hip pouches.
  oval(pelvis,'shirt',[0,0,0],[.194,.16,.133]);
  cut(chest,'coat',[0,0,0],[[.2,-.076],[.203,-.048],[.171,.14],[.206,.29],
      [.241,.409],[.216,.493],[.095,.55],[.01,.55]],.703);
  band(chest,'leather',.101,.025,.187,.2,.76);
  for (const y of [.028,.098]) band(chest,'trim',y+.009,y-.004,.195,.205,.753);
  block(chest,'trim',[0,.065,-.149],[.102,.067,.022]);
  block(chest,'leather',[0,.065,-.163],[.069,.036,.009]);
  for (const side of [-1,1]) {
    block(chest,'leather',[side*.174,.034,.052],[.107,.112,.106],-side*.107);
    block(chest,'lining',[side*.174,.056,.111],[.108,.066,.029],-side*.107);
    oval(chest,'trim',[side*.174,.044,.127],[.012,.012,.009]);
    block(chest,'leather',[0,.311,side*.139],[.061,.56,.031],.695);
  }
  const head=joint(chest,0,.544,0);
  band(head,'skin',.099,-.052,.076);
  oval(head,'skin',[0,.179,-.026],[.135,.173,.129]);
  oval(head,'skin',[0,.156,-.148],[.027,.036,.031]);
  for (const s of [-1,1]) {
    oval(head,'hair',[s*.052,.174,-.145],[.019,.009,.011]);
    oval(head,'hair',[s*.052,.202,-.144],[.036,.008,.007]).rotation.z=s*.12;
    oval(head,'hair',[s*.102,.221,-.094],[.036,.064,.043]);
  }
  oval(head,'hair',[0,.274,-.03],[.144,.119,.154]);
  // Soft peaked hood with a lined rim and a swept copper feather.
  oval(head,'coat',[0,.206,.067],[.176,.222,.172]);
  oval(head,'mantle',[0,.328,-.015],[.179,.115,.185]);
  oval(head,'trim',[0,.289,-.077],[.18,.038,.149]).rotation.x=.1;
  oval(head,'coat',[0,.308,-.069],[.181,.043,.166]).rotation.x=.13;
  for(const side of [-1,1]) {
    oval(head,'coat',[.134*side,.184,-.008],[.049,.16,.13]);
    oval(head,'trim',[.155*side,.192,-.098],[.018,.119,.023]).rotation.x=.053;
  }
  oval(head,'trim',[-.18,.237,.02],[.031,.043,.035]);
  const plume=joint(head,-.178,.245,.019);
  oval(plume,'plume',[0,.119,.044],[.031,.151,.059]).rotation.x=.42;
  oval(plume,'trim',[0,.113,.044],[.007,.149,.009]).rotation.x=.42;
  // Two independent panels flutter from the short shoulder mantle.
  const tails=[];
  for (const s of [-1,1]) {
    const pivot=joint(chest,s*.081,.418,.14);
    pivot.rotation.z=s*.107;
    const base=joint(pivot,0,-.201,.053);
    block(pivot,'mantle',[0,-.11,.026],[.161,.243,.025]).rotation.x=-.223;
    block(pivot,'trim',[s*.079,-.11,.026],[.008,.243,.027]).rotation.x=-.223;
    block(base,'coat',[0,-.132,0],[.167,.278,.023]);
    block(base,'trim',[s*.079,-.132,.002],[.009,.278,.023]);
    block(base,'trim',[0,-.252,.003],[.166,.013,.026]);
    block(base,'band',[0,-.231,.005],[.164,.011,.025]);
    tails.push({pivot,base,s});
  }
  cut(chest,'mantle',[0,.428,.012],[[.292,-.005],[.298,.02],[.191,.129],[.084,.145]],.79);
  band(chest,'trim',.451,.428,.301,.303,.79);
  oval(chest,'coat',[0,.565,-.008],[.188,.075,.174]);
  oval(chest,'mantle',[0,.589,-.023],[.19,.058,.181]);
  // A compass brooch and diamond crest, readable from the chase view.
  for (const side of [-1,1]) {
    const z=.247*side;
    const pin=mesh(chest,new T.CylinderGeometry(.064,.064,.018,12),mats.trim,0,.434,z);
    pin.rotation.x=Math.PI/2;
    block(chest,'iron',[0,.434,z+side*.013],[.071,.071,.009],PI/4);
    block(chest,'band',[0,.434,z+side*.019],[.039,.039,.008],PI/4);
  }
  return {head,chest,tails,plume};
}

function limb(side,chest,pelvis,art) {
  const {band,oval,cut,block}=art;
  const shoulder=joint(chest,.257*side,.422,0), elbow=joint(shoulder,0,-.331,0);
  band(shoulder,'shirt',0,-.348,.087,.063);
  oval(shoulder,'iron',[.033*side,0,0],[.134,.116,.146]);
  const cap=joint(shoulder,.036*side,0,0);
  cap.rotation.z=side*.24;
  cut(cap,'steel',[0,0,0],[[.146,-.052],[.142,.018],[.12,.081],[.057,.12],[.01,.121]],.99);
  band(cap,'trim',-.034,-.058,.148,.15);
  band(shoulder,'lining',-.17,-.199,.084);
  oval(elbow,'leather',[0,-.008,0],[.076,.077,.076]);
  band(elbow,'leather',-.033,-.282,.078,.053);
  band(elbow,'steel',-.065,-.204,.078,.066);
  band(elbow,'trim',-.055,-.081,.081);
  band(elbow,'trim',-.198,-.213,.069);
  oval(elbow,'boot',[0,-.323,-.009],[.067,.095,.075]);
  oval(elbow,'leather',[-side*.035,-.303,-.061],[.037,.056,.035]);

  const hip=joint(pelvis,side*.109,0,0);
  const knee=joint(hip,0,-.48,0);
  const foot=joint(knee,0,-.47,0);
  oval(hip,'shirt',[0,-.169,0],[.109,.268,.121]);
  band(hip,'shirt',-.235,-.48,.102,.077);
  band(hip,'leather',-.26,-.304,.106,.105,1.14);
  block(hip,'trim',[side*.106,-.28,0],[.014,.035,.061]);
  oval(knee,'iron',[0,.014,-.014],[.104,.116,.11]);
  oval(knee,'steel',[0,0,-.084],[.088,.104,.061]);
  band(knee,'boot',-.054,-.471,.096,.066);
  band(knee,'leather',-.086,-.305,.115,.092);
  band(knee,'trim',-.079,-.101,.117,.12);
  band(knee,'lining',-.262,-.295,.1,.099);
  oval(knee,'iron',[0,-.185,-.084],[.072,.143,.039]);
  band(knee,'lining',-.405,-.433,.086,.091);
  oval(foot,'boot',[0,-.019,-.055],[.091,.098,.164]);
  oval(foot,'sole',[0,-.085,-.062],[.097,.035,.188]);
  oval(foot,'leather',[0,-.041,-.162],[.088,.058,.085]);
  return {side,shoulder,elbow,hip,knee,foot};
}

// A forward pole keeps the knee flexing toward the trail, even when the
// heel rises behind the hips. Clamp reach instead of stretching bones.
function solveLeg({hip,knee,foot}, target, pitch) {
  const upper=.48, lower=.47;
  const direction=target.sub(hip.position);
  const d=clamp(direction.length(),.14,upper+lower-.0001);
  direction.normalize();
  const along=(upper*upper+d*d-lower*lower)/(2*d);
  const pole=vec(0,0,-1);
  pole.addScaledVector(direction,-pole.dot(direction)).normalize();
  const bend=direction.clone().multiplyScalar(along)
    .addScaledVector(pole, Math.sqrt(Math.max(0,upper*upper-along*along)));
  const shin=direction.multiplyScalar(d).sub(bend).normalize();
  hip.quaternion.setFromUnitVectors(down,bend.normalize());
  const inv=hip.quaternion.clone().invert();
  knee.quaternion.setFromUnitVectors(down,shin.applyQuaternion(inv));
  foot.quaternion.copy(knee.quaternion).invert().multiply(inv);
  foot.rotateX(pitch);
}

// Swing phases are normalized within the non-contact part of the gait.
// Forward reach, height and foot pitch follow through heel recovery,
// knee lift, extension and landing. The stance uses a world-space plant.
const swingKnots = [
  [0,-.46,.0,.0],[.14,-.736,.25,-.98],[.31,-.597,.49,-1.23],
  [.53,.008,.393,-.72],[.76,.548,.211,-.15],[.908,.618,.069,.123],[1,.46,0,0]
];
function swing(u) {
  let n=1;
  while(n<swingKnots.length-1 && u>swingKnots[n][0]) ++n;
  const a=swingKnots[n-1], b=swingKnots[n], d=b[0]-a[0];
  const prev=swingKnots[Math.max(n-2,0)], next=swingKnots[Math.min(n+1,swingKnots.length-1)];
  const t=clamp((u-a[0])/d), h=smooth(t);
  return [1,2,3].map(i=> mix(a[i],b[i],h)
    +t*(1-t)*d*((1-t)*(b[i]-prev[i])/(b[0]-prev[0])-t*(next[i]-a[i])/(next[0]-a[0])));
}

export function runner(scene) {
  const root=joint(scene), pelvis=joint(root), art=outfit();
  const {head,chest,tails,plume}=torso(pelvis,art);
  const limbs=[-1,1].map(s=>limb(s,chest,pelvis,art));
  // Soft contact darkening keeps the soles readable on grass and gravel.
  const shadow=mesh(root,new T.CircleGeometry(1,28),new T.ShaderMaterial({
    transparent:true,depthWrite:false,
    vertexShader:`varying vec2 st; void main(){st=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader:`varying vec2 st; void main(){
      gl_FragColor=vec4(.028,.026,.038,.46*(1.-smoothstep(.02,.5,length(st-.5))));}`
  }),0,.018,0);
  shadow.rotation.x=-PI/2;
  shadow.scale.set(.54,.69,1);
  shadow.castShadow=false;
  shadow.receiveShadow=false;

  // Everything is a pure function of time and arc length. Going
  // backwards on the timeline restores the exact same planted feet.
  return function pose(path, time, ground) {
    const p=path.sample(time);
    const {x,z,h,s}=p;
    const surface=ground.height(x,z);
    const prev=path.sample(time-.106), next=path.sample(time+.106);
    const speed=Math.max(0,(next.s-prev.s)/.212);
    const turning=clamp((next.h-prev.h)/.212,-4,4);
    const run=smooth(clamp(speed/4.55));
    const stride=3.79, contact=.244;
    const phase=s/stride + contact*.5;
    const cycle=tau*(phase-contact*.5);
    const drive=sin(cycle);
    const dip=cos(2*cycle);
    const lift=mix(1.038+.004*cos(3.1*time),.91-.046*dip,run);
    const co=cos(h), si=sin(h);
    root.position.set(x,surface,z);
    root.rotation.y=-h;
    pelvis.position.set(.019*run*cos(cycle),lift,0);
    chest.rotation.set(-run*(.229+.03*dip)-.02,-.205*drive*run,
                       .04*run*cos(cycle)-.079*turning*run);
    head.rotation.set(.116*run,.146*drive*run-.089*turning,.047*turning*run);
    plume.rotation.x=run*(.47+.13*sin(2*cycle))+.042*sin(time*4);
    for (const {pivot,base,s:side} of tails) {
      pivot.rotation.x=-.05-run*(.52+.17*sin(2*cycle-.27*side));
      base.rotation.x=-.12-run*(.33+.29*cos(2*cycle+side*.46))+.049*cos(time*4);
      base.rotation.z=side*.068 + run*.092*drive;
    }
    for (const limb of limbs) {
      const {side,shoulder,elbow}=limb;
      const ph=(phase+(side===1 ? .5 : 0))%1;
      const pump=sin((ph-contact*.5)*tau);
      shoulder.rotation.set(mix(-.178,-.26+.88*pump,run),side*.135,side*(.162+.07*run));
      elbow.rotation.set(mix(.37,1.315+.225*pump,run),side*.142,-side*.07);
      let forward, rise, pitch, across=side*.115;
      if (ph<=contact) {
        const footfall=path.byDistance(s+(contact*.5-ph)*stride);
        const dx=footfall.x-x+side*.111*cos(footfall.h);
        const dz=footfall.z-z+side*.111*sin(footfall.h);
        across=dx*co+dz*si;
        forward=dx*si-dz*co;
        rise=0;
        pitch=0;
      } else {
        [forward,rise,pitch]=swing((ph-contact)/(1-contact));
      }
      across=mix(side*.149,across,run);
      forward=mix(side*.055,forward,run);
      const worldX=x+across*co+forward*si, worldZ=z+across*si-forward*co;
      const grade=ground.height(worldX,worldZ)-surface;
      const pivot=Math.abs(turning)*.024*(1-run)*Math.max(0,side*cos(time*16));
      solveLeg(limb,vec(across-pelvis.position.x,.123+grade+run*rise+pivot-lift,-forward),pitch*run);
    }
    return {...p,speed,y:surface};
  };
}
