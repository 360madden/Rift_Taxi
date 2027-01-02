/* Offline Instant Adventure snapshot replay. Call TaxiAdventure.replay(doc,
 * places) with a normalized taxi.adventure/1 and the editor's zone labels.
 * Each decision references that frame's data. A target is a marker to
 * display, never a path, an interaction request or a combat command.
 * No DOM, clock, storage, network or game access.
 *
 * Inspect.Quest.Detail supplies the instant domain, objective counts,
 * completion and indicator list. Inspect.Map.Detail gives XYZ but does
 * not certify a marker's zone. Require explicit marker context and never
 * infer it from a nearby pin, matching XZ or objective wording.
 */
(() => {
  "use strict";
  const world="telara-world";
  const fields={
    adventure:["schema","name","mapId","frames"],
    frame:["time","zoneId","xyz","combat","alive","instance","quest"],
    quest:["id","name","domain","complete","failed","objectives"],
    objective:["id","name","done","total","complete","markers"],
    marker:["id","xyz","zoneId"]
  };

  function check(ok,message){
    if(!ok)throw Error(message);
  }
  function data(value,key){
    const d=Object.getOwnPropertyDescriptor(value,key);
    return d&&d.enumerable&&Object.hasOwn(d,"value");
  }
  function record(value,kind){
    const keys=fields[kind];
    check(value&&typeof value==="object"&&!Array.isArray(value)&&
      Reflect.ownKeys(value).length===keys.length&&keys.every(k=>data(value,k)),
      "Missing or unexpected "+kind+" fields.");
  }
  function list(value,min,max,field){
    check(Array.isArray(value)&&value.length>=min&&value.length<=max&&
      Reflect.ownKeys(value).length===value.length+1,"Invalid "+field+" list.");
    for(let i=0;i<value.length;i++)check(data(value,i),"Missing "+field+" entry.");
  }
  function text(s,limit=128){
    check(typeof s==="string"&&s.length>0&&s.length<=limit*2&&[...s].length<=limit&&
      s.trim()===s&&!/\p{C}/u.test(s),"Invalid adventure ID or label.");
  }
  function flags(...values){
    check(values.every(v=>typeof v==="boolean"),"Expected true or false for adventure flags.");
  }
  function position(row){
    if(row.zoneId!==null)text(row.zoneId);
    list(row.xyz,3,3,"XYZ");
    for(let i=0;i<3;i++){
      const n=row.xyz[i];
      check((i===1&&n===null)||(Number.isFinite(n)&&Math.abs(n)<=1e6),"Invalid map position.");
    }
  }

  // Reject the entire document on bad shape, even if the faulty record
  // would have been hidden by combat or a completed quest. Bound the sum
  // as well as each array so their maximum sizes cannot multiply.
  function validate(doc){
    record(doc,"adventure");
    check(doc.schema==="taxi.adventure/1"&&doc.mapId===world,"Expected a Telara world adventure.");
    text(doc.name,500);
    list(doc.frames,1,2000,"frame");
    let budget=20000;
    for(const frame of doc.frames){
      record(frame,"frame");
      check(Number.isFinite(frame.time)&&frame.time>=0,"Expected elapsed seconds.");
      flags(frame.alive,frame.combat,frame.instance);
      position(frame);
      const q=frame.quest;
      if(q===null)continue;
      record(q,"quest");
      text(q.id);text(q.name,500);flags(q.complete,q.failed);
      if(q.domain!==null)text(q.domain);
      list(q.objectives,0,32,"objective");
      const objectives=new Set(),locations=new Map();
      for(const o of q.objectives){
        record(o,"objective");
        text(o.id);text(o.name,500);flags(o.complete);
        check(!objectives.has(o.id),"Duplicate objective ID.");
        objectives.add(o.id);
        check([o.done,o.total].every(n=>Number.isInteger(n)&&n>=0&&n<=1e6),"Invalid objective count.");
        list(o.markers,0,128,"marker");
        budget-=1+o.markers.length;
        check(budget>=0,"Too many objectives or markers.");
        const seen=new Set();
        for(const m of o.markers){
          record(m,"marker");
          text(m.id);position(m);
          // A shared indicator can serve two tasks. It must identify
          // one location within this snapshot, though it may move later.
          const known=locations.get(m.id);
          check(!seen.has(m.id)&&(!known||(known.zoneId===m.zoneId&&
            known.xyz.every((n,i)=>n===m.xyz[i]))),"Duplicate or conflicting marker ID.");
          seen.add(m.id);locations.set(m.id,m);
        }
      }
    }
  }

  function zoneNames(places){
    const names=new Map();
    for(const {zoneId,zone,mapId} of places){
      if(typeof zoneId!=="string"||!zoneId)continue;
      if(typeof zone!=="string"||!zone||(mapId!==undefined&&mapId!==world)||
          (names.has(zoneId)&&names.get(zoneId)!==zone))names.set(zoneId,null);
      else names.set(zoneId,zone);
    }
    return names;
  }

  // The replay has no teleport signal. Treat a large discontinuity in
  // source units as a context break, allowing 24 units for sparse motion
  // or 18 per second. These are preview heuristics, never live thresholds.
  function discontinuity(a,b,seconds){
    const [x,y,z]=a.xyz,[u,v,w]=b.xyz;
    return Math.hypot(x-u,z-w,y===null||v===null?0:y-v)>Math.max(24,18*seconds);
  }

  function decide(frame,zones,prior,last){
    const quest=frame.quest, zone=frame.instance?null:zones.get(frame.zoneId)??null;
    const hold=(state,reason)=>({state,reason,zone,target:null,objective:null,quest,frame});
    const dt=prior?frame.time-prior.time:0;
    if(prior&&(dt<=0||dt>5))return hold("stale","Waiting for a fresh snapshot");
    if(!frame.alive)return hold("dead","Waiting for revival");
    if(frame.instance)return hold("instance","Inside an instance");
    if(!zone)return hold("unknown-zone","Zone unavailable on this map");
    if(prior&&(!prior.alive||prior.instance||prior.zoneId!==frame.zoneId||discontinuity(prior,frame,dt)))
      return hold("transition","Confirming the new position");
    if(frame.combat)return hold("combat","Paused during combat");
    if(quest?.domain!=="instant")return hold("waiting","Waiting for an Instant Adventure");
    if(quest.failed)return hold("failed","Adventure failed");
    if(quest.complete)return hold("complete","Adventure complete");

    // Retain only identity across consecutive eligible snapshots. Always
    // use the newest marker, including its latest coordinates. A finished
    // group objective loses its target even before the quest flag changes.
    let objective=null,target=null,best=Infinity,pending=false;
    for(const o of quest.objectives){
      if(o.complete||(o.total>0&&o.done>=o.total))continue;
      pending=true;
      for(const m of o.markers){
        if(m.zoneId!==frame.zoneId)continue;
        if(last?.target?.id===m.id&&last.objective.id===o.id&&last.quest.id===quest.id){
          return {state:"target",reason:"Tracking current marker",zone,target:m,objective:o,quest,frame};
        }
        // Compare horizontal distances uniformly when elevations may be
        // unknown. Equal distances use the snapshot's original order.
        const distance=Math.hypot(m.xyz[0]-frame.xyz[0],m.xyz[2]-frame.xyz[2]);
        if(distance<best){
          best=distance;target=m;objective=o;
        }
      }
    }
    if(!target)return hold("waiting",pending?"No active marker in this zone":"Waiting for new objectives");
    return {state:"target",reason:"Nearest active marker",zone,target,objective,quest,frame};
  }

  function replay(doc,places=[]){
    validate(doc);
    const zones=zoneNames(places),rows=[];
    let prior=null;
    for(const frame of doc.frames){
      rows.push(decide(frame,zones,prior,rows.at(-1)));
      // Out-of-order snapshots clear the target but cannot rewind time.
      // After a gap the first new pose is the baseline for the next one.
      if(!prior||frame.time>prior.time)prior=frame;
    }
    return rows;
  }

  globalThis.TaxiAdventure=Object.freeze({replay});
})();
