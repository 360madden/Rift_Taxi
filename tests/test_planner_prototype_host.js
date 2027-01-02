// Unit checks for the pipe and private saves. No browser or real child process is needed.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs/promises");
const {PassThrough} = require("node:stream");
const {worker,save,listRoutes,readSaved,characters} = require("../scripts/prototype_host.cjs");

test("the local roster returns only character and shard names, never accounts or addon files",async t=>{
  const root=await fs.mkdtemp(path.join(require("node:os").tmpdir(),"taxi-roster-"));
  t.after(()=>fs.rm(root,{recursive:true,force:true}));
  for(const parts of [["accountA","East","River"],["accountB","West","River"],
                     ["accountB","West","Étoile"],["accountA","SavedVariables","Ignored"]]){
    await fs.mkdir(path.join(root,...parts,"SavedVariables"),{recursive:true});
  }
  await fs.mkdir(path.join(root,"accountB","West","Empty"));
  assert.deepEqual((await characters([root,root,path.join(root,"missing")])).sort(),
    ["River@East","River@West","Étoile@West"]);
});

const plan = {schema:"taxi.route-plan/1", requiresFreshQualification:true, executionEligible:false};
const text = JSON.stringify(plan);
const trial = JSON.stringify({schema:"taxi.blocked-trial/1",plan});

const python = "C:\\Test\\python.exe";
function stub() {
  const calls = [];
  const engine = worker(python, (program, args, options, done) => {
    const stdin = new PassThrough();
    calls.push({program,args,options,done,stdin});
    return {stdin, kill() { done({killed:true}, "", ""); }};
  });
  return {calls,engine};
}

test("fixed isolated worker, one request at a time and no shell arguments from the draft",async () => {
  const {calls,engine} = stub();
  const input = JSON.stringify({name:'Quotes " & spaces in a draft'});
  const first = engine.run(input);
  await assert.rejects(engine.run(input), /already running/);
  assert.equal(calls.length, 1);
  const {program,args,options,done,stdin} = calls[0];
  assert.equal(program, python);
  assert.deepEqual(args, ["-I","-B","scripts/prototype_run.py"]);
  assert.equal(options.cwd, path.resolve(__dirname,".."));
  assert.ok(!options.shell && options.windowsHide && options.timeout > 0);
  assert.equal(options.maxBuffer, 12 << 20);
  assert.equal(stdin.read().toString(), input);
  const result = {model:{status:"arrived"}, singlePairModel:{status:"stopped"}};
  done(null, JSON.stringify(result), "");
  assert.deepEqual(await first, result);
  const next = engine.run(input);
  engine.stop();
  await assert.rejects(next);
  await assert.rejects(engine.run(input), /closed/);
});

test("invalid launch paths and non-text or oversized UTF-8 input cannot start a job",async () => {
  for (const entry of ["python.exe","C:\\Test\\python.cmd","\\\\server\\test\\python.exe"])
    assert.throws(() => worker(entry), /local python/);
  const {calls,engine} = stub();
  for (const raw of [null, {}, Buffer.from("{}"), "é".repeat(1048577)])
    await assert.rejects(engine.run(raw), /2 MiB/);
  assert.equal(calls.length,0);
});

test("the pipe reports rejected input, timeouts and invalid output, then accepts another job",async () => {
  const {calls,engine} = stub();
  for (const [error,output,stderr,match] of [
    [{code:2},""," Invalid terrain.\n",/Invalid terrain\./],
    [{killed:true},"","",/timed out/],
    [{code:"ERR_CHILD_PROCESS_STDIO_MAXBUFFER"},"","",/12 MiB/],
    [null,"not JSON","",/Invalid rehearsal/],
    [null,'{"model":[]}',"",/Invalid rehearsal/]
  ]) {
    const pending = engine.run("{}");
    calls.at(-1).done(error, output, stderr);
    await assert.rejects(pending, match);
  }
});

test("downloads stay under the private folder and duplicate names never replace data",async t => {
  const folder = await fs.mkdtemp(path.join(__dirname,"prototype-test-"));
  const source = path.join(folder,"staging");
  const download = name => ({suggestedFilename:()=>name, url:()=>"blob:null/test", path:async()=>source});
  t.after(async () => {
    for (const file of await fs.readdir(folder)) await fs.unlink(path.join(folder,file));
    await fs.rmdir(folder);
  });
  await fs.writeFile(source, text);
  const first = await save(download("My hill.route.json"), folder);
  const updated = JSON.stringify({...plan,name:"Edited"});
  await fs.writeFile(source, updated);
  const second = await save(download("My hill.route.json"), folder);
  assert.equal(first, path.join(folder,"My hill.route.json"));
  assert.equal(second, path.join(folder,"My hill (2).route.json"));
  assert.equal(await readSaved(folder,path.basename(first)), text);
  assert.equal(await readSaved(folder,path.basename(second)), updated);
  assert.equal((await listRoutes(folder)).length,2);
  assert.equal(await save(download("CON.trial.json"),folder),path.join(folder,"Taxi CON.trial.json"));
  for (const bad of ["../escape.route.json","..\\escape.route.json","C:bad.trial.json","app.js","bad.json"])
    await assert.rejects(save(download(bad),folder),/local route/);
});

async function temporary(t) {
  const dir = await fs.mkdtempDisposable(path.join(__dirname,"library-test-"));
  t.after(() => dir.remove());
  return dir.path;
}

test("library handles a missing folder and lists the latest hundred local JSON saves",async t => {
  const dir = await temporary(t);
  assert.deepEqual(await listRoutes(path.join(dir,"missing")), []);
  await fs.mkdir(path.join(dir,"Nested.route.json"));
  await fs.writeFile(path.join(dir,"Other.json"),text);
  for (let i=0; i<102; i++) {
    const file=path.join(dir,i+".route.json");
    await fs.writeFile(file,text);
    await fs.utimes(file,100+i,100+i);
  }
  const file=path.join(dir,"Trial.TRIAL.JSON");
  await fs.writeFile(file,trial);
  await fs.utimes(file,300,300);
  const entries=await listRoutes(dir);
  assert.equal(entries.length,100);
  assert.deepEqual(entries[0],{name:"Trial.TRIAL.JSON",time:300000});
  assert.equal(entries.at(-1).name,"3.route.json");
  assert.equal(await readSaved(dir,entries[0].name),trial);
  await assert.rejects(readSaved(dir,"trial.trial.json"));
});

test("only exact direct regular saves can be reopened",async t => {
  const dir = await temporary(t);
  const routes=path.join(dir,"routes");
  await fs.mkdir(routes);
  const out=path.join(dir,"External.route.json");
  await fs.writeFile(out,text);
  const redirect=path.join(dir,"alias");
  await fs.symlink(routes,redirect,"junction");
  await fs.writeFile(path.join(routes,"Local.route.json"),text);
  await assert.rejects(listRoutes(redirect),/unredirected/);
  await assert.rejects(readSaved(redirect,"Local.route.json"),/unredirected/);
  await fs.link(out,path.join(routes,"Hard.route.json"));
  // File symlinks require extra privileges on some Windows installations.
  try { await fs.symlink(out,path.join(routes,"Linked.route.json"),"file"); }
  catch (e) { if (e.code !== "EPERM") throw e; }
  for (const name of [null,[],"../External.route.json","..\\External.route.json",out,
                      "Local.route.json:secret.trial.json","Hard.route.json","Linked.route.json"])
    await assert.rejects(readSaved(routes,name));
  assert.deepEqual((await listRoutes(routes)).map(e=>e.name),["Local.route.json"]);
});

test("read rechecks size, UTF-8, JSON, matching type and offline flags",async t => {
  const dir = await temporary(t);
  const name="Check.route.json";
  for (const invalid of [Buffer.alloc((2<<20)+1),Buffer.from([255]),"no JSON",trial,
                         JSON.stringify({...plan,executionEligible:true})]) {
    await fs.writeFile(path.join(dir,name),invalid);
    await assert.rejects(readSaved(dir,name));
  }
});
