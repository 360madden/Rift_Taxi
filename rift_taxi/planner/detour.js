/*
 * Offline suggestion for one short XZ leg. suggestDetour takes source XYZ
 * endpoints, map features and a local ground function, with optional
 * ground.precise(x, z) for the pinned grid. After a failed rehearsal,
 * alternateDetours takes the same inputs and the original interior points.
 * No browser or game access.
 * Preserve the user's endpoints and actions. Only return interior guides.
 * Terrain and footprint checks cannot establish clearance during steering.
 */
(() => {
  "use strict";

  const WIDTH = 12, BASE_PAD = .6;
  const finite = n => Number.isFinite(n) && Math.abs(n) <= 1000000;
  const point = p => Array.isArray(p) && p.length === 3 && finite(p[0]) && finite(p[1]) && finite(p[2]);
  const distance = (p, q) => Math.hypot(q[0] - p[0], q[2] - p[2]);
  const none = reason => ({points: [], reason});
  const budget = () => ({samples: 36000, work: 3000000, trees: false, searched: false});

  function nearby(features, a, b, pad, width) {
    if(features?.length>512&&globalThis.TaxiFootprints)
      features=TaxiFootprints.near(features,[a[0],a[2]],[b[0],b[2]],pad+width);
    if (!Array.isArray(features) || features.length > 4096) return null;
    const shapes = [];
    let remaining = 24000;
    for (const f of features) {
      if (!f) return null;
      if (!(f.kind === "rock" || f.kind === "building" || f.kind === "bridge" ||
            f.kind === "trunk" || f.kind === "bound" ||
            (f.kind === "other" && typeof f.name === "string" && /^fence\b/i.test(f.name)))) continue;
      const poly = f.polygon;
      if (!Array.isArray(poly) || poly.length < 3 || (remaining -= poly.length) < 0) return null;
      let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
      for (const p of poly) {
        if (!Array.isArray(p) || !finite(p[0]) || !finite(p[1])) return null;
        left = Math.min(left, p[0] - pad);
        right = Math.max(right, p[0] + pad);
        top = Math.min(top, p[1] - pad);
        bottom = Math.max(bottom, p[1] + pad);
      }
      if (left <= Math.max(a[0], b[0]) + width && right >= Math.min(a[0], b[0]) - width &&
          top <= Math.max(a[2], b[2]) + width && bottom >= Math.min(a[2], b[2]) - width)
        shapes.push({poly, left, right, top, bottom, tree: f.kind === "trunk",source:f});
    }
    return shapes;
  }

  function blocked(poly, x, z, pad) {
    let inside = false, a = poly[poly.length - 1];
    for (const b of poly) {
      const u = x - a[0], v = z - a[1], dx = b[0] - a[0], dz = b[1] - a[1];
      const length2 = dx*dx + dz*dz;
      const t = length2 ? Math.max(0, Math.min(1, (u*dx + v*dz) / length2)) : 0;
      if ((u - t*dx)**2 + (v - t*dz)**2 <= pad*pad) return true;
      if ((a[1] > z) !== (b[1] > z) && u < v * dx / dz) inside = !inside;
      a = b;
    }
    return inside;
  }

  // Build once per editor. Drawing feedback must use the same 0.6-unit
  // footprint clearance as the search, even if object drawing is off.
  // The projected margin is a warning only. Passing the pointer test
  // cannot replace the complete walking and triangle sweep.
  globalThis.placementReview = function placementReview(features){
    const local=features?.length>512&&globalThis.TaxiFootprints;
    const all=local?null:nearby(features,[-1e6,0,-1e6],[1e6,0,1e6],BASE_PAD,0);
    return (x,z,y)=>{
      if(!finite(x)||!finite(z))return null;
      const shapes=local?nearby(features,[x,y,z],[x,y,z],BASE_PAD,0):all;
      if(!shapes)return null;
      for(const s of shapes){
        if(x<s.left||x>s.right||z<s.top||z>s.bottom)continue;
        const f=s.source;
        if(f.kind!=="bridge"&&finite(y)&&(f.ymax<y+.05||f.ymin>y+2))continue;
        if(blocked(s.poly,x,z,BASE_PAD))return f;
      }
      return null;
    };
  };

  function solve(a, b, features, ground, remaining, pad, density, offset, {spacing=1, taper=false}={}) {
    if (typeof ground !== "function" || !point(a) || !point(b))
      return none("Set both endpoint heights to terrain first.");
    const span = distance(a, b);
    if (span < 1 || span > 64) return none("Choose a leg between 1 and 64 units long.");
    const width = WIDTH*spacing;
    const shapes = nearby(features, a, b, pad, width);
    if (!shapes) return none("The footprint layer is incomplete or too large to check.");
    remaining.trees ||= shapes.some(s => s.tree);

    const exhausted = () => remaining.samples <= 0 || remaining.work <= 0;
    function probe(x, z) {
      if (!finite(x) || !finite(z) || --remaining.samples < 0 || (remaining.work -= shapes.length) < 0) return null;
      // Extra room for steering between the endpoints. Keep the normal
      // clearance at either authored point and reach 1 unit after 2 units
      // of travel. Every intervening probe still requires at least 0.6.
      const clearance = taper ? Math.min(pad, BASE_PAD+.2*Math.min(
        Math.hypot(x-a[0],z-a[2]), Math.hypot(x-b[0],z-b[2]))) : pad;
      const y = ground(x, z);
      if(!finite(y))return null;
      for (const s of shapes) {
        if (x < s.left || x > s.right || z < s.top || z > s.bottom) continue;
        // Placement already distinguishes objects far below the road.
        // Keep a wider Y margin here for steering between half-unit probes.
        if(ground.surveyed&&globalThis.TaxiFootprints?.separated(s.source,y,y))continue;
        if ((remaining.work -= s.poly.length) < 0 || blocked(s.poly, x, z, clearance)) return null;
      }
      return [x, y, z];
    }

    const endpoints = new Map();
    for (const p of [a, b]) {
      const q = probe(p[0], p[2]);
      if (!q) return {...none("Move both endpoints onto known ground clear of mapped footprints."),endpoint:true};
      endpoints.set(p, q);
      if (Math.abs(q[1] - p[1]) > 0.01)
        return none("Set both endpoint heights to terrain before suggesting a detour.");
    }

    // Two-unit terrain cells align to even source X and Z. Half-unit probes
    // can miss a clipped cell only when both grid lines are crossed between
    // them. Check halfway between those crossings, even on very short clips.
    function knownCorner(p, q) {
      const x = Math.floor(p[0]/2), z = Math.floor(p[2]/2);
      const u = Math.floor(q[0]/2), v = Math.floor(q[2]/2);
      if (x === u || z === v) return true;
      const dx = q[0] - p[0], dz = q[2] - p[2];
      const t = ((2*Math.max(x,u) - p[0])/dx + (2*Math.max(z,v) - p[2])/dz) / 2;
      const mid = probe(p[0] + dx*t, p[2] + dz*t);
      return mid && Math.abs(mid[1] - p[1]) <= 0.5 * distance(p, mid) &&
        Math.abs(mid[1] - q[1]) <= 0.5 * distance(mid, q);
    }

    // Match RouteSurface.profile on the pinned two-unit Silverwood grid.
    // An interval can cross a tiny steep triangle and leave it again
    // between regular grade probes. Split at grid lines and both possible
    // diagonals. The surface within each resulting triangle is planar.
    // The saved route follower profiles at terrain Y after checking the
    // authored heights. Rounding Y before very short cuts can invent a cliff.
    const height = typeof ground.precise === "function" ? ground.precise : ground;
    const terrain = new WeakMap();
    function support(p) {
      if (!terrain.has(p)) {
        const y = --remaining.samples < 0 ? null : height(p[0], p[2]);
        terrain.set(p, finite(y) ? [p[0], y, p[2]] : null);
      }
      return terrain.get(p);
    }
    function profileClear(p, q) {
      const x = p[0], z = p[2], dx = q[0]-x, dz = q[2]-z;
      const cuts = new Set();
      for (const [base, delta] of [[x,dx], [z,dz], [x+z,dx+dz], [x-z,dx-dz]]) {
        if (Math.abs(delta) < 1e-9) continue;
        const first = Math.floor(Math.min(base, base+delta)/2)+1;
        const last = Math.ceil(Math.max(base, base+delta)/2);
        for (let k = first; k < last; k++) cuts.add((2*k-base)/delta);
      }
      let prev = support(p);
      const end = support(q);
      if (!prev || !end) return false;
      for (const t of [...cuts].sort((a,b) => a-b)) {
        const u = x+t*dx, v = z+t*dz, step = Math.hypot(u-prev[0], v-prev[2]);
        // Match the runtime's duplicate-cut suppression near vertices.
        if (step <= 1e-5 || Math.hypot(u-q[0], v-q[2]) <= 1e-5) continue;
        if (--remaining.samples < 0) return false;
        const y = height(u, v);
        if (!finite(y) || Math.abs(y-prev[1]) > 0.5*step) return false;
        prev = [u,y,v];
      }
      return Math.abs(end[1]-prev[1]) <= 0.5*distance(prev, end);
    }

    // Same intervals as terrainReview. Every position on a checked leg is
    // within 0.25 of a probe, so even a very thin fence meets the 0.6 pad.
    function visible(p, q) {
      const count = 2 * Math.ceil(distance(p, q));
      let prev = endpoints.get(p) || p;
      for (let k = 1; k <= count; k++) {
        const s = k === count ? endpoints.get(q) || q :
          probe(p[0] + (q[0] - p[0]) * (k / count), p[2] + (q[2] - p[2]) * (k / count));
        if (!s || !knownCorner(prev, s)) return false;
        const rise = 0.5 * distance(prev, s);
        // Check both the measured surface and the unchanged user heights.
        if (Math.abs(s[1] - prev[1]) > rise ||
            (k === 1 && Math.abs(s[1] - p[1]) > rise) ||
            (k === count && Math.abs(q[1] - prev[1]) > rise)) return false;
        prev = s;
      }
      return true;
    }
    const checked = (p, q) => visible(p, q) && profileClear(p, q);
    if (checked(a, b)) return {...none("The direct leg is already clear in this map review."),direct:true};
    remaining.searched = true;

    // A* on a lattice aligned to the leg. Denser retries can redistribute
    // nodes along its length but never exceed 65 by 25 positions.
    const steps = Math.min(64, Math.ceil(span*density));
    const ux = (b[0] - a[0]) / span, uz = (b[2] - a[2]) / span;
    const positions = [], limit = Math.min(2*span + 8, span + 32);
    function search(wide) {
      // The first pass finds a rough chain quickly. The second adds 2:1
      // headings so a hillside can be traversed at a shallower angle than
      // the eight standard grid headings, checking each edge in full.
      const nodes = [], radius = wide ? 2 : 1;
      function at(i,j) {
        const lane = (j+offset)*spacing;
        if (Math.abs(lane) > width) return null;
        const key = i * (2*WIDTH + 1) + j + WIDTH;
        if (nodes[key] === undefined) {
          if (positions[key] === undefined) {
            positions[key] = j === 0 && i === 0 ? a : j === 0 && i === steps ? b :
              probe(+(a[0] + ux * span * i / steps - uz * lane).toFixed(4),
                    +(a[2] + uz * span * i / steps + ux * lane).toFixed(4));
          }
          const p = positions[key];
          nodes[key] = p && {i, j, p, cost: Infinity};
        }
        return nodes[key];
      }
      const start = at(0, 0), end = at(steps, 0), open = [start];
      start.cost = 0;
      start.score = span;
      while (open.length && !exhausted()) {
        let best = 0;
        for (let k = 1; k < open.length; k++) if (open[k].score < open[best].score) best = k;
        const cur = open.splice(best, 1)[0];
        if (cur === end) break;
        cur.closed = true;
        for (let i = Math.max(0, cur.i-radius); i <= Math.min(steps, cur.i+radius); i++) {
          for (let j = Math.max(-WIDTH, cur.j-radius); j <= Math.min(WIDTH, cur.j+radius); j++) {
            const di = Math.abs(cur.i-i), dj = Math.abs(cur.j-j);
            if ((di === 2 || dj === 2) && di+dj !== 3) continue;
            const to = at(i, j);
            if (!to || to.closed) continue;
            const cost = cur.cost + distance(cur.p, to.p), score = cost + distance(to.p, b);
            if (score > limit || cost >= to.cost || !visible(cur.p, to.p)) continue;
            if (wide && !profileClear(cur.p, to.p)) continue;
            if (!to.from) open.push(to);
            Object.assign(to, {cost, score, from: cur});
          }
        }
      }
      if (!end.from || exhausted())
        return none("No short detour found on covered terrain within the 50% grade limit.");

      const path = [], points = [];
      for (let n = end; n; n = n.from) path.push(n.p);
      // Every output leg, even an adjacent edge, must pass both the
      // sampled review and the triangle-level check on either pass.
      for (let k = path.length - 1; k > 0;) {
        let next = 0;
        while (next < k && !checked(path[k], path[next])) next++;
        if (next === k || (next > 0 && points.length >= 8))
          return none("Try a shorter leg or move the endpoints for a simpler detour.");
        if (next > 0) points.push(path[next]);
        k = next;
      }
      return {points, reason: "Review the suggested guides against the map before using them."};
    }
    const simple = search(false);
    return simple.points.length || exhausted() ? simple : search(true);
  }

  globalThis.suggestDetour = function suggestDetour(a, b, features, ground) {
    const shared = budget();
    const first = solve(a, b, features, ground, shared, BASE_PAD, 1, 0);
    if (first.points.length || !shared.searched || !shared.trees ||
        shared.samples <= 0 || shared.work <= 0) return first;
    // A fallen trunk and adjacent rocks can close the entire 12-unit
    // strip. Spread the same 25 lanes over 18 units on each side. Rebuild
    // the obstacle set for that width, keeping the length and work caps.
    const wider = solve(a, b, features, ground, shared, 1, 1, 0, {spacing:1.5, taper:true});
    return wider.points.length ? wider : first;
  };

  // The desktop editor can ask for alternatives after the original route
  // fails in motion. Give the first retry more space for steering around
  // a footprint and additional forward samples for tighter grade changes.
  // For the second, approach from the far end on half-offset lanes. Reverse
  // the guides only, leaving all authored stops and actions in travel order.
  globalThis.alternateDetours = function alternateDetours(a, b, features, ground, primary) {
    if (!Array.isArray(primary) || !primary.length || primary.length > 8 || !primary.every(point)) return [];
    const shared = budget(), results = [];
    const seen = new Set([JSON.stringify(primary)]);
    function offer(points) {
      const key = JSON.stringify(points);
      if (points.length && !seen.has(key)) {
        seen.add(key);
        results.push(points);
      }
    }
    offer(solve(a, b, features, ground, shared, 1.25, 1.5, 0).points);
    if (shared.samples > 0 && shared.work > 0)
      offer(solve(b, a, features, ground, shared, .85, 1, .5).points.reverse());
    // A tree near an endpoint can eliminate both fixed-margin retries.
    // Try one distinct forward approach last, using the remaining budget.
    if (shared.trees && shared.samples > 0 && shared.work > 0)
      offer(solve(a, b, features, ground, shared, 1, .75, .5, {taper:true}).points);
    return results;
  };
})();
