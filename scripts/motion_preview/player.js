// Single-page offline playback. The display consumes static JSON only.
// Time, distance and key state are independently recoverable when seeking.
import * as T from 'three';
import {createWorld, dispose, prepareSurfaces} from './world.js';
import {runner} from './runner.js';
import {trajectory,follow} from './playback.js';

const $ = id => document.getElementById(id);
const scenarios = JSON.parse($('data').textContent);
const hasRecording = scenarios.some(s=>s.recorded);
const canvas = $('world');
const panels = Array.from(document.querySelectorAll('.panel'));
const rows = Array.from(document.querySelectorAll('#bands div'));
const clamp = (x,a,b)=>Math.min(b,Math.max(a,x));
const ftime = v => v.toFixed(2)+'s';
const metric = t => {
  const holds = t.keys.filter(k=>k[2]==='W');
  const total = holds.reduce((sum,[a,b])=>sum+b-a,0);
  return {holds,total,duty:total/t.span};
};

function HUD(panel) {
  panel.append($('panel').content.cloneNode(true));
  const one=selector=>panel.querySelector(selector);
  const stats=panel.querySelectorAll('.stat strong');
  const keys=Array.from(panel.querySelectorAll('kbd'));
  const pace=one('.pace'),clock=one('.clock');
  return {
    reset(track,old,recorded) {
      const {holds,duty}=metric(track);
      one('.tag').textContent=old && recorded ? 'Recorded positions' : 'Local simulation';
      one('h2').textContent=old ? (recorded?'Earlier run':'Short steps') : 'Continuous run';
      stats[0].textContent=holds.length;
      one('.stat span').textContent=holds.length===1?'W press':'W presses';
      stats[1].textContent=(duty*100).toFixed(duty>.99999?0:1)+'%';
    },
    draw(path,t,speed) {
      const active=path.keys.filter(([a,b])=>t>=a && t<b).map(k=>k[2]);
      for(const key of keys) key.classList.toggle('active',active.includes(key.textContent));
      const move=active.includes('W'), turn=active.includes('A')||active.includes('D');
      const text= t>=path.span ? 'Approach ended' : move ? (turn?'Running turn':'Forward') :
        turn?'Standing turn':'Keys up';
      const value = speed>.15 ? text+' · '+speed.toFixed(1)+' u/s' : text;
      if (pace.textContent!==value) pace.textContent=value;
      clock.textContent=ftime(Math.min(path.span,t));
    }
  };
}

function information(scenario) {
  const list = scenario.recorded ? scenarios.filter(s=>s.recorded) : [scenario];
  const [left,right]=[0,1].map(i=>list.reduce((n,s)=>n+metric(s.tracks[i]).holds.length,0));
  const label=scenario.recorded?'Across '+list.length+' approaches':'Three bends';
  $('summary').innerHTML=label+' · <span>'+left+' forward presses</span> → <span>'+right+
    (right===1?' press':' presses')+'</span>';
  $('note').textContent=scenario.recorded
    ? 'Original 3D scene. Recorded facing is estimated from travel. The continuous approach is simulated.'
    : 'Both runs use the same synthetic guide. Colored bars show forward holds. No game input.';
  document.title='RIFT Taxi · '+(scenario.recorded?'Recorded movement':'Offline rehearsal');
}

const hud=panels.map(HUD);
let renderer, world, pose, paths, trails, index=0, width=0, height=0;
let duration=0, t=0, playing=false, rate=1, dirty=true, rotate=0, zoom=1;
let previous=performance.now();
const camera = new T.PerspectiveCamera(41,1,.06,275);
const view=$('view'), play=$('play'), loop=$('loop'), scrub=$('scrub');
const layout=$('layout'), main=document.querySelector('main');
const repeating=()=>loop.getAttribute('aria-pressed')==='true';

function label(i) {
  if (scenarios[i].recorded) return 'Approach '+String(i+1).padStart(2,'0');
  return hasRecording?'Three bends':['Three bends','Fast turns','Reversed keys'][i] || 'Course '+(i+1);
}

// The overhead view shows the distance actually covered as a solid
// ribbon. A faint continuation shows where the samples will go. Both
// paths share one origin and coordinate transform for this approach.
function ribbon(path,color) {
  const xyz=[], mark=[];
  const length=path.sample(path.span+.5).s;
  const count=Math.max(2,Math.ceil(length/.12));
  for(let k=0;k<=count;k++) {
    const p=path.byDistance(length*k/count);
    for(const side of [-1,1]) {
      const x=p.x+Math.cos(p.h)*side*.114, z=p.z+Math.sin(p.h)*side*.114;
      xyz.push(x,world.terrain.height(x,z)+.056,z);
    }
    const i=k*2;
    if (k>0) mark.push(i-2,i-1,i,i,i-1,i+1);
  }
  const geom=new T.BufferGeometry();
  geom.setAttribute('position',new T.Float32BufferAttribute(xyz,3));
  geom.setIndex(mark);
  const full=new T.Mesh(geom,new T.MeshBasicMaterial({
    color,side:T.DoubleSide,transparent:true,depthWrite:false,opacity:.32
  }));
  const past=new T.Mesh(geom.clone(),new T.MeshBasicMaterial({color,side:T.DoubleSide}));
  world.scene.add(full,past);
  return (visible,distance)=>{
    full.visible=past.visible=visible;
    if(visible) past.geometry.setDrawRange(0,6*Math.floor(distance/length*count));
  };
}

function visible(i) {
  return layout.value==='split' || (layout.value==='solo' ? i===1 : i===0);
}

// When a single runner finishes, advance immediately after its settling
// samples. The split view waits for the slower approach at the same rate.
function relayout() {
  main.dataset.layout=layout.value;
  duration=Math.max(...paths.filter((_,i)=>visible(i)).map(p=>p.span))+.5;
  for(let j=0;j<2;j++) {
    rows[j].replaceChildren();
    if(!visible(j)) continue;
    for (const [a,b] of metric(paths[j]).holds) {
      const tick=document.createElement('i');
      tick.style.left=100*a/duration+'%';
      tick.style.width=100*(b-a)/duration+'%';
      rows[j].append(tick);
    }
  }
  t=Math.min(t,duration);
  scrub.max=duration;
  $('end').textContent=ftime(duration);
  dirty=true;
}

function choose(i) {
  index=i;
  const s=scenarios[i];
  t=0;
  previous=performance.now();
  if (world) dispose(world.scene);
  world=createWorld(s,127+i*101);
  pose=runner(world.scene);
  paths=s.tracks.map(trajectory);
  trails=paths.map((p,i)=>ribbon(p,i?0x0a8880:0xd2591e));
  Array.from($('scenes').children).forEach((b,n)=>b.setAttribute('aria-pressed',String(n===index)));
  layout.querySelector('[value=prior]').textContent=s.recorded?'Earlier run':'Short steps';
  for (let j=0;j<2;j++) hud[j].reset(paths[j],j===0,s.recorded);
  information(s);
  relayout();
  previous=performance.now();
}

// Follow the subject with a camera bearing smoothed separately from
// the actual positions. No camera smoothing is applied to the feet.
function frame(path,sec,aspect,index) {
  const {terrain,illuminate}=world;
  const p=pose(path,sec,terrain);
  trails.forEach((set,i)=>set(view.value==='trail' && i===index,p.s));
  follow(camera,path,sec,terrain,p,{
    aspect,view:view.value,split:layout.value==='split',rotate,zoom
  });
  illuminate(p.x,p.y,p.z,sec);
  return p.speed;
}

function draw() {
  const rect=canvas.getBoundingClientRect();
  if (width!==rect.width || height!==rect.height) {
    width=rect.width;
    height=rect.height;
    renderer.setSize(width,height,false);
  }
  renderer.setScissorTest(true);
  panels.forEach((panel,i)=>{
    if(!visible(i)) return;
    const r=panel.getBoundingClientRect();
    const x=r.left-rect.left,y=rect.bottom-r.bottom;
    renderer.setViewport(x,y,r.width,r.height);
    renderer.setScissor(x,y,r.width,r.height);
    const speed=frame(paths[i],t,r.width/r.height,i);
    renderer.render(world.scene,camera);
    hud[i].draw(paths[i],t,speed);
  });
  scrub.value=t;
  $('elapsed').textContent=ftime(t);
  document.querySelector('#bands b').style.left=(t/duration*100)+'%';
  dirty=false;
}

function pause(yes) {
  playing=!yes;
  previous=performance.now();
  play.querySelector('path').setAttribute('d',yes?'M6 3L21 12 6 21Z':'M5 4h5v16H5ZM14 4h5v16h-5Z');
  play.setAttribute('aria-label',yes?'Play':'Pause');
}

function tick(now) {
  if (playing && !document.hidden) {
    t+=clamp((now-previous)/1000,0,.25)*rate;
    if (t>=duration) {
      if(repeating()) t=0;
      else choose((index+1)%scenarios.length);
    }
    dirty=true;
  }
  previous=now;
  if (dirty) draw();
  requestAnimationFrame(tick);
}

// Playback controls act inside this document only. Keyboard shortcuts
// leave native buttons, range sliders and select menus accessible.
function controls() {
  scenarios.forEach((s,i)=>{
    const b=document.createElement('button');
    b.textContent=label(i);
    b.onclick=()=>choose(i);
    $('scenes').append(b);
  });
  play.onclick=()=>{ if(t>=duration)t=0; pause(playing); };
  $('reset').onclick=()=>{ t=0; dirty=true; previous=performance.now(); };
  $('speed').onchange=e=>rate=Number(e.target.value);
  loop.onclick=()=>loop.setAttribute('aria-pressed',String(!repeating()));
  layout.onchange=relayout;
  const focus=$('focus');
  focus.onclick=()=>{
    const active=main.classList.toggle('focused');
    main.classList.toggle('touch',matchMedia('(pointer: coarse)').matches);
    focus.setAttribute('aria-pressed',String(active));
    focus.title=active?'Show controls (Esc)':'Hide controls (F)';
    focus.setAttribute('aria-label',active?'Show controls':'Hide controls');
    focus.blur();
    dirty=true;
  };
  view.onchange=()=>{ rotate=0; zoom=1; dirty=true; };
  scrub.oninput=()=>{ pause(true); t=Number(scrub.value); dirty=true; };
  window.addEventListener('keydown',e=>{
    if(e.code==='Escape' && main.classList.contains('focused')) {
      focus.click(); return;
    }
    if (e.target.matches('select,button,input') || e.ctrlKey || e.altKey || e.metaKey) return;
    switch(e.code) {
      case 'Space':play.click();break;
      case 'KeyR':$('reset').click();break;
      case 'KeyF':focus.click();break;
      case 'KeyC':view.selectedIndex=(view.selectedIndex+1)%view.length;view.onchange();break;
      case 'ArrowRight':case 'ArrowLeft':
        pause(true); t=clamp(t+(e.code==='ArrowRight' ? .1 : -.1),0,duration);dirty=true;break;
      default:return;
    }
    e.preventDefault();
  });
  let drag;
  canvas.title='Drag to orbit · Scroll to zoom · Double-click to reset';
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);
    drag={x:e.clientX,angle:rotate,y:e.clientY,scale:zoom};
  };
  canvas.onpointermove=e=>{
    if (!drag||!canvas.hasPointerCapture(e.pointerId)) return;
    rotate=drag.angle+(e.clientX-drag.x)*.009;
    zoom=clamp(drag.scale+(e.clientY-drag.y)*.004,.72,1.45);
    dirty=true;
  };
  canvas.onlostpointercapture=()=>{ drag=null; };
  canvas.ondblclick=view.onchange;
  canvas.addEventListener('wheel',e=>{
    e.preventDefault();
    zoom=clamp(zoom*Math.exp(.001*e.deltaY),.72,1.45);
    dirty=true;
  },{passive:false});
  new ResizeObserver(()=>{dirty=true;}).observe(canvas);
  document.addEventListener('visibilitychange',()=>{previous=performance.now();});
}

function failure() {
  $('error').hidden=false;
  $('error').textContent='The 3D view needs a browser with WebGL 2. Turn on hardware acceleration, then reopen the file.';
  pause(true);
}
async function start() {
  await prepareSurfaces();
  renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'high-performance'});
  renderer.setPixelRatio(Math.min(1.5,devicePixelRatio));
  renderer.shadowMap.enabled=true;
  renderer.shadowMap.type=T.PCFSoftShadowMap;
  canvas.addEventListener('webglcontextlost',failure);
  canvas.addEventListener('webglcontextrestored',()=>{$('error').hidden=true;dirty=true;});
  controls();
  choose(0);
  draw();
  $('stage').setAttribute('aria-busy','false');
  pause(matchMedia('(prefers-reduced-motion: reduce)').matches);
  requestAnimationFrame(tick);
}

start().catch(err=>{
  failure();
  console.error(err);
});
