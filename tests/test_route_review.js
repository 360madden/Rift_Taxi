/*
 * Run node --test tests/test_route_review.js. Synthetic XZ outlines exercise
 * the offline review without map assets, a browser or game interaction.
 */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
require("../rift_taxi/planner/review.js");
const review = globalThis.routeReview;

const point = (x, z, y = 1) => ({xyz: [x, y, z]});
const box = (name, kind, left, right) => ({
  name, kind, id: name + "-id",
  polygon: [[left, 0], [right, 0], [right, 2], [left, 2]]
});
const near = box("Near", "building", 1, 3);
const far = box("Far", "rock", 6, 7);
const bridge = box("Bridge", "bridge", 8, 10);
const line = [point(0, 1), point(12, 1)];

test("conservative object bounds warn without claiming collision", () => {
  const seam=box("Seam", "bound", 1, 2);
  assert.deepEqual(review(line,[seam]).legs,
    [{index:0,kind:"footprint",name:"Seam",id:"Seam-id"}]);
});

test("first footprint follows plotted direction and retains original leg indices", () => {
  const result = review([point(-1, 1), ...line, line[0]], [far, near]);
  assert.deepEqual(result, {legs: [
    {index: 1, kind: "footprint", name: "Near", id: "Near-id"},
    {index: 2, kind: "footprint", name: "Far", id: "Far-id"}
  ], missingHeight: 0});
});

test("a later bridge takes priority over a building containing the start", () => {
  const laterBridge = box("Later bridge", "bridge", 10, 11);
  assert.deepEqual(review([point(2, 1), point(12, 1)], [near, laterBridge, far, bridge]).legs,
    [{index: 0, kind: "bridge", name: "Bridge", id: "Bridge-id"}]);
});

test("both endpoint directions, full containment and unknown heights", () => {
  const points = [point(0, 1, null), point(1.5, 1), point(2.5, 1, null), point(5, 1)];
  const result = review(points, [near]);
  assert.deepEqual(result.legs.map(row => row.index), [0, 1, 2]);
  assert.equal(result.missingHeight, 2);
  assert.equal(review([point(1, 1, null)], []).missingHeight, 1);
  assert.deepEqual(review([], []), {legs: [], missingHeight: 0});
});

test("a corner touch or overlapping boundary counts in either direction", () => {
  for (const segment of [
    [point(0, -1), point(1, 0)], [point(1.25, 0), point(2.75, 0)], [point(0, 1), point(2, -1)]
  ]) {
    assert.equal(review(segment, [near]).legs.length, 1);
    assert.equal(review(segment.reverse(), [near]).legs.length, 1);
  }
});

test("a bounding box hit alone cannot flag an open notch", () => {
  const notch = {...near, polygon: [[0, 0], [4, 0], [4, 4], [3, 4], [3, 1], [1, 1], [1, 4], [0, 4]]};
  assert.equal(review([point(1.2, 3), point(2.5, 3)], [notch]).legs.length, 0);
  assert.equal(review([point(1.2, 3), point(3.5, 3)], [notch]).legs.length, 1);
});

test("canopies and props are excluded, mapped fences remain relevant", () => {
  const props = [box("Silverwood", "tree", 2, 4), box("Underwater Plant", "other", 5, 7)];
  assert.deepEqual(review(line, props).legs, []);
  const trunk = box("Low limb", "trunk", 2, 3);
  assert.equal(review(line, [...props, trunk]).legs[0].id, trunk.id);
  const fence = box("Fence Silverwood Curved 01", "other", 4, 5);
  assert.equal(review(line, [...props, fence]).legs[0].id, fence.id);
});

test("oversized or malformed outlines cannot suppress a supported bridge", () => {
  const oversized = {...near, polygon: new Array(100000)};
  const broken = {...near, polygon: [[1, 2], [0, 0], [NaN, 1]]};
  const dense = {...near, polygon: Array(12000).fill([1, 0])};
  assert.equal(review(line, [oversized, broken, bridge]).legs[0].id, bridge.id);
  assert.equal(review(line, [dense, bridge]).legs[0].id, bridge.id);
});
