/* Validate the browser's blocked-section preview without a browser or private map.
 * Run node --test tests/test_planner_trial.js. The Python reader remains authoritative. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const source=fs.readFileSync(path.join(__dirname,"../rift_taxi/planner/trial.js"),"utf8");
const ranges=vm.runInNewContext(source+"\nblockedTrialRanges");
const guide=(x,z=0,kind="guide")=>({xyz:[x,10,z],kind});

test("exclude guides near the start or a stop and prevent crossing the stop",()=>{
  const r=ranges([guide(0),guide(1.57),guide(10),guide(16),guide(20,0,"hard_stop"),
    guide(22),guide(30),guide(40,0,"destination")]);
  assert.deepEqual([...r.starts],[2,3,6]);
  assert.deepEqual([...r.ends(2)],[2,3]);
  assert.equal(r.section(2,3).length,13);
  assert.equal(r.section(2,3).disks,14);
  assert.equal(r.section(6,6).length,12);
});

test("a loopback passing the start is excluded even if its endpoints are safe",()=>{
  const r=ranges([guide(0),guide(8),guide(-8),guide(-16,0,"destination")]);
  assert.deepEqual([...r.starts],[1,2]);
  assert.deepEqual([...r.ends(1)],[1]);
  assert.equal(r.section(1,1).length,10);
});

test("the real chain shape previews the full 180-unit barrier",()=>{
  const turns=Array.from({length:8},(_,i)=>[guide(-7*i,16*(i%2)),guide(-7*(i+1),16*(i%2))]).flat();
  const points=[guide(0,28),...turns,guide(-56,1,"hard_stop"),guide(-76,17,"destination")];
  const original=JSON.stringify(points);
  const r=ranges(points), result=r.section(1,16);
  assert.equal(result.length,180);
  assert.equal(result.disks,181);
  assert.deepEqual([...result.line[0]],[0,6]);
  assert.deepEqual([...result.line.at(-1)],[-56,10]);
  assert.equal(JSON.stringify(points),original);
});

test("do not offer an over-budget barrier",()=>{
  const r=ranges([guide(0),guide(20),guide(519),guide(520),guide(530,0,"destination")]);
  assert.deepEqual([...r.ends(1)],[1,2]);
  assert.equal(r.section(1,2).disks,512);
  assert.equal(r.section(1,3).disks,513);
  assert.deepEqual([...r.next([{b:2,...r.section(1,2)}]).choices],[]);
});

test("successive sections start later and share the obstacle budget",()=>{
  const r=ranges([guide(0),guide(8),guide(16),guide(24,0,"hard_stop"),guide(32),guide(40),guide(48,0,"destination")]);
  const retained=[{b:2,...r.section(1,2)}];
  assert.deepEqual([...r.next(retained).choices],[4,5]);
  assert.deepEqual([...r.ends(4,13)],[4]);
  assert.deepEqual([...r.ends(4,11)],[]);
  assert.equal(r.next(retained).budget,512-retained[0].disks);
  assert.deepEqual([...r.next(Array(8).fill(retained[0])).choices],[]);
});
