// Offline draft storage tests. All disk writes go into disposable test folders.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const {draftStore,launch} = require("../scripts/prototype_host.cjs");

const plan = {schema:"taxi.route-plan/1", requiresFreshQualification:true, executionEligible:false,
  points:[{kind:"guide", xyz:[1,null,2], autoY:true}]};
const raw = JSON.stringify({plan, selected:0},null,2);
const blank = JSON.stringify({plan:{...plan,points:[]},selected:-1});
async function temporary(t) {
  const dir = await fs.mkdtempDisposable(path.join(__dirname,"draft-test-"));
  t.after(() => dir.remove());
  return dir.path;
}

test("ordered saves survive close and retain the exact unfinished editor snapshot",async t => {
  const dir = await temporary(t), first = draftStore(dir);
  assert.equal(await first.last(),null);
  const jobs = [first.save(raw),first.save(blank),first.save(raw)];
  await first.close();
  assert.equal(await fs.readFile(path.join(dir,"draft.json"),"utf8"),raw);
  assert.deepEqual(await Promise.all(jobs),[true,true,true]);
  assert.deepEqual(await fs.readdir(dir),["draft.json"]);
  await assert.rejects(first.save(null),/closed/);
  const second = draftStore(dir);
  assert.equal(await second.last(),raw);
  assert.equal(await second.save(null),false);
  assert.equal(await second.last(),raw);
  await second.save(blank);
  assert.equal(await second.last(),blank);
  assert.equal(await second.save(null),true);
  assert.deepEqual(await fs.readdir(dir),[]);
});

test("a stale desktop window cannot clear even an identical later snapshot",async t => {
  const dir = await temporary(t), a = draftStore(dir), b = draftStore(dir);
  await a.save(raw);
  await b.save(raw);
  assert.equal(await a.save(null),false);
  assert.equal(await a.last(),raw);
  for (let i=0;i<5;i++) {
    await a.save(blank);
    await Promise.all([a.save(null),b.save(raw)]);
    assert.equal(await b.last(),raw);
  }
  assert.equal(await b.save(null),true);
});

test("reject invalid, oversized and unsafe input without replacing a valid draft",async t => {
  const dir = await temporary(t), store = draftStore(dir);
  await store.save(raw);
  for (const bad of [undefined,{}, "invalid JSON", "null","[]", "é".repeat(524289),
    JSON.stringify({plan,selected:1}), JSON.stringify({plan,selected:-2}),
    JSON.stringify({plan,selected:0,filename:"../other.json"}),
    JSON.stringify({plan:{...plan,executionEligible:true},selected:0})])
    await assert.rejects(store.save(bad));
  assert.equal(await store.last(),raw);
  const file = path.join(dir,"draft.json");
  for (const bad of [Buffer.alloc((1<<20)+1),Buffer.from([255]), "{}", "false"]) {
    await fs.writeFile(file,bad);
    await assert.rejects(store.last());
  }
});

test("reject redirected folders and linked targets including the exclusive staging name",async t => {
  const dir = await temporary(t);
  const sub = path.join(dir,"sub"), alias = path.join(dir,"junction");
  await fs.mkdir(sub);
  await fs.symlink(sub,alias,"junction");
  await assert.rejects(draftStore(alias).save(raw),/unredirected/);
  await assert.rejects(launch("unused",true,true,alias),/unredirected/);
  await assert.rejects(draftStore(alias).last(),/unredirected/);
  const store = draftStore(sub);
  const other = path.join(dir,"outside"), file = path.join(sub,"draft.json");
  await fs.writeFile(other,blank);
  await fs.link(other,file);
  await assert.rejects(store.last(),/regular/);
  await assert.rejects(store.save(raw),/regular/);
  await fs.unlink(file);
  await fs.link(other,file+".tmp");
  await assert.rejects(store.save(raw),/Autosave busy.*draft\.json\.tmp/);
  assert.equal(await fs.readFile(other,"utf8"),blank);
  assert.deepEqual(await fs.readdir(sub),["draft.json.tmp"]);
});

test("headless sessions default to isolated memory and reject the real folder",async () => {
  const session = draftStore();
  assert.equal(await session.save(null),false);
  await session.save(raw);
  assert.equal(await session.last(),raw);
  assert.equal(await draftStore().last(),null);
  await assert.rejects(launch("unused",true,false,path.resolve(__dirname,"../artifacts/route-planner")),/separate/);
  for (const invalid of ["relative","\\\\network\\share"])
    assert.throws(()=>draftStore(invalid),/local draft folder/);
});
