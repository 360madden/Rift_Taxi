/* A snapshot preview can export the current pair of positions as a
 * travel draft. It never joins separate frames into a navigable track. */
(() => {
  "use strict";
  const $=id=>document.getElementById(id);
  const plane=p=>[p.xyz[0],p.xyz[2]];
  function show({item,data,preview,newPoint,icon,abbrev,showLocal,locationWarning}){
    const frames=TaxiAdventure.replay(item.doc,data.places);
    let index=0,timer=null,points=[];
    const box=$("trip-playback");
    box.innerHTML='<div id="objective-progress"></div><div id="adventure-controls">'+
      '<button id="adventure-play" type="button"></button>'+
      '<button id="adventure-prev" type="button" class="icon" aria-label="Previous snapshot">'+icon("chevron")+'</button>'+
      '<input type="range" id="adventure-seek" min="0" aria-label="Adventure snapshot" step="1">'+
      '<button id="adventure-next" type="button" class="icon" aria-label="Next snapshot">'+icon("chevron")+'</button>'+
      '<span id="adventure-time"></span></div>';
    const play=$("adventure-play"),seek=$("adventure-seek");
    seek.max=String(frames.length-1);
    const point=(row,label)=>newPoint(plane(row),"draw",row.xyz[1]??undefined,abbrev(label));
    const caption=()=>{
      play.innerHTML=icon(timer?"pause":"play")+(timer?"Pause":index===frames.length-1?"Replay":"Play");
    };
    function stop(){if(timer!==null)clearInterval(timer);timer=null;caption()}
    function update(){
      const {state,zone,objective,target,quest,reason,frame}=frames[index];
      seek.value=String(index);
      $("adventure-time").textContent=(index+1)+" / "+frames.length;
      $("adventure-prev").disabled=!index;
      $("adventure-next").disabled=index===frames.length-1;
      play.disabled=frames.length===1;
      caption();
      const label=$("trip-title"),detail=$("trip-details"),status=$("trip-safety");
      label.textContent=objective?.name||reason;label.title=label.textContent;
      detail.textContent=[zone,(item.external?"Imported":"Simulated")+" · "+Number(frame.time.toFixed(1))+" s",
        target?reason:null].filter(Boolean).join(" · ");
      status.dataset.state=state;
      status.classList.toggle("caution",!target&&state!=="complete");
      const progress=$("objective-progress");
      progress.replaceChildren();
      for(const o of quest?.domain==="instant"?quest.objectives:[]){
        const row=document.createElement("span");
        row.className=o.complete||o.total>0&&o.done>=o.total?"done":o===objective?"active":"";
        row.textContent=o.name+"  "+o.done+(o.total?" / "+o.total:"");
        row.title=row.textContent;progress.append(row);
      }
      progress.hidden=!progress.childElementCount;
      points=[];
      const pins=[];
      if(zone&&state!=="stale"&&state!=="dead"){
        points.push(point(frame,"Current position"));
        pins.push({xy:plane(frame),label:"You",type:"actor"});
      }
      if(target){
        const d=Math.hypot(target.xyz[0]-frame.xyz[0],target.xyz[2]-frame.xyz[2]);
        if(d>=1e-5){
          points.push(point(target,objective.name));
          pins.unshift({xy:plane(target),label:"Objective",type:"goal"});
          status.textContent=(d<.1?"<0.1":Number(d.toFixed(1)))+" u · "+
            (points.some(p=>p.xyz[1]===null)?"Map preview only · Missing terrain":"Plot this leg to check the path.");
          const warnings=points.map(({xyz:[x,y,z]})=>locationWarning?.(x,z,y));
          const warning=warnings.findIndex(Boolean);
          if(warning>=0){
            status.classList.add("caution");
            status.textContent=(warning?"Objective":"Start")+" · "+warnings[warning];
          }
        }else{
          const y=frame.xyz[1],v=target.xyz[1];
          status.textContent=y===null||v===null?"Same map position · Height unknown":
            Math.abs(y-v)>.1?"Same map position · Height differs":"At the marker · Waiting for progress";
        }
      }else status.textContent=state==="complete"?"All objectives finished.":state==="combat"?
        "Travel paused · The next clear snapshot selects a fresh marker.":"No travel target · "+reason;
      const area=points.length===1?[[frame.xyz[0]-60,frame.xyz[2]-60],[frame.xyz[0]+60,frame.xyz[2]+60]]:
        points.map(plane);
      // A matched trail opens its own preview. Leave the recorded arm,
      // including its XYZ and objective, unchanged for Plot this leg.
      showLocal?.(item.external?null:zone,points);
      preview(points,pins,area,status.classList.contains("caution"));
      $("apply").textContent="Plot this leg";$("apply").disabled=points.length!==2;
    }
    function go(i){stop();index=Math.max(0,Math.min(frames.length-1,i));update()}
    $("adventure-prev").onclick=()=>go(index-1);
    $("adventure-next").onclick=()=>go(index+1);
    seek.oninput=()=>go(+seek.value);
    play.onclick=()=>{
      if(timer!==null){stop();return}
      if(index===frames.length-1)index=0;
      timer=setInterval(()=>{
        if(!box.isConnected||!$("modal").open||document.hidden){stop();return}
        if(++index===frames.length-1)stop();
        update();
      },1200);
      update();
    };
    update();
    return {dispose:()=>{stop();box.replaceChildren()},leg:()=>points,
      name:()=>frames[index].objective?.name,zone:()=>frames[index].zone};
  }
  globalThis.TaxiAdventureView={show};
})();
