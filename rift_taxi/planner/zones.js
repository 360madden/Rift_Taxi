/* Offline world-map directory and trip outlines. TaxiZones.index consumes
 * the editor's place rows and returns references to those same markers.
 * No DOM, files, game or network. A pin identifies a named place only.
 * Neither a boundary between zones nor a walkable path is inferred.
 */
(() => {
  "use strict";

  // Each group names a zone followed by quest hubs in visiting order.
  // Resolve against the installed pack, never copied coordinates. No
  // dungeon, portal, fast travel or mainland-to-island link is implied.
  const outlines=[
    ["Sanctum to Stillmoor",
      ["Sanctum","Sanctum"],
      ["Silverwood","Sanctum Watch","Silver Landing","Marsh House","Argent Glade","Quicksilver College"],
      ["Gloamwood","Silkweb Outpost","Gloamwood Pines","Tearfall Run"],
      ["Scarlet Gorge","Crimson Wash","Grove Lift"],
      ["Scarwood Reach","Vigil Camp","Portage Camp","The Sagespire"],
      ["Stillmoor","Phoenix Rise","Broken Vale","Wolfsbane","Zareph's Return"]],
    ["Moonshade to Iron Pine Peak",
      ["Moonshade Highlands","Three Springs","Hammerlord Post","Stonemason's Watch","Seersage Camp","Timbervell"],
      ["Gloamwood","Gnarlwood Post","Tearfall Run","Loggerman's Lift"],
      ["Iron Pine Peak","Whitefall Lift","Breaker's Camp","Whitefall","Oathbound Pass","Radiant Guard"]],
    ["Meridian to Scarwood Reach",
      ["Meridian","Meridian"],
      ["Freemarch","Eliam Fields","King's Retreat"],
      ["Stonefield","Quarrystone Base Camp","Granite Falls","Camp Fergos"],
      ["Scarlet Gorge","Scarwood Lift Base","Rocklift"],
      ["Scarwood Reach","Scarwood Ridge","Granite Watch","Heroes' Stand"]],
    ["Meridian to Shimmersand",
      ["Meridian","Meridian"],
      ["Freemarch","Eliam Fields","Knight's Stand","Denegar's Stand","Savage Hill"],
      ["Droughtlands","Lantern Plateau","Broodwatch Post"],
      ["Shimmersand","Sandaxle Pit","Nomad's Furnace","Fortune's Shore","Wyrmbane Spire"]],
    ["Ember Isle circuit",
      ["Ember Isle","Talos Landing","Farhall","Ember Watch","Atia","Fort Zarnost","Talos Landing"]]
  ];

  // Index the editor's validated rows once. Never sort the source array,
  // since search keeps its own display order and may include zone hints.
  function index(rows=[]) {
    const grouped=new Map(), byPosition=new Map();
    for(const p of rows){
      if(p.approximate||p.kind==="zone"||!Number.isFinite(p.x)||!Number.isFinite(p.z))continue;
      if(!grouped.has(p.zone))grouped.set(p.zone,[]);
      grouped.get(p.zone).push(p);
      // Several labels in one zone can share a marker. Once two zones
      // disagree, later rows cannot restore a unique assignment.
      const key=p.x+","+p.z;
      if(!byPosition.has(key))byPosition.set(key,p);
      else if(byPosition.get(key)?.zone!==p.zone)byPosition.set(key,null);
    }
    const compare=(a,b)=>a.name.localeCompare(b.name,"en");
    const zones=Array.from(grouped,([name,places])=>{
      places.sort((a,b)=>compare(a,b)||a.kind.localeCompare(b.kind,"en")||a.x-b.x||a.z-b.z);
      return {name,places};
    }).sort(compare);
    const places=zones.flatMap(zone=>zone.places);
    function at(x,z){
      if(!Number.isFinite(x)||!Number.isFinite(z))return null;
      return byPosition.get(x+","+z)??null;
    }

    // Record the first original waypoint index of each visit. Unmarked
    // guides contribute length but never start, end or split a zone.
    function summary(points){
      const visits=[];
      let distance=0,missing=0;
      points.forEach(({xyz:[x,y,z]},index)=>{
        if(index){
          const [px,,pz]=points[index-1].xyz;
          distance+=Math.hypot(x-px,z-pz);
        }
        if(y===null)missing++;
        const zone=at(x,z)?.zone;
        if(zone&&zone!==visits.at(-1)?.zone)visits.push({zone,index});
      });
      const zones=[...new Set(visits.map(v=>v.zone))];
      const label=visits.length>2?zones.length+" zones":zones.join(" → ");
      return {visits,zones,label,distance,missing};
    }

    // Never splice across a missing hub, select a namesake in another
    // zone or replace a settlement with its same-named portal. Require
    // consecutive pins to meet the v1 plan's 1e-5 horizontal spacing.
    function resolve([zone,...names]){
      const local=grouped.get(zone)??[];
      return names.map(name=>{
        const matches=local.filter(p=>p.kind==="questhub"&&p.name===name);
        return matches.length===1?matches[0]:null;
      });
    }
    const presets=[];
    for(const [name,...groups] of outlines){
      const pins=groups.flatMap(resolve);
      if(pins.every((p,i)=>p&&at(p.x,p.z)?.zone===p.zone&&
          (!i||Math.hypot(p.x-pins[i-1].x,p.z-pins[i-1].z)>=1e-5))){
        presets.push({name,places:pins});
      }
    }
    // A destination survey can fill every pin height while long stretches
    // between them are still unknown. Keep the original outline in map
    // preview even after reversing, exporting or reopening it. An edited
    // track with new guides is independently eligible for a fresh check.
    function isOutline(points){
      return presets.some(({places:pins})=>pins.length===points.length&&[false,true].some(reverse=>
        pins.every(({x,z},i)=>{
          const p=points[reverse?points.length-1-i:i];
          return p.xyz[0]===x&&p.xyz[2]===z&&p.action!=="fight";
        })));
    }
    return {zones,places,at,summary,presets,isOutline};
  }

  // The raw hillside below these two city portals drops over 60 units
  // below the known arrival floor. No surveyed entrance surface exists.
  // Preserve the map marker, leave the elevation blank on insertion.
  function placementHeight(p){
    if(p.zoneId==="z487C9102D2EA79BE"&&(
      (p.kind==="portal"&&p.x===7460&&p.z===3050)||
      (p.kind==="portalworld"&&p.x===7455&&p.z===3060)))return null;
    return undefined;
  }
  // A coverage shortcut frames actual surveyed pins, never an arbitrary
  // zone center. This says where to look, not that the place is reachable.
  // Keep both axes nonzero for solitary pins and very short city links.
  function surveyViews(directory,data){
    const regions=new Map();
    if(!data.survey)return regions;
    for(const group of directory.zones){
      const found=group.places.filter(p=>(p.kind==="questhub"||p.kind==="portal")&&
        data.terrain.some(g=>p.x>=g.xMin&&p.z>=g.zMin&&p.x<=g.xMin+(g.cols-1)*g.step&&
          p.z<=g.zMin+(g.rows-1)*g.step));
      if(found.length)regions.set(group.name,found.flatMap(p=>[[p.x-50,p.z-50],[p.x+50,p.z+50]]));
    }
    return regions;
  }
  // Only the builder's independently rehearsed travel plans belong here.
  // A single-place lookup should offer the closest *arriving* route. A
  // two-place request must match both named pins in the requested order.
  // A local trailhead has no source pin and cannot join two settlements.
  function trailAccess(directory,trails){
    const hubs=directory.places.filter(p=>p.kind==="questhub"||p.kind==="other");
    // The source has two outdoor markers called Hillcrest in Stillmoor.
    // Show both coordinates before selection, and require the exporter's
    // full disambiguated name to match the right arrival. Never associate
    // a dungeon entrance with a nearby outdoor marker of the same name.
    const labels=new Map();
    for(const pin of hubs){
      if(pin.kind==="other"&&hubs.some(p=>p!==pin&&p.kind===pin.kind&&p.zone===pin.zone&&p.name===pin.name))
        labels.set(pin,pin.name+" ("+pin.x+", "+pin.z+")");
    }
    const label=p=>labels.get(p)||p.name;
    const endpoint=p=>label(p)+(p.kind==="other"?" exterior":"");
    function origin(p,zones){
      const [x,y,z]=p.xyz;
      if(!Number.isFinite(y))return null;
      const parts=p.name.match(/^(.+) (approach|nearby trail) \((\d+\.\d) away\)$/);
      const pins=hubs.filter(q=>zones.includes(q.zone)&&endpoint(q)===(parts?parts[1]:p.name));
      if(pins.length!==1)return null;
      const pin=pins[0],offset=Math.hypot(x-pin.x,z-pin.z);
      // Verify the author's rounded XZ label and the same 24/96-unit
      // search limits as adventure_search. A name alone is insufficient.
      if(!parts)return offset<1e-5?{pin,offset:0}:null;
      if(!(offset>0&&offset<=96)||Math.abs(offset-Number(parts[3]))>.050001||
          (parts[2]==="approach")!==(offset<=24))return null;
      return {pin,offset};
    }
    const arrivals=new Map();
    for(const trail of trails){
      const zones=trail.zone.split(" → ");
      const start=origin(trail.points[0],zones[0].split(" / "));
      const end=origin(trail.points.at(-1),zones.at(-1).split(" / "));
      if(!end)continue;
      if(!arrivals.has(end.pin))arrivals.set(end.pin,[]);
      arrivals.get(end.pin).push({trail,start,end});
    }
    // Prefer the shortest remaining walk to the destination. Break ties
    // in favor of a named departure over an anonymous local trailhead.
    for(const items of arrivals.values())items.sort((a,b)=>a.end.offset-b.end.offset||
      (a.start?.offset??Infinity)-(b.start?.offset??Infinity));
    function resolve(point,zone){
      // Built-in replay labels can be "Current position" or an
      // objective. Only their original in-zone XZ resolves the pin.
      const matches=hubs.filter(p=>p.x===point.xyz[0]&&p.z===point.xyz[2]&&
        (zone?p.kind==="questhub"&&p.zone===zone:label(p)===point.name));
      return matches.length===1?matches[0]:null;
    }
    const nearest=pin=>arrivals.get(pin)?.[0];
    function between(from,to){
      if(!from||!to)return;
      return arrivals.get(to)?.find(item=>item.start?.pin===from);
    }
    // The middle hub can be a nearby bank or clearing. Check all three
    // pin identities in order. Never splice travel documents in the UI,
    // even if two separate approaches share a place name.
    function rehearsal(item,fights){
      if(item.external||item.itinerary?.length!==3)return;
      const pins=item.itinerary.map(q=>resolve(q,item.zone));
      if(pins.some((p,i)=>!p||p.name!==item.itinerary[i].name)||new Set(pins).size!==3)return;
      for(const {trail,start} of arrivals.get(pins[2])||[]){
        const fight=fights.get(trail);
        if(!fight||trail.zone!==item.zone||start?.pin!==pins[0]||
           fight.zone!==item.zone||fight.points.length!==trail.points.length)continue;
        const marks=fight.points.filter(p=>p.action==="fight");
        if(marks.length!==1||marks[0].kind!=="hard_stop"||origin(marks[0],[item.zone])?.pin!==pins[1])continue;
        if(trail.points.every((p,i)=>p.action==="travel"&&p.name===fight.points[i].name&&
          p.xyz.every((n,k)=>Number.isFinite(n)&&n===fight.points[i].xyz[k])))return trail;
      }
    }
    return {nearest,between,resolve,label,rehearsal};
  }
  globalThis.TaxiZones={index,placementHeight,surveyViews,trailAccess};
})();
