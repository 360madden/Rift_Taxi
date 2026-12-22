/* Run node --test tests/test_planner_detour.js. No private layers required. */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
require("../rift_taxi/planner/review.js");
require("../rift_taxi/planner/terrain.js");
require("../rift_taxi/planner/detour.js");
const {suggestDetour, alternateDetours, routeReview, terrainReview} = globalThis;

const a = [0, 10, 0], b = [12, 10, 0], flat = () => 10;
function box(kind, name = kind, x0 = 4, x1 = 8, z0 = -1, z1 = 1) {
  return {name, id: name, kind, polygon: [[x0,z0], [x1,z0], [x1,z1], [x0,z1]]};
}
const rock = box("rock");

test("a cave below a surveyed road no longer blocks an unrelated tree detour",()=>{
  const cave={...box("bound","Cave",-2,15,-20,20),ymin:-40,ymax:-6};
  const crown={...box("rock","Overhang",-2,15,-20,20),ymin:20,ymax:40};
  const trunk=box("trunk","Trunk");
  const ground=Object.assign(()=>10,{surveyed:true,precise:flat});
  const shapes=[cave,crown,trunk];
  // This distinction needs a known floor. External or incomplete maps
  // keep the projected warning instead of trusting waypoint heights.
  assert.equal(suggestDetour(a,b,shapes,flat).endpoint,true);
  for(const [p,q] of [[a,b],[b,a]]){
    const result=suggestDetour(p,q,shapes,ground);
    assert.ok(result.points.length,result.reason);
    const leg=[p,q].map(xyz=>({xyz}));
    assert.equal(routeReview(leg,shapes).legs[0].id,"Cave");
    assert.equal(routeReview(leg,shapes,ground).legs[0].id,"Trunk");
    assert.deepEqual(routeReview([p,...result.points,q].map(xyz=>({xyz})),shapes,ground).legs,[]);
  }
  for(const extra of [{ymax:10},{ymax:NaN},{ymin:50},{kind:"bridge"},{kind:"trunk"}]){
    assert.ok(suggestDetour(a,b,[{...cave,...extra}],ground).endpoint);
  }
});

test("route review retains incomplete, wrong-floor and crest contacts",()=>{
  const overhead={...rock,ymin:13.5,ymax:23};
  const leg=[a,b].map(xyz=>({xyz}));
  const review=height=>routeReview(leg,[overhead],{surveyed:true,precise:height}).legs;
  assert.deepEqual(review(flat),[]);
  assert.equal(review(x=>10+Math.min(x,12-x)*.45).length,1);
  assert.equal(review(x=>x>6&&x<8?null:10).length,1);
  assert.equal(review(()=>5).length,1);
  const long=[a,[65,10,0]].map(xyz=>({xyz}));
  assert.equal(routeReview(long,[overhead],{surveyed:true,precise:flat}).legs.length,1);
});

test("placement advice matches the search margin and ignores elevated or decorative objects",()=>{
  const trunk=box("trunk","Old oak");
  const query=placementReview([box("tree","Crown",1,9),{...rock,ymin:12.1,ymax:18},trunk]);
  assert.equal(query(3.41,0,10),trunk);
  assert.equal(query(3.39,0,10),null);
  assert.equal(query(5,0,10),trunk);
  assert.equal(query(5,0,11).kind,"rock");
  assert.equal(query(3.4,2,10),null);
  assert.equal(placementReview([box("other","Fence 1")])(5,0,10).name,"Fence 1");
  assert.equal(placementReview([box("bound")])(6,0,10).kind,"bound");
});
function check(start, end, shapes, ground) {
  const original = structuredClone({start, end, shapes});
  const {points, reason} = suggestDetour(start, end, shapes, ground);
  assert.deepEqual({start, end, shapes}, original);
  assert.ok(points.length > 0 && points.length <= 8, reason);
  for (const p of points) {
    assert.notDeepEqual(p, start);
    assert.notDeepEqual(p, end);
    assert.equal(p[1], ground(p[0], p[2]));
  }
  const route = [start, ...points, end].map(xyz => ({xyz}));
  assert.deepEqual(routeReview(route, shapes).legs, []);
  assert.deepEqual(terrainReview(route, ground).legs, []);
  return points;
}

test("avoid closed footprints including bridges and named fences, in either direction", () => {
  for (const shape of [rock, box("building"), box("bridge"), box("trunk"), box("other", "Fence Silverwood")]) {
    check(a, b, [shape], flat);
    check(b, a, [shape], flat);
  }
  // A feature far thinner than a terrain sampling interval still blocks a crossing.
  check(a, b, [box("other", "fEnCe rail", 4.06, 4.07)], flat);
});

test("compression can weave between staggered barriers without cutting through either", () => {
  const west = box("building", "Wall", 3, 4, -20, 0.5);
  const east = box("rock", "Stone", 8, 9, -0.5, 20);
  const path = check(a, b, [west, east], flat);
  assert.ok(path.some(p => p[2] > 0.5) && path.some(p => p[2] < -0.5));
});

test("a seam body with only a mapped bound still blocks a shortcut", () => {
  const bound = box("bound","Survey edge");
  const path = check(a,b,[bound],flat);
  assert.ok(path.some(p=>Math.abs(p[2])>1));
  const closed = box("bound","Survey edge",5,6,-25,25);
  assert.deepEqual(suggestDetour(a,b,[closed],flat).points,[]);
});

test("two optional retries keep the original proposal and stay inside reviewed space", () => {
  const primary = check(a, b, [rock], flat);
  const copy = structuredClone(primary);
  const retries = alternateDetours(a, b, [rock], flat, primary);
  assert.deepEqual(primary, copy);
  assert.deepEqual(retries, alternateDetours(a, b, [rock], flat, primary));
  assert.equal(retries.length, 2);
  assert.equal(new Set([primary,...retries].map(p => JSON.stringify(p))).size, 3);
  // One retry gives this boulder additional clearance. The other can
  // search the opposite side without reversing the user's travel order.
  assert.ok(retries[0].some(p => Math.abs(p[2]) > 2));
  assert.ok(retries[0][0][2] * retries[1][0][2] < 0);
  for (const guides of retries) {
    assert.ok(guides.length <= 8 && guides[0][0] < guides.at(-1)[0]);
    const via = [a,...guides,b].map(xyz=>({xyz}));
    assert.deepEqual(routeReview(via, [rock]).legs, []);
    assert.deepEqual(terrainReview(via, flat).legs, []);
  }
  // Duplicate candidates never request another identical rehearsal.
  assert.deepEqual(alternateDetours(a, b, [rock], flat, retries[0]), [retries[1]]);
});

test("alternate searches share one terrain budget and respect the same bounds", () => {
  const far = [64,10,0], primary = [[12,10,1]];
  let calls = 0;
  const ground = (x,z) => {
    assert.ok(x>=0 && x<=64 && Math.abs(z)<=12);
    calls++;
    return x>60 && x<62 ? null : 10;
  };
  ground.precise = ground;
  assert.deepEqual(alternateDetours(a, far, [rock], ground, primary), []);
  assert.ok(calls>0 && calls<=36000);
  const fence = box("other", "Fence", 6.05, 6.06, -25, 25);
  assert.deepEqual(alternateDetours(a, b, [fence], flat, primary), []);
  for (const invalid of [null, [], [[1,null,2]], Array(9).fill(a)]) {
    assert.deepEqual(alternateDetours(a, b, [rock], () => assert.fail(), invalid), []);
  }
});

test("an already clear leg needs no change, including beneath canopy outlines", () => {
  const result = suggestDetour(a, b, [box("tree"), box("other", "Decoration")], flat);
  assert.deepEqual(result.points, []);
  assert.match(result.reason, /direct|already/i);
});

test("a long fallen trunk can use wider lanes without missing outer obstacles", () => {
  // A 12-unit search cannot pass either end. The wider lattice needs to
  // include additional footprints in its review, even off the first strip.
  const end = [24,10,0], log = box("trunk","Fallen tree",8,15,-13,13);
  const path = check(a,end,[log],flat);
  assert.ok(path.some(p=>Math.abs(p[2])>13));
  assert.ok(path.every(p=>Math.abs(p[2])<=18));
  const north = box("other","Fence north",0,24,13.1,22);
  const south = box("rock","Boulder",0,24,-22,-13.1);
  assert.deepEqual(suggestDetour(a,end,[log,north,south],flat).points,[]);
  const oneSide = check(a,end,[log,north],flat);
  assert.ok(oneSide.some(p=>p[2] < -13));
});

test("a tree alternate can leave a narrow endpoint while retaining the minimum pad", () => {
  const log = box("trunk","Tree",4,8,-1,1);
  // The start clears the normal 0.6 margin. Both older fixed-width
  // retries reject it immediately at their 1.25 and 0.85 margins.
  const near = box("rock","Behind",-2,-.7,-1,1);
  const primary = check(a,b,[log,near],flat);
  const paths = alternateDetours(a,b,[log,near],flat,primary);
  assert.equal(paths.length,1);
  assert.notDeepEqual(paths[0],primary);
  const via = [a,...paths[0],b].map(xyz=>({xyz}));
  assert.deepEqual(routeReview(via,[log,near]).legs,[]);
  assert.deepEqual(terrainReview(via,flat).legs,[]);
  const blocked = box("rock","Too close",-2,-.59,-1,1);
  assert.deepEqual(suggestDetour(a,b,[log,blocked],flat).points,[]);
  assert.deepEqual(alternateDetours(a,b,[log,blocked],flat,primary),[]);
});

test("additional tree searches share the existing work bounds and cannot cross unknown ground", () => {
  const tall = box("trunk","Tree",2,6,-13,13);
  let calls = 0;
  const missing = (x,z) => {
    assert.ok(x>=0&&x<=24&&Math.abs(z)<=18);
    calls++;
    return Math.abs(z)>12 || x>7&&x<9 ? null : 10;
  };
  missing.precise = missing;
  const end = [24,10,0];
  assert.deepEqual(suggestDetour(a,end,[tall],missing).points,[]);
  assert.ok(calls>0 && calls<=36000);
  calls=0;
  assert.deepEqual(alternateDetours(a,end,[tall],missing,[[3,10,15]]),[]);
  assert.ok(calls>0 && calls<=36000);
});

test("compression rechecks blocked shortcuts, known ground and climb in both directions", () => {
  const gap = (x,z) => z < -0.25 ? null : 10 + Math.max(0, 1 - Math.abs(x - 6)) * (z < 3 ? 4 : 0);
  const first = check(a, b, [rock], gap);
  assert.ok(first.some(p => p[2] >= 3));
  assert.deepEqual(suggestDetour(a, b, [rock], gap).points, first);
  check(b, a, [rock], gap);
});

test("detour around missing or steep terrain alone, preserving endpoints and XZ axes", () => {
  check([0, 10, 0], [0, 10, 10], [], (x,z) => z > 4 && z < 6 && Math.abs(x) < 2 ? null : 10);
  check(a, b, [], (x,z) => 10 + Math.max(0, 2 - Math.hypot(x - 6, z)));
});

test("a 64-unit leg at the 50% grade limit is allowed uphill and downhill", () => {
  const lo = [0, 0, 0], hi = [64, 32, 0];
  check(lo, hi, [rock], x => x/2);
  check(hi, lo, [rock], x => x/2);
});

test("never cross a full wall, unknown strip, or unclimbable escarpment", () => {
  const wall = box("building", "Hall", 6.04, 6.05, -32, 32);
  assert.deepEqual(suggestDetour(a, b, [wall], flat).points, []);
  let calls = 0;
  const unknown = x => {
    calls++;
    return x > 60 && x < 62 ? null : 10;
  };
  assert.deepEqual(suggestDetour(a, [64, 10, 0], [], unknown).points, []);
  assert.ok(calls <= 36000);
  assert.deepEqual(suggestDetour(a, [12, 30, 0], [], x => x < 6 ? 10 : 30).points, []);
});

test("a tiny clipped corner of an unknown terrain cell defeats a shortcut", () => {
  // Half-unit samples at x=3.67 and x=4 miss a 0.02-wide clipped corner.
  const missing = (x,z) => x >= 2 && x < 4 && z >= 4 && z < 6 ? null : 10;
  const start = [0, 10, 0.02], end = [8, 10, 8.02];
  check(start, end, [], (x,z) => missing(x,z) === null ? 40 : 10);
  const route = [start, ...check(start, end, [], missing), end];
  for (let i = 1; i < route.length; i++) {
    const p = route[i-1], q = route[i];
    for (let k = 0; k <= 1000; k++) {
      assert.equal(missing(p[0] + (q[0]-p[0])*k/1000, p[2] + (q[2]-p[2])*k/1000), 10);
    }
  }
});

test("a short steep triangle cannot hide between samples or behind a detour shortcut", () => {
  // The direct leg clips the triangle between x+z=4 and x=4. A half-unit
  // interval averages its 80% slope down to 32%. Check the projected path
  // independently, including a case with an earlier boulder.
  const ridge = (x,z) => 10 + .8*Math.max(0, Math.min(z, x+z-4));
  const start = [0,10,.2], end = [8,10.16,.2];
  assert.ok(terrainReview([start,end].map(xyz=>({xyz})),ridge).maxGrade < .33);
  for (const [p,q] of [[start,end],[end,start]]) {
    for (const features of [[],[box("rock","Boulder",1.75,2.25,-.45,.45)]]) {
      const path = [p,...check(p,q,features,ridge),q];
      for (let n=1; n<path.length; n++) {
        const [x,,z]=path[n-1], dx=path[n][0]-x, dz=path[n][2]-z;
        const step=Math.hypot(dx,dz)/2000;
        let prior=ridge(x,z);
        for (let i=1; i<=2000; i++) {
          const next=ridge(x+dx*i/2000,z+dz*i/2000);
          assert.ok(Math.abs(next-prior) <= .5*step+1e-10);
          prior=next;
        }
      }
    }
  }
});

test("slight fixed-Y differences cannot hide a steep endpoint in either direction", () => {
  const floor = (x,z) => x === 0 && z === 0 ? 10.009 : 10 - 0.49 * Math.hypot(x,z);
  const end = [12, floor(12, 0), 0];
  for (const [p,q] of [[a,end],[end,a]]) {
    assert.deepEqual(suggestDetour(p, q, [rock], floor).points, []);
  }
});

test("cut heights use exact ground without changing rounded waypoint heights", () => {
  // A 0.0001-wide first interval looks vertical at the display precision.
  // The actual slope is a constant 45% in both directions.
  const precise = x => 10.00004 + .45*(x-3.9999);
  const ground = x => +precise(x).toFixed(4);
  ground.precise = precise;
  const left = [3.9999,10,0], right = [8,ground(8),0];
  for (const [start,end] of [[left,right],[right,left]]) {
    assert.match(suggestDetour(start,end,[],ground).reason, /already clear/);
  }
  // No rounded sample can repair missing support on the actual mesh.
  ground.precise = x => Math.abs(x-4) < 1e-9 ? null : precise(x);
  const refused = suggestDetour(left,right,[],ground);
  assert.deepEqual(refused.points, []);
  assert.doesNotMatch(refused.reason, /already clear/);
});

test("reject missing ground, fixed floor mismatches, buried endpoints and invalid input", () => {
  assert.match(suggestDetour([0, 11, 0], b, [rock], flat).reason, /terrain/i);
  for (const start of [[0, null, 0], [0, 11, 0], [0, NaN, 0], [5, 10, 0], b, []]) {
    assert.deepEqual(suggestDetour(start, b, [rock], flat).points, []);
  }
  for (const bad of [null, undefined, NaN, Infinity]) {
    assert.deepEqual(suggestDetour(a, b, [rock], x => x === 12 ? bad : 10).points, []);
  }
  assert.deepEqual(suggestDetour(a, b, [{...rock, polygon: []}], flat).points, []);
  assert.deepEqual(suggestDetour(a, b, Array(4097).fill(rock), flat).points, []);
  assert.deepEqual(suggestDetour(a, [65, 10, 0], [], () => assert.fail()).points, []);
});
