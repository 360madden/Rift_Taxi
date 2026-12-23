/* Display the offline CPU's decisions on the route it actually walked.
 * show() receives only a worker result. A recording, an imported route or
 * a map click can never issue combat commands or edit the user's draft.
 * Keep every selection, strike, release and received objective update.
 * Compress long stretches of travel only in the playback controls.
 */
(() => {
  "use strict";
  const $=id=>document.getElementById(id);
  const xy=point=>[point[0],point[2]];
  function highlights(events){
    const stride=Math.max(1,Math.ceil(events.length/32));
    return events.filter((e,i)=>!i||i===events.length-1||e.action!=="move"||
      e.state!==events[i-1].state||e.task!==events[i-1].task||
      e.scan!==events[i-1].scan||e.state==="approach"||i%stride===0);
  }
  function describe(e,name,result){
    if(e.update==="group")return "Group finished the scouts · Dropping the old target";
    if(e.update==="kill")return "Kill credited · "+(e.task==="join"?"Regrouping":e.task==="leader"?"Finding the captain":"Finding the next scout");
    if(e.action==="attack")return name+" · Strike "+e.strikes+(e.health?" · "+e.health+" HP left":" · Defeated");
    if(e.action==="select")return "Targeting "+name;
    if(e.action==="release")return "Stopping movement";
    if(e.state==="complete")return result.kills+" kills · "+result.strikes+" strikes"+
      (result.groupCredits?" · 1 group credit":"")+" · Reached destination";
    if(e.state==="search")return e.scan==="following-trail"?"Heading to the search area":"Scanning for eligible hostiles";
    return ({approach:"Closing on "+name,combat:"Waiting for combat to clear",
      cooldown:"Waiting for the next strike",travel:"Returning to the group",
      "awaiting-progress":"Waiting for objective credit",disengaging:"Clearing the target"})[e.state]||
      "Paused · "+e.reason.replaceAll("-"," ");
  }

  function show({result,preview,icon,zone}){
    const events=highlights(result.events),path=result.path;
    const mobs=new Map(result.mobs.map(m=>[m.id,m]));
    const tasks=["scouts","leader","join"],names=["Defeat scouts","Defeat the captain","Regroup"];
    const box=$("trip-playback");
    box.innerHTML='<div id="objective-progress"></div><div id="adventure-controls">'+
      '<button id="adventure-play" type="button"></button>'+
      '<button id="adventure-prev" type="button" class="icon" aria-label="Previous decision">'+icon("chevron")+'</button>'+
      '<input id="adventure-seek" type="range" min="0" step="1" aria-label="CPU decision">'+
      '<button id="adventure-next" type="button" class="icon" aria-label="Next decision">'+icon("chevron")+'</button>'+
      '<button type="button" id="practice-end">Result</button></div>';
    const play=$("adventure-play"),seek=$("adventure-seek"),last=events.length-1;
    seek.max=String(last);
    let index=0,timer=null;
    const caption=()=>{play.innerHTML=icon(timer?"pause":"play")+(timer?"Pause":index===last?"Replay":"Play")};
    function stop(){clearTimeout(timer);timer=null;caption()}
    function draw(){
      const e=events[index],pos=path[e.index],task=tasks.indexOf(e.task),target=mobs.get(e.target);
      const ended=index===last,failed=ended&&result.status!=="complete";
      seek.value=String(index);
      $("adventure-next").disabled=ended;
      $("adventure-prev").disabled=!index;
      $("practice-end").disabled=ended;
      const title=$("trip-title"),note=$("trip-safety");
      title.title=title.textContent=failed?"Practice stopped":ended?"Adventure complete":names[task]||"Regroup";
      $("trip-details").textContent=[zone,result.mode==="solo"?"CPU solo":"CPU with group",e.time+" s",
        e.combat?"In combat":""].filter(Boolean).join(" · ");
      note.textContent=failed?"Stopped · "+e.reason.replaceAll("-"," "):describe(e,target?.name,result);
      note.classList.toggle("caution",failed);
      note.dataset.state=failed?"stopped":e.state;
      const progress=$("objective-progress");
      progress.replaceChildren();
      for(const [i,label] of ["Scouts","Captain","Regroup"].entries()){
        const row=document.createElement("span"),total=i?1:2;
        row.textContent=label+" "+e.counts[i]+"/"+total;
        row.className=e.counts[i]===total?"done":task===i?"active":"";
        progress.append(row);
      }
      // Zoom while selecting nearby units, then restore the full trail.
      // Labels for rejected candidates are neutral, not attack markers.
      const close=!ended&&(target||e.visible.length&&task!==2);
      const [x,z]=xy(pos),pins=[{xy:[x,z],label:"You",type:"actor"}];
      if(close){
        if(target)pins.push({xy:xy(path[target.index]),label:target.name,type:"battle"});
        for(const id of e.visible){
          if(id===e.target)continue;
          const mob=mobs.get(id);
          pins.push({xy:xy(path[mob.index]),label:id==="bystander"?"Friendly":id==="decoy"?"Sentry":mob.name});
        }
      }else if(task>=0){
        pins.push({xy:xy(path[result.markers[task]]),label:task===2?"Group":"Search area",type:"goal"});
      }
      const lo=close?Math.max(0,e.index-150):0,hi=close?Math.min(path.length-1,e.index+150):path.length-1;
      const trail=[];
      for(let i=lo;i<hi;i+=close?1:5)trail.push({xyz:path[i]});
      trail.push({xyz:path[hi]});
      preview(trail,pins,close?[[x-26,z-26],[x+26,z+26]]:trail.map(p=>xy(p.xyz)));
      caption();
    }
    function go(i){stop();index=Math.max(0,Math.min(last,i));draw()}
    function advance(){
      draw();
      if(index===last||!box.isConnected||!$("modal").open||document.hidden){stop();return}
      const e=events[index];
      timer=setTimeout(()=>{
        if(!box.isConnected||!$("modal").open||document.hidden){stop();return}
        index++;advance();
      },e.update||e.action==="attack"||e.action==="select"?950:e.action==="move"?225:440);
      caption();
    }
    $("adventure-prev").onclick=()=>go(index-1);
    $("adventure-next").onclick=()=>go(index+1);
    $("practice-end").onclick=()=>go(last);
    seek.oninput=()=>go(+seek.value);
    play.onclick=()=>{
      if(timer){stop();return}
      if(index===last)index=0;
      advance();
    };
    advance();
    return {dispose(){stop();box.replaceChildren()}};
  }
  globalThis.TaxiPractice=Object.freeze({show,highlights,describe});
})();
