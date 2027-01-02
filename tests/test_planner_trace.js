/*
 * Run node --test tests/test_planner_trace.js. Invented XZ strokes exercise
 * the offline simplifier without map files or any user interactions.
 */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
require("../rift_taxi/planner/trace.js");
const simplify = globalThis.simplifyStroke;

test("empty, stationary and two-point strokes return independent pairs", () => {
  assert.deepEqual(simplify([], 0), []);
  const point = Object.freeze([3, 2]);
  const stroke = Object.freeze([point, point, point]);
  const result = simplify(stroke, 0);
  assert.deepEqual(result, [[3, 2]]);
  result[0][0] = 7;
  assert.equal(point[0], 3);
  assert.deepEqual(simplify([point, point, [4, 5], [4, 5]], 100), [[3, 2], [4, 5]]);
});

test("the tolerance is an inclusive XZ distance", () => {
  const bend = [[1, 0], [1.5, 1], [1, 2]];
  assert.deepEqual(simplify(bend, .5), [bend[0], bend[2]]);
  assert.deepEqual(simplify(bend, .499), bend);
  assert.deepEqual(simplify([[0, 0], [2, -2], [3, -3], [5, -5]], 0), [[0, 0], [5, -5]]);
});

test("turns inside a straight chord and past its endpoint both survive", () => {
  const xz = xs => xs.map(x => [x, 0]);
  assert.deepEqual(simplify(xz([0, 1, 5, 5, 4, 3, 2, 3, 6]), 1), xz([0, 5, 2, 6]));
  assert.deepEqual(simplify(xz([0, 3, 5, 4.9, 8]), .2), xz([0, 8]));
  assert.deepEqual(simplify(xz([0, 3, 6, 3, 1]), .2), xz([0, 6, 1]));
  assert.deepEqual(simplify(xz([0, 2, 5, 4, 3, 0]), .2), xz([0, 5, 0]));
});

test("closed loops retain closure and nonconsecutive returns stay ordered", () => {
  const square = [[0, 0], [1, 0], [2, 0], [2, 2], [0, 2], [0, 0], [0, 0]];
  assert.deepEqual(simplify(square, .1), [[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]);
  assert.deepEqual(simplify(square, 10), [[0, 0], [2, 2], [0, 0]]);
  const crossing = [[0, 0], [2, 1], [2, 3], [0, 0], [-2, 1], [-2, 3], [0, 0]];
  assert.deepEqual(simplify(crossing, .1), crossing);
});

test("each removed sample lies within tolerance of its retained segment", () => {
  const stroke = Array.from({length: 400}, (_, i) => [i, 7 * Math.sin(i / 12)]);
  const result = simplify(stroke, .4);
  assert.ok(result.length < 100);
  assert.deepEqual(result[0], stroke[0]);
  assert.deepEqual(result.at(-1), stroke.at(-1));
  for (let i = 1; i < result.length; i++) {
    const [x, z] = result[i - 1], [u, v] = result[i];
    assert.ok(x < u);
    assert.deepEqual(result[i], stroke[u]);
    for (let k = x + 1; k < u; k++) {
      const dx = u - x, dz = v - z;
      const fraction = ((k - x) * dx + (stroke[k][1] - z) * dz) / (dx * dx + dz * dz);
      const t = Math.max(0, Math.min(1, fraction));
      assert.ok(Math.hypot(k - x - t * dx, stroke[k][1] - z - t * dz) <= .4);
    }
  }
});

test("the largest permitted sawtooth is iterative and is never silently truncated", () => {
  const samples = Array.from({length: 4096}, (_, i) => [i, i % 2]);
  assert.deepEqual(simplify(samples, .1), samples);
  assert.throws(() => simplify([...samples, [4096, 0]], .1), /4,096/);
});

test("bad positions and tolerance values are rejected", () => {
  for (const value of [-1, NaN, Infinity, "0", true, null]) {
    assert.throws(() => simplify([], value));
  }
  for (const value of [null, [null], [[0]], [[1, 2, 3]], [[1, NaN]], [[false, 2]], [[0, -1000001]]]) {
    assert.throws(() => simplify(value, .5));
  }
});
