/*
 * node --test tests/test_planner_terrain.js
 * Synthetic terrain callbacks exercise the offline review without browser,
 * private map layers or client access. Coordinates are ordered X, Y, Z.
 */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
require("../rift_taxi/planner/terrain.js");
const review = globalThis.terrainReview;

test("mark a water risk separately from a missing cell",()=>{
  const p=[{xyz:[0,1,0]},{xyz:[1,1,0]}], ground=x=>x===.5?null:1;
  assert.equal(review(p,ground,x=>x===.5).legs[0].water,true);
  assert.equal(review(p,ground,()=>false).legs[0].water,undefined);
});
const point = (x, z = 0, y = null) => ({xyz: [x, y, z]});

test("a ridge between level waypoints contributes both ascent and descent", () => {
  const result = review([point(0), point(2), point(6)], x => Math.max(0, 2 - Math.abs(x - 4)));
  assert.deepEqual(result, {
    legs: [{index: 1, kind: "steep", maxGrade: 1}],
    uphill: 2, downhill: 2, knownXZ: 6, totalXZ: 6, maxGrade: 1
  });
});

test("grade is absolute rise over XZ run, strictly above one half", () => {
  // A fractional sample spacing at large X used to produce 0.50000000000038.
  const exact = review([point(7200), point(7207.1)], x => x / 2);
  assert.equal(exact.maxGrade, 0.5);
  assert.deepEqual(exact.legs, []);
  const down = review([point(0, 1), point(0, 0.75)], (_, z) => z * 2);
  assert.deepEqual(down.legs, [{index: 0, kind: "steep", maxGrade: 2}]);
  assert.equal(down.downhill, 0.5);
});

test("terrain gaps split the measurement even when waypoint heights are known", () => {
  const result = review([point(0, 0, 11), point(2, 0, 12)],
    x => x < 1 ? x : x === 1 ? null : 100 - x);
  assert.deepEqual(result, {
    legs: [{index: 0, kind: "partial", maxGrade: 1}],
    uphill: 0.5, downhill: 0.5, knownXZ: 1, totalXZ: 2, maxGrade: 1
  });
});

test("one isolated observation gives no grade or climb estimate", () => {
  const result = review([point(0), point(1), point(2)], x => x === 1.5 ? 42 : NaN);
  assert.deepEqual(result, {
    legs: [{index: 0, kind: "unknown", maxGrade: null},
           {index: 1, kind: "partial", maxGrade: null}],
    uphill: null, downhill: null, knownXZ: 0, totalXZ: 2, maxGrade: null
  });
});

test("a blank plan and a coincident drag have no measurable span", () => {
  const unexpected = () => assert.fail("no ground query needed");
  for (const points of [[], [point(3)]]) {
    assert.deepEqual(review(points, unexpected).legs, []);
  }
  const same = review([point(3), point(3)], unexpected);
  assert.deepEqual(same.legs, [{index: 0, kind: "unknown", maxGrade: null}]);
  assert.equal(same.maxGrade, null);
});

test("short approaches leave enough samples for a full bridge crossing", () => {
  const points=Array.from({length:51},(_,i)=>point(i));
  points.push(point(180));
  const result=review(points,()=>1);
  assert.deepEqual(result.legs,[]);
  assert.equal(result.knownXZ,180);
});

test("500 giant legs share a finite budget, without bridging skipped stretches", () => {
  const points = Array.from({length: 501}, (_, i) => point(i * 1000));
  let calls = 0;
  const result = review(points, x => {
    assert.ok(++calls <= 8192);
    return x / 8;
  });
  assert.equal(result.totalXZ, 500000);
  assert.equal(result.legs.length, 500);
  assert.ok(result.legs.every((leg, i) => leg.index === i && leg.kind === "partial"));
  assert.ok(result.knownXZ > 0 && result.knownXZ < result.totalXZ / 100);
  assert.equal(result.uphill, result.knownXZ / 8);
  assert.equal(result.downhill, 0);
  assert.equal(result.maxGrade, 0.125);
});
