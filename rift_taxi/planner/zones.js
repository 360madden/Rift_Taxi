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
  globalThis.TaxiZones={index,placementHeight,surveyViews};
})();
