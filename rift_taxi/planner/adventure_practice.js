/* Display the offline CPU's decisions on the route it actually walked.
 * show() receives only a worker result. A recording, an imported route or
 * a map click can never issue combat commands or edit the user's draft.
 * Keep every selection, strike, release and received objective update.
 * Compress long stretches of travel only in the playback controls. For
 * pursuit runs, path indexes refer to actor samples, route indexes to the
 * original trail, and positions to this observation's moving units only.
 */
(() => {
  "use strict";
  const $=id=>document.getElementById(id);
  const xy=point=>[point[0],point[2]];
  const maneuver=e=>e.phase&&e.phase!=="trail";
  // Older adventure traces have fixed tasks. Regular quest traces carry
  // their own ordered metadata, with no group rendezvous at the end.
  const adventure=[
    {id:"scouts",label:"Scouts",name:"Defeat scouts",total:2},
    {id:"leader",label:"Captain",name:"Defeat the captain",total:1},
    {id:"join",label:"Regroup",name:"Regroup",total:1}
  ];
  const signal=[
    {id:"supplies",label:"Supplies",name:"Collect signal supplies",total:2},
    {id:"beacon",label:"Beacon",name:"Light the beacon",total:1}
  ];
  function highlights(events){
    const stride=Math.max(1,Math.ceil(events.length/32));
    // Credit can interrupt movement. Keep each local maneuver, including
    // the first observation on the trail after a rejoin or an abandoned chase.
    return events.filter((e,i)=>!i||i===events.length-1||e.action!=="move"||e.update||
      e.phase!==events[i-1].phase||maneuver(e)||e.detour||events[i-1].detour||
      e.questId!==events[i-1].questId||e.state!==events[i-1].state||e.task!==events[i-1].task||
      e.scan!==events[i-1].scan||e.state==="approach"||i%stride===0);
  }
  function describe(e,name,result){
    const quest=result?.quest,objective=quest?.objectives.find(o=>o.id===e.task);
    if(e.state==="complete"){
      if(result.completedQuests&&e.questId==="practice-patrol")return "Regrouped · Next quest: Signal for help";
      return (result.completedQuests?result.completedQuests.length+" quests · ":"")+
        result.kills+(result.kills===1?" kill":" kills")+" · "+result.strikes+" strikes"+
        (result.groupCredits?" · "+result.groupCredits+(result.groupCredits===1?" group credit":" group credits"):"")+
        " · Reached destination";
    }
    if(e.questId==="signal"){
      if(e.update==="group")return "Group collected the remaining supplies · Heading to the beacon";
      if(e.update==="interaction")return e.task==="beacon"?"Supplies ready · Heading to the beacon":"Supplies credited · Finding the next cache";
      if(e.action==="interact")return e.task==="beacon"?"Lighting the beacon":"Collecting supplies";
      if(e.action==="move")return e.task==="beacon"?"Heading to the beacon":"Heading to the supply cache";
    }
    if(quest&&e.update==="kill")return "Kill credited · "+(objective?.name||"All objectives complete");
    if(e.update==="group")return "Group finished the scouts · "+(e.phase?"Ending pursuit":"Dropping the old target");
    if(e.update==="kill")return "Kill credited · "+(e.task==="join"?"Regrouping":e.task==="leader"?"Finding the captain":"Finding the next scout");
    if(e.action==="attack")return name+" · Strike "+e.strikes+(e.health?" · "+e.health+" HP left":" · Defeated");
    if(e.action==="select")return "Targeting "+name;
    if(e.action==="release")return "Stopping movement";
    if(e.action==="move"&&e.phase){
      const prefix=e.detour?"Detour · ":"";
      if(e.phase==="rejoin")return prefix+"Rejoining the trail";
      if(e.phase==="scan")return prefix+"Searching for "+(quest?objective?.label||"targets":e.task==="leader"?"the captain":"scouts");
      if(e.phase==="chase"){
        const mob=e.positions[e.target],pos=result.path[e.index];
        if(!mob)return "Target out of sight";
        // Match the worker's 3D range even though the map projects onto XZ.
        const range=Math.hypot(mob[0]-pos[0],mob[1]-pos[1],mob[2]-pos[2]);
        return prefix+"Chasing "+name+" · "+range.toFixed(1)+" u away";
      }
      if(quest&&!objective)return "Continuing to the destination";
    }
    if(e.state==="search")return e.scan==="following-trail"?"Heading to the search area":"Scanning for eligible hostiles";
    return ({approach:"Closing on "+name,combat:"Waiting for combat to clear",
      cooldown:"Waiting for the next strike",travel:quest?"Continuing to the destination":"Returning to the group",
      "awaiting-progress":"Waiting for objective credit",disengaging:"Clearing the target"})[e.state]||
      "Paused · "+e.reason.replaceAll("-"," ");
  }

  function show({result,preview,icon,zone,onRestart}){
    const events=highlights(result.events),path=result.path;
    const pursuit=result.route?{route:result.route,blockers:result.blockers||[]}:null;
    const mode={solo:"CPU solo",group:"CPU with group",pursuit:"Solo pursuit","pursuit-group":"Group pursuit",
      chain:"Solo","chain-group":"Group"};
    const mobs=new Map(result.mobs.map(m=>[m.id,m]));
    const quest=result.quest,chain=result.mode==="chain"||result.mode==="chain-group";
    const restart=quest&&onRestart;
    const box=$("trip-playback");
    let key;
    if(pursuit){
      key=document.createElement("div");
      key.id="practice-key";
      key.innerHTML='<span class="trail">Trail</span><span class="walked">Walked</span>'+
        (pursuit.blockers.length?'<span class="boulder">Boulder</span>':'');
      $("trip-view").append(key);
    }
    box.innerHTML='<div id="objective-progress"></div><div id="adventure-controls">'+
      '<button id="adventure-play" type="button"></button>'+
      '<button id="adventure-prev" type="button" class="icon" aria-label="Previous decision">'+icon("chevron")+'</button>'+
      '<input id="adventure-seek" type="range" min="0" step="1" aria-label="CPU decision">'+
      '<button id="adventure-next" type="button" class="icon" aria-label="Next decision">'+icon("chevron")+'</button>'+
      (restart?'<button id="practice-restart" type="button" title="Restart the trail with only these confirmed kills"></button>':'')+
      '<button type="button" id="practice-end">Result</button></div>';
    const play=$("adventure-play"),seek=$("adventure-seek"),last=events.length-1;
    seek.max=String(last);
    let index=0,timer=null;
    const caption=()=>{play.innerHTML=icon(timer?"pause":"play")+(timer?"Pause":index===last?"Replay":"Play")};
    function stop(){clearTimeout(timer);timer=null;caption()}
    function draw(){
      const e=events[index],pos=path[e.index],second=e.questId==="signal";
      // Derive the journal from this observation on every seek. Jumping
      // back over a quest change must also restore the old quota labels.
      const tasks=quest?quest.objectives:second?signal:adventure;
      const task=tasks.findIndex(o=>o.id===e.task),target=mobs.get(e.target);
      if(restart){
        const done=e.counts.reduce((sum,n)=>sum+n,0);
        const total=tasks.reduce((sum,o)=>sum+o.total,0);
        $("practice-restart").textContent="Restart at "+done+"/"+total;
        $("practice-restart").onclick=()=>{stop();onRestart(done)};
      }
      const ended=index===last,failed=ended&&result.status!=="complete";
      seek.value=String(index);
      $("adventure-next").disabled=ended;
      $("adventure-prev").disabled=!index;
      $("practice-end").disabled=ended;
      const title=$("trip-title"),note=$("trip-safety");
      title.title=title.textContent=failed?"Practice stopped":ended?(quest?"Quest complete":"Adventure complete"):
        chain&&e.state==="complete"?"Patrol complete":
        tasks[task]?.name||(quest?"Continuing route":"Regroup");
      const chapter=chain?(second?"2/2 · Signal for help":"1/2 · Road patrol"):"";
      $("trip-details").textContent=[result.player?.character,zone,chapter,quest?quest.name:mode[result.mode],e.time+" s",
        e.combat?"In combat":""].filter(Boolean).join(" · ");
      note.textContent=failed?"Stopped · "+e.reason.replaceAll("-"," "):describe(e,target?.name,result);
      note.classList.toggle("caution",failed);
      note.dataset.state=failed?"stopped":e.state;
      const progress=$("objective-progress");
      progress.replaceChildren();
      for(const [i,{label,total}] of tasks.entries()){
        const row=document.createElement("span");
        row.textContent=label+" "+e.counts[i]+"/"+total;
        row.className=e.counts[i]===total?"done":task===i?"active":"";
        progress.append(row);
      }
      // Never substitute a spawn point for an unseen moving mob. Seeking
      // must produce the same frame regardless of the previous observation.
      const visible=pursuit?Object.keys(e.positions):e.visible;
      const position=m=>pursuit?e.positions[m.id]:path[m.index];
      // A scout can still be alive after group credit. Demote it to a
      // neutral pin during rejoin and restore the overview on the trail.
      const changed=pursuit&&e.update==="group";
      const focus=target&&!changed&&position(target);
      const close=!ended&&(pursuit?maneuver(e):focus||visible.length&&e.task!=="join");
      const [x,z]=xy(pos),pins=[{xy:[x,z],label:result.player?.character.split("@")[0]||"You",type:"actor"}];
      if(close){
        if(focus)pins.push({xy:xy(focus),label:target.name,type:"battle"});
        for(const id of visible){
          if(focus&&id===e.target)continue;
          const mob=mobs.get(id);
          pins.push({xy:xy(position(mob)),label:id==="bystander"?"Friendly":id==="decoy"?"Sentry":mob.name});
        }
      }
      // While waiting for credit the worker can already see a possible
      // search point. It has not decided to go there yet.
      // A quest can finish its last kill far from the destination, or
      // start with all kills credited. No new hunt begins on this walk.
      const onward=quest&&task<0&&!ended;
      if((task>=0||onward)&&e.state!=="awaiting-progress"&&(!close||changed||(!focus&&e.waypoint))){
        const trail=result.route||path;
        const goal=e.waypoint||(onward?trail.at(-1):trail[result.markers[task]]);
        pins.push({xy:xy(goal),label:e.phase==="rejoin"?"Rejoin":onward?"Destination":
          second?(e.task==="beacon"?"Beacon":"Supplies"):
          e.task==="join"?"Group":"Search area",type:"goal"});
      }
      if(pursuit){
        // Include every bend around an obstacle and no future movement.
        // Full views fit both paths so a failed chase remains visible.
        const walked=path.slice(0,e.index+1);
        // fit() adds enough padding to include the 20-unit sight radius.
        const bounds=close?[[x-18,z-18],[x+18,z+18]]:result.route.concat(walked).map(xy);
        preview(walked.map(xyz=>({xyz})),pins,bounds,false,pursuit);
      }else{
        const lo=close?Math.max(0,e.index-150):0,hi=close?Math.min(path.length-1,e.index+150):path.length-1;
        const trail=[];
        for(let i=lo;i<hi;i+=close?1:5)trail.push({xyz:path[i]});
        trail.push({xyz:path[hi]});
        preview(trail,pins,close?[[x-26,z-26],[x+26,z+26]]:trail.map(p=>xy(p.xyz)));
      }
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
    return {dispose(){stop();box.replaceChildren();key?.remove();preview([])}};
  }
  globalThis.TaxiPractice=Object.freeze({show,highlights,describe});
})();
