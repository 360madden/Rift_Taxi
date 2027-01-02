/*
 * Offline XZ review for a plotted list of route points and planner features.
 * routeReview reports at most one footprint per leg. These outlines may span
 * open air or the wrong floor. Neither a crossing nor an empty list decides
 * collision, clearance or movement. No DOM, file or runtime dependencies.
 */
(() => {
  "use strict";

  // The whole atlas is immutable for one editor session. Keep *source*
  // feature order for tied crossings, independently of tile and pan order.
  // A WeakMap lets a closed view release its index with the feature array.
  const cache=new WeakMap(), cell=n=>Math.floor(n/32);
  const finite=n=>Number.isFinite(n)&&Math.abs(n)<=1e6;
  function prepare(features){
    if(features.length>100000)return null;
    const buckets=new Map(),wide=[],bounds=[];
    let vertices=2000000,copies=500000;
    for(const [index,f] of features.entries()){
      const poly=f?.polygon;
      if(!Array.isArray(poly)||poly.length<3||poly.length>10000||(vertices-=poly.length)<0)return null;
      let x0=Infinity,x1=-Infinity,z0=Infinity,z1=-Infinity;
      for(const p of poly){
        if(!Array.isArray(p)||p.length!==2||!finite(p[0])||!finite(p[1]))return null;
        x0=Math.min(x0,p[0]);x1=Math.max(x1,p[0]);
        z0=Math.min(z0,p[1]);z1=Math.max(z1,p[1]);
      }
      bounds.push({x0,x1,z0,z1});
      const a=cell(x0),b=cell(x1),c=cell(z0),d=cell(z1);
      // A huge outline belongs in the overflow list once. Do not allocate
      // a world-sized grid or silently discard a shared-edge obstacle.
      if((b-a+1)*(d-c+1)>64){wide.push(index);continue}
      for(let i=a;i<=b;i++)for(let j=c;j<=d;j++){
        if(--copies<0)return null;
        const key=i*65536+j;
        if(!buckets.has(key))buckets.set(key,[]);
        buckets.get(key).push(index);
      }
    }
    return {buckets,wide,bounds};
  }

  // Return all features touching a padded XZ rectangle, or null if the
  // layer cannot be checked. Detours apply their existing work limits
  // *after* this query, so remote zones cannot consume the local budget.
  function near(features,a,b,pad=0){
    if(!Array.isArray(features)||!a||!b||![a[0],a[1],b[0],b[1],pad].every(finite)||pad<0)return null;
    if(!cache.has(features))cache.set(features,prepare(features));
    const index=cache.get(features);
    if(!index||index.bounds.length!==features.length)return null;
    const {buckets,wide,bounds}=index;
    const x0=Math.min(a[0],b[0])-pad,x1=Math.max(a[0],b[0])+pad;
    const z0=Math.min(a[1],b[1])-pad,z1=Math.max(a[1],b[1])+pad;
    const overlaps=({x0:l,x1:r,z0:t,z1:u})=>l<=x1&&r>=x0&&t<=z1&&u>=z0;
    const i0=cell(x0),i1=cell(x1),j0=cell(z0),j1=cell(z1);
    // For world overviews a single linear scan is cheaper and bounded.
    if((i1-i0+1)*(j1-j0+1)>2048)
      return features.filter((_,i)=>overlaps(bounds[i]));
    const found=new Set(wide);
    for(let i=i0;i<=i1;i++)for(let j=j0;j<=j1;j++){
      const bucket=buckets.get(i*65536+j);
      if(bucket)for(const k of bucket)found.add(k);
    }
    return [...found].filter(k=>overlaps(bounds[k])).sort((a,b)=>a-b).map(i=>features[i]);
  }
  // Preserve the whole XZ warning for bridges, walk-height tree pieces
  // and incomplete bodies. For a surveyed static obstacle require clear
  // vertical separation from the entire actor band. Add .35 to both ends
  // for movement between probes, steering height error and rounding.
  function separated(f,low,high){
    return f.kind!=="bridge"&&f.kind!=="trunk"&&finite(low)&&finite(high)&&low<=high&&
      finite(f.ymin)&&finite(f.ymax)&&f.ymin<=f.ymax&&
      (f.ymax<low+.05-.35||f.ymin>high+2+.35);
  }
  globalThis.TaxiFootprints=Object.freeze({near,separated});

  // Restrict height-aware review to short ground legs with a complete
  // two-unit triangle profile. A straight interpolation between authored
  // Y values would miss the crest of a hill. Intersect the grid and both
  // diagonal families, also sampling each open interval to catch holes.
  // Outside this budget, retain the original projection warning.
  function groundBand(a,b,ground,budget){
    if(!ground?.surveyed||typeof ground.precise!=="function"||
       !finite(a[1])||!finite(b[1])||budget.left<=0)return null;
    const [x,,z]=a,dx=b[0]-x,dz=b[2]-z;
    if(!(Math.hypot(dx,dz)<=64))return null;
    const cuts=new Set([0,1]);
    for(const [v,d] of [[x,dx],[z,dz],[x+z,dx+dz],[x-z,dx-dz]]){
      if(!d)continue;
      for(let k=Math.floor(Math.min(v,v+d)/2)+1;k<Math.ceil(Math.max(v,v+d)/2);k++){
        cuts.add((2*k-v)/d);
      }
    }
    if((budget.left-=2*cuts.size-1)<0)return null;
    let lo=Infinity,hi=-Infinity,last=0;
    for(const t of [...cuts].sort((u,v)=>u-v)){
      for(const u of t===0?[0]:[(last+t)/2,t]){
        const y=ground.precise(x+u*dx,z+u*dz);
        if(!finite(y)||u===0&&Math.abs(y-a[1])>.01||u===1&&Math.abs(y-b[1])>.01)return null;
        lo=Math.min(lo,y);hi=Math.max(hi,y);
      }
      last=t;
    }
    return [lo,hi];
  }

  function outlines(features,limit=12000) {
    const bridges = [], structures = [];
    for (const feature of features) {
      if (!feature || typeof feature.name !== "string" || typeof feature.id !== "string") continue;
      // Some Silverwood fences are tagged "other" alongside decorative
      // plants, props and effects. Only the separate walk-height tree parts
      // are blockers. The full-height envelope may include a broad canopy.
      const {kind, name} = feature;
      if (kind === "bridge") bridges.push(feature);
      else if (kind === "building" || kind === "rock" || kind === "trunk" || kind === "bound" ||
               (kind === "other" && /^fence\b/i.test(name))) structures.push(feature);
    }
    // Separate budgets prevent structures earlier in the layer from
    // consuming the bridge review budget.
    return [bounded(bridges,limit), bounded(structures,limit)];
  }

  function bounded(group,remaining) {
    const shapes = [];
    for (const source of group) {
      const {polygon,name,id}=source;
      if (!Array.isArray(polygon) || polygon.length < 3 || polygon.length > remaining) continue;
      remaining -= polygon.length;
      let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
      for (const p of polygon) {
        if (!Array.isArray(p) || !Number.isFinite(p[0]) || !Number.isFinite(p[1])) {
          left = NaN;
          break;
        }
        left = Math.min(left, p[0]);
        right = Math.max(right, p[0]);
        top = Math.min(top, p[1]);
        bottom = Math.max(bottom, p[1]);
      }
      if (Number.isFinite(left)) shapes.push({polygon, left, right, top, bottom, name, id, source});
    }
    return shapes;
  }

  function entry(a, b, polygon) {
    // Fraction along the closed leg to its first boundary contact. A leg
    // ending inside must cross an edge unless it also starts inside.
    const x = a[0], z = a[2], dx = b[0] - x, dz = b[2] - z;
    const square = dx * dx + dz * dz;
    let inside = false, first = Infinity;
    let p = polygon[polygon.length - 1];
    for (const q of polygon) {
      const u = p[0] - x, v = p[1] - z;
      const ex = q[0] - p[0], ez = q[1] - p[1];
      if ((p[1] > z) !== (q[1] > z) && u - v * ex / ez > 0) inside = !inside;
      const det = dx * ez - dz * ex;
      const side = u * dz - v * dx;
      if (det !== 0) {
        const t = (u * ez - v * ex) / det;
        const edge = side / det;
        if (t >= 0 && t <= 1 && edge >= 0 && edge <= 1) first = Math.min(first, t);
      } else if (side === 0 && square > 0) {
        // Collinear overlap, including a corner or a reversed boundary.
        const t = (u * dx + v * dz) / square;
        const end = t + (ex * dx + ez * dz) / square;
        if (Math.max(t, end) >= 0 && Math.min(t, end) <= 1) {
          first = Math.min(first, Math.max(0, Math.min(t, end)));
        }
      }
      p = q;
    }
    return inside ? 0 : first;
  }

  function earliest(a, b, shapes, ground, budget) {
    const left = Math.min(a[0], b[0]), right = Math.max(a[0], b[0]);
    const top = Math.min(a[2], b[2]), bottom = Math.max(a[2], b[2]);
    let match = null, best = Infinity, band;
    for (const shape of shapes) {
      if (shape.left > right || shape.right < left || shape.top > bottom || shape.bottom < top) continue;
      const t = entry(a, b, shape.polygon);
      if (t < best) {
        if(ground&&shape.source.kind!=="trunk"){
          if(band===undefined)band=groundBand(a,b,ground,budget);
          if(band&&separated(shape.source,...band))continue;
        }
        match = shape;
        best = t;
        if (best === 0) break;
      }
    }
    return match;
  }

  globalThis.routeReview = function routeReview(points, features, ground) {
    const budget={left:12000};
    const local = Array.isArray(features) && features.length>512;
    const small = local ? null : outlines(Array.isArray(features) ? features : []);
    const legs = [];
    let missingHeight = 0, remaining=3000000, incomplete=false;
    for (let i = 0; i < Math.min(points.length, 500); i++) {
      const b = points[i].xyz;
      if (!Number.isFinite(b[1])) missingHeight++;
      if (!i) continue;
      const a = points[i - 1].xyz;
      let groups=small;
      if(local){
        if(remaining<=0){incomplete=true;continue}
        const candidates=near(features,[a[0],a[2]],[b[0],b[2]]);
        if(!candidates){incomplete=true;continue}
        // Do not silently clear an unreviewed leg on a dense world route.
        const count=candidates.reduce((sum,f)=>sum+f.polygon.length,0);
        if((remaining-=count)<0){incomplete=true;continue}
        groups=outlines(candidates,count);
      }
      const [bridges,structures]=groups;
      const bridge = earliest(a, b, bridges);
      const match = bridge || earliest(a, b, structures, ground, budget);
      if (match) legs.push({index: i - 1, kind: bridge ? "bridge" : "footprint",
        name: match.name, id: match.id});
    }
    return incomplete ? {legs,missingHeight,incomplete} : {legs,missingHeight};
  };
})();
