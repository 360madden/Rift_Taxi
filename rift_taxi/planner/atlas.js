/* Canvas map, Y-up source coordinates. A map pixel is not ground evidence.
   Imagery and conservative body footprints are independent layers. */
// Exact exposed arcs of the (bounded, offline) rehearsal disks, in XZ radians.
// A single nonzero fill handles their union. Only the boundary needs pairwise
// intersections, computed once per trace, independent of pan and zoom.
function blockerEdges(disks){
  const turn=2*Math.PI;
  return disks.map(([x,z,r],i)=>{
    const covered=[];
    for(let j=0;j<disks.length;j++){
      if(i===j)continue;
      const [u,v,s]=disks[j],dx=u-x,dz=v-z;
      if(Math.abs(dx)>=r+s||Math.abs(dz)>=r+s)continue;
      const d=Math.hypot(dx,dz);
      if(d+r<=s&&(r!==s||j<i))return []; // Draw coincident boundaries once.
      if(d>=r+s||d+s<=r)continue;
      const half=Math.acos(Math.max(-1,Math.min(1,(d*d+r*r-s*s)/(2*r*d))));
      const start=(Math.atan2(dz,dx)-half+turn)%turn,end=start+2*half;
      covered.push([start,Math.min(end,turn)]);
      if(end>turn)covered.push([0,end-turn]);
    }
    covered.sort((p,q)=>p[0]-q[0]);
    const edges=[];
    let cursor=0;
    for(const [start,end] of covered){
      if(start>cursor)edges.push([cursor,start]);
      cursor=Math.max(end,cursor);
    }
    if(cursor<turn)edges.push([cursor,turn]);
    return edges;
  });
}

// Bound the retained pixel and line data independently. A contour block
// is a typed array, a relief image is an RGBA canvas. Even empty blocks
// take a cache slot. Recently visible entries survive a short pan back.
function atlasCache(bytes, entries){
  const items=new Map();
  let used=0;
  return {
    get(key,build){
      let item=items.get(key);
      if(item)items.delete(key);
      else{
        const value=build(),size=value.byteLength??value.width*value.height*4;
        if(size>bytes)return value;
        while(items.size>=entries||used+size>bytes){
          const oldest=items.keys().next().value;
          used-=items.get(oldest).size;
          items.delete(oldest);
        }
        item={value,size};used+=size;
      }
      items.set(key,item);
      return item.value;
    },
    clear(){items.clear();used=0}
  };
}

// Index immutable source rectangles in 256-unit XZ bins once per atlas.
// Put both ends into the index, including an exact maximum on a tile edge.
// A query there must still see the first valid grid in source order. Generic
// very coarse maps fall back to a scan instead of allocating a huge index.
function atlasCandidates(items,box){
  const columns=new Map(),empty=[],bin=n=>Math.floor(n/256);
  let remaining=4096;
  for(const item of items){
    const {xMin,zMin,xMax,zMax}=box(item);
    const a=bin(xMin),b=bin(xMax),d=bin(zMin),e=bin(zMax);
    if(![a,b,d,e].every(Number.isSafeInteger)||a>b||d>e||
       (remaining-=(b-a+1)*(e-d+1))<0)return ()=>items;
    for(let i=a;i<=b;i++){
      if(!columns.has(i))columns.set(i,new Map());
      const rows=columns.get(i);
      for(let j=d;j<=e;j++){
        if(!rows.has(j))rows.set(j,[]);
        rows.get(j).push(item);
      }
    }
  }
  return (x,z)=>columns.get(bin(x))?.get(bin(z))??empty;
}

function createAtlas(canvas, data, requestDraw, options) {
  "use strict";
  const mini=options?.mini===true;
  const c = canvas.getContext("2d", {alpha:false});
  const layers = {imagery:true, terrain:!mini, features:!mini, contours:false, coverage:false,
    grid:!mini, labels:!mini, reference:false, markers:false, treeSample:false};
  let x=7200,z=3050,scale=3, width=1,height=1,ratio=1;
  const clamp=(a,l,h)=>Math.max(l,Math.min(h,a));
  const screen=([a,b])=>[(a-x)*scale+width/2,(b-z)*scale+height/2];
  const world=([s,t])=>[x+(s-width/2)/scale,z+(t-height/2)/scale];
  const plane=p=>[p.xyz[0],p.xyz[2]];
  const images=new Map(), relief=atlasCache(24<<20,128), contours=atlasCache(12<<20,512);
  // Do not change a grid another open atlas might already be using.
  const grids=data.terrain.map((g,index)=>({...g,index,gaps:null,holes:new Set(g.invalidCells||[]),
    xMax:g.xMin+(g.cols-1)*g.step,zMax:g.zMin+(g.rows-1)*g.step}));
  const gridsAt=atlasCandidates(grids,g=>g);
  // Keep the original array identity so route review, hover and rendering
  // share one footprint index. Only compute drawing bounds for a candidate.
  const features=data.features,boxes=new WeakMap();
  function bounds(f){
    let box=boxes.get(f);
    if(!box){
      let xMin=Infinity,xMax=-Infinity,zMin=Infinity,zMax=-Infinity;
      for(const [a,b] of f.polygon){
        xMin=Math.min(xMin,a);xMax=Math.max(xMax,a);
        zMin=Math.min(zMin,b);zMax=Math.max(zMax,b);
      }
      box={xMin,xMax,zMin,zMax};
      boxes.set(f,box);
    }
    return box;
  }
  // A standalone display without the optional index still checks every
  // outline. An empty query result is different from an unavailable index.
  const nearby=(a,b)=>globalThis.TaxiFootprints?.near?.(features,a,b,0)??features;
  const bridge=features.filter(f=>f.kind==="bridge");
  const bridgesAt=atlasCandidates(bridge,bounds);
  let view={};
  function inside(poly,a,b){
    let hit=false;
    for(let i=0,j=poly.length-1;i<poly.length;j=i++){
      const [u,v]=poly[i],[s,t]=poly[j];
      if(a>=Math.min(u,s)&&a<=Math.max(u,s)&&b>=Math.min(v,t)&&b<=Math.max(v,t)&&
         Math.abs((s-u)*(b-v)-(t-v)*(a-u))<=1e-8)return true;
      if((v>b)!==(t>b) && a<(s-u)*(b-v)/(t-v)+u) hit=!hit;
    }
    return hit;
  }
  const inBox=(box,a,b)=>a>=box.xMin&&a<=box.xMax&&b>=box.zMin&&b<=box.zMax;
  const contains=(f,a,b)=>inBox(bounds(f),a,b)&&inside(f.polygon,a,b);
  const strip=data.obsidian,proxy=new Set(strip?.proxies);
  // Only the fully screened strip can supply a second walking height.
  // Keep footprint clearance even at the join between two narrow rows.
  const pad=.401;
  function onStrip(x,z){
    if(!strip||z-pad<strip.z||z+pad>strip.z+strip.rows.length*strip.step)return false;
    const end=Math.ceil((z+pad-strip.z)/strip.step);
    for(let i=Math.floor((z-pad-strip.z)/strip.step);i<end;i++){
      const [lo,hi]=strip.rows[i];
      if(x-pad<lo||x+pad>hi)return false;
    }
    return true;
  }
  function isBridge(a,b){
    if(onStrip(a,b))return true;
    for(const f of bridgesAt(a,b))if(contains(f,a,b))return true;
    return false;
  }
  // The original Watch surface remains display-only. The separate
  // Obsidian selection has a measured corridor and two dry landfalls.
  function deckHeight(a,b,source=data.deck){
    if(!source)return null;
    for(const [p,q,r] of source.triangles){
      const ux=q[0]-p[0],uz=q[2]-p[2],vx=r[0]-p[0],vz=r[2]-p[2];
      const d=ux*vz-uz*vx;
      if(Math.abs(d)<1e-10)continue;
      const s=((a-p[0])*vz-(b-p[2])*vx)/d,t=(ux*(b-p[2])-uz*(a-p[0]))/d;
      if(s>=-1e-9&&t>=-1e-9&&s+t<=1+1e-9)return p[1]+s*(q[1]-p[1])+t*(r[1]-p[1]);
    }
    return null;
  }
  // All routing and automatic Y updates enter here. The terrain under a
  // multi-level bridge is not its walking surface, with or without layers.
  // Keep full precision when checking the grade of a short detour segment.
  // Automatic waypoint heights still round to four decimal places. Both
  // ground queries share the same bridge veto and missing terrain rules.
  const roundedHeight=h=>h===null?null:+h.toFixed(4);
  function ground(a,b){return roundedHeight(ground.precise(a,b))}
  // Projected obstacles on another floor can only be ruled out with
  // actual terrain under the stroke. Never infer that from a route Y.
  ground.surveyed=data.alternatingTriangles===true&&grids.length>0&&
    grids.every(g=>g.step===2&&g.xMin%2===0&&g.zMin%2===0);
  // A higher lake can span the seam between two tiles. Compare against
  // every containing threshold, even if the first valid sample came from
  // the other grid. A threshold alone can never supply a missing height.
  const localWater=grids.some(g=>Number.isFinite(g.waterReviewY));
  function low(y,a,b){
    if(y===null)return false;
    if(Number.isFinite(data.waterReviewY)&&y<=data.waterReviewY)return true;
    if(localWater)for(const g of gridsAt(a,b))
      if(Number.isFinite(g.waterReviewY)&&y<=g.waterReviewY&&inBox(g,a,b))return true;
    return false;
  }
  const possibleWater=(a,b)=>!isBridge(a,b)&&low(sampleHeight(a,b),a,b);
  ground.onStrip=onStrip;
  ground.stripProxy=f=>proxy.has(f.id);
  ground.precise=(a,b)=>{
    if(onStrip(a,b)){
      if(bridgesAt(a,b).some(f=>!proxy.has(f.id)&&contains(f,a,b)))return null;
      const floor=sampleHeight(a,b),top=deckHeight(a,b,strip);
      if(floor===null)return null;
      const y=top===null?floor:Math.max(top,floor);
      return low(y,a,b)?null:y;
    }
    if(isBridge(a,b))return null;
    const y=sampleHeight(a,b);
    return low(y,a,b)?null:y;
  };
  function terrainHeight(a,b){return roundedHeight(sampleHeight(a,b))}
  function sampleHeight(a,b){
    for(const g of gridsAt(a,b)){
      const u=(a-g.xMin)/g.step,v=(b-g.zMin)/g.step;
      if(u<0||v<0||u>g.cols-1||v>g.rows-1)continue;
      const i=Math.min(Math.floor(u),g.cols-2),j=Math.min(Math.floor(v),g.rows-2);
      // Missing triangles stay unknown even when all four vertices exist.
      if(g.holes.has(j*(g.cols-1)+i))continue;
      const k=j*g.cols+i,du=u-i,dv=v-j,h=g.heights;
      const [l,r,m,n]=[h[k],h[k+1],h[k+g.cols],h[k+g.cols+1]];
      if(![l,r,m,n].every(Number.isFinite))continue;
      // The pinned exports alternate the diagonal for each two-unit cell.
      // Interpolate on one source triangle. Generic grids retain bilinear
      // interpolation because their triangle layout has not been measured.
      if(data.alternatingTriangles){
        const share=(i+j)&1?Math.max(0,du+dv-1):Math.min(du,dv);
        return l+(r-l)*du+(m-l)*dv+(l-r-m+n)*share;
      }
      return ((1-du)*l+du*r)*(1-dv)+((1-du)*m+du*n)*dv;
    }
    return null;
  }
  function resize(){
    view={};
    const box=canvas.getBoundingClientRect();
    width=box.width; height=box.height; ratio=clamp(window.devicePixelRatio||1,1,2.5);
    canvas.width=Math.max(1,Math.round(width*ratio));
    canvas.height=Math.max(1,Math.round(height*ratio));
  }
  function center(a,b,s=scale){x=a;z=b;scale=clamp(s,.012,96);view={};requestDraw()}
  function fit(points){
    if(!points.length)return;
    const u=points.map(p=>p[0]), v=points.map(p=>p[1]);
    const a=Math.min(...u),b=Math.max(...u),d=Math.min(...v),e=Math.max(...v);
    if(mini&&layers.treeSample){
      center((a+b)/2,(d+e)/2,Math.min(64,width*.70/Math.max(b-a,4),height*.57/Math.max(e-d,4)));
      return;
    }
    center((a+b)/2,(d+e)/2,Math.min(15,width*.73/Math.max(b-a,8),height*.63/Math.max(e-d,8)));
  }
  function extent(){
    const items=data.tiles.length?data.tiles:grids;
    if(!items.length){center(7190,3050,2);return}
    const a=Math.min(...items.map(t=>t.xMin)),b=Math.max(...items.map(t=>t.xMax));
    const d=Math.min(...items.map(t=>t.zMin)),e=Math.max(...items.map(t=>t.zMax));
    center((a+b)/2,(d+e)/2,Math.min((width-70)/(b-a),(height-86)/(e-d)));
  }
  function zoom(factor,anchor=[width/2,height/2]){
    const [a,b]=world(anchor);
    const s=clamp(scale*factor,.012,96);
    center(a-(anchor[0]-width/2)/s,b-(anchor[1]-height/2)/s,s);
  }
  function pan(dx,dy){center(x-dx/scale,z-dy/scale)}
  function path(nodes,closed=false){
    c.beginPath();
    nodes.forEach(([u,v],i)=>i?c.lineTo(u,v):c.moveTo(u,v));
    if(closed)c.closePath();
  }
  function stroke(color,w=1){c.strokeStyle=color;c.lineWidth=w;c.stroke()}
  function fill(color){c.fillStyle=color;c.fill()}
  function dot(u,v,r){c.beginPath();c.arc(u,v,r,0,Math.PI*2)}
  function visible(box){
    return box.xMax>=x-width/scale/2&&box.xMin<=x+width/scale/2&&
           box.zMax>=z-height/scale/2&&box.zMin<=z+height/scale/2;
  }
  function raster(t){
    if(!visible(t))return;
    let im=images.get(t);
    if(!im){
      im=new Image();images.set(t,im);im.onload=requestDraw;im.src=t.src;
    }
    if(!im.complete||!im.naturalWidth)return;
    const [u,v]=screen([t.xMin,t.zMin]),[s,h]=screen([t.xMax,t.zMax]);
    c.save();
    if(layers.crisp&&scale>2)c.imageSmoothingEnabled=false;
    if(t.top==="maxZ"){c.translate(0,v+h);c.scale(1,-1)}
    // Extend by one device pixel to close subpixel seams between tiles.
    c.drawImage(im,u,v,s-u+.7/ratio,h-v+.7/ratio);
    c.restore();
  }
  // Pointer redraws and asynchronous image callbacks share the current
  // viewport. Pan, zoom, resize and release invalidate both visible lists.
  function visibleTiles(limit){
    // Keep a wide overview to one request. Without an overview (older
    // packs), prefer the 380 tiles nearest the view center. Cancel stale
    // callbacks before recycling slots so a pan cannot trigger evictions
    // and redraws of the same visible images in a loop.
    let tiles=data.overview&&scale<.65?[data.overview]:data.tiles.filter(visible);
    if(tiles.length>limit){
      if(data.overview)tiles=[data.overview];
      else{
        const distance=t=>(t.xMin+t.xMax-2*x)**2+(t.zMin+t.zMax-2*z)**2;
        tiles=tiles.sort((a,b)=>distance(a)-distance(b)).slice(0,limit);
      }
    }
    return tiles;
  }
  function imagery(){
    const limit=380,tiles=view.tiles??=visibleTiles(limit);
    if(!view.trimmed&&images.size+tiles.length>limit){
      const keep=new Set(tiles);
      for(const [t,img] of images)if(!keep.has(t)){img.onload=null;images.delete(t)}
    }
    view.trimmed=true;
    for(const t of tiles)raster(t);
  }
  function shade(g){
    // Missing neighbors leave a transparent cell. The ordinary shaded
    // layer never builds a contour, even on the first visit to this grid.
    const img=document.createElement("canvas"); img.width=g.cols; img.height=g.rows;
    const ctx=img.getContext("2d"), pixels=ctx.createImageData(g.cols,g.rows);
    const h=g.heights, col=g.cols;
    for(let j=1;j<g.rows-1;j++)for(let i=1;i<col-1;i++){
      if(g.holes.has(j*(g.cols-1)+i))continue;
      const k=i+j*col;
      if(![h[k],h[k+1],h[k+col+1],h[k+col],h[k-col],h[k-1]].every(Number.isFinite))continue;
      const dx=(h[k+1]-h[k-1])/(2*g.step), dz=(h[k+col]-h[k-col])/(2*g.step);
      const light=(dx+dz+.85)/Math.hypot(1,dx,dz)-.85;
      if(low(h[k],g.xMin+i*g.step,g.zMin+j*g.step)){pixels.data.set([28,90,140,132],4*k);continue}
      pixels.data.set(light>0?[255,246,197,Math.min(118,light*180)]:[2,19,24,Math.min(170,-light*165)],4*k);
    }
    ctx.putImageData(pixels,0,0);
    return img;
  }

  // Retain five numbers per segment, in local grid coordinates. This
  // avoids rounding large world coordinates to single precision. Generate
  // only visible 32-cell blocks and only when contours can actually draw.
  const block=32;
  function contourBlock(g,left,top){
    const lines=[],h=g.heights,col=g.cols,kx=[0,1,1,0],kz=[0,0,1,1];
    const right=Math.min(left+block,col-1),bottom=Math.min(top+block,g.rows-1);
    for(let j=top;j<bottom;j++)for(let i=left;i<right;i++){
      if(g.holes.has(j*(col-1)+i))continue;
      const k=i+j*col,vs=[h[k],h[k+1],h[k+col+1],h[k+col]];
      if(!vs.every(Number.isFinite))continue;
      const base=Math.ceil(Math.min(...vs)/2)*2, end=Math.max(...vs);
      if(end-base>120)continue;
      const faces=data.alternatingTriangles?((i+j)&1?[[0,1,3],[1,2,3]]:[[0,1,2],[0,2,3]]):[[0,1,2,3]];
      for(let t=base;t<=end;t+=2)for(const face of faces){
        let firstX,firstZ;
        for(let k=0;k<face.length;k++){
          const a=face[k],b=face[(k+1)%face.length];
          if((vs[a]>t)===(vs[b]>t)) continue;
          const part=(t-vs[a])/(vs[b]-vs[a]);
          const u=i+kx[a]+part*(kx[b]-kx[a]),v=j+kz[a]+part*(kz[b]-kz[a]);
          if(firstX===undefined){firstX=u;firstZ=v}
          else{lines.push(firstX,firstZ,u,v,t);firstX=undefined}
        }
      }
    }
    return new Float32Array(lines);
  }
  function terrain(){
    for(const g of grids){
      if(!visible(g))continue;
      const [a,b]=screen([g.xMin,g.zMin]),unit=g.step*scale;
      if(layers.terrain){
        const img=relief.get(g,()=>shade(g));
        c.save();
        if(layers.imagery&&data.tiles.length)c.globalAlpha=scale>2?.32:.56;
        c.drawImage(img,a-unit/2,b-unit/2,g.cols*unit,g.rows*unit);
        c.restore();
      }
      if(!layers.contours||scale<.3)continue;
      const left=Math.max(0,Math.floor(-a/(unit*block))*block);
      const top=Math.max(0,Math.floor(-b/(unit*block))*block);
      const right=Math.min(g.cols-1,(width-a)/unit),bottom=Math.min(g.rows-1,(height-b)/unit);
      c.beginPath();
      for(let j=top;j<bottom;j+=block)for(let i=left;i<right;i+=block){
        const lines=contours.get(g.index+"/"+i+"/"+j,()=>contourBlock(g,i,j));
        for(let k=0;k<lines.length;k+=5){
          if(scale<1.5&&lines[k+4]%10)continue;
          const u=a+lines[k]*unit,v=b+lines[k+1]*unit;
          if(u<-unit||u>width+unit||v<-unit||v>height+unit)continue;
          c.moveTo(u,v);c.lineTo(a+lines[k+2]*unit,b+lines[k+3]*unit);
        }
      }
      stroke("#f8e5b54a",1);
    }
  }
  function spacing(){
    const base=Math.pow(10,Math.floor(Math.log10(94/scale)));
    return [1,2,5,10].map(n=>n*base).find(d=>d*scale>=68)||10*base;
  }
  function grid(){
    const step=spacing(),[a,b]=world([0,0]),[r,h]=world([width,height]);
    c.font='10px Consolas,monospace';c.fillStyle="#fffc";
    c.beginPath();
    for(let u=Math.ceil(a/step)*step;u<r;u+=step){
      const [px]=screen([u,0]);c.moveTo(px,0);c.lineTo(px,height);
      if(px>142&&px<width-145)c.fillText(String(+u.toFixed(2)),px+4,height-12);
    }
    for(let v=Math.ceil(b/step)*step;v<h;v+=step){
      const py=screen([0,v])[1];c.moveTo(0,py);c.lineTo(width,py);
      if(py>90&&py<height-66)c.fillText(String(+v.toFixed(2)),8,py-6);
    }
    stroke("#edfffa1a",1);
  }
  const colors={bridge:["#eab56a0d","#edc48988"],rock:["#bfc3bc36","#eee7cf75"],
    tree:["#62ac820e","#91d3a063"],trunk:["#db995764","#ffc27bf2"],
    building:["#c9985821","#e4c48c88"],bound:["#e490572a","#efa465ad"]};
  function visibleOutlines(){
    // Crown projections can cover walkable space around a tree. Keep
    // smaller walk-height trunk outlines visible above those projections.
    const ordinary=[],trunks=[];
    for(const f of nearby(world([0,0]),world([width,height]))){
      if(mini&&layers.treeSample&&f.kind!=="trunk")continue;
      if(!colors[f.kind])continue;
      const box=bounds(f);
      if(!visible(box))continue;
      const size=Math.max(box.xMax-box.xMin,box.zMax-box.zMin)*scale;
      const trunk=f.kind==="trunk";
      if(size<(trunk?1.5:4))continue;
      (trunk?trunks:ordinary).push(f);
    }
    return ordinary.concat(trunks);
  }
  function outlines(){
    if(scale<.72)return;
    for(const f of view.outlines??=visibleOutlines()){
      // Avoid allocating a projected point array per face on every frame.
      const color=colors[f.kind],poly=f.polygon;
      c.beginPath();
      for(let i=0;i<poly.length;i++){
        const u=(poly[i][0]-x)*scale+width/2,v=(poly[i][1]-z)*scale+height/2;
        if(i)c.lineTo(u,v);else c.moveTo(u,v);
      }
      c.closePath();fill(color[0]);stroke(color[1],f.kind==="trunk"?1.7:1);
    }
  }
  // These points have neither a footprint nor a walkable height. Keep
  // them out of collision queries and draw a fixed-size symbol instead.
  // At broad zoom retain a single pin per small area. Canvas, tooltip
  // and hit testing always use the same positions, reset when panning.
  function reviewPins(){
    if(!layers.markers||mini||!data.reviewMarkers?.length)return [];
    if(view.review)return view.review;
    const colors={tree:"#aae2a1",rock:"#d4c8ff",water:"#8edcff",lava:"#ffa16f"};
    const output=view.review=[];
    const gap=scale<2?9:13;
    for(const mark of data.reviewMarkers){
      const [u,v]=screen(plane(mark));
      if(u<0||v<0||u>width||v>height)continue;
      if(output.some(p=>(u-p.u)**2+(v-p.v)**2<gap*gap))continue;
      output.push({mark,u,v,color:colors[mark.kind]});
    }
    return output;
  }
  function reviewAt([u,v]){
    let best=8*8,match=null;
    for(const p of reviewPins()){
      const d=(p.u-u)**2+(p.v-v)**2;
      if(d<=best){match=p.mark;best=d}
    }
    return match;
  }
  function drawReview(){
    c.save();c.textAlign="center";c.textBaseline="middle";c.font="bold 10px system-ui";
    for(const {u,v,color} of reviewPins()){
      dot(u,v,scale<2?3.5:6);fill(color);stroke("#0b1b22",1.5);
      if(scale>=2){c.fillStyle="#102027";c.fillText("?",u,v+.3)}
    }
    c.restore();
  }
  // These colored regions show measured source coverage only. A body
  // inventory is independent of terrain and does not prove clearance.
  function gaps(g){
    const runs=[],n=g.cols,h=g.heights;
    if(!g.holes.size&&!h.includes(null))return runs;
    let missing=0;
    for(let j=0;j<g.rows-1;j++){
      let start=-1;
      for(let i=0;i<n;i++){
        const k=j*n+i;
        const gap=i<n-1&&(g.holes.has(j*(n-1)+i)||h[k]===null||h[k+1]===null||
          h[k+n]===null||h[k+n+1]===null);
        if(gap&&start<0)start=i;
        if(!gap&&start>=0){
          // Leave highly fragmented grids uncolored instead of painting
          // holes or constructing an unbounded canvas path on every pan.
          if(runs.length===4096)return false;
          runs.push([start,j,i-start]);missing+=i-start;start=-1;
        }
      }
    }
    return missing===(n-1)*(g.rows-1)?false:runs;
  }
  // Survey tiles describe the inventory that owns an XZ origin. Unlike a
  // height vertex, a pointer on the upper edge belongs to the next tile.
  // More limited evidence wins if an origin occurs in multiple lists.
  const survey=new Map(),tileSize=data.provenance?.tileSize;
  if(Number.isFinite(tileSize)&&tileSize>0){
    for(const [key,kind] of [["bodyTilesXZ","objects"],["boundsOnlyTilesXZ","bounds"],["partialTilesXZ","partial"]]){
      const list=data.provenance[key];
      if(!Array.isArray(list))continue;
      for(const p of list){
        if(!Array.isArray(p)||p.length!==2||!p.every(Number.isFinite))continue;
        const [xMin,zMin]=p;
        survey.set(xMin+"/"+zMin,{xMin,zMin,xMax:xMin+tileSize,zMax:zMin+tileSize,kind});
      }
    }
  }
  function coverageAt(a,b){
    for(const box of survey.values())
      if(a>=box.xMin&&a<box.xMax&&b>=box.zMin&&b<box.zMax)return box.kind;
    return null;
  }
  function coverage(){
    for(const g of grids){
      if(!visible(g))continue;
      g.gaps??=gaps(g);
      if(!g.gaps)continue;
      const [u,v]=screen([g.xMin,g.zMin]),unit=g.step*scale;
      const w=(g.cols-1)*unit,h=(g.rows-1)*unit;
      c.beginPath();c.rect(u,v,w,h);
      for(const [i,j,n] of g.gaps)c.rect(u+i*unit,v+j*unit,n*unit,unit);
      c.fillStyle="#72beff36";c.fill("evenodd");
      c.beginPath();c.rect(u,v,w,h);stroke("#72beff",1.5);
    }
    for(const box of survey.values()){
      if(!visible(box))continue;
      const side=tileSize*scale,color=box.kind==="partial"?"#ffa46b":box.kind==="bounds"?"#f2c278":"#79f2cf";
      c.beginPath();c.rect(...screen([box.xMin,box.zMin]),side,side);
      fill(color+"40");stroke(color,1.5);
    }
  }
  function label(name,a,b,size){
    const [u,v]=screen([a,b]);
    if(v<65||v>height-64||u<0||u>width)return;
    c.save();c.textAlign="center";c.font="600 "+size+"px Georgia,serif";c.letterSpacing=size>14?"3px":"1.1px";
    c.shadowColor="#0b0c0a";c.shadowBlur=5;c.lineWidth=3;c.strokeStyle="#0c140cb0";c.strokeText(name,u,v);
    c.fillStyle="#ffefcc";c.fillText(name,u,v);c.restore();
  }
  function names(){
    // Zone names are approximate area captions. Ignore overlaps at low zoom
    // and preserve the full list in Find, even if labels are hidden.
    const used=[];
    for(const p of data.places){
      const zone=p.kind==="zone";
      if(zone?scale>.52:scale<.22||(scale<.6&&p.kind!=="questhub"))continue;
      const [u,v]=screen([p.x,p.z]),r=(zone?5:4)*p.name.length+12;
      if(u<r||v<60||u>width-r||v>height-45)continue;
      if(used.some(q=>Math.abs(q[0]-u)<q[2]+r&&Math.abs(q[1]-v)<25))continue;
      used.push([u,v,r]);
      if(!zone){
        dot(u,v,3.8);fill(p.kind.includes("portal")?"#9dd8ff":"#ffdd98");stroke("#1f2828",1.6);
      }
      label(zone?p.name.toUpperCase():p.name,p.x,p.z-(zone?0:9/scale),zone?14:13);
    }
    if(bridge.length&&scale>1.25)label("Guardian Bridge",7280,3042,12);
    if(strip&&scale>1.25)label("Obsidian Bridge",strip.guide[0][0]-14,strip.z-6,12);
  }
  function stripOverlay(){
    if(!strip||scale<.5||mini||!layers.features)return;
    const north=screen(strip.guide[0]),south=screen(strip.guide.at(-1));
    if(north[1]>height||south[1]<0||Math.abs(north[0]-width/2)>width/2+40*scale)return;
    // Render the union of certified rows. A broad hull around this bend
    // would include unmeasured space and steep sections of the shoulders.
    const sides=[[],[]];
    for(let i=0;i<strip.rows.length;i++){
      const z=strip.z+i*strip.step;
      strip.rows[i].forEach((x,j)=>sides[j].push(screen([x,z]),screen([x,z+strip.step])));
    }
    path([...sides[0],...sides[1].reverse()],true);
    fill("#4c9dbb92");stroke("#aadaffdf",1.4);
  }
  function deck(){
    if(!data.deck||!layers.deck||scale<.5)return;
    const project=([a,,b])=>screen([a,b]);
    for(const triangle of data.deck.triangles){
      path(triangle.map(project),true);fill("#447dcb84");stroke("#aadaff88",1);
    }
    const center=data.deck.center.map(project);
    path(center);stroke("#123554cc",4);stroke("#c3ecff",2);
    for(const q of center){dot(...q,2.4);fill("#d9f3ff")}
  }
  function background(){
    c.fillStyle="#263838";c.fillRect(0,0,width,height);
    if(layers.imagery){
      imagery();
      c.fillStyle=scale>2?"rgba(15,34,36,.1)":"rgba(15,34,36,.17)";c.fillRect(0,0,width,height);
    }
    // On a distant world overview a two-unit cell is below half a pixel.
    // Keep the coverage overlay visible without decoding all relief maps.
    if((layers.terrain||layers.contours)&&(!layers.imagery||!data.overview||scale>=.2))terrain();
    if(layers.coverage)coverage();
    if(layers.features||mini&&layers.treeSample)outlines();
    deck();stripOverlay();
    if(layers.grid&&!mini)grid();
    if(layers.labels&&!mini)names();
    if(layers.markers&&!mini)drawReview();
    if(layers.reference && data.reference){
      path(data.reference.map(([a,,b])=>screen([a,b])));
      stroke("#f8e1a290",Math.max(3,2*scale));stroke("#ffe7ab",1);
    }
  }
  function arrow(u,v,angle,color,player=false){
    c.save();c.translate(u,v);c.rotate(angle);const r=player?14:6;
    path([[r,0],[-r*.73,-r*.75],[-r*.45,0],[-r*.73,r*.75]],true);
    stroke("#0b2224",player?5:2);fill(color);c.restore();
  }
  function flag(pts,start,detour,used,controls){
    const [u,v]=start?pts[0]:pts.at(-1);
    if(u<0||u>width||v<0||v>height)return;
    const name=start?"Start":"End",w=start?57:54;
    // Point away from the adjacent leg. For horizontal roads retain the
    // familiar Start below / End above. Try the sides near a map edge.
    const [a,b]=(start?pts[1]:pts.at(-2))||[u,v];
    const below=Math.abs(b-v)<1?start:b<v;
    const center=clamp(u,w/2+4,width-w/2-4),side=(a<u?1:-1)*(w/2+29);
    const panel=detour&&document.getElementById("proposal");
    const floor=x=>panel?.offsetHeight&&Math.abs(x-width/2)<(w+panel.offsetWidth)/2+4?
      panel.offsetTop-4:height-34;
    const beside=x=>[x,clamp(v-11.5,76,floor(x)-23)];
    const position=[[center,below?v+21:v-45],beside(u+side),beside(u-side),
      [center,below?v-45:v+21]].find(([x,y])=>{
      if(x<w/2+4||x>width-w/2-4||y<76||y+23>floor(x)||Math.abs(y+11.5-v)>40)return false;
      if(used.some(([cx,cy,cw])=>Math.abs(cx-x)<(w+cw)/2+6&&Math.abs(cy-y)<28))return false;
      const cy=y+11.5;
      const covers=([px,py])=>Math.abs(px-x)<w/2+14&&Math.abs(py-cy)<26;
      // A long leg can cross the label without a marker inside it. Reject
      // intersections on the box axes and the normal to each route segment.
      function crosses(p,i,line){
        if(covers(p))return true;
        if(!i)return false;
        const [ax,ay]=line[i-1],[bx,by]=p,rx=w/2+5,ry=17;
        if(Math.max(ax,bx)<x-rx||Math.min(ax,bx)>x+rx||
           Math.max(ay,by)<cy-ry||Math.min(ay,by)>cy+ry)return false;
        const dx=bx-ax,dy=by-ay;
        return Math.abs((ax-x)*dy-(ay-cy)*dx)<=rx*Math.abs(dy)+ry*Math.abs(dx);
      }
      return !pts.some(crosses)&&!detour?.some(crosses)&&!controls.some(covers);
    });
    // The colored endpoint marker remains visible even on a crowded bend.
    if(!position)return;
    const [x,top]=position,left=x-w/2;
    used.push([x,top,w]);
    c.beginPath();c.roundRect(left,top,w,23,6);fill("#101c22ed");stroke(start?"#7beac5":"#f5c071",1);
    c.textAlign="center";c.textBaseline="middle";c.fillStyle="#fff";c.font='600 12px "Segoe UI",sans-serif';
    c.fillText(name,left+w/2,top+11.5);
  }
  function stopNames(points,pts,actor,handle,used){
    // Keep a readable annotation for planned encounters even when the
    // pointer is elsewhere. Skip labels that would obscure another stop.
    if(!layers.labels||scale<.42)return;
    c.textAlign="center";c.textBaseline="middle";c.font='600 12px "Segoe UI",sans-serif';
    for(let i=1;i<points.length-1;i++){
      const p=points[i];if(p.kind!=="hard_stop")continue;
      const [u,v]=pts[i],fight=p.action==="fight";
      if(u<0||u>width||v<116||v>height-43)continue;
      const text=c.measureText(p.name).width>145?[...p.name].slice(0,17).join("")+"…":p.name;
      const w=c.measureText(text).width+20;
      // A return patrol can end at the same bank as an earlier fight.
      const [ex,ey]=pts.at(-1);
      const sharesEnd=Math.abs(u-ex)<w/2+33&&Math.abs(v-ey)<28;
      const close=actor&&Math.abs(actor[0]-u)<w/2+20&&Math.abs(actor[1]-v+34)<37;
      const top=sharesEnd||close?v+21:v-45;
      if(top>height-34||(actor&&Math.abs(actor[0]-u)<w/2+20&&Math.abs(actor[1]-top-11)<35))continue;
      if(handle&&Math.abs(handle[0]-u)<w/2+13&&Math.abs(handle[1]-top-11)<24)continue;
      if(u<w/2+5||u>width-w/2-5||used.some(q=>Math.abs(q[0]-u)<(w+q[2])/2+6&&Math.abs(q[1]-top)<28))continue;
      if(pts.some(([s,t],j)=>j!==i&&Math.abs(s-u)<w/2+13&&Math.abs(t-top-11)<24))continue;
      c.beginPath();c.roundRect(u-w/2,top,w,23,6);fill("#101c22ed");stroke(fight?"#ff907d":"#ffca7e");
      c.fillStyle=fight?"#ffaf99":"#ffe0a6";c.fillText(text,u,top+11.5);
      used.push([u,top,w]);
    }
  }
  function joinLabel([u,v],[a,b],advance){
    if(u<0||u>width||v<0||v>height||width<128)return;
    // Reserve the top toolbar and keep the label clear of the actor.
    const x=clamp(u,64,width-64);
    const top=[v-45,v+21].find(y=>y>=110&&y<=height-34&&
      (Math.abs(x-a)>84||Math.abs(y+12-b)>42));
    if(top===undefined)return;
    c.textAlign="center";c.textBaseline="middle";c.font='600 12px "Segoe UI",sans-serif';
    c.beginPath();c.roundRect(x-59,top,118,24,6);fill("#101c22ed");stroke("#8dffe4");
    c.fillStyle="#8dffe4";c.fillText("Rejoin +"+advance.toFixed(1)+" u",x,top+12);
  }
  let edgeSource,edges;
  function barriers(disks){
    if(edgeSource!==disks){
      edges=blockerEdges(disks);edgeSource=disks;
    }
    // Each disk gets its own subpath. Connecting centers would fill safe
    // gaps. Clip the outline inward so even a narrow opening stays open.
    c.save();c.beginPath();
    const visible=[];
    for(let i=0;i<disks.length;i++){
      const [x,z,r]=disks[i],[u,v]=screen([x,z]),radius=r*scale;
      if(u+radius<0||v+radius<0||u-radius>width||v-radius>height)continue;
      c.moveTo(u+radius,v);c.arc(u,v,radius,0,2*Math.PI);
      visible.push([u,v,radius,edges[i]]);
    }
    fill("#c3454eb3");c.clip();
    c.beginPath();
    for(const [u,v,r,arcs] of visible)for(const [start,end] of arcs){
      c.moveTo(u+r*Math.cos(start),v+r*Math.sin(start));
      c.arc(u,v,r,start,end);
    }
    stroke("#ff9583",2.8);c.restore();
  }
  function travel(trace,last,blocked){
    // A knock is an observation jump, never a commanded path through a wall.
    // The playhead's exact sample also handles dwells and repeated positions.
    c.beginPath();
    for(let i=0;i<=last;i++){
      const s=trace[i],[u,v]=screen(plane(s));
      if(!i||s.displaced)c.moveTo(u,v);else c.lineTo(u,v);
    }
    stroke("#182124de",blocked?6:4);stroke("#ffcc74",blocked?3.4:2.2);
  }
  // Screen-space handle for the selected fight only. Try alternate compass
  // directions around the ring before falling back to the sidebar slider.
  // Reserve the existing 14 px waypoint and 9 px line insertion targets,
  // plus the handle's own 11 px hit area. All coordinates are CSS pixels.
  function radiusHandle(points,selected){
    const point=points[selected];
    if(point?.action!=="fight"||point.radius*scale<26)return null;
    const pts=points.map(p=>screen(plane(p))),[a,b]=pts[selected];
    const unit=scale,initial=point.radius,r=initial*unit;
    if(a<0||b<0||a>width||b>height)return null;
    function free(u,v){
      if(u<16||v<82||u>width-72||v>height-94)return false;
      for(let i=0;i<pts.length;i++){
        const [x,z]=pts[i];
        if(Math.hypot(x-u,z-v)<26)return false;
        if((!i||i===pts.length-1)&&Math.abs(x-u)<43&&Math.abs(z-v)<57)return false;
        if(!i)continue;
        const dx=pts[i-1][0]-x,dz=pts[i-1][1]-z,len2=dx*dx+dz*dz;
        if(!len2)continue;
        const t=clamp(((u-x)*dx+(v-z)*dz)/len2,0,1);
        if(Math.hypot(u-x-t*dx,v-z-t*dz)<21)return false;
      }
      return true;
    }
    for(const i of [1,3,0,4,2,7,5,6]){
      const angle=i*Math.PI/4,dx=r*Math.cos(angle),dy=r*Math.sin(angle);
      const xy=[a+dx,b+dy];
      if(!free(...xy))continue;
      // Capture the initial center, scale and grab offset. Never accumulate
      // rounded changes or retarget another octant while dragging.
      const vector=([u,v],origin=xy)=>[dx+(u-origin[0]),dy+(v-origin[1])];
      const cursor=["ew","nwse","ns","nesw"][i%4]+"-resize";
      return {xy,cursor,angle,
        hit:([u,v])=>Math.hypot(u-xy[0],v-xy[1])<=11,
        radius(pos,origin=xy){
          if(pos[0]===origin[0]&&pos[1]===origin[1])return initial;
          return clamp(Math.round(2*Math.hypot(...vector(pos,origin))/unit)/2,1,50);
        },
        preview(pos,origin,value){
          const [x,y]=vector(pos,origin);
          const bearing=x||y?Math.atan2(y,x):angle;
          return {angle:bearing,xy:[a+value*unit*Math.cos(bearing),b+value*unit*Math.sin(bearing)]};
        }
      };
    }
    return null;
  }
  function paintRadius({xy:[u,v],angle},hot,value){
    // A double-ended arrow distinguishes this grip from a numbered marker
    // and from the plus shown when hovering a route segment.
    dot(u,v,10);fill(hot?"#ffe7d7":"#ff997f");stroke("#321e20",2);
    c.save();c.translate(u,v);c.rotate(angle);
    path([[-6,0],[6,0]]);stroke("#492422",1.7);
    for(const s of [-1,1]){
      path([[s*3,-3],[s*6,0],[s*3,3]]);stroke("#492422",1.7);
    }
    c.restore();
    if(value===undefined)return;
    const x=clamp(u+(u>width-86?-45:45),31,width-31),y=clamp(v,16,height-16);
    c.beginPath();c.roundRect(x-27,y-12,54,24,6);fill("#171f25f2");stroke("#ff997f");
    c.font='600 12px "Segoe UI",sans-serif';c.textAlign="center";c.textBaseline="middle";
    c.fillStyle="#ffcfbe";c.fillText(value+" u",x,y);
  }
  function draw({points,selected,hover,drag,mode,mouse,player,warnings,trace,blockers=[],suggestion,insertion,relocation,pursuit}){
    const blocked=!!(trace?.length&&blockers.length);
    c.setTransform(ratio,0,0,ratio,0,0);c.lineCap=c.lineJoin="round";c.textAlign="left";c.textBaseline="alphabetic";
    background();
    const pts=points.map(p=>screen(plane(p)));
    if(mini){
      // A trip preview has its own canvas and caption. Do not query or
      // update the editor HUD, draw edit handles, or number dense guides.
      if(pursuit){
        // The dashed reference is the original XYZ route, including any
        // portions the CPU skipped. Only the solid trace has been walked.
        // Keep rehearsal disks separate from the editor's obstacle layer.
        c.save();
        path(pursuit.route.map(([a,,b])=>screen([a,b])));
        c.setLineDash([7,6]);stroke("#10232bd9",4);stroke("#cee0e8",2);
        c.restore();
        if(pursuit.blockers.length)barriers(pursuit.blockers);
      }
      if(pts.length>1){
        if(layers.treeSample){
          // RouteSurface sweeps a box extending .35 on both X and Z.
          // Project that width perpendicular to the chord. The center
          // can miss the trunk even when the character clips its edge.
          const start=pts[0],end=pts.at(-1);
          const dx=Math.abs(start[0]-end[0]),dz=Math.abs(start[1]-end[1]);
          c.save();path([start,end]);
          if(dx+dz>0){
            c.lineCap="butt";stroke("#ff995466",.7*scale*(dx+dz)/Math.hypot(dx,dz));
          }
          c.lineCap="round";c.setLineDash([6,5]);
          stroke("#301e16ee",4);stroke("#ffaf76",2);c.restore();
        }
        path(pts);stroke("#0c2329dd",6);stroke("#8cffdb",3);
        // During pursuit the final point is the actor's current position.
        dot(...pts.at(-1),6);fill(pursuit?"#72edc9":"#ffca7e");stroke("#0e2529",2);
      }
      if(pts.length){dot(...pts[0],5);fill("#72edc9");stroke("#0e2529",2)}
      return;
    }
    const actor=player&&screen(player.xy),anchor=player?.anchor&&screen(player.anchor);
    const sizing=drag?.radius;
    const handle=sizing?sizing.preview(mouse||drag.origin,drag.origin,points[selected].radius):
      !drag&&!player&&!trace&&!["pan","trace"].includes(mode)&&radiusHandle(points,selected);
    const onHandle=!!(handle&&(sizing||mouse&&handle.hit(mouse)));
    const returnLine=anchor&&(player.correction?.guides?.map(([x,,z])=>screen([x,z]))||[actor,anchor]);
    for(let i=0;i<points.length;i++){
      if(points[i].action!=="fight")continue;
      const [u,v]=pts[i];
      dot(u,v,points[i].radius*scale);fill("#ff67522b");
      c.setLineDash([6,5]);stroke("#ff957c",2);c.setLineDash([]);
    }
    if(pts.length>1){
      path(pts);
      if(blocked){stroke("#112a32ce",5);stroke("#bfd8e7",2.4)}
      else{stroke("#0c2329dd",9);stroke("#28ae97",5);stroke("#8cffdb",3)}
      for(let i=1;i<pts.length;i++){
        const [a,b]=pts[i-1],[u,v]=pts[i],dx=u-a,dy=v-b;
        if(warnings?.has(i-1)){
          path([[a,b],[u,v]]);c.setLineDash([8,6]);stroke("#ffb264",4);c.setLineDash([]);
        }
        const len=Math.hypot(dx,dy),n=Math.floor(len/87);
        if(!n||blocked)continue;
        // Only visit arrows inside the viewport. Imported plans may span
        // millions of units even when zoomed all the way in on one bend.
        let lo=0,hi=1;
        for(const [origin,delta,extent] of [[a,dx,width],[b,dy,height]]){
          if(!delta){if(origin<0||origin>extent)hi=-1;continue}
          const a1=-origin/delta,a2=(extent-origin)/delta;
          lo=Math.max(lo,Math.min(a1,a2));hi=Math.min(hi,Math.max(a1,a2));
        }
        for(let j=Math.ceil(lo*n-.5);j+.5<=hi*n;j++)
          arrow(a+dx*(j+.5)/n,b+dy*(j+.5)/n,Math.atan2(dy,dx),"#e9fff1");
      }
    }
    if(blockers.length)barriers(blockers);
    if(trace?.length&&!blocked)travel(trace,trace.length-1,false);
    if(blocked&&player){
      if(returnLine){
        path(returnLine);stroke("#10232be6",5.8);
        c.setLineDash([7,6]);stroke("#77ffe4",3);c.setLineDash([]);
      }
      // Amber is measured travel only. It covers the dashed return as
      // the current sample advances, without predicting a future success.
      if(Number.isInteger(player.sampleIndex))travel(trace,player.sampleIndex,true);
    }
    const detour=suggestion?.map(screen);
    if(detour){
      path(detour);stroke("#17222cdd",8);c.setLineDash([8,5]);stroke("#9edfff",4);c.setLineDash([]);
      for(const p of detour.slice(1,-1)){dot(...p,7);fill("#9edfff");stroke("#142534",2)}
    }
    if(drag?.stroke?.length){
      path(pts.length?[pts.at(-1),...drag.stroke]:drag.stroke);
      stroke("#12352bd9",7);stroke("#a7ffe5",3);
    }
    if(mouse&&pts.length&&["draw","stop","fight"].includes(mode)&&!drag&&hover<0&&!insertion&&!onHandle){
      const from=pts[pts.length-1];
      path([from,mouse]);c.setLineDash([5,6]);stroke("#ffe6aa",2);c.setLineDash([]);
    }
    const crowded=pts.length>40||scale<1;
    const order=points.map((_,i)=>i).filter(i=>i!==selected);if(points[selected])order.push(selected);
    for(const i of order){
      const [u,v]=pts[i];if(u<-40||v<-40||u>width+40||v>height+40)continue;
      const active=i===hover||i===selected&&(!blocked||i>0),start=!i,end=i&&i===pts.length-1;
      const fight=points[i].action==="fight",stop=points[i].kind==="hard_stop",mark=start||end||fight||stop;
      const color=fight?"#ff907d":start?"#72edc9":end||stop?"#ffca7e":"#e5fff8";
      // During a blocked replay, keep important stations and any guide
      // explicitly selected for editing. Do not number the barrier itself.
      if(blocked&&!mark&&!active)continue;
      const r=active?11:mark?10:crowded?3.5:scale>=8?9:8;
      if(active){dot(u,v,r+6);fill("#f8c87844");stroke("#ffe3a9",2)}
      dot(u,v,r);stroke("#0e2529",5);fill(color);
      if(start){dot(u,v,4);fill("#154339")}
      else if(fight){
        path([[u-4.5,v-4.5],[u+4.5,v+4.5]]);stroke("#5a1e1a",2.7);
        path([[u+4.5,v-4.5],[u-4.5,v+4.5]]);stroke("#5a1e1a",2.7);
      }else if(end){
        path([[u-3,v+5],[u-3,v-5]]);stroke("#3d2a15",2);
        path([[u-3,v-5],[u+6,v-2],[u-3,v+1]],true);fill("#3d2a15");
      }else if(stop){c.fillStyle="#3d2a15";c.fillRect(u-4,v-4,8,8)}
      else if(r>=8){
        c.textAlign="center";c.textBaseline="middle";c.fillStyle="#13302d";c.font='bold '+(i>98?8:10)+'px "Segoe UI",sans-serif';
        c.fillText(String(i+1),u,v+.5);
      }
    }
    if(relocation){
      // This marks a change in the plan, not a suggested walk through a
      // trunk. The current endpoint stays visible until the user accepts.
      const [u,v]=screen([relocation.xyz[0],relocation.xyz[2]]);
      dot(u,v,11);fill("#aadeff");stroke("#0c2739",2);
      path([[u-5,v],[u+5,v]]);stroke("#0c2739",2);
      path([[u,v-5],[u,v+5]]);stroke("#0c2739",2);
    }
    if(insertion){
      const [u,v]=insertion;
      dot(u,v,8.5);fill("#99ffe2");stroke("#10272b",2);
      path([[u-4,v],[u+4,v]]);stroke("#13302d",2);
      path([[u,v-4],[u,v+4]]);stroke("#13302d",2);
    }
    const used=[],controls=[handle?.xy,insertion].filter(Boolean);
    stopNames(points,pts,actor,handle?.xy,used);
    if(pts.length)flag(pts,true,detour,used,controls);
    if(pts.length>1&&Math.hypot(pts.at(-1)[0]-pts[0][0],pts.at(-1)[1]-pts[0][1])>65)
      flag(pts,false,detour,used,controls);
    if(handle)paintRadius(handle,onHandle,sizing&&drag.moved?points[selected].radius:undefined);
    if(anchor){
      if(!blocked){
        path(returnLine);c.setLineDash([5,4]);stroke("#8dffe4",3);c.setLineDash([]);
      }
      // Color only the portion completed at observed switchback exits.
      // The dashed line still shows the unwalked portion during combat.
      const exits=player.correction?.turnExits;
      if(exits?.length){
        if(player.turnsPassed&&!blocked){
          path(returnLine.slice(0,exits[player.turnsPassed-1]+1));stroke("#64e0b3",4);
        }
        exits.forEach((index,i)=>{
          const passed=i<player.turnsPassed;
          dot(...returnLine[index],4);fill(passed?"#ffcc74":"#0c222a");stroke(passed?"#182124":"#8dffe4",2);
        });
      }
      dot(...anchor,7);fill("#122a31");stroke("#8dffe4",2.5);
      if(player.correction?.advanceXZ>0)joinLabel(anchor,actor,player.correction.advanceXZ);
    }
    if(actor&&actor[0]>=0&&actor[0]<=width&&actor[1]>=0&&actor[1]<=height){
      const [a,b]=actor;
      dot(a,b,20);fill("#142229dc");stroke("#ffcc70",2);arrow(a,b,player.angle,"#ffcc70",true);
      // Keep the marker at its exact location. Move only the status
      // captions when the actor approaches a map edge or the toolbar.
      const panel=clamp(a,82,width-82);
      const statusTop=b<174?Math.max(112,b+36):b-66;
      const actionTop=b<174?statusTop+36:b>height-99?statusTop-30:b+35;
      if(player.remaining!==undefined){
        c.textAlign="center";c.textBaseline="middle";c.font='600 13px "Segoe UI",sans-serif';
        c.beginPath();c.roundRect(panel-63,statusTop,126,23,6);fill("#101c22ed");
        c.fillStyle=player.remaining?"#ffaf99":"#7beac5";
        c.fillText(player.remaining+" hostile"+(player.remaining===1?"":"s")+" left",panel,statusTop+11.5);
      }
      if(player.showHealth&&player.health<100){
        c.fillStyle="#142126";c.fillRect(panel-62,statusTop+23,124,7);
        c.fillStyle=player.health<=60?"#ff907d":"#7beac5";
        c.fillRect(panel-61,statusTop+24,122*player.health/100,5);
      }
      if(player.emergency){
        c.strokeStyle="#79caff";c.lineWidth=3;c.beginPath();c.arc(a,b,31,0,Math.PI*2);c.stroke();
      }
      if(player.defense||player.emergency||player.lastStand){
        dot(a,b,27);stroke("#85ffd1",3);
        c.textAlign="center";c.textBaseline="middle";c.font='600 13px "Segoe UI",sans-serif';
        c.beginPath();c.roundRect(panel-78,actionTop,156,25,6);fill("#102826ed");stroke("#85ffd1");
        c.fillStyle=player.lastStand?"#ffb290":player.emergency?"#79caff":"#85ffd1";
        c.fillText(player.lastStand?"Shield down · "+player.health+"%":player.emergency?"Shield test · "+player.health+"%":
          player.defense==="confirmed"?"HP now "+player.health+"%":"Heal test · "+player.health+"% HP",panel,actionTop+12.5);
      }else if(player.hit){
        dot(a,b,29);stroke("#ffab79",3);
        c.textAlign="center";c.textBaseline="middle";c.font='600 13px "Segoe UI",sans-serif';
        c.beginPath();c.roundRect(panel-72,actionTop,144,25,6);fill("#311e1ced");stroke("#f98d71");
        c.fillStyle="#ffcbac";c.fillText("Sweeping Strike [4]",panel,actionTop+12.5);
      }
    }
    const bar=document.getElementById("scale"), step=spacing();
    bar.textContent=+(step.toFixed(2))+" u";bar.style.width=step*scale+"px";
  }
  function hit(xy,points,selected){
    const distances=points.map(p=>{const [a,b]=screen(plane(p));return Math.hypot(xy[0]-a,xy[1]-b)});
    const best=Math.min(...distances);
    if(best>14)return -1;
    return distances[selected]===best?selected:distances.indexOf(best);
  }
  // The dialog can be reopened with this same atlas after closing it.
  // Pending image callbacks and buffers belong only to this canvas.
  function release(){
    view={};
    for(const image of images.values())image.onload=null;
    images.clear();relief.clear();contours.clear();
    for(const g of grids)delete g.gaps;
    edgeSource=edges=undefined;
  }
  function feature(a,b){
    if(!layers.features)return;
    const point=[a,b];
    let first;
    for(const f of nearby(point,point)){
      if(f.kind==="other"||(first&&f.kind!=="trunk")||!contains(f,a,b))continue;
      if(f.kind==="trunk")return f;
      first=f;
    }
    return first;
  }
  resize();
  return {layers,world,screen,zoom,pan,fit,extent,center,draw,resize,release,hit,radiusHandle,ground,isBridge,deckHeight,terrainHeight,possibleWater,
          location:()=>[x,z],scale:()=>scale,feature,coverageAt,reviewAt};
}
