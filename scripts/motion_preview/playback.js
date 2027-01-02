// Position and camera sampling for local playback. These helpers use
// track time in seconds, heading in radians, and cumulative horizontal
// distance. No state depends on frame rate, panel order or seek history.
const clamp = (x,a,b)=>Math.min(b,Math.max(a,x));

export function trajectory(track) {
  // Angle unwrap and a cumulative horizontal odometer. Interpolation
  // cannot advance a stationary sample. Distinct, repeated positions are
  // important here as visible evidence of pauses in the old approach.
  const list=[];
  for (const [t,x,y,z,bearing] of track.rows) {
    const last=list.at(-1);
    const dh=last ? bearing-last.h : 0;
    const h=last ? last.h+Math.atan2(Math.sin(dh),Math.cos(dh)) : bearing;
    const s=last ? last.s+Math.hypot(x-last.x,z-last.z) : 0;
    list.push({t,x,y,z,h,s});
  }
  function interpolate(key,u) {
    if (u<=list[0][key]) return list[0];
    if (u>=list.at(-1)[key]) return list.at(-1);
    let left=0, right=list.length-1;
    while (right-left>1) {
      const mid=(left+right)>>1;
      if (list[mid][key]<=u) left=mid;
      else right=mid;
    }
    const a=list[left], b=list[right], part=(u-a[key])/(b[key]-a[key]);
    const read = k=>a[k]+(b[k]-a[k])*part;
    return {t:read('t'),x:read('x'),y:read('y'),z:read('z'),h:read('h'),s:read('s')};
  }
  return {sample:t=>interpolate('t',t),byDistance:s=>interpolate('s',s),...track};
}

// Shorten the camera arm where its line of sight passes through solid
// scenery. A gradual lateral falloff keeps entering a turn from producing
// a hard change of distance. Recompute from the sample on every seek.
function clearance(terrain,{x,y,z},a,distance) {
  const dx=-Math.sin(a), dz=Math.cos(a);
  let result=distance;
  for(const obstacle of terrain.obstacles) {
    const u=obstacle.x-x, v=obstacle.z-z;
    const along=u*dx+v*dz;
    const radius=obstacle.radius+.17;
    // An off-axis obstacle can project onto the arm while still being
    // farther than its end. The nearest point on its circle gives a
    // continuous lower bound on the unobstructed camera distance.
    if(along<=0 || along-radius>=distance || obstacle.top<y+.52)continue;
    const stop=Math.hypot(u,v)-radius;
    if(stop>=distance)continue;
    const across=Math.abs(u*dz-v*dx);
    const w=clamp(1-(across-radius)/2.3,0,1);
    result=Math.min(result,distance-(distance-stop)*w*w*(3-2*w));
  }
  return clamp(result,Math.min(3.98,distance),distance);
}

// Follow the subject with a smoothed camera bearing. Steering and foot
// placement always consume the original track, including its pauses.
export function follow(camera,path,sec,terrain,subject,{aspect,view,split,rotate,zoom}) {
  const {x,y,z}=subject;
  // A weighted circular mean follows a sharp turn without whirling
  // around when a bearing crosses the +/-pi boundary. This filter never
  // feeds the player trajectory or steering decisions.
  let cos=0,sin=0;
  for(let k=-7;k<=7;k++) {
    const w=8-Math.abs(k);
    const heading=path.sample(sec-.10+k*.088).h;
    cos+=w*Math.cos(heading);
    sin+=w*Math.sin(heading);
  }
  const h=Math.atan2(sin,cos);
  const side=view==='side', top=view==='trail', wide=view==='chase';
  const a=(side?Math.PI*.48:top?0:h)+rotate;
  const viewScale=clamp(.97/Math.max(.3,aspect),1,wide?1.24:1.37);
  const chase=split?7.85:10.55;
  const requested=(top?5.6:side?5.27:wide?chase:5.32)*zoom*viewScale;
  const dist=top?requested:clearance(terrain,subject,a,requested);
  const cx=x-Math.sin(a)*dist,cz=z+Math.cos(a)*dist;
  const above=top?14*zoom:side?1.56:wide?1.57+.19*dist:2.26;
  camera.fov=top?51:side?36:wide?47:38;
  camera.aspect=aspect;
  camera.updateProjectionMatrix();
  camera.position.set(cx,Math.max(y+above,terrain.height(cx,cz)+.87),cz);
  // Ease the aiming point back to the torso in close quarters. Avoid
  // losing the feet at minimum zoom, especially in a side-on orbit.
  const room=clamp((dist-3.9)/3.2,0,1);
  const lead=top ? .8 : side ? .18*room : wide ? 2.62*room : .38*room;
  const aim=top ? .5 : wide ? 1+.58*room : .965+.11*room;
  camera.lookAt(x+Math.sin(h)*lead,y+aim,z-Math.cos(h)*lead);
}
