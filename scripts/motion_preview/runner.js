// Original skinned humanoid for the offline viewer, measured in scene
// units. The model faces -Z. Clothing deforms across the spine and knees,
// articulated equipment follows individual bones. This code sees only
// the resulting playback track. It does not control the simulated player.
import * as T from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

const {sin,cos,PI}=Math, tau=2*PI;
const vec=(...p)=>new T.Vector3(...p);
const clamp=(x,l=0,h=1)=>Math.min(h,Math.max(l,x));
const mix=(a,b,u)=>a+(b-a)*u;
const smooth=u=>u*u*(3-2*u);
const down=vec(0,-1,0), up=vec(0,1,0);
const upper=.48, lower=.47;
// Leave 16 degrees of knee flexion at maximum extension. The solver
// approaches a singularity as the two segments straighten completely.
const reach=Math.sqrt(upper**2+lower**2+2*upper*lower*cos(16*PI/180));

// A quadratic join with continuous first derivative instead of a hard
// clamp. A zero width selects the exact limit during weight-bearing.
function softLimit(value,limit,width) {
  if(value<=limit-width)return value;
  if(value>=limit+width)return limit;
  return value-(value-limit+width)**2/(4*width);
}

function joint(parent,x=0,y=0,z=0) {
  const obj=new T.Group();
  obj.position.set(x,y,z);
  parent.add(obj);
  return obj;
}

function mesh(parent,geometry,material,x=0,y=0,z=0) {
  const obj=new T.Mesh(geometry,material);
  obj.position.set(x,y,z);
  obj.receiveShadow=obj.castShadow=true;
  parent.add(obj);
  return obj;
}

// Elliptical cross sections go from low to high. The last two optional
// values shift the center in Z and X. Rounded contours use interpolated
// sections, rigid edges can use adjacent sharply spaced rings directly.
function contour(rows,divisions=20,steps=2) {
  const positions=[],indices=[];
  const count=(rows.length-1)*steps;
  for(let j=0;j<=count;j++) {
    const index=Math.min(rows.length-2,Math.floor(j/steps));
    const t=j/steps-index;
    function value(k) {
      const read=n=>rows[clamp(n,0,rows.length-1)][k]||0;
      const a=read(index), b=read(index+1);
      return mix(a,b,smooth(t))+.5*t*(1-t)*(
        (1-t)*(b-read(index-1))-t*(read(index+2)-a));
    }
    const y=value(0),rx=Math.max(.0001,value(1)),rz=Math.max(.0001,value(2));
    const x=value(4),z=value(3);
    for(let i=0;i<divisions;i++) {
      const a=tau*i/divisions;
      positions.push(x+rx*sin(a),y,z+rz*cos(a));
      if(j>0) {
        const u=(j-1)*divisions+i,v=(j-1)*divisions+(i+1)%divisions;
        indices.push(u,v,u+divisions,v,v+divisions,u+divisions);
      }
    }
  }
  const last=count*divisions;
  for(let i=1;i<divisions-1;i++) indices.push(0,i+1,i,last,last+i,last+i+1);
  const geo=new T.BufferGeometry();
  geo.setAttribute('position',new T.Float32BufferAttribute(positions,3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

function palette() {
  const material=(color,roughness=.81,metalness=0)=>new T.MeshStandardMaterial({color,roughness,metalness});
  const leather=material(0x5f3524,.63),dark=material(0x33242a,.76),cord=material(0xb77e48);
  const iron=material(0x596274,.45,.58),silver=material(0xc2c5b8,.34,.65);
  const brass=material(0xbb8746,.38,.65), midnight=material(0x1b242e);
  const fabric=material(0x38313d), jacket=material(0x4a3832,.73), sole=material(0x15131a);
  const skin=material(0xb77d60),ruby=material(0x6e2224,.49);
  const hair=material(0x24171a,.62), sheen=material(0x462723,.5);
  return {leather,dark,cord,iron,silver,brass,midnight,fabric,jacket,sole,skin,ruby,hair,sheen};
}

function oval(parent,mat,p,scale,rz=0) {
  const o=mesh(parent,new T.SphereGeometry(1,12,9),mat,...p);
  o.scale.set(...scale);
  o.rotation.z=rz;
  return o;
}
function bar(parent,mat,p,size,rz=0) {
  const obj=mesh(parent,new T.BoxGeometry(...size),mat,...p);
  obj.rotation.z=rz;
  return obj;
}
function sleeve(parent,mat,y,span,r,depth,offset=0) {
  const c=mesh(parent,new T.CylinderGeometry(r,r*.987,span,20),mat,0,y,offset);
  c.scale.z=depth/r;
  return c;
}
function tube(parent,mat,pts,r,steps=12) {
  const line=new T.CatmullRomCurve3(pts.map(p=>vec(...p)));
  return mesh(parent,new T.TubeGeometry(line,steps,r,6),mat);
}

// Bind once in a neutral standing pose. The rest vertices are in root
// space, with a two-bone blend around each flexion rather than a hinge
// between disconnected parts. Position and time come from the driver.
function skeleton(root) {
  const bones=[];
  function bone(name,parent,x=0,y=0,z=0) {
    const b=new T.Bone();
    b.name=name; b.position.set(x,y,z);
    parent.add(b); bones.push(b);
    return b;
  }
  const pelvis=bone('hips',root);
  const chest=bone('spine',pelvis);
  const head=bone('head',chest,0,.526,-.008);
  const locks=[bone('hair base',head,0,.196,.088)];
  locks.push(bone('hair end',locks[0],0,-.123,.06));
  const limbs=[-1,1].map(side=>{
    const id=side===1?'right ':'left ';
    const shoulder=bone(id+'upper arm',chest,side*.195,.423,0);
    const elbow=bone(id+'forearm',shoulder,0,-.301,0);
    const wrist=bone(id+'hand',elbow,0,-.246,0);
    const hip=bone(id+'thigh',pelvis,side*.091,0,0);
    const knee=bone(id+'shin',hip,0,-upper,0);
    const foot=bone(id+'boot',knee,0,-lower,0);
    return {side,shoulder,elbow,wrist,hip,knee,foot};
  });
  root.updateMatrixWorld(true);
  const skeleton=new T.Skeleton(bones);
  function skin(material,rows,parent,child,start,end) {
    const geometry=contour(rows,24,3);
    const pos=geometry.attributes.position;
    const weights=[],indices=[];
    const a=bones.indexOf(parent),b=bones.indexOf(child);
    for(let i=0;i<pos.count;i++){
      const blend=smooth(clamp((pos.getY(i)-start)/(end-start)));
      weights.push(1-blend,blend,0,0);
      indices.push(a,b,0,0);
    }
    geometry.applyMatrix4(parent.matrixWorld);
    geometry.setAttribute('skinIndex',new T.Uint16BufferAttribute(indices,4));
    geometry.setAttribute('skinWeight',new T.Float32BufferAttribute(weights,4));
    const cloth=new T.SkinnedMesh(geometry,material);
    cloth.frustumCulled=false;
    cloth.castShadow=cloth.receiveShadow=true;
    root.add(cloth);
    cloth.bind(skeleton,new T.Matrix4());
  }
  return {pelvis,chest,head,limbs,locks,skin,bones};
}

function face({head,locks},m) {
  sleeve(head,m.skin,.024,.17,.052,.052);
  // Sculpted jaw, eye sockets, cheeks and brow.
  mesh(head,contour([
    [.037,.032,.046,-.058],[.065,.064,.068,-.035],[.105,.078,.093,-.015],
    [.14,.084,.097,-.008],[.17,.083,.10,-.007],
    [.213,.073,.093,.002],[.244,.046,.065,.004],[.257,.013,.024,.004]
  ],24,3),m.skin);
  for(const s of [-1,1]){
    oval(head,m.skin,[s*.082,.119,.002],[.015,.031,.014],s*.19);
    oval(head,m.dark,[s*.034,.129,-.097],[.016,.005,.007],s*.07);
    oval(head,m.sole,[s*.033,.13,-.102],[.006,.005,.004]);
    oval(head,m.hair,[s*.033,.149,-.099],[.022,.004,.005],s*.12);
    oval(head,m.brass,[s*.084,.098,.003],[.007,.011,.007]);
    tube(head,m.hair,[[s*.012,.238,-.033],[s*.071,.198,-.068],
      [s*.087,.137,-.049],[s*.077,.052,-.041]],.011);
  }
  oval(head,m.skin,[0,.117,-.104],[.012,.027,.014]);
  oval(head,m.ruby,[0,.081,-.104],[.017,.003,.004]);
  // Brushed-back hair with a bound, articulated tail.
  oval(head,m.hair,[0,.175,.036],[.104,.108,.115]);
  oval(head,m.hair,[0,.22,-.027],[.093,.068,.091],-.16);
  for(let i=-6;i<=6;i++) {
    const u=i/6,s=Math.sign(u||1);
    tube(head,i%3===0?m.sheen:m.hair,[
      [.072*u,.207-.026*Math.abs(u),-.088+.018*Math.abs(u)],
      [.085*u,.266-.042*u*u,-.018],[.083*u,.255-.024*u*u,.071],
      [.041*u,.205,.135],[.024*s,.193,.149]],.0095);
  }
  sleeve(locks[0],m.brass,.008,.037,.041,.041,.052).rotation.x=-.36;
  for(let i=0;i<7;i++) {
    const u=(i-3)/3;
    tube(locks[0],i%2===0?m.hair:m.sheen,
      [[.014*u,.03,.036],[.043*u,-.022,.078],[.038*u,-.097,.07],[.024*u,-.14,.065]],.017);
    tube(locks[1],i%2===0?m.hair:m.sheen,[
      [.024*u,.022,.006],[.037*u,-.07,.031],[.034*u-.009,-.153,.077],
      [.018*u-.011,-.204+.034*u*u,.088]],.012);
  }
}

function outfit({chest,pelvis,skin},m) {
  // Fitted travelling tunic with a split riding skirt and tool belt.
  skin(m.jacket,[
    [-.049,.153,.108,.006],[.025,.167,.116,.008],[.116,.138,.098,.006],
    [.208,.131,.094,0],[.295,.149,.107,-.004],[.36,.176,.125,-.013],
    [.43,.191,.104,.002],[.465,.169,.086,.006],[.506,.066,.061,0]
  ],pelvis,chest,.028,.30);
  oval(pelvis,m.fabric,[0,-.038,.015],[.176,.128,.118]);
  const belt=sleeve(pelvis,m.dark,.052,.071,.177,.13,.006);
  belt.rotation.z=.046;
  for(const y of [.019,.08])sleeve(pelvis,m.leather,y,.014,.178,.131,.006).rotation.z=.046;
  for(let i=0;i<16;i++) {
    const a=i*tau/16;
    oval(pelvis,m.brass,[.178*sin(a),.049+.009*sin(a),.006+.13*cos(a)],[.007,.007,.006]);
  }
  bar(pelvis,m.brass,[0,.053,-.128],[.085,.064,.016],.05);
  bar(pelvis,m.dark,[0,.053,-.138],[.062,.04,.011],.05);
  // A pair of layered leather flaps, with pressed edges at the seams.
  for(const s of [-1,1]) {
    const pouch=joint(pelvis,.153*s,.004,.084);
    pouch.rotation.y=s*.76;
    pouch.rotation.z=-s*.111;
    bar(pouch,m.leather,[0,-.012,0],[.112,.124,.061]);
    bar(pouch,m.dark,[0,.019,.034],[.12,.064,.012]);
    bar(pouch,m.cord,[0,-.008,.038],[.108,.005,.006]);
    oval(pouch,m.brass,[0,-.008,.044],[.012,.012,.006]);
    // A dark side panel down the vest and folded collar.
    tube(chest,m.leather,[[.092*s,.075,.077],[.095*s,.188,.066],
      [.122*s,.305,.065],[.135*s,.438,.07]],.011);
    tube(chest,m.cord,[[.093*s,.118,-.075],[.092*s,.227,-.074],
      [.12*s,.352,-.111],[.116*s,.454,-.076]],.0036);
  }
  sleeve(chest,m.midnight,.482,.051,.106,.095);
  sleeve(chest,m.ruby,.514,.07,.103,.099);
  oval(chest,m.ruby,[0,.534,.008],[.113,.037,.108],.066);
  for(let i=0;i<4;i++) {
    bar(chest,m.leather,[0,.2+i*.046,-.114],[.065,.012,.012]);
    oval(chest,m.brass,[-.013,.2+i*.046,-.121],[.008,.008,.006]);
  }
  // Buckled diagonal harness, on both faces of the doublet.
  for(const s of [-1,1]) {
    const strap=bar(chest,m.dark,[.008,.295,.122*s],[.058,.482,.016],s*.728);
    strap.rotation.x=-.04;
    const clasp=bar(chest,m.brass,[-.074*s,.384,.136*s],[.073,.042,.009],s*.728);
    clasp.rotation.x=-.04;
    bar(chest,m.leather,[-.074*s,.384,.141*s],[.053,.027,.008],s*.728);
  }
}

function gear(chest,m) {
  // Full length recurved bow with horn tips, string and hand-wrapped grip.
  const bow=joint(chest,.007,.209,.204);
  bow.rotation.z=-.663;
  bow.rotation.y=-.67;
  const arc=t=>.037*Math.sin(2.2*t)-.19*t*t+.06*Math.pow(t,10);
  for(const s of [-1,1]) {
    const pts=Array.from({length:11},(_,i)=>[0,s*.79*i/10,arc(i/10)]);
    tube(bow,m.leather,pts,.012,24);
    tube(bow,m.cord,pts.map(([x,y,z])=>[x-.005,y,z+.008]),.004,22);
    tube(bow,m.brass,pts.slice(8),.012,6);
    sleeve(bow,m.iron,s*.138,.036,.019,.018,arc(.175));
    oval(bow,m.silver,[0,.79*s,arc(1)],[.012,.032,.015]);
  }
  tube(bow,m.cord,[[0,-.79,arc(1)],[0,.79,arc(1)]],.0019,2);
  for(let i=0;i<9;i++) sleeve(bow,i%2?m.dark:m.leather,(i-4)*.023,.025,.019,.021);
  // A narrow quiver and separately modeled shafts and split fletchings.
  const pack=joint(chest,-.069,.295,.151);
  pack.rotation.z=.48;
  pack.rotation.x=.15;
  sleeve(pack,m.leather,0,.553,.061,.062);
  for(const y of [-.27,-.19,.18,.272])sleeve(pack,m.dark,y,.032,.066,.065);
  for(const y of [-.268,.275])sleeve(pack,m.brass,y,.011,.067,.066);
  for(let i=0;i<6;i++){
    const a=i*tau/6, end=.483+.054*cos(i*2.37);
    const arrow=joint(pack,.036*sin(a),.238,.042*cos(a));
    arrow.rotation.z=-.126*sin(a);
    arrow.rotation.x=.14*cos(a);
    sleeve(arrow,m.cord,(end-.238)*.5,end-.238,.0035,.0035);
    for(const s of [-1,1]) {
      const f=oval(arrow,i%2?m.ruby:m.silver,[s*.007,end-.303,0],[.009,.055,.004],-.07*s);
      f.rotation.y=a*.31;
    }
  }
}

function clothes(limb,skin,m) {
  const {side:s,shoulder,elbow,wrist,hip,knee,foot}=limb;
  skin(m.skin,[
    [-.564,.031,.031],[-.445,.042,.04],[-.369,.058,.058,-.004],
    [-.312,.047,.047],[-.274,.046,.049],[-.165,.061,.063,.005],
    [-.077,.063,.069],[-.002,.078,.08,0,-s*.022],[.05,.049,.035,0,-s*.04]
  ],shoulder,elbow,-.237,-.375);
  // Asymmetric spaulders made from inset layered shells. Straps leave
  // part of the upper arm uncovered and avoid hiding the elbow motion.
  const pad=joint(shoulder,s*.014,.009,0);
  pad.rotation.z=s*.236;
  if(s===-1) {
    for(let i=0;i<3;i++) {
      const r=.098+i*.003, y=i*.039-.07;
      sleeve(pad,m.iron,y,.042,r,r*1.048);
      sleeve(pad,m.silver,y-.017,.009,r+.004,r*1.08);
    }
    oval(pad,m.iron,[0,.033,0],[.109,.085,.112]);
    for(let i=-2;i<=2;i++) oval(pad,m.brass,
      [.105*sin(i*.48),-.023,.105*cos(i*.48)],[.008,.008,.008]);
  } else {
    oval(pad,m.dark,[0,.011,0],[.101,.086,.103]);
    sleeve(pad,m.leather,-.019,.046,.093,.106);
    sleeve(pad,m.brass,-.038,.008,.098,.105);
  }
  sleeve(shoulder,m.leather,-.179,.029,.066,.069);
  sleeve(shoulder,m.brass,-.188,.006,.068,.071);
  sleeve(elbow,m.dark,-.156,.18,.053,.056);
  oval(elbow,m.leather,[.026*s,-.115,0],[.04,.118,.062],-.11*s);
  for(const y of [-.061,-.121,-.204]) sleeve(elbow,m.leather,y,.024,.061,.066);
  tube(elbow,m.iron,[[.058*s,-.044,.0],[.059*s,-.119,.0],[.046*s,-.228,0]],.016);
  sleeve(elbow,m.silver,-.226,.016,.052,.053);
  // Individual gloved fingers curl into a relaxed running grip.
  oval(wrist,m.dark,[0,-.051,0],[.038,.068,.05]);
  for(let i=0;i<4;i++){
    const z=.033-i*.022, y=-.083+.006*Math.abs(i-2);
    oval(wrist,m.leather,[-.017*s,y,z],[.021,.041,.013],-.54*s);
  }
  oval(wrist,m.leather,[-.031*s,-.052,-.038],[.017,.042,.021],.32*s);
  skin(m.fabric,[
    [-.93,.053,.058],[-.722,.077,.072,.017],[-.543,.077,.081,.008],
    [-.497,.073,.078,-.005],[-.461,.071,.078,-.007],[-.39,.076,.078,-.003],
    [-.286,.083,.097,-.005],[-.144,.097,.117,.002],[-.038,.1,.12,.012],
    [.035,.073,.084,0,-s*.022]
  ],hip,knee,-.399,-.56);
  // High boots. The upper cuff moves with the calf, the foot follows
  // the local ground tangent independently during the planted interval.
  mesh(knee,contour([[-.47,.052,.065],[-.399,.057,.06],[-.304,.067,.073,.008],
    [-.213,.084,.094,.017],[-.139,.092,.099,.018],[-.071,.088,.089,.006]],22),m.dark);
  sleeve(knee,m.leather,-.092,.064,.095,.104,.012);
  sleeve(knee,m.brass,-.065,.009,.097,.105,.012);
  for(const y of [-.163,-.231,-.371,-.414]) {
    const r=y>-.31 ? .091 : .064;
    sleeve(knee,m.leather,y,.025,r,r+.005,.01);
    bar(knee,m.brass,[s*r,y,0],[.01,.024,.037]);
  }
  oval(knee,m.iron,[0,-.111,-.071],[.069,.128,.029]);
  oval(knee,m.leather,[0,.004,-.068],[.067,.062,.026]);
  mesh(foot,contour([[-.101,.08,.149,-.062],[-.065,.079,.158,-.071],[-.034,.074,.127,-.045],
    [.016,.064,.086,.004],[.093,.063,.067,.012]],24),m.dark);
  const sole=mesh(foot,contour([[-.119,.081,.151,-.062],[-.103,.083,.159,-.066],
    [-.091,.081,.153,-.067]],24),m.sole);
  sole.name='boot sole';
  limb.support=sole.geometry.attributes.position;
  oval(foot,m.leather,[0,-.079,-.168],[.066,.035,.067]);
  sleeve(foot,m.leather,.041,.024,.069,.081,.004);
  if(s===1) {
    sleeve(hip,m.leather,-.26,.037,.092,.112);
    sleeve(hip,m.dark,-.211,.035,.097,.12);
    bar(hip,m.brass,[s*.094,-.25,.004],[.018,.034,.046]);
  }
}

// Batch rigid gear by its nearest bone and material. This preserves the
// exact neutral transforms without submitting one draw per strap or rivet.
function combineEquipment(bones) {
  for(const bone of bones) {
    const groups=new Map();
    function collect(node) {
      for(const o of node.children) {
        if(o.isBone)continue;
        if(o.isMesh) {
          if(!groups.has(o.material))groups.set(o.material,[]);
          groups.get(o.material).push(o);
        } else collect(o);
      }
    }
    collect(bone);
    const transform=bone.matrixWorld.clone().invert();
    for(const [mat,group] of groups) {
      if(group.length<2) continue;
      const parts=group.map(o=>{
        const geo=o.geometry;
        geo.deleteAttribute('uv');
        geo.applyMatrix4(new T.Matrix4().multiplyMatrices(transform,o.matrixWorld));
        o.removeFromParent();
        return geo;
      });
      mesh(bone,mergeGeometries(parts),mat);
      parts.forEach(g=>g.dispose());
    }
  }
}

// A forward pole keeps the knee flexing toward the trail, even when the
// heel rises behind the hips. Clamp reach instead of stretching bones.
function solveLeg({hip,knee,foot},target,rotation,swing) {
  const direction=target.sub(hip.position);
  const d=softLimit(Math.max(.14,direction.length()),reach,swing*.062);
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
  foot.quaternion.copy(knee.quaternion).invert().multiply(inv).multiply(rotation);
}

// Swing phases are normalized within the non-contact part of the gait.
// Forward reach, height and foot pitch follow through heel recovery,
// knee lift, extension and landing. The stance uses a world-space plant.
const swingKnots = [
  [0,-.46,.0,.0],[.14,-.714,.249,-.77],[.292,-.531,.43,-1.19],
  [.55,.002,.305,-.72],[.76,.548,.171,-.15],[.908,.618,.069,.123],[1,.46,0,0]
];
function swing(u) {
  let n=1;
  while(n<swingKnots.length-1 && u>swingKnots[n][0]) ++n;
  const a=swingKnots[n-1], b=swingKnots[n], d=b[0]-a[0];
  const prev=swingKnots[Math.max(n-2,0)], next=swingKnots[Math.min(n+1,swingKnots.length-1)];
  const t=clamp((u-a[0])/d), h=smooth(t);
  // Ease the pitch into and out of a planted boot with zero angular
  // velocity. Keep the lift rate for clearing the ground at push-off.
  return [1,2,3].map(i=>{
    const start=prev===a&&i===3?0:(b[i]-prev[i])/(b[0]-prev[0]);
    const end=next===b&&i===3?0:(next[i]-a[i])/(next[0]-a[0]);
    return mix(a[i],b[i],h)+t*(1-t)*d*((1-t)*start-t*end);
  });
}

// Freeze the boot's bearing as well as its ankle during stance. Fit
// heel-to-toe pitch and cross-slope roll in that fixed frame. The ankle
// is then raised only enough for the actual sole to clear the rendered
// triangles, even on a break in the slope or when settling into idle.
function fitBoot(ground,support,x,z,bearing,heading,pitch,landing) {
  const co=cos(bearing),si=sin(bearing);
  const sample=(out,forward)=>ground.height(x+out*co+forward*si,z+out*si-forward*co);
  const grade=(sample(0,.18)-sample(0,-.07))/.25;
  const bank=(sample(.078,.045)-sample(-.078,.045))/.156;
  const tilt=pitch+landing*clamp(Math.atan(grade),-.54,.54);
  const roll=landing*clamp(Math.atan(bank*cos(tilt)),-.48,.48);
  const rotation=new T.Quaternion().setFromEuler(new T.Euler(tilt,-bearing,roll,'YXZ'));
  const pt=vec();
  const height=ground.height(x,z)+.124;
  // A small clearance avoids coplanar faces without adding height to
  // the airborne foot. Support coordinates are local to the foot bone.
  let floor=-Infinity;
  for(let i=0;i<support.count;i++) {
    pt.fromBufferAttribute(support,i).applyQuaternion(rotation);
    floor=Math.max(floor,ground.height(x+pt.x,z+pt.z)-pt.y);
  }
  rotation.premultiply(new T.Quaternion().setFromAxisAngle(up,heading));
  return {rotation,height,floor:floor+.002};
}

// Account for the height available at the next strike and push-off.
// A grade can exhaust leg reach at either edge of contact. Waiting for
// that frame would yank the hips down. Spread each necessary reduction
// over the surrounding half stride, looking up poses by distance alone.
function anticipate(path,ground,s,side,stride,contact) {
  const shift=side===1?.5:0;
  const center=(Math.round(s/stride-shift)+shift)*stride;
  const half=stride*contact*.5, span=stride*.25;
  if(Math.abs(s-center)>=half+span)return 0;
  const step=path.byDistance(center);
  const fx=step.x+side*.094*cos(step.h),fz=step.z+side*.094*sin(step.h);
  const footY=ground.height(fx,fz)+.124;
  let adjustment=0;
  for(const sign of [-1,1]){
    const end=center+half*sign;
    const w=1-Math.abs(s-end)/span;
    if(w<=0)continue;
    const p=path.byDistance(end);
    const lateral=side*.091+.019*cos(tau*end/stride);
    const dx=fx-p.x-lateral*cos(p.h),dz=fz-p.z-lateral*sin(p.h);
    const available=footY-ground.height(p.x,p.z)+Math.sqrt(Math.max(0,reach**2-dx*dx-dz*dz));
    // Keep a little flex in reserve. Fine adjustments use the actual
    // planted sole after rotation. Flat stretches need no correction.
    adjustment+=smooth(w)*clamp(available-.925,-.128,0);
  }
  return adjustment;
}

export function runner(scene) {
  const root=joint(scene), rig=skeleton(root), m=palette();
  const {pelvis,chest,head,limbs,locks}=rig;
  outfit(rig,m);
  face(rig,m);
  gear(chest,m);
  limbs.forEach(l=>clothes(l,rig.skin,m));
  root.updateMatrixWorld(true);
  combineEquipment(rig.bones);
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
    let lift=mix(1.057+.0035*cos(3.1*time),.903-.032*dip,run);
    const correction=run*(anticipate(path,ground,s,-1,stride,contact)+
      anticipate(path,ground,s,1,stride,contact));
    lift+=correction;
    const targets=[];
    const co=cos(h), si=sin(h);
    root.position.set(x,surface,z);
    root.rotation.y=-h;
    pelvis.position.set(.019*run*cos(cycle),0,0);
    chest.rotation.set(-run*(.211+.021*dip)-.018,-.155*drive*run,
                       .029*run*cos(cycle)-.057*turning*run);
    head.rotation.set(.128*run,.115*drive*run-.069*turning,.044*turning*run);
    locks[0].rotation.set(-.003-run*(.52+.153*sin(cycle*2-.32)),0,run*.165*drive);
    locks[1].rotation.set(-.026-run*(.33+.246*cos(2*cycle))+.044*cos(time*3),0,run*.21*cos(cycle));
    for (const limb of limbs) {
      const {side,shoulder,elbow}=limb;
      const ph=(phase+(side===1 ? .5 : 0))%1;
      const pump=sin((ph-contact*.5)*tau);
      shoulder.rotation.set(mix(-.139,-.217+.907*pump,run),side*.105,side*(.149+.067*run));
      elbow.rotation.set(mix(.282,1.193+.173*pump,run),side*.17,-side*.058);
      limb.wrist.rotation.set(.046*run,side*.188,-side*.084);
      let forward, rise, pitch, across=side*.094, bearing=h;
      // Carry the actual contact point a little way into either end of
      // swing. A constant local stride would snap sideways on a tight bend.
      const u=clamp((ph-contact)/(1-contact));
      [forward,rise,pitch]=ph<=contact?[0,0,0]:swing(u);
      const planted=1-smooth(clamp(Math.min(u,1-u)/.16));
      if (planted>0) {
        const offset=contact*.5-ph+(u>.5?1:0);
        const footfall=path.byDistance(s+offset*stride);
        bearing=mix(h,footfall.h,planted*run);
        const dx=footfall.x-x+side*.094*cos(footfall.h);
        const dz=footfall.z-z+side*.094*sin(footfall.h);
        across=mix(across,dx*co+dz*si,planted);
        forward=mix(forward,dx*si-dz*co,planted);
      }
      across=mix(side*.124,across,run);
      forward=mix(side*.055,forward,run);
      const worldX=x+across*co+forward*si, worldZ=z+across*si-forward*co;
      const landing=1-smooth(clamp(rise/.15))*run;
      const pivot=Math.abs(turning)*.024*(1-run)*Math.max(0,side*cos(time*16));
      const boot=fitBoot(ground,limb.support,worldX,worldZ,bearing,h,pitch*run,landing);
      // Through recovery the swinging foot follows the hips more than
      // the ground below it. Following a descending surface all the way
      // through the stride would drive the trailing knee up too sharply.
      const airborne=smooth(clamp(rise/.255))*run;
      const carry=airborne*(.67*correction+.7*(surface+.124-boot.height));
      const height=Math.max(boot.floor,boot.height+run*rise+pivot+carry);
      const target=vec(across-pelvis.position.x,height-surface,-forward);
      targets.push({limb,target,rotation:boot.rotation,swing:1-landing});
      // Find the tallest possible pelvis common to both feet. Uphill
      // push-off and downhill landing can otherwise pull a planted boot
      // out of position when the solver hits its fixed reach. Keep
      // recovery free to bend, and ease the constraint into swing.
      const horizontalSq=(target.x-limb.hip.position.x)**2+forward**2;
      const ceiling=target.y+Math.sqrt(Math.max(0,reach**2-horizontalSq));
      const relief=Math.min(.32,2.15*rise)*run;
      lift=softLimit(lift,ceiling+relief,.045);
    }
    pelvis.position.y=lift;
    for(const {limb,target,rotation,swing} of targets) {
      target.y-=lift;
      solveLeg(limb,target,rotation,swing);
    }
    return {...p,speed,y:surface};
  };
}
