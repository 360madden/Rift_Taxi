/*
 * Run node --test tests/test_route_plan.js. A plain JavaScript context
 * exercises the editor script without a browser, build tool or app runtime.
 * These synthetic plans mirror tests/test_route_plan.py.
 */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const source = fs.readFileSync(require.resolve("../rift_taxi/planner/plan.js"), "utf8");
const context = {};
vm.runInNewContext(source, context);
const api = context.TaxiPlan;

function draft() {
  return {
    schema: "taxi.route-plan/1", name: "Evening walk", zone: "Sanctum Watch",
    mapId: "telara-world", mapSha256: null, intent: "travel_and_defend",
    axisOrder: ["x", "y", "z"], upAxis: "y",
    requiresFreshQualification: true, executionEligible: false, points: [
      {name: "Entrée", kind: "guide", xyz: [-0, 10, 3], action: "travel", radius: null},
      {name: "Stop", kind: "hard_stop", xyz: [5, null, 4.5], action: "fight", radius: 12.5},
      {name: "Home", kind: "destination", xyz: [0, null, 3], action: "travel", radius: null}
    ]
  };
}

test("classic script exposes one frozen API and returns detached canonical data", () => {
  assert.deepEqual(Object.keys(context), ["TaxiPlan"]);
  assert.ok(Object.isFrozen(api));
  assert.doesNotMatch(source, /<\/script/i);
  const plan = draft();
  const text = api.stringify(plan);
  const result = api.parse(text);
  assert.deepEqual(JSON.parse(text), JSON.parse(JSON.stringify(plan)));
  assert.equal(api.stringify(result), text);
  assert.equal(result.points[1].xyz[1], null);
  const copy = api.validate(plan);
  assert.equal(Object.is(copy.points[0].xyz[0], -0), false);
  copy.points[0].xyz[0] = 9;
  copy.axisOrder.reverse();
  assert.deepEqual(plan, draft());
});

test("travel preference does not alter fight stops or force one at the destination", () => {
  for (const intent of ["travel", "travel_and_defend"]) {
    for (const radius of [1, 50]) {
      const plan = {...draft(), intent, mapSha256: "ab".repeat(32)};
      Object.assign(plan.points[1], {action: "travel", radius: null});
      Object.assign(plan.points[2], {action: "fight", radius});
      assert.deepEqual(JSON.parse(api.stringify(plan)), JSON.parse(JSON.stringify(plan)));
    }
  }
});

test("no authority, metadata confusion, frame change or extra fields", () => {
  for (const fields of [{schema: "taxi.local-route-plan/1"}, {executionEligible: 0},
    {executionEligible: true}, {requiresFreshQualification: 1}, {requiresFreshQualification: false},
    {inputSent: false}, {online: true}, {axisOrder: ["x", "z", "y"]}, {upAxis: "z"},
    {intent: "attack"}, {mapId: "../local"}, {mapId: "x".repeat(101)}, {mapSha256: "A".repeat(64)},
    {mapSha256: "a".repeat(63)}, {zone: " bad"}, {name: "x\nx"}, {name: ""}]) {
    assert.throws(() => api.validate({...draft(), ...fields}));
  }
  for (const key of Object.keys(draft())) {
    const plan = draft();
    delete plan[key];
    assert.throws(() => api.validate(plan));
  }
});

test("required point actions, exact geometry and radius limits", () => {
  for (const [i, fields] of [[0, {kind: "hard_stop"}], [0, {action: "fight", radius: 4}],
    [0, {radius: 1}], [1, {kind: "guide"}], [1, {kind: "destination"}], [2, {kind: "guide"}],
    [1, {action: "auto"}], [1, {action: "travel"}], [1, {radius: null}], [1, {skip: true}],
    [1, {radius: 0.999}], [1, {radius: 50.001}], [1, {radius: true}], [1, {radius: Infinity}]]) {
    const plan = draft();
    Object.assign(plan.points[i], fields);
    assert.throws(() => api.validate(plan));
  }
  for (const xyz of [[null, 1, 2], [1, 2, null], [1, true, 3], [1, 2], [1, 2, 3, 4],
    [0, -1000001, 3], [NaN, 2, 3], [0, 20, 3], [0.000001, null, 3], [1, , 3]]) {
    const plan = draft();
    plan.points[1].xyz = xyz;
    assert.throws(() => api.stringify(plan));
  }
});

test("in-memory data cannot hide a field, accessor, symbol or sparse entry", () => {
  const plan = draft();
  let read = false;
  Object.defineProperty(plan, "intent", {get() { read = true; return "travel"; }});
  assert.throws(() => api.validate(plan));
  assert.equal(read, false);
  assert.throws(() => api.validate(Object.create(draft())));
  assert.throws(() => api.validate({...draft(), [Symbol("extra")]: 1}));
  const sparse = draft();
  delete sparse.points[1];
  assert.throws(() => api.validate(sparse));
  const extended = draft();
  extended.axisOrder.extra = true;
  assert.throws(() => api.validate(extended));
});

test("escaped duplicate names at any depth, invalid syntax and nonfinite numbers fail", () => {
  const raw = JSON.stringify(draft());
  for (const changed of [
    raw.replace('"name":', '"na\\u006de":"other", "name":'),
    raw.replace('"radius":12.5', '"radius":9,"radius":12.5'),
    raw.replace('"executionEligible":', '"executionEligible":true, "executionEligible":')
  ]) assert.throws(() => api.parse(changed), /duplicate/i);
  for (const bad of [raw.slice(0, -1), raw.replace("12.5", "NaN"), raw.replace("12.5", "1e999"),
    raw.replace("{", '{"__proto__":{},'), "[".repeat(20000), null, {}, ""]) {
    assert.throws(() => api.parse(bad));
  }
});

test("JSON-like text inside names round-trips without becoming structure", () => {
  const name = '{"name":"quote \\\\"} ] ' + "<" + "/script>";
  const text = api.stringify({...draft(), name});
  assert.doesNotMatch(text, /<\/script/i);
  assert.equal(api.parse(text).name, name);
});

test("Unicode length, UTF-8 byte boundary and 500-point limit", () => {
  const plan = draft();
  plan.name = "🚲".repeat(100);
  const raw = api.stringify(plan);
  const exact = raw + " ".repeat(1024 * 1024 - Buffer.byteLength(raw));
  assert.equal(api.parse(exact).name, plan.name);
  assert.throws(() => api.parse(exact + " "), /1 MiB/);
  for (const name of [plan.name + "z", "a\u00a0b", "\ud800", "a\u202eb"]) {
    assert.throws(() => api.validate({...plan, name}));
  }
  const guide = plan.points[0];
  plan.points = Array.from({length: 500}, (_, i) => ({...guide, xyz: [i, null, -1000000]}));
  plan.points[499].kind = "destination";
  assert.equal(api.parse(api.stringify(plan)).points.length, 500);
  plan.points.unshift(guide);
  assert.throws(() => api.validate(plan));
  assert.throws(() => api.validate({...plan, points: []}));
});
