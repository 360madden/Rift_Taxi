/* Long offline guide suggestions for the editor's pinned two-unit terrain.
 * suggestLongDetour(a,b,features,ground) returns interior XYZ guides only.
 * It never changes a user point or certifies steering or collision. The
 * desktop rehearsal must independently check the entire saved route.
 * No DOM, files, network, game or clock access.
 */
(() => {
  "use strict";
  const none = reason => ({points:[], reason});
  const valid = n => Number.isFinite(n) && Math.abs(n)<=1e6;
  const point = p => Array.isArray(p) && p.length===3 && valid(p[0]) && valid(p[1]) && valid(p[2]);
  const distance = (p,q) => Math.hypot(p.x-q.x,p.z-q.z);
  const LIMIT = Symbol("bounded search");

  // Push new priorities in place of decrease-key. A settled node never
  // reopens and any superseded entries are ignored on removal.
  function frontier() {
    const heap=[];
    function push(node,score) {
      let i=heap.length;
      while(i){
        const parent=(i-1)>>1;
        if(heap[parent].score<=score)break;
        heap[i]=heap[parent]; i=parent;
      }
      heap[i]={node,score};
    }
    function pop() {
      while(heap.length){
        const first=heap[0], tail=heap.pop();
        if(heap.length){
          let i=0;
          while(2*i+1<heap.length){
            let child=2*i+1;
            if(child+1<heap.length&&heap[child+1].score<heap[child].score)child++;
            if(heap[child].score>=tail.score)break;
            heap[i]=heap[child]; i=child;
          }
          heap[i]=tail;
        }
        if(!first.node.closed)return first.node;
      }
      return null;
    }
    return {push,pop};
  }

  function plan(a,b,features,ground) {
    if(!point(a)||!point(b)||typeof ground!=="function")return none("Set both endpoint heights to terrain first.");
    const length=Math.hypot(a[0]-b[0],a[2]-b[2]);
    if(length<1||length>512)return none("Choose a leg between 1 and 512 units long.");

    // Limit the area to these two endpoints and a local margin. Keep the
    // lattice on world grid lines. Even a diagonal crosses its terrain cell
    // split only at a lattice vertex or at the exact edge midpoint.
    const step=length<=96?1:2, margin=Math.min(64,24+length/6);
    const x0=step*Math.floor((Math.min(a[0],b[0])-margin)/step);
    const z0=step*Math.floor((Math.min(a[2],b[2])-margin)/step);
    const cols=Math.ceil((Math.max(a[0],b[0])+margin-x0)/step)+1;
    const rows=Math.ceil((Math.max(a[2],b[2])+margin-z0)/step)+1;
    const maxLength=Math.min(2*length+64,length+256);
    const precise=typeof ground.precise==="function"?ground.precise:ground;
    // Bound terrain queries, spatial tests and expansions independently.
    let calls=96000,work=2500000,visits=8000;
    function height(x,z,get=precise){
      if(--calls<0)throw LIMIT;
      if(!valid(x)||!valid(z))return null;
      const y=get(x,z);
      return valid(y)?y:null;
    }

    // Project only the same blockers as route review, retaining a walking
    // margin. Cap both polygon size and bucket copies for large overlapping
    // outlines. Whole tree crowns are display hints, never solid trunks.
    const pad=1.2, buckets=new Map(), stride=Math.ceil(cols*step/8)+1;
    if(features?.length>512&&globalThis.TaxiFootprints)
      features=TaxiFootprints.near(features,[x0,z0],[x0+(cols-1)*step,z0+(rows-1)*step],pad);
    if(!Array.isArray(features)||features.length>4096)return none("Check the footprint layer first.");
    let vertices=24000,copies=65536;
    for(const f of features){
      if(!f)throw LIMIT;
      if(!["rock","building","bound","trunk","bridge"].includes(f.kind)&&
         !(f.kind==="other"&&typeof f.name==="string"&&/^fence\b/i.test(f.name)))continue;
      const poly=f.polygon;
      if(!Array.isArray(poly)||poly.length<3||(vertices-=poly.length)<0)throw LIMIT;
      let left=Infinity,right=-Infinity,top=Infinity,bottom=-Infinity;
      for(const p of poly){
        if(!Array.isArray(p)||!valid(p[0])||!valid(p[1]))throw LIMIT;
        left=Math.min(left,p[0]-pad);right=Math.max(right,p[0]+pad);
        top=Math.min(top,p[1]-pad);bottom=Math.max(bottom,p[1]+pad);
      }
      const shape={poly,left,right,top,bottom};
      const imin=Math.max(0,Math.floor((left-x0)/8)), imax=Math.min(stride-1,Math.floor((right-x0)/8));
      const jmin=Math.max(0,Math.floor((top-z0)/8)), jmax=Math.min(Math.floor(rows*step/8),Math.floor((bottom-z0)/8));
      for(let j=jmin;j<=jmax;j++)for(let i=imin;i<=imax;i++){
        if(--copies<0)throw LIMIT;
        const key=j*stride+i;
        if(!buckets.has(key))buckets.set(key,[]);
        buckets.get(key).push(shape);
      }
    }
    function clear(x,z){
      const bucket=buckets.get(Math.floor((z-z0)/8)*stride+Math.floor((x-x0)/8));
      if(!bucket)return true;
      if((work-=bucket.length)<0)throw LIMIT;
      for(const f of bucket){
        if(x<f.left||x>f.right||z<f.top||z>f.bottom)continue;
        if((work-=f.poly.length)<0)throw LIMIT;
        // Preserve the short planner's 0.6 minimum at the user's points.
        const r=Math.min(pad,.6+.2*Math.min(Math.hypot(x-a[0],z-a[2]),Math.hypot(x-b[0],z-b[2])));
        let inside=false, prev=f.poly.at(-1);
        for(const next of f.poly){
          const u=x-prev[0],v=z-prev[1],dx=next[0]-prev[0],dz=next[1]-prev[1];
          const t=Math.max(0,Math.min(1,(u*dx+v*dz)/(dx*dx+dz*dz||1)));
          if((u-t*dx)**2+(v-t*dz)**2<=r*r)return false;
          if((prev[1]>z)!==(next[1]>z)&&u<v*dx/dz)inside=!inside;
          prev=next;
        }
        if(inside)return false;
      }
      return true;
    }

    function endpoint(xyz){
      const [x,y,z]=xyz,h=height(x,z),display=height(x,z,ground);
      if(h===null||display===null||Math.abs(h-y)>.01||Math.abs(display-y)>.01||!clear(x,z))return null;
      return {x,z,h,xyz,display,cost:0};
    }
    const start=endpoint(a),end=endpoint(b);
    if(!start||!end)return none("Use terrain heights and keep endpoints clear of mapped footprints.");
    function shown(p){return p.xyz??=[p.x,height(p.x,p.z,ground),p.z]}

    // Recheck connectors and every shortcut on the actual terrain. Split
    // at all grid lines and both possible diagonals. Test the open interval
    // as well as its ends so even a tiny clip of an unknown cell is refused.
    function visible(p,q){
      const span=distance(p,q),dx=q.x-p.x,dz=q.z-p.z;
      if(span<1e-5||Math.abs(q.h-p.h)>.5*span)return false;
      const count=2*Math.ceil(span), first=shown(p)[1], last=shown(q)[1];
      if(first===null||last===null||Math.abs(first-p.h)>.01||Math.abs(last-q.h)>.01)return false;
      let y=p.display??first, px=p.x, pz=p.z;
      for(let i=1;i<=count;i++){
        const x=i===count?q.x:p.x+dx*(i/count),z=i===count?q.z:p.z+dz*(i/count);
        if(i<count&&!clear(x,z))return false;
        const h=i===count?(q.display??last):height(x,z,ground);
        const rise=.5*Math.hypot(x-px,z-pz);
        if(h===null||Math.abs(h-y)>rise||(i===1&&Math.abs(h-first)>rise)||
            (i===count&&Math.abs(last-y)>rise))return false;
        y=h;px=x;pz=z;
      }
      const cuts=new Set([1]);
      for(const [value,delta] of [[p.x,dx],[p.z,dz],[p.x+p.z,dx+dz],[p.x-p.z,dx-dz]]){
        if(!delta)continue;
        const lo=Math.floor(Math.min(value,value+delta)/2)+1,hi=Math.ceil(Math.max(value,value+delta)/2);
        for(let i=lo;i<hi;i++){
          const t=(2*i-value)/delta;
          if(t>0&&t<1)cuts.add(t);
        }
      }
      let prev=0;
      y=p.h;
      for(const t of [...cuts].sort((a,b)=>a-b)){
        const middle=(prev+t)/2;
        const mid=height(p.x+middle*dx,p.z+middle*dz);
        const h=t===1?q.h:height(p.x+t*dx,p.z+t*dz);
        if(mid===null||h===null)return false;
        const rounding=8*Number.EPSILON*Math.max(1,Math.abs(y),Math.abs(mid),Math.abs(h));
        if(Math.max(Math.abs(mid-y),Math.abs(h-mid))>.25*span*(t-prev)+rounding)return false;
        y=h;prev=t;
      }
      return true;
    }
    if(visible(start,end))return none("The direct leg is already clear in this map review.");

    const nodes=new Array(cols*rows), open=frontier();
    function at(i,j){
      if(i<0||j<0||i>=cols||j>=rows)return null;
      const k=j*cols+i;
      if(nodes[k]===undefined){
        const x=x0+i*step,z=z0+j*step,h=height(x,z);
        nodes[k]=h!==null&&clear(x,z)?{i,j,x,z,h,cost:Infinity}:null;
      }
      return nodes[k];
    }
    // An aligned adjacent edge needs only its half-way terrain split.
    // Sample the actual line at most 0.5 units apart around thin objects.
    function edge(p,q,d){
      if(Math.abs(p.h-q.h)>.5*d)return Infinity;
      const mid=height((p.x+q.x)/2,(p.z+q.z)/2);
      if(mid===null)return Infinity;
      const grade=2*Math.max(Math.abs(mid-p.h),Math.abs(q.h-mid))/d;
      if(grade>.5)return Infinity;
      const n=Math.ceil(2*d);
      for(let i=1;i<n;i++)if(!clear(p.x+(q.x-p.x)*i/n,p.z+(q.z-p.z)*i/n))return Infinity;
      return d*(1+grade*grade);
    }
    // A bounded weighted A* prioritizes forward progress on long trips.
    // Penalize steep edges and frequent changes of direction, keeping the
    // actual path length independent of these search preferences.
    function offer(q,p,d,cost){
      const left=distance(q,end),length=(p.length||0)+d;
      if(length+left>maxLength||cost>=q.cost)return;
      q.prev=p;q.length=length;q.cost=cost;
      open.push(q,cost+1.13*left);
    }
    const u=Math.round((start.x-x0)/step), v=Math.round((start.z-z0)/step);
    for(let i=u-2;i<=u+2;i++)for(let j=v-2;j<=v+2;j++){
      const q=at(i,j);
      if(!q)continue;
      const d=distance(start,q);
      if(d===0||visible(start,q))offer(q,start,d,d);
    }
    let path=null;
    for(let p=open.pop();p;p=open.pop()){
      if(--visits<0)throw LIMIT;
      p.closed=true;
      const d=distance(p,end);
      if(d<=step*2.5&&(d===0||visible(p,end))){
        path=[end];
        for(let q=p;q!==start;q=q.prev)
          if(distance(q,start)>=1e-5&&distance(q,end)>=1e-5)path.push(q);
        path.push(start);path.reverse();break;
      }
      for(let i=p.i-1;i<=p.i+1;i++)for(let j=p.j-1;j<=p.j+1;j++){
        const q=at(i,j);
        if(!q||q.closed)continue;
        const span=distance(p,q);
        if(p.cost+span>=q.cost)continue;
        const bend=p.prev===start||p.x-p.prev.x===q.x-p.x&&p.z-p.prev.z===q.z-p.z?0:.25;
        offer(q,p,span,p.cost+edge(p,q,span)+bend);
      }
    }
    if(!path)return none("No local path met the footprint, coverage and 50% grade limits.");

    // Exponential lookahead and a short binary refinement avoid rescanning
    // the whole remaining route for every corner. No unchecked leg survives.
    const points=[];
    for(let i=0;i<path.length-1;){
      let last=i,next=i+1;
      for(;;){
        if(!visible(path[i],path[next]))break;
        last=next;
        if(last===path.length-1)break;
        next=Math.min(path.length-1,i+2*(last-i));
      }
      while(next>last+1){
        const mid=(next+last)>>1;
        if(visible(path[i],path[mid]))last=mid;
        else next=mid;
      }
      if(last===i||(points.length>=64&&last<path.length-1))return none("Try a shorter leg with a clear intermediate point.");
      if(last<path.length-1)points.push(shown(path[last]));
      i=last;
    }
    return {points,reason:"Review the proposed guides and rehearse the full route."};
  }

  globalThis.suggestLongDetour = function suggestLongDetour(a,b,features,ground){
    try{return plan(a,b,features,ground)}
    catch(error){
      if(error!==LIMIT)throw error;
      return none("Map search limit reached. Split this leg at a clear point.");
    }
  };
})();
