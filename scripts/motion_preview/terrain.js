// Visual-only geometry built around two relative position traces. The
// trail grade follows the profiles where possible. The surrounding hills
// and levelled clearing are invented and never enter any route decision.
const {cos,sin}=Math;
const clamp=(v,lo=0,hi=1)=>Math.max(lo,Math.min(hi,v));
const blend=(lo,hi,v)=>lo+(hi-lo)*v;
function ramp(lo,hi,v) {
  const f=clamp((v-lo)/(hi-lo));
  return f*f*(3-2*f);
}
export function valley({tracks,range}) {
  // Resample the course across the forward axis. Reject perspective or
  // timing dependencies here: orbiting and seeking must never move terrain.
  const start=-22, end=Math.ceil(range)+28, columns=[];
  const last=Math.max(...tracks.map(t=>-t.rows.at(-1)[3]));
  for(let f=start;f<=end;f++) {
    const pair=tracks.map(({rows})=>{
      let best=Infinity, sample;
      for(const r of rows) {
        const d=Math.abs(-r[3]-f);
        if(d<best) { best=d; sample=r; }
      }
      return {x:sample[1],y:sample[2]};
    }).sort((a,b)=>a.x-b.x);
    const [a,b]=pair;
    const k=ramp(last,last+24,f);
    const mid=blend((a.x+b.x)*.5,-1.5+3.3*sin(f*.085),k);
    columns.push([mid,(b.x-a.x)*.5*(1-k),a.x,a.y,b.x,b.y]);
  }
  const line=(f,i=0)=>{
    const t=clamp(f,start,end-.001)-start;
    const j=Math.floor(t);
    return blend(columns[j][i],columns[j+1][i],t-j);
  };
  // Conservative lateral extent for both trajectories over the depth
  // of a rock. This preserves space for the default side camera even
  // where the guide bends sharply or the approaches have separated.
  function extent(side,f,depth) {
    let border=-Infinity;
    for(let t=Math.floor(f-depth);t<=Math.ceil(f+depth);t++)
      border=Math.max(border,line(t)*side+line(t,1));
    return border;
  }
  const center=f=>line(f)+.94*sin(.147*f-.36)+.48*sin(.335*f)-.34;
  const road=(x,z)=>x-center(-z);
  const edge=(x,z)=>Math.abs(road(x,z))-1.55-.34*cos(z*.266)-.15*sin(x*1.74+z*.86);
  function contour(x,z) {
    const f=-z, offset=x-line(f), dist=Math.abs(offset)-line(f,1);
    const a=line(f,2), b=line(f,4);
    const grade=blend(line(f,3),line(f,5),clamp((x-a+.08)/(b-a+.16)));
    const sweep=Math.hypot(x,Math.max(0,-16-f,f-range-20));
    const near=.022*sin(1.471*x+.744*z)+.019*cos(z*.8-x*.46);
    const hummock=(.56+.76*sin(z*.161+.24*x)+.63*cos(z*.193-x*.075)+.28*sin(.63*x+.43*z));
    const escarpment=29+7*sin(z*.117+x*.023)+3*cos(x*.19+z*.13)+2*sin(z*.23+x*.25);
    const flank=ramp(escarpment-10,escarpment+3,sweep);
    const noise=sin(x*.9+z*.13)*.38+cos(z*.54+x*.62)*.39+.24*cos(x*2.45+z*1.61);
    const ridge=(6.3+2.25*sin(.103*z+.184*x)+2.6*cos(.173*z+.1*x)+noise);
    const distant=ramp(36,72,sweep)*(10+4*sin(x*.09+z*.137)+4.5*cos(.073*x-.16*z));
    return grade*(1-ramp(12,42,dist))+near+hummock*ramp(1.4,12,dist)
      +.36*Math.max(0,dist-9)*ramp(7,24,dist)+flank*ridge+distant;
  }
  // A compact, level clearing to the side of both tracks. Keep a
  // minimum clearance even when the paths differ by several units.
  const postX=5.5+Math.max(...[16,18,20,22,24,26].map(f=>line(f)+line(f,1)));
  const padY=contour(postX,-20);
  const tentX=postX+5.65,tentZ=-21.5;
  const clearing=(x,z)=>Math.min(Math.hypot(x-postX,z+18),
    Math.hypot(x-tentX,z-tentZ)-1.37);
  const height=(x,z)=>blend(padY,contour(x,z),ramp(2.16,4.6,clearing(x,z)));
  const obstacles=[
    {x:postX,z:-18,radius:2.04,top:padY+3.5},
    {x:tentX,z:tentZ,radius:3.38,top:padY+4.2}
  ];
  return {height,road,edge,line,range,postX,tentX,tentZ,clearing,obstacles,extent};
}

// The actual mesh uses a nonuniform, rectilinear grid and Three's
// PlaneGeometry diagonal. Sample the same triangle as the renderer. The
// analytic hills could otherwise leave small rocks floating on steep
// slopes, and a planted foot might slip below the trail between samples.
export function heightSampler(pos,nx,nz) {
  const stride=nx+1;
  const xs=Array.from({length:stride},(_,i)=>pos.getX(i));
  const zs=Array.from({length:nz+1},(_,i)=>pos.getZ(i*stride));
  function cell(axis,v) {
    let lo=0,hi=axis.length-1;
    while(hi-lo>1) {
      const mid=(lo+hi)>>1;
      if(axis[mid]<=v)lo=mid;
      else hi=mid;
    }
    return lo;
  }
  return (x,z)=>{
    const i=cell(xs,x),j=cell(zs,z);
    const u=clamp((x-xs[i])/(xs[i+1]-xs[i]));
    const v=clamp((z-zs[j])/(zs[j+1]-zs[j]));
    const a=j*stride+i,b=a+stride;
    if(u+v<=1)return pos.getY(a)*(1-u-v)+pos.getY(a+1)*u+pos.getY(b)*v;
    return pos.getY(b+1)*(u+v-1)+pos.getY(b)*(1-u)+pos.getY(a+1)*(1-v);
  };
}
