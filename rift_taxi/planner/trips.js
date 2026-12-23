/* The trip picker edits a detached list. Committing the whole list is a
 * single editor transaction. A place or a preview line says nothing about
 * the space between stops. The offline rehearsal checks that separately.
 * Quests and Instant Adventures can practice on the same built-in trails.
 * A CPU run is a standalone preview, never a source of editor points. */
(() => {
  "use strict";
  const $=id=>document.getElementById(id);
  const make=(tag,text,cls)=>{
    const row=document.createElement(tag);
    if(cls)row.className=cls;
    if(text!==undefined)row.textContent=text;
    return row;
  };
  const button=(text,action,cls)=>{
    const row=make("button",text,cls);
    row.type="button";row.onclick=action;return row;
  };
  const glyph=(name,icon)=>{
    const span=make("span");span.innerHTML=icon(name);return span;
  };
  const kinds={questhub:"Quest hub",portal:"Portal",portalworld:"World portal",
    cave:"Cave",dungeon:"Dungeon entrance",other:"Landmark"};
  const abbrev=text=>[...text.replace(/\p{Z}/gu," ").trim()].slice(0,100).join("").trim();
  const plane=p=>[p.xyz[0],p.xyz[2]];
  const same=(a,b)=>a&&b&&Math.hypot(a.xyz[0]-b.xyz[0],a.xyz[2]-b.xyz[2])<1e-5;
  const count=(n,what)=>n+" "+what+(n===1?"":"s");
  const distance=n=>Math.round(n).toLocaleString("en-US")+" u";
  const summaryText=(s,points,zone)=>[zone||(s.zones.length?count(s.zones.length,"zone"):null),
    count(points.length,"point"),distance(s.distance)].filter(Boolean).join(" · ");
  const normalize=s=>s.toLowerCase().replace(/['’]/g,"").trim();
  const tabs=["places","routes","quests","adventure"];
  // These choices describe the starting scenario only. Playback uses the
  // worker's observed objective IDs, progress and totals for every frame.
  const quests={
    wolves:{name:"Thin the pack",targets:"wolves",total:3,leader:"alpha"},
    raiders:{name:"Road raiders",targets:"raiders",total:2,leader:"chief"}
  };
  // Keep the selected offline character for this planner window only.
  // A shard is part of the key. Account names and live IDs are never used.
  const profiles=new Map();
  let character="";
  function profile(){
    if(!profiles.has(character))profiles.set(character,{strikeSeconds:1,credit:new Map()});
    return profiles.get(character);
  }
  const layout=
    '<div id="trip-picker">'+
    '<div id="trip-head"><div id="trip-tabs" role="group" aria-label="Plan by">'+
      '<button type="button" id="trip-places">Places</button>'+
      '<button type="button" id="trip-routes">Routes</button>'+
      '<button type="button" id="trip-quests">Quests</button>'+
      '<button type="button" id="trip-adventure">Instant Adventures</button>'+
    '</div><div id="trip-local" hidden>'+
      '<button id="trip-area" type="button" class="quiet">View terrain</button>'+
      '<button id="trip-trails" type="button" hidden></button>'+
      '<button id="trip-both" type="button" hidden>Preview both legs</button>'+
    '</div></div>'+
    '<div id="trip-body">'+
      '<div id="trip-browser">'+
        '<input id="trip-search" type="search" aria-label="Search zones and places" autocomplete="off">'+
        '<div id="trip-context"></div><div id="trip-results"></div>'+
      '</div>'+
      '<div id="trip-preview">'+
        '<div id="trip-view"><canvas id="trip-map" aria-label="Trip overview"></canvas><div id="trip-markers"></div></div>'+
        '<div id="trip-caption"><div><h3 id="trip-title"></h3><div id="trip-details"></div></div>'+
          '<button id="trip-reverse" type="button" class="quiet" hidden>Reverse</button>'+
          '<button id="trip-clear" type="button" class="quiet">Clear</button></div>'+
        '<div id="trip-stops"></div>'+
        '<div id="trip-safety"></div>'+
        '<div id="trip-playback" hidden></div>'+
      '</div>'+
    '</div>'+
    '<div id="practice-tools" hidden><span id="practice-note">Offline hunt · Simulated mobs</span>'+
      '<label id="player-label">Offline player <select id="practice-player" aria-label="Offline player"></select></label>'+
      '<div id="practice-custom" hidden><input id="practice-name" maxlength="80" placeholder="Name@Shard" aria-label="Character name and optional shard">'+
      '<button type="button" id="practice-add">Use</button></div>'+
      '<label hidden>Strike every <select id="practice-interval"><option value="1">1 s</option>'+
      '<option value="1.5">1.5 s</option><option value="2">2 s</option></select></label>'+
      '<label hidden>Quest <select id="quest-mode"></select></label>'+
      '<label hidden>Starting credit <select id="quest-progress"></select></label>'+
      '<button type="button" id="practice-back" hidden>Back to replay</button>'+
      '<select id="practice-mode" aria-label="CPU practice mode">'+
        '<optgroup label="Off-route pursuit"><option value="pursuit-group">Moving mobs · Group</option>'+
        '<option value="pursuit">Moving mobs · Solo</option></optgroup>'+
        '<optgroup label="Patrol, supplies and beacon"><option value="chain-group">Two quests · Group</option>'+
        '<option value="chain">Two quests · Solo</option></optgroup>'+
        '<optgroup label="On the trail"><option value="group">Stationary · Group</option>'+
        '<option value="solo">Stationary · Solo</option></optgroup></select>'+
      '<button type="button" id="practice-run">Run CPU</button></div>'+
    '<div id="trip-bottom"><label><input id="trip-extend" type="checkbox"> Add to current route</label>'+
      '<span class="spacer"></span><button type="button" id="trip-fight" hidden>With fight</button>'+
      '<button type="button" id="trip-unguided" hidden>Try without guides</button>'+
      '<button type="button" id="trip-guides" hidden>Use checked trail</button></div></div>';

  function open({data,directory,dialog,icon,current,newPoint,imported,commit,section="places",capture=null,
                 views=new Map(),viewSurvey,locationWarning,practice=null}){
    const journey=data.journey?imported(data.journey):null;
    const trails=(data.trails||[]).map(p=>imported(p));
    // Both directions of both variants passed independently. A travel
    // route never acquires an action just because its coordinates match.
    const fights=new Map(),travelOnly=new Map(),practicePlans=new Map();
    for(const [path,encounter] of data.links||[]){
      const plain=imported(path),fight=imported(encounter);
      trails.push(plain);fights.set(plain,fight);travelOnly.set(fight,plain);
      practicePlans.set(plain,path);
    }
    const trees=new Set();
    for(const pair of data.treeTrails||[])for(const doc of pair){
      const trail=imported(doc);
      trees.add(trail);trails.push(trail);
    }
    const access=TaxiZones.trailAccess(directory,trails);
    const travel=pin=>newPoint([pin.x,pin.z],"draw",TaxiZones.placementHeight(pin),abbrev(access.label(pin)));
    // A named objective at the same XZ may be on another floor. Offer
    // only a checked travel route with BOTH endpoints on this terrain,
    // allowing for the map's rounded heights. Never snap to a nearby pin.
    const onFloor=(a,b)=>same(a,b)&&a.xyz[1]!==null&&b.xyz[1]!==null&&Math.abs(a.xyz[1]-b.xyz[1])<.001;
    const routeBetween=(a,b)=>trails.find(p=>onFloor(a,p.points[0])&&onFloor(b,p.points.at(-1)));
    const outline=directory.presets.map(p=>({name:p.name,points:p.places.map(travel)}));
    // Show each verified trail once. The opposite direction is available
    // only if it passed an independent check in the private build.
    const listed=[],reverseOf=new Map();
    for(const p of trails){
      if(reverseOf.has(p))continue;
      // Two trails can share both hubs while using different intermediate
      // stops. Reversal must keep the complete geometry of this choice.
      const back=trails.find(q=>q!==p&&!reverseOf.has(q)&&q.points.length===p.points.length&&
        trees.has(q)===trees.has(p)&&fights.has(q)===fights.has(p)&&
        p.points.every((point,i)=>onFloor(point,q.points.at(-i-1))));
      if(back){reverseOf.set(p,back);reverseOf.set(back,p)}
      listed.push(p);
    }
    const presets=[...(journey?[journey]:[]),...listed,...outline];
    const checked=p=>p&&(trails.includes(p)||p===journey||travelOnly.has(p));
    // A checked bank approach can end a few units from a real pin. Its
    // verified zone belongs in search even if neither endpoint is a pin.
    const localTo=(p,name)=>p.zone?.split(/ → | \/ /).includes(name)||directory.summary(p.points).zones.includes(name);
    const trailsFor=name=>listed.filter(p=>!trees.has(p)&&localTo(p,name));
    const concise=title=>title.replace(/ (?:approach|nearby trail) \(([\d.]+) away\)/gi," ($1 u away)");
    let scope="all",localZone=null;
    const rehearsals=new Map();
    const samples=TaxiAdventureSamples.build(data).filter(item=>{
      const path=access.rehearsal(item,fights);
      if(path)rehearsals.set(item,path);
      return path||!item.alternate;
    });
    // Resolve both catalogs BEFORE adding any imported replay. Only the
    // verified starter patrol needs conversion from a fixed fight to a
    // travel-only copy. Keep its stop and leave the source untouched.
    const plans=new Map();
    for(const item of samples){
      let plan=practicePlans.get(rehearsals.get(item));
      if(!item.itinerary&&data.initial?.name==="Silverwood patrol")
        plan={...data.initial,intent:"travel",points:data.initial.points.map(p=>({...p,action:"travel",radius:null}))};
      if(plan)plans.set(item,plan);
    }
    if(capture)samples.unshift({doc:capture,name:capture.name,zone:"Imported replay",external:true});
    let zone=null,stops=[],preset=null,tab=section,activeSample=null,replay=null;
    let questRoute=plans.keys().next().value;
    let points=[],marks=[],look=[],frame=null,disposed=false,warnings=new Set(),pursuit=null;
    dialog("Plan a trip",layout,()=>{
      if(tab==="quests")throw Error("Choose Run CPU to practice this quest.");
      if($("apply").disabled)throw Error("Choose a place first.");
      const addition=tab==="adventure"?replay.leg():stops;
      const extending=extend();
      const summary=directory.summary(extending?current.points.concat(addition):addition);
      const name=tab==="adventure"?replay.name():tripName();
      const label=tab==="adventure"?replay.zone():!extending&&checked(preset)?preset.zone:summary.label;
      if(!commit({name:abbrev(name),zone:abbrev(label||"Telara"),points:addition,
        extend:extending,original:tab==="adventure"||!checked(preset)?null:{...preset,points:addition}}))
        throw Error("The current draft is still open.");
    },"Create route");
    const root=$("trip-picker"),canvas=$("trip-map"),query=$("trip-search"),list=$("trip-results");
    const modal=$("modal"),markers=$("trip-markers"),context=$("trip-context");
    const extension=$("trip-extend");
    const extend=()=>tab!=="adventure"&&tab!=="quests"&&current.points.length>0&&extension.checked;
    $("trip-bottom").querySelector("label").hidden=!current.points.length;
    $("trip-routes").hidden=!presets.length;
    extension.onchange=()=>{browse();refresh()};
    function requestDraw(){
      if(disposed||frame!==null)return;
      frame=requestAnimationFrame(()=>{
        frame=null;
        if(!disposed&&root.isConnected)map.draw({points,warnings,pursuit});
      });
    }
    const map=createAtlas(canvas,data,requestDraw,{mini:true});
    function layoutMap(){
      if(disposed||!root.isConnected)return;
      map.resize();
      if(look.length)map.fit(look);else map.extent();
      requestDraw();
      markers.replaceChildren();
      // Keep the marker anchor visible. A short leader line lets nearby
      // zone names share a small overview without sitting on the path.
      const width=canvas.clientWidth,height=canvas.clientHeight,taken=[];
      for(const m of marks){
        const [x,y]=map.screen(m.xy);
        if(x<0||x>width||y<0||y>height)continue;
        const node=m.click?button(m.label,m.click):make("span",m.label);
        node.className="trip-pin "+(m.type||"");
        node.title=m.title||m.label;node.style.left=x+"px";node.style.top=y+"px";
        markers.append(node);
        const w=node.offsetWidth,h=node.offsetHeight;
        const dx=w/2+10,dy=h/2+9;
        const offsets=m.type==="place"?[[0,-dy],[0,dy]]:[
          [0,-dy],[0,dy],[dx,0],[-dx,0],[dx,-dy],[-dx,-dy],[dx,dy],[-dx,dy],[0,-dy-25],[0,dy+25],
          [-dx,dy+25],[dx,dy+25],[-dx,-dy-25],[dx,-dy-25],[-dx-32,0],[dx+32,0]];
        let placed=false;
        for(const [a,b] of offsets){
          const left=x+a-w/2,top=y+b-h/2;
          if(left<1||left+w>width-1||top<1||top+h>height-1||taken.some(r=>
            left<r.x+r.w+3&&left+w+3>r.x&&top<r.y+r.h+2&&top+h+2>r.y))continue;
          node.style.left=left+"px";node.style.top=top+"px";
          taken.push({x:left,y:top,w,h});placed=true;
          const line=make("span",undefined,"trip-leader");
          line.style.left=x+"px";line.style.top=y+"px";
          line.style.width=Math.hypot(a,b)+"px";line.style.transform="rotate("+Math.atan2(b,a)+"rad)";
          markers.prepend(line);break;
        }
        if(!placed)node.remove();
        const anchor=make("span",undefined,"trip-anchor "+(m.type||""));
        anchor.style.left=x+"px";anchor.style.top=y+"px";markers.prepend(anchor);
      }
    }
    function preview(route,pins=[],bounds=route.map(plane),warn=false,overlay=null){
      // A short tree example benefits from a close view of the trunk
      // under the avoided straight line. Keep regular overviews uncluttered.
      map.layers.treeSample=tab==="routes"&&(trees.has(preset)||preset?.treeTrial===true)&&!extend();
      warnings=new Set();
      for(let i=1;i<route.length;i++)
        if(warn||route[i-1].xyz[1]===null||route[i].xyz[1]===null)warnings.add(i-1);
      points=route;marks=pins;look=bounds;pursuit=overlay;layoutMap();
    }
    const observer=new ResizeObserver(layoutMap);
    observer.observe(canvas);
    function dispose(){
      disposed=true;replay?.dispose();observer.disconnect();
      if(frame!==null)cancelAnimationFrame(frame);
      map.release();
      // The editor keeps a reusable dialog. Free the detached replay and
      // its callbacks even if the user never opens another dialog.
      if(root.isConnected){$("entry").onsubmit=null;root.remove()}
      modal.removeEventListener("close",closed);
    }
    function closed(){if(!modal.open||!root.isConnected)dispose()}
    modal.addEventListener("close",closed);
    const releaseOnReplace=new MutationObserver(()=>{
      if(!root.isConnected){releaseOnReplace.disconnect();if(!disposed)dispose()}
    });
    releaseOnReplace.observe($("modal-content"),{childList:true});
    const booking=()=>stops.length&&stops.length+(extend()?current.points.length:0)<=500;
    function tripName(){
      if(preset)return preset.name;
      if(!stops.length)return zone?.name||"Choose a starting place";
      const a=stops[0].name,b=stops.at(-1).name;
      return stops.length===1?a:a===b?a+" circuit":a+" to "+b;
    }
    function chooseZone(group){
      zone=group;
      if(tab!=="places"){switchTab("places");return}
      query.value="";browse();refresh();query.focus();
    }
    // Opening a region is a view operation. The user's plan is changed
    // only by Create route, never by exploring a replay or browsing trails.
    function showLocal(name,pair=null){
      const show=!!name&&views.has(name);
      $("trip-local").hidden=!show;
      if(!show)return;
      const local=trailsFor(name),link=$("trip-trails");
      const area=$("trip-area");
      area.title="View surveyed terrain in "+name+" without changing the route";
      area.onclick=()=>{modal.close();viewSurvey(name)};
      // Opening a checked alternative is explicit. Preserve Plot this leg
      // and Add as drawn, including any original missing/blocked endpoint.
      const adventure=tab==="adventure";
      const resolve=p=>access.resolve(p,adventure?name:null);
      const pick=pair?.length===1&&!adventure?access.nearest(resolve(pair[0])):
        pair?.length===2?access.between(resolve(pair[0]),resolve(pair[1])):null;
      const nearby=pick&&(pick.end.offset>0||pair.length===2&&pick.start.offset>0);
      const floorOK=pick&&(pick.end.offset||onFloor(pair.at(-1),pick.trail.points.at(-1)))&&
        (pair.length===1||pick.start.offset||onFloor(pair[0],pick.trail.points[0]));
      // A named practice leg without a quest hub (e.g. Watch patrol)
      // still qualifies by matching both positions and both heights.
      const exact=adventure&&pair?.length===2&&trails.find(p=>p.zone===name&&
        onFloor(pair[0],p.points[0])&&onFloor(pair[1],p.points.at(-1)));
      const match=exact||(floorOK&&localTo(pick.trail,name)&&pick.trail);
      link.hidden=!local.length||tab==="routes"||tab==="adventure"&&pair?.length!==2;
      link.textContent=match?(nearby&&!exact?"Preview nearby trail":"Preview checked trail"):count(local.length,"checked trail");
      link.title=match?match.name:"Browse checked trails in "+name;
      function previewTrail(trail){
        scope="survey";switchTab("routes");localZone=name;
        query.value=name;loadRoute(trail);
        list.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:"nearest"});
        query.select();
      }
      link.onclick=()=>previewTrail(match||local[0]);
      // An optional complete practice run is independent of the original
      // markers. Keep every travel option hidden during holds and transfers.
      const full=adventure&&pair?.length===2&&activeSample?.zone===name&&rehearsals.get(activeSample);
      const both=$("trip-both");
      both.hidden=!full;
      both.title=full?full.name:"";
      both.onclick=full?()=>previewTrail(full):null;
    }
    function add(pin){
      const p=travel(pin);
      if(same(p,stops.at(-1))||(!stops.length&&extend()&&same(p,current.points.at(-1))))return;
      if(stops.length+(extend()?current.points.length:0)>=500){$("problem").textContent="Maximum 500 waypoints.";return}
      stops.push(p);preset=null;
      if(query.value){query.value="";zone=null}
      const top=list.scrollTop;browse();list.scrollTop=top;refresh();query.focus({preventScroll:true});
      $("trip-stops").scrollLeft=$("trip-stops").scrollWidth;
    }
    function row(name,subtitle,symbol,click,options={}){
      const b=button(undefined,click,"trip-row"),body=make("span");
      body.append(make("span",name),make("small",subtitle));b.append(body,glyph(symbol,icon));
      if(options.selected)b.setAttribute("aria-pressed","true");
      if(options.disabled)b.disabled=true;
      if(options.title)b.title=options.title;
      list.append(b);return b;
    }
    function browse(){
      const fromList=list.contains(document.activeElement);
      list.replaceChildren();list.scrollTop=0;context.replaceChildren();
      const token=normalize(query.value),tokens=token.split(/\s+/);
      const matches=str=>tokens.every(t=>normalize(str).includes(t));
      if(tab==="routes"){
        if(listed.length){
          const scopes=[["all","All"],["survey","Terrain"]];
          if(fights.size)scopes.push(["fight","Fights"]);
          if(trees.size)scopes.push(["trees","Trees"]);
          scopes.push(["outline","World map"]);
          for(const [key,label] of scopes){
            const filter=button(label,()=>{
              scope=key;browse();
              // Keep a custom list intact. A selected built-in route
              // should stay visible or switch to the first matching one.
              if(preset&&!list.querySelector('[aria-pressed="true"]')){
                const first=list.querySelector(".trip-row");
                if(first)first.click();
                else{stops=[];preset=null;refresh()}
              }
              context.querySelector('[data-trip-scope="'+key+'"]').focus({preventScroll:true});
            },"quiet");
            filter.dataset.tripScope=key;filter.setAttribute("aria-pressed",String(scope===key));
            context.append(filter);
          }
        }else context.textContent="Choose a route to preview";
        for(const p of presets){
          if(scope==="survey"&&(!checked(p)||trees.has(p))||scope==="outline"&&checked(p)||
             scope==="trees"&&!trees.has(p)||scope==="fight"&&!(p===journey||fights.has(p)))continue;
          if(scope==="survey"&&localZone&&!localTo(p,localZone))continue;
          const s=directory.summary(p.points);
          if(!matches([p.name,p.zone,...s.zones,...p.points.map(q=>q.name)].join(" ")))continue;
          const plain=travelOnly.get(preset)??preset;
          const reverse=reverseOf.has(p)&&reverseOf.get(p)===plain;
          const visible=plain===p||reverse?preset:p;
          const proof=p===journey?"Checked · 1 fight":trees.has(p)?"Checked · "+count(p.points.length-2,"guide"):
            checked(p)?"Checked · "+(visible.zone||"Travel")+
            (fights.has(p)?" · Fight option":""):"Map only · "+count(s.zones.length,"zone");
          row(concise(visible.name),proof+" · "+distance(s.distance),"route",()=>loadRoute(visible),
            {selected:visible===preset,title:visible.name});
        }
      }else if(tab==="quests"){
        context.textContent=count(plans.size,"practice route");
        for(const [item,plan] of plans){
          if(!matches([item.zone,item.name,...(item.itinerary||plan.points).map(p=>p.name)].join(" ")))continue;
          row(item.name,item.zone+" · "+distance(directory.summary(plan.points).distance),"route",
            ()=>loadQuest(item),{selected:questRoute===item,title:plan.name});
        }
      }else if(tab==="adventure"){
        const load=button("Open replay…",()=>{modal.close();$("file").click()},"quiet");
        context.append(make("span","Offline replays"),load);
        for(const item of samples){
          if(!matches([item.zone,item.name,...(item.itinerary||[]).map(p=>p.name)].join(" ")))continue;
          const info=item.external?"":rehearsals.get(item)?" · 2 checked legs":" · Simulated";
          row(item.name,item.zone+info,"play",
            ()=>loadReplay(item),{selected:activeSample===item});
        }
      }else{
        query.placeholder=zone?"Search "+zone.name:"Search zones or places";
        if(zone){
          context.append(button("‹ All zones",()=>chooseZone(null),"quiet"),make("span",zone.name));
        }else context.textContent=token?"Choose a zone or add a place":count(directory.zones.length,"zone")+" · "+count(directory.places.length,"place");
        if(!zone)for(const g of directory.zones){
          if(!matches(g.name))continue;
          const n=trailsFor(g.name).length;
          row(g.name,count(g.places.length,"place")+(n?" · "+count(n,"checked trail"):views.has(g.name)?" · Terrain":""),
            "chevron",()=>chooseZone(g));
        }
        const choices=(zone||directory).places;
        // An exact "Silver Landing" should beat "Divine Landing" in
        // Silverwood, even though the latter also matches both words.
        const rank=p=>10*Number(normalize(p.name)===token)+
          3*Number(normalize(p.name).startsWith(token))+Number(p.kind==="questhub");
        const ordered=token?choices.slice().sort((a,b)=>rank(b)-rank(a)):choices;
        if(zone||token)for(const pin of ordered){
          const kind=kinds[pin.kind]||pin.kind;
          if(!matches([access.label(pin),pin.zone,kind].join(" ")))continue;
          const p=travel(pin);
          const disabled=same(p,stops.at(-1)||(extend()?current.points.at(-1):null));
          const warning=locationWarning?.(pin.x,pin.z,p.xyz[1]);
          const detail=warning?warning.split(" · ")[0]:p.xyz[1]===null?"Map only":"Terrain";
          const pick=access.nearest(pin);
          const info=pick?(pick.end.offset?"Trail "+pick.end.offset.toFixed(1)+" u away":"Trail to pin"):detail;
          const label=[zone?null:pin.zone,pick&&warning?detail:kind,info].filter(Boolean).join(" · ");
          const choice=row(access.label(pin),label,
            disabled?"pin":"plus",()=>add(pin),
            {disabled,title:"Add "+pin.name+" · X "+pin.x+" · Z "+pin.z+(warning?" · "+warning:"")+
              (pick?"\n"+pick.trail.name:"")});
          if(pick)choice.classList.add("trip-access");
        }
      }
      if(!list.childElementCount)list.append(make("p",tab==="quests"&&!plans.size?
        "This map has no checked quest routes.":tab==="adventure"&&!samples.length?
        "Open an adventure replay to inspect active objectives.":"No matches. Try a shorter name."));
      if(fromList)list.querySelector('button[aria-pressed="true"]')?.focus({preventScroll:true});
    }
    function loadRoute(p){
      stops=p.points.slice();preset=p;
      const top=list.scrollTop;browse();list.scrollTop=top;refresh();
    }
    let request=0;
    const questMode=$("quest-mode"),credit=$("quest-progress");
    const player=$("practice-player"),interval=$("practice-interval"),custom=$("practice-custom");
    const input=$("practice-name");
    player.add(new Option("Practice CPU",""));
    const roster=new Set([...(window.taxiCharacters||[]),...profiles.keys()]);
    for(const label of [...roster].filter(Boolean).sort())player.add(new Option(label,label));
    player.add(new Option("Add character…","+"));
    player.value=character;
    function refreshPlayer(){
      // Reopening the exercise revokes every old callback, including a
      // result still in flight and any restart button from another player.
      resetCredit();
      if(tab==="quests")loadQuest(questRoute);else loadReplay(activeSample);
    }
    player.onchange=()=>{
      if(player.value!=="+")character=player.value;
      refreshPlayer();
      if(player.value==="+")input.focus();
    };
    $("practice-add").onclick=()=>{
      const name=input.value.trim().normalize("NFC");
      if(!name||name.length>80||name.split("@").length>2||
         name.split("@").some(part=>part.trim()!==part||!/^[\p{L}\p{N}][\p{L}\p{M}\p{N}’' -]*$/u.test(part))){
        $("problem").textContent="Enter a character name, optionally followed by @Shard.";return;
      }
      const existing=[...player.options].find(o=>o.value.toLowerCase()===name.toLowerCase());
      if(!existing)player.add(new Option(name,name),player.options.length-1);
      player.value=existing?.value||name;input.value="";player.onchange();
    };
    input.onkeydown=e=>{
      if(e.key==="Enter"){e.preventDefault();$("practice-add").click()}
    };
    interval.onchange=()=>{profile().strikeSeconds=Number(interval.value);refreshPlayer()};
    for(const [value,quest] of Object.entries(quests))questMode.add(new Option(quest.name,value));
    function resetCredit(){
      const {total,targets}=quests[questMode.value];
      credit.replaceChildren(new Option("Start fresh","0"));
      for(let i=1;i<=total;i++)credit.add(new Option(i+"/"+total+" "+targets,String(i)));
      credit.add(new Option("All kills credited",String(total+1)));
      credit.value=String(profile().credit.get(questMode.value)||0);
    }
    resetCredit();
    questMode.onchange=()=>{resetCredit();loadQuest(questRoute)};
    credit.onchange=()=>{
      profile().credit.set(questMode.value,Number(credit.value));loadQuest(questRoute);
    };
    function loadQuest(item){
      // Changing routes or starting credit invalidates the old simulation,
      // including a result still in flight. No adventure replay is opened.
      ++request;
      replay?.dispose();replay=null;questRoute=item;
      $("problem").textContent="";$("apply").disabled=true;
      const top=list.scrollTop;browse();list.scrollTop=top;
      const plan=plans.get(item),note=$("trip-safety"),title=$("trip-title");
      delete note.dataset.state;note.classList.remove("caution");
      if(!plan){
        preview([]);title.title=title.textContent="No quest routes available";
        $("trip-details").textContent="";note.textContent="Open a map with checked practice trails.";
        return;
      }
      const {name,targets,total,leader}=quests[questMode.value],start=Number(credit.value);
      title.title=title.textContent=name;
      $("trip-details").textContent=item.zone+" · "+item.name+" · Solo quest";
      note.textContent=start>total?"All kills credited · Follow the trail to the destination.":
        start===total?"Defeat the "+leader+", then continue to the destination.":
        "Defeat "+total+" "+targets+", then the "+leader+" · "+start+"/"+total+" "+targets+" credited";
      preview(plan.points,[{xy:plane(plan.points[0]),label:"Start",type:"actor"},
        {xy:plane(plan.points.at(-1)),label:"Destination",type:"goal"}]);
      configurePractice(item,true);
    }
    function loadReplay(item){
      ++request;
      $("problem").textContent="";
      activeSample=item;replay?.dispose();
      const top=list.scrollTop;browse();list.scrollTop=top;
      replay=TaxiAdventureView.show({item,data,preview,newPoint,icon,abbrev,showLocal,locationWarning});
      configurePractice(item,false);
    }
    function configurePractice(item,quest){
      const plan=plans.get(item);
      const run=$("practice-run"),back=$("practice-back"),mode=$("practice-mode");
      $("practice-tools").hidden=!plan||(!practice&&!quest);
      const adding=player.value==="+";
      custom.hidden=!adding;
      player.parentElement.hidden=!practice;
      interval.parentElement.hidden=!practice||!character||adding;
      interval.value=String(profile().strikeSeconds);
      $("practice-note").hidden=!!practice&&(!!character||adding);
      mode.onchange=()=>{
        $("practice-note").textContent=!practice?"Open the desktop planner to run this quest.":
          !quest&&mode.value.startsWith("chain")?"Offline · Patrol, supplies and beacon":"Offline hunt · Simulated mobs";
      };
      mode.onchange();
      questMode.parentElement.hidden=credit.parentElement.hidden=!quest;
      mode.hidden=quest;
      back.hidden=true;back.onclick=quest?null:()=>loadReplay(item);
      run.hidden=!practice;
      run.disabled=mode.disabled=questMode.disabled=credit.disabled=false;run.textContent="Run CPU";
      if(adding)run.disabled=mode.disabled=questMode.disabled=credit.disabled=true;
      run.onclick=async()=>{
        if(!plan||!practice||item.external||run.disabled)return;
        const key=++request;
        replay?.dispose();replay=null;
        showLocal(null);$("apply").disabled=true;
        $("problem").textContent="";$("trip-safety").textContent="Checking terrain and simulating encounters…";
        $("trip-safety").dataset.state="running";
        $("trip-title").title=$("trip-title").textContent=quest?quests[questMode.value].name:item.name;
        $("trip-details").textContent=item.zone+" · Offline practice";
        run.disabled=mode.disabled=questMode.disabled=credit.disabled=true;run.textContent="Running…";back.hidden=quest;
        try{
          const actor=character?{character,strikeSeconds:profile().strikeSeconds}:undefined;
          const result=await practice(plan,quest?questMode.value:mode.value,quest?Number(credit.value):undefined,actor);
          if(key!==request||disposed||!root.isConnected||!modal.open)return;
          // A restart rehearses the trail anew. Carry over only the
          // observed count, never a selected mob, strike or route index.
          const onRestart=quest?done=>{
            if(key!==request||disposed||!modal.open||run.disabled)return;
            credit.value=String(done);
            profile().credit.set(questMode.value,done);
            run.click();
          }:null;
          replay=TaxiPractice.show({result,preview,icon,zone:item.zone,onRestart});
        }catch(error){
          if(key!==request||disposed||!root.isConnected||!modal.open)return;
          if(quest)loadQuest(item);else loadReplay(item);
          $("problem").textContent=error.message;
        }finally{
          if(key===request&&!disposed){
            run.disabled=mode.disabled=questMode.disabled=credit.disabled=false;run.textContent="Run again";
          }
        }
      };
    }
    function remove(index){
      const rest=stops.slice();rest.splice(index,1);
      if(rest[0]?.kind==="hard_stop"){
        $("problem").textContent="Keep a starting point before the first stop.";return;
      }
      if(same(rest[index-1],rest[index])){
        $("problem").textContent="Those two places would overlap. Remove one first.";return;
      }
      stops=rest;preset=null;browse();refresh();
    }
    function refresh(){
      if(tab==="adventure"||tab==="quests")return;
      $("problem").textContent="";
      const full=extend()?current.points.concat(stops):stops;
      const s=directory.summary(full);
      const pins=tab==="places"&&!extend()&&!preset&&stops.length<=2?stops:null;
      const selectedZone=tab==="places"&&zone?zone.name:checked(preset)&&views.has(preset.zone)?
        preset.zone:s.zones.length===1?s.zones[0]:pins?.length===2?s.zones.at(-1):null;
      showLocal(selectedZone,pins);
      const conflict=extend()&&same(current.points.at(-1),stops[0]);
      $("apply").disabled=!booking()||!!conflict;
      if(conflict)$("problem").textContent="Your route already ends here. Remove the first new point.";
      else if(full.length>500)$("problem").textContent="Maximum 500 waypoints.";
      $("apply").textContent=extend()?"Add to route":stops.length===1?"Start here":"Create route";
      $("trip-clear").hidden=!stops.length;
      const backRoute=stops.length>1&&reverseOf.get(travelOnly.get(preset)??preset);
      const back=travelOnly.has(preset)?fights.get(backRoute):backRoute;
      $("trip-reverse").hidden=stops.length<2||stops.some(p=>p.action==="fight")&&!travelOnly.has(preset)||checked(preset)&&!back;
      $("trip-reverse").onclick=()=>{
        if(checked(preset)){loadRoute(back);return}
        const reversed=stops.slice().reverse();
        reversed[0]={...reversed[0],kind:"guide"};
        stops=reversed;preset=null;browse();refresh();
      };
      $("trip-title").textContent=concise(tripName());
      $("trip-title").title=tripName();
      const place=!extend()&&checked(preset)&&preset.zone?.split(" → ").every(name=>views.has(name))?preset.zone:null;
      $("trip-details").textContent=stops.length?(extend()?"Combined · ":"")+summaryText(s,full,place):
        zone?count(zone.places.length,"place"):"Select a zone on the map or search by name.";
      const chips=$("trip-stops");chips.replaceChildren();
      if(!stops.length)chips.textContent="Add places in visiting order.";
      function allPoints(){
        chips.replaceChildren();
        stops.forEach((p,i)=>{
          const chip=button((i+1)+"  "+p.name,()=>remove(i),"trip-chip");
          chip.append(glyph("x",icon));chip.title="Remove "+p.name;
          chip.setAttribute("aria-label",chip.title);chips.append(chip);
        });
      }
      if(place&&stops.length>7&&preset!==journey){
        // Navigation bends can number in the hundreds. Keep the places
        // and any fight visible together. Expand before editing a guide.
        const variant=fights.get(preset);
        const pinned=stops.slice(1,-1).filter((p,i)=>p.kind==="hard_stop"||variant?.points[i+1].action==="fight");
        const travelStops=pinned.filter(p=>p.kind==="hard_stop"&&p.action==="travel");
        if(travelStops.length)$("trip-details").textContent+=" · "+count(travelStops.length,"travel stop");
        const marker=p=>{
          // Keep the full offsets in the title, safety note and tooltip.
          // Numbered bends remain editable under Show points.
          const label=concise(p.name).replace(/ \([\d.]+ u away\)$/,"");
          const span=make("span",label,"trip-stop"+(p.action==="fight"?" battle":""));
          span.title=p.name;chips.append(span);
        };
        marker(stops[0]);
        pinned.filter(p=>p.action==="fight"||!/^Bend \d+$/.test(p.name)).forEach(marker);
        marker(stops.at(-1));
        const expand=button("Show "+count(stops.length,"point"),()=>{
          allPoints();chips.scrollLeft=0;chips.firstElementChild?.focus({preventScroll:true});
        },"quiet");
        expand.id="trip-expand";chips.append(expand);
      }else if(stops.length)allPoints();
      const note=$("trip-safety");
      delete note.dataset.state;
      const outlineOnly=directory.isOutline(full);
      note.classList.toggle("caution",s.missing>0||outlineOnly);
      note.textContent=!stops.length?"Choose Routes for a ready-made itinerary.":
        s.missing?"Map preview only · "+count(s.missing,"point")+" without terrain height":
        outlineOnly?"Map preview only · The legs between these places are unverified":
        journey&&preset===journey?(extend()?"Adds 1 fight · Check the combined route":"Checked crossing · 1 fight · Auto-defend on"):
        checked(preset)&&!extend()?"Terrain checked · Travel only":stops.length===1?
          "Add a destination or start drawing from this point.":"Straight legs · Check terrain and objects before travel.";
      const trail=stops.length===2&&routeBetween(stops[0],stops[1]);
      const fight=fights.get(preset)||travelOnly.get(preset)||(journey&&stops.length===2&&
        same(journey.points[0],stops[0])&&same(journey.points.at(-1),stops[1])&&journey);
      $("trip-fight").hidden=!fight;
      $("trip-fight").textContent=travelOnly.has(preset)?"Travel only":"With fight";
      $("trip-fight").onclick=()=>{
        if(fight){if(tab==="places"){zone=null;query.value=""}loadRoute(fight)}
      };
      $("trip-guides").hidden=!trail;
      $("trip-guides").onclick=()=>{zone=null;query.value="";loadRoute(trail)};
      $("trip-unguided").hidden=tab!=="routes"||extend()||!trees.has(preset);
      $("trip-unguided").onclick=()=>{
        if(trees.has(preset)&&!extend())loadRoute({name:preset.name+" · Automatic",treeTrial:true,
          points:[stops[0],stops.at(-1)]});
      };
      if((fight||trail)&&!checked(preset)&&!s.missing)note.textContent="A checked path connects these places."+(fight?" Choose travel only or include a fight.":"");
      if(preset?.treeTrial&&!extend())note.textContent="Start and destination only. Create the route, then run it to test automatic tree avoidance.";
      if(checked(preset)&&!extend()){
        if(trees.has(preset)&&tab==="routes")
          note.textContent="The orange strip clips a tree. The green path clears it both ways.";
        if(preset!==journey&&data.obsidian&&stops.length===data.obsidian.guide.length&&
            stops.every(p=>data.obsidian.guide.some(([x,z])=>p.xyz[0]===x&&p.xyz[2]===z)))
          note.textContent="Measured deck · Bank to bank only. Nearby trees and rocks have incomplete data.";
        const offsets=[stops[0],stops.at(-1)].map((p,i)=>{
          const d=p.name.match(/ \(([\d.]+) away\)$/);
          return d?(i?"end":"start")+" "+d[1]+" u from pin":"";
        }).filter(Boolean);
        if(offsets.length)note.textContent+=" · "+offsets.join(" · ");
        if(travelOnly.has(preset)){
          const middle=stops.find(p=>p.action==="fight");
          note.textContent="Fight at "+middle.name+" · Auto-defend on"+(offsets.length?" · "+offsets.join(" · "):"");
        }
      }else if(!preset&&stops.length){
        const [x,y,z]=stops.at(-1).xyz,warning=locationWarning?.(x,z,y);
        if(warning){
          note.classList.add("caution");
          note.textContent=stops.at(-1).name+" · "+warning;
        }
      }
      if(tab==="places"&&zone){
        const pins=zone.places.slice().sort((a,b)=>Number(b.kind==="questhub")-Number(a.kind==="questhub"))
          .map(p=>({xy:[p.x,p.z],label:access.label(p),click:()=>add(p),type:"place",
            title:"Add "+p.name+" · "+(kinds[p.kind]||p.kind)}));
        preview(full,pins,pins.map(p=>p.xy));
      }else if(!stops.length){
        const pins=directory.zones.map(g=>{
          const label=data.places.find(p=>p.kind==="zone"&&p.zone===g.name);
          const mean=k=>g.places.reduce((t,p)=>t+p[k],0)/g.places.length;
          return {label:g.name,xy:label?[label.x,label.z]:[mean("x"),mean("z")],click:()=>chooseZone(g)};
        });
        preview([],pins,directory.places.map(p=>[p.x,p.z]));
      }else{
        const marks=place?
          [{label:"Start",xy:plane(full[0]),type:"actor"},{label:"End",xy:plane(full.at(-1)),type:"goal"},
            ...full.filter(p=>p.action==="fight").map(p=>({label:"Fight · "+concise(p.name),xy:plane(p),type:"battle"}))]:
          s.visits.map(v=>({label:v.zone,xy:plane(full[v.index])}));
        preview(full,marks,full.length===1?[[full[0].xyz[0]-100,full[0].xyz[2]-100],
          [full[0].xyz[0]+100,full[0].xyz[2]+100]]:full.map(plane));
      }
    }
    function switchTab(next){
      ++request;$("practice-tools").hidden=$("practice-back").hidden=true;
      replay?.dispose();replay=null;
      localZone=null;
      showLocal(null);
      tab=next;query.value="";$("problem").textContent="";root.dataset.tab=tab;
      for(const name of tabs)$("trip-"+name).setAttribute("aria-pressed",String(name===tab));
      const exercise=tab==="adventure"||tab==="quests";
      $("trip-bottom").hidden=exercise;
      $("trip-playback").hidden=!exercise;
      $("trip-stops").hidden=exercise;
      $("trip-clear").hidden=exercise||!stops.length;
      $("trip-reverse").hidden=true;
      query.placeholder=tab==="adventure"?"Search adventures":"Search routes or zones";
      query.setAttribute("aria-label",tab==="places"?"Search zones and places":query.placeholder);
      if(tab==="quests")loadQuest(questRoute);
      else if(tab==="adventure"){
        if(samples.length)loadReplay(activeSample||samples[0]);
        else{
          browse();preview([]);$("trip-title").textContent="No replay loaded";$("trip-details").textContent="";
          $("trip-safety").textContent="Choose a taxi.adventure/1 file.";$("apply").disabled=true;
        }
      }else if(tab==="routes"&&!stops.length&&presets.length)loadRoute(presets[0]);
      else{browse();refresh()}
      query.focus({preventScroll:true});
    }
    for(const name of tabs)$("trip-"+name).onclick=()=>switchTab(name);
    $("trip-clear").onclick=()=>{stops=[];preset=null;browse();refresh()};
    query.oninput=()=>{localZone=null;browse()};
    query.onkeydown=e=>{
      if(e.key==="Enter"||e.key==="ArrowDown"){
        e.preventDefault();const first=list.querySelector("button:enabled");
        if(e.key==="Enter")first?.click();else first?.focus();
      }else if(e.key==="Escape"&&query.value){e.preventDefault();query.value="";localZone=null;browse()}
    };
    list.onkeydown=e=>{
      if(e.key!=="ArrowDown"&&e.key!=="ArrowUp")return;
      e.preventDefault();
      const rows=[...list.querySelectorAll("button:enabled")],idx=rows.indexOf(document.activeElement);
      (e.key==="ArrowDown"?rows[idx+1]:(rows[idx-1]||query))?.focus();
    };
    switchTab(section);
  }
  globalThis.TaxiTrips={open};
})();
