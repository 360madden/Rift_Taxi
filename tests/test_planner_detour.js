/* Run node --test tests/test_planner_detour.js. No private layers required. */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
require("../rift_taxi/planner/review.js");
require("../rift_taxi/planner/terrain.js");
require("../rift_taxi/planner/detour.js");
const {suggestDetour, routeReview, terrainReview} = globalThis;

const a = [0, 10, 0], b = [12, 10, 0], flat = () => 10;
function box(kind, name = kind, x0 = 4, x1 = 8, z0 = -1, z1 = 1) {
  return {name, id: name, kind, polygon: [[x0,z0], [x1,z0], [x1,z1], [x0,z1]]};
}
const rock = box("rock");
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
  for (const shape of [rock, box("building"), box("bridge"), box("other", "Fence Silverwood")]) {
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

test("an already clear leg needs no change, including beneath canopy outlines", () => {
  const result = suggestDetour(a, b, [box("tree"), box("other", "Decoration")], flat);
  assert.deepEqual(result.points, []);
  assert.match(result.reason, /direct|already/i);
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

test("slight fixed-Y differences cannot hide a steep endpoint in either direction", () => {
  const floor = (x,z) => x === 0 && z === 0 ? 10.009 : 10 - 0.49 * Math.hypot(x,z);
  const end = [12, floor(12, 0), 0];
  for (const [p,q] of [[a,end],[end,a]]) {
    assert.deepEqual(suggestDetour(p, q, [rock], floor).points, []);
  }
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
