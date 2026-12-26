/* Offline search for the current route and the bundled place list. Never
 * infer a point's identity from its coordinates or name. A return journey
 * can intentionally visit the same place on two different legs. */
(() => {
  "use strict";

  function entry(point, index, points, issues) {
    const role = !index ? "Start" : point.action === "fight" ? "Fight" :
      index === points.length - 1 ? "Destination" : point.kind === "hard_stop" ? "Stop" : "Travel";
    return {name:point.name, x:point.xyz[0], z:point.xyz[2], pointIndex:index,
      kind:"point", role, zone:"#"+(index+1)+" · "+role, issue:issues.get(index)};
  }

  globalThis.plannerSearch = function plannerSearch(points, places, issues) {
    const pins = points.map((p,i)=>entry(p,i,points,issues));
    const zones = places.filter(p=>p.kind==="zone");
    const all = [...pins,...zones,...places.filter(p=>p.kind!=="zone")];
    const groups = {waypoints:pins, fights:pins.filter(p=>p.role==="Fight"),
      review:pins.filter(p=>p.issue), all};

    function search(query, scope="all") {
      const text=query.toLowerCase().trim();
      if (!text) return scope==="all" ? [...pins,...zones] : groups[scope];
      // Match the displayed number exactly. In particular #2 cannot
      // accidentally make a search for #20 delete the wrong guide.
      const id=/^(?:#\s*|(?:point|waypoint)\s+#?)?(\d+)$/.exec(text);
      if (id) return groups[scope].filter(p=>p.pointIndex===Number(id[1])-1);
      const tokens=text.split(/[\s,]+/);
      if (scope==="all" && tokens.length===2 &&
          tokens.every(v=>/^-?(?:\d+(?:\.\d*)?|\.\d+)$/.test(v) && Math.abs(+v)<=1e6))
        return [{name:"Coordinates",zone:"X "+tokens[0]+"   Z "+tokens[1],x:+tokens[0],z:+tokens[1],kind:"point"}];
      // A half-typed coordinate like "4," must not select waypoint 4.
      if(text.includes(",")&&/^[\d\s,.\-+]+$/.test(text))return [];
      const score=p=>{
        const n=p.name.toLowerCase();
        return n===text ? 3 : n.startsWith(text) ? 2 : n.includes(text) ? 1 : 0;
      };
      // Stable sort keeps equal-name matches in route order. Places stay
      // distinct from route pins, even when the displayed label matches.
      return groups[scope].filter(p=>{
        const key=[p.name,p.zone,p.kind,p.issue].join(" ").toLowerCase();
        return tokens.every(t=>key.includes(t));
      }).sort((a,b)=>score(b)-score(a));
    }
    return {search, groups};
  };
})();
