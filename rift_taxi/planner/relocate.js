/*
 * Offline endpoint proposals for one tree-blocked travel leg.
 * suggestRelocations(points, index, features, ground) returns up to four
 * detached XYZ alternatives for review. No route edits, I/O or commands.
 * Recheck the adjacent leg (including any detour) and rehearse the entire
 * route before offering a change. These are local landing checks only.
 */
(() => {
  "use strict";
  const PAD=.6, RADIUS=4;
  const finite=n=>Number.isFinite(n)&&Math.abs(n)<=1e6;
  const distance=(a,b)=>Math.hypot(b[0]-a[0],b[2]-a[2]);

  // Same projected body classes and margin as Find detour. A canopy
  // alone says nothing about a trunk at walking height. Keep only boxes
  // within reach of a candidate, its neighbor, or a bridge crossing.
  function neighborhood(features,a,b){
    if(features?.length>512&&globalThis.TaxiFootprints)
      features=TaxiFootprints.near(features,[a[0],a[2]],[b[0],b[2]],RADIUS+1+PAD);
    if(!Array.isArray(features)||features.length>4096)return;
    const local=[];
    let vertices=24000;
    for(const f of features){
      if(!f||typeof f.kind!=="string")return;
      if(!["bridge","trunk","building","rock","bound"].includes(f.kind)&&
         !(f.kind==="other"&&typeof f.name==="string"&&/^fence\b/i.test(f.name)))continue;
      const poly=f.polygon;
      if(!Array.isArray(poly)||poly.length<3||(vertices-=poly.length)<0)return;
      let l=Infinity,r=-Infinity,t=Infinity,u=-Infinity;
      for(const p of poly){
        if(!Array.isArray(p)||p.length!==2||!finite(p[0])||!finite(p[1]))return;
        l=Math.min(l,p[0]-PAD);r=Math.max(r,p[0]+PAD);
        t=Math.min(t,p[1]-PAD);u=Math.max(u,p[1]+PAD);
      }
      const range=RADIUS+1;
      if(l<=Math.max(a[0]+range,b[0])&&r>=Math.min(a[0]-range,b[0])&&
         t<=Math.max(a[2]+range,b[2])&&u>=Math.min(a[2]-range,b[2]))
        local.push({kind:f.kind,poly,l,r,t,u,source:f});
    }
    return local;
  }

  function touches({poly,l,r,t,u,source},x,z,work,y){
    if(--work.left<0)return true;
    if(x<l||x>r||z<t||z>u)return false;
    if(work.surveyed&&globalThis.TaxiFootprints?.separated(source,y,y))return false;
    if((work.left-=poly.length)<0)return true;
    let inside=false,p=poly.at(-1);
    for(const q of poly){
      const dx=q[0]-p[0],dz=q[1]-p[1],vx=x-p[0],vz=z-p[1];
      const w=Math.max(0,Math.min(1,(vx*dx+vz*dz)/(dx*dx+dz*dz||1)));
      if((vx-w*dx)**2+(vz-w*dz)**2<=PAD*PAD)return true;
      if((p[1]>z)!==(q[1]>z)&&vx<vz*dx/dz)inside=!inside;
      p=q;
    }
    return inside;
  }

  globalThis.suggestRelocations=function(points,index,features,ground){
    if(!Array.isArray(points)||points.length<2||points.length>500||typeof ground!=="function"||
       (index!==0&&index!==points.length-1)||points[index]?.autoY!==true)return [];
    for(const [i,p] of points.entries()){
      if(!p||p.kind!==(i===points.length-1?"destination":"guide")||p.action!=="travel"||
         p.radius!==null||!Array.isArray(p.xyz)||p.xyz.length!==3||
         !finite(p.xyz[0])||!finite(p.xyz[1])||!finite(p.xyz[2]))return [];
    }
    const a=points[index].xyz,b=points[index===0?1:index-1].xyz;
    if(distance(a,b)<1||distance(a,b)>64)return [];
    for(const p of [a,b]){
      const y=ground(p[0],p[2]);
      if(!finite(y)||Math.abs(y-p[1])>.01)return [];
    }
    // Bound repeated footprint tests even for a dense or malformed layer.
    const shapes=neighborhood(features,a,b),work={left:1000000,surveyed:ground.surveyed};
    if(!shapes||shapes.some(f=>touches(f,b[0],b[2],work,b[1])))return [];
    const contacts=new Set(shapes.filter(f=>touches(f,a[0],a[2],work,a[1])));
    if(!contacts.size||[...contacts].some(f=>f.kind!=="trunk"))return [];
    const bridges=shapes.filter(f=>f.kind==="bridge");
    function crossesBridge(p){
      if(!bridges.length)return false;
      const n=Math.ceil(2*distance(p,b));
      for(let i=0;i<=n;i++){
        const x=p[0]+(b[0]-p[0])*i/n,z=p[2]+(b[2]-p[2])*i/n;
        if(bridges.some(f=>touches(f,x,z,work)))return true;
      }
      return false;
    }
    if(crossesBridge(a))return [];

    // Check every two-unit grid edge and triangle diagonal in the short
    // displacement as well as uniform probes. Never bridge missing cells,
    // change floor, or jump across a neighboring body to escape a trunk.
    const terrain=typeof ground.precise==="function"?ground.precise:ground;
    const other=shapes.filter(f=>!contacts.has(f));
    function supported(p,q,avoid){
      const x=p[0],z=p[2],dx=q[0]-x,dz=q[2]-z,span=distance(p,q);
      const cuts=new Set([1]),n=Math.ceil(2*span);
      for(let i=1;i<n;i++)cuts.add(i/n);
      for(const [base,d] of [[x,dx],[z,dz],[x+z,dx+dz],[x-z,dx-dz]]){
        for(let i=Math.floor(Math.min(base,base+d)/2)+1;i<Math.ceil(Math.max(base,base+d)/2);i++)
          cuts.add((2*i-base)/d);
      }
      let last=0,px=x,pz=z,h=terrain(x,z);
      if(!finite(h)||Math.abs(h-p[1])>.01)return false;
      for(const end of [...cuts].sort((a,b)=>a-b)){
        for(const t of [(end+last)/2,end]){
          const u=x+dx*t,v=z+dz*t,y=terrain(u,v);
          if(!finite(y))return false;
          const rounding=8*Number.EPSILON*Math.max(1,Math.abs(y),Math.abs(h));
          if(Math.abs(y-h)>.5*Math.hypot(u-px,v-pz)+rounding||
             avoid.some(f=>touches(f,u,v,work,y)))return false;
          last=t;h=y;px=u;pz=v;
        }
      }
      return true;
    }
    // Half-unit candidates, nearest first. For a tie prefer the side
    // facing the next guide. Leave room between independent alternatives.
    const candidates=[],result=[];
    for(let i=-RADIUS*2;i<=RADIUS*2;i++)for(let j=-RADIUS*2;j<=RADIUS*2;j++){
      const d=i*i+j*j;
      if(d&&d<=4*RADIUS*RADIUS)candidates.push({dx:i/2,dz:j/2,d,toward:i*(b[0]-a[0])+j*(b[2]-a[2])});
    }
    candidates.sort((a,b)=>a.d-b.d||b.toward-a.toward);
    for(const {dx,dz} of candidates){
      if(work.left<=0)break;
      const x=a[0]+dx,z=a[2]+dz;
      if(!finite(x)||!finite(z))continue;
      const q=[x,ground(x,z),z],span=distance(q,b);
      if(!finite(q[1])||span<1||span>64||shapes.some(f=>touches(f,x,z,work,q[1]))||
         result.some(p=>distance(p,q)<.75)||crossesBridge(q))continue;
      const approach=[x+(b[0]-x)/span,null,z+(b[2]-z)/span];
      if(!supported(a,q,other)||!supported(q,approach,shapes))continue;
      result.push(q);
      if(result.length===4)break;
    }
    return result;
  };
})();
