// Unit checks for the pipe and private saves. No browser or real child process is needed.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs/promises");
const {PassThrough} = require("node:stream");
const {worker,save} = require("../scripts/prototype_host.cjs");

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
  await fs.writeFile(source, "first");
  const first = await save(download("My hill.route.json"), folder);
  await fs.writeFile(source, "second");
  const second = await save(download("My hill.route.json"), folder);
  assert.equal(first, path.join(folder,"My hill.route.json"));
  assert.equal(second, path.join(folder,"My hill (2).route.json"));
  assert.equal(await fs.readFile(first,"utf8"), "first");
  assert.equal(await fs.readFile(second,"utf8"), "second");
  assert.equal(await save(download("CON.trial.json"),folder),path.join(folder,"Taxi CON.trial.json"));
  for (const bad of ["../escape.route.json","..\\escape.route.json","C:bad.trial.json","app.js","bad.json"])
    await assert.rejects(save(download(bad),folder),/local route/);
});
