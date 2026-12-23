/* Synthetic Instant Adventure examples for TaxiAdventure.replay(doc, places).
 * TaxiAdventureSamples.build(data) uses only the embedded offline map. Its
 * named pins and starter route are real editor inputs. All quest names, group
 * counts, timing, fights and transfers are invented for practice. No game
 * reads, spawn locations, commands, routes between hubs or execution flags.
 */
(() => {
  "use strict";
  const world="telara-world";
  // Resolve the precise quest hub, never its nearby portal or the
  // approximate center of a zone. Coordinates stay in the private map.
  const areas=[
    ["Freemarch","Ark of the Ascended","King's Retreat","Kelari Refuge"],
    ["Gloamwood","Gloamwood Pines","Silkweb Outpost","Gnarlwood Post"],
    ["Stonefield","Camp Fergos","Granite Falls","Quarrystone Base Camp"],
    ["Silverwood","Quicksilver College","Argent Glade","Marsh House"],
    ["Scarwood Reach","Kain's Command","Grove Keepers' House","Keenblade Barricade"],
    ["Stillmoor","Phoenix Rise","Broken Vale","Wolfsbane"],
    ["Shimmersand","Fortune's Shore","Nomad's Furnace","Khaliti Refuge"],
    ["Ember Isle","Talos Landing","Ember Watch","Atia"]
  ];
  const finite=n=>Number.isFinite(n)&&Math.abs(n)<=1e6;

  function hubs(places,zone,zoneId,names){
    const pins=[];
    for(const name of names){
      const matches=places.filter(p=>p.kind==="questhub"&&!p.approximate&&p.zone===zone&&p.name===name);
      if(matches.length!==1)return;
      const {x,z}=matches[0];
      if(!finite(x)||!finite(z)||pins.some(p=>p.xyz[0]===x&&p.xyz[2]===z))return;
      pins.push({name,zoneId,xyz:[x,null,z]});
    }
    return pins;
  }

  function patrol(data,zoneId){
    // Only map the known starter to this exercise. Never reinterpret an
    // arbitrary imported document or infer its zone from nearby labels.
    const p=data.initial,model=data.model;
    if(p?.name!=="Silverwood patrol"||p.zone!=="Silverwood"||p.mapId!==world||
       !data.mapSha256||p.mapSha256!==data.mapSha256||!data.alternatingTriangles||
       model?.status!=="arrived"||model.surfaceModel!==true||!model.releasedAtEnd||
       model.gameInputSent!==false||!Array.isArray(p.points)||p.points.length!==7)return;
    const names=["West trail","Approach","North bend","Guard post","Low road","East bend","Lookout"];
    if(!names.every((name,i)=>{
      const q=p.points[i];
      return q?.name===name&&Array.isArray(q.xyz)&&q.xyz.length===3&&
        finite(q.xyz[0])&&finite(q.xyz[1])&&finite(q.xyz[2]);
    }))return;
    return p.points.map(({name,xyz})=>({name,xyz,zoneId}));
  }

  function frame(time,actor,first,next,work,combat=false){
    const {zoneId}=actor;
    const task=(pin,id,done,total)=>({id,name:"Group at "+pin.name,done,total,complete:done===total,
      markers:[{id:"practice-"+id,xyz:[...pin.xyz],zoneId:pin.zoneId}]});
    const objectives=[task(first,"rally",Math.min(work,3),3)];
    if(work>=3)objectives.push(task(next,"regroup",work-3,2));
    return {time,zoneId,xyz:[...actor.xyz],combat,alive:true,instance:false,
      quest:{id:"practice-"+first.name,name:first.name+" practice",domain:"instant",
             complete:work===5,failed:false,objectives}};
  }

  function sample(zone,pins,route,transfer){
    // On the patrol, follow measured points. Other examples keep the
    // actor at a named hub as the hypothetical group updates its progress.
    const [start,first,next]=pins;
    const at=(time,i,work,combat)=>frame(time,route?route[i]:start,first,next,work,combat);
    const frames=[at(0,0,0),at(3,1,1),at(5,2,2,true),at(6,2,3,true)];
    let resume=7;
    if(zone==="Stillmoor"){
      frames.push(at(12,2,3)); // A six-second gap requires a fresh sample.
      resume=13;
    }else if(zone==="Stonefield"||zone==="Scarwood Reach"){
      const pause=at(7,2,3);
      if(zone==="Stonefield")pause.alive=false;
      else pause.instance=true;
      frames.push(pause,at(8,2,3));
      resume=9;
    }
    frames.push(at(resume,2,3),at(resume+5,4,4),at(resume+9,6,5));
    if(transfer){
      // A separate observation in another zone, never a line joining
      // two continents. The first frame after the switch must hold.
      const t=resume+10;
      frames.push(frame(t,...transfer,0),frame(t+1,...transfer,0),frame(t+5,...transfer,5));
    }
    const name=first.name+" practice";
    // Keep the three source pins beside the built-in sample only. These
    // help find a separately rehearsed trail, never extend a recording.
    const item={name,zone,doc:{schema:"taxi.adventure/1",name:"Synthetic adventure · "+name,mapId:world,frames}};
    if(!route)item.itinerary=pins;
    return item;
  }

  function build(data){
    if(data?.mapId!==world||!Array.isArray(data.places)||data.places.some(p=>!p||typeof p!=="object"))return [];
    const found=new Map(),out=[];
    for(const [zone,...names] of areas){
      // A zone label can supply an identity but never a coordinate.
      const ids=new Set(data.places.filter(p=>p.zone===zone).map(p=>p.zoneId));
      if(ids.size!==1)continue;
      const [id]=ids;
      if(typeof id!=="string"||!id||id.length>128||id.trim()!==id||/\p{C}/u.test(id)||
         data.places.some(p=>p.zoneId===id&&(p.zone!==zone||(p.mapId!==undefined&&p.mapId!==world))))continue;
      const route=zone==="Silverwood"&&patrol(data,id);
      if(route)out.push(sample(zone,[route[0],route[3],route[6]],route));
      const pins=hubs(data.places,zone,id,names);
      if(pins)found.set(zone,pins);
    }
    for(const [zone,pins] of found)
      out.push(sample(zone,pins,null,zone==="Ember Isle"&&found.get("Freemarch")));
    // Farhall is a different exercise. Never replace the Atia objective
    // or continue a replay across its separate Freemarch transfer.
    const ember=found.get("Ember Isle");
    if(ember&&data.islandSha256&&data.links?.length){
      const pins=hubs(data.places,"Ember Isle",ember[0].zoneId,
        ["Talos Landing","Ember Watch","Farhall"]);
      if(pins){
        const item=sample("Ember Isle",pins);
        item.name="Farhall via Ember Watch";
        item.doc.name="Synthetic adventure · "+item.name;
        item.alternate=true;
        out.push(item);
      }
    }
    return out;
  }

  globalThis.TaxiAdventureSamples=Object.freeze({build});
})();
