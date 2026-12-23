/* Offline desktop shell. The fixed planner page never supplies an executable,
 * a path or command-line arguments. Chrome and Python use local pipes only.
 * Desktop saves use the private planner workspace. Headless runs have volatile
 * drafts unless explicitly passed a separate directory for integration tests. */
"use strict";

const {execFile} = require("node:child_process");
const fs = require("node:fs/promises");
const {existsSync} = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");

const root = path.resolve(__dirname, "..");
const folder = path.join(root, "artifacts", "route-planner");
const qa = path.join(folder, "qa");
const trusted = pathToFileURL(path.join(folder, "RiftTaxiPrototype.html")).href;
const limit = 2 << 20;
const browsers = [
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe"
];

function worker(python, execute=execFile) {
  if (typeof python !== "string" || !/^[a-z]:[\\/]/i.test(python) || path.win32.basename(python).toLowerCase() !== "python.exe")
    throw Error("An absolute local python.exe path is required.");
  let child, closed=false;
  async function run(text) {
    if (typeof text !== "string" || Buffer.byteLength(text) > limit)
      throw Error("Send one route or trial of at most 2 MiB.");
    if (closed) throw Error("The planner is closed.");
    if (child) throw Error("A rehearsal is already running.");
    return new Promise((resolve, reject) => {
      child = execute(python, ["-I", "-B", "scripts/prototype_run.py"],
        {cwd:root, windowsHide:true, timeout:60000, maxBuffer:12 << 20},
        (error, out, err) => {
          child = null;
          if (error) {
            const reason = error.code === "ERR_CHILD_PROCESS_STDIO_MAXBUFFER" ? "Rehearsal result exceeds 12 MiB." :
              error.killed ? "Rehearsal timed out." : err.trim().slice(0, 2048) || "Rehearsal failed.";
            return reject(Error(reason));
          }
          try {
            const reply = JSON.parse(out);
            if (!reply?.model || typeof reply.model !== "object" || Array.isArray(reply.model)) throw Error();
            resolve(reply);
          } catch { reject(Error("Invalid rehearsal response.")); }
        });
      // A rejected input may close the pipe before the write completes.
      child.stdin.on("error", () => {}).end(text, "utf8");
    });
  }
  return {run, stop() { closed=true; child?.kill(); }};
}

const reserved = /^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]) *(\.|$)/i;
const savedName = /^[\p{L}\p{N} ._()-]{1,120}\.(?:route|trial)\.json$/iu;

async function localFolder(routes) {
  if (!(await fs.lstat(routes)).isDirectory() || path.relative(routes, await fs.realpath(routes)))
    throw Error("The routes folder must be local and unredirected.");
}

// Offer local character names as optional hints for offline practice.
// Only enumerate real directories under the standard RIFT Saved roots.
// Never open addon files, infer a login from timestamps, or send account
// names or paths to the page. A missing installation leaves manual entry.
async function characters(roots=[process.env.USERPROFILE,process.env.OneDrive]
  .filter(Boolean).map(base=>path.join(base,"Documents","RIFT","Interface","Saved"))){
  async function folders(dir){
    try{
      await localFolder(dir);
      return (await fs.readdir(dir,{withFileTypes:true})).filter(e=>e.isDirectory()&&!e.isSymbolicLink()
        &&e.name.toLowerCase()!=="savedvariables").slice(0,128).map(e=>e.name);
    }catch{return []}
  }
  const names=new Set(),valid=/^[\p{L}\p{N}][\p{L}\p{M}\p{N}'’ -]*$/u;
  for(const base of new Set(roots)){
    for(const account of await folders(base)){
      const dir=path.join(base,account);
      for(const shard of await folders(dir)){
        if(!valid.test(shard))continue;
        for(const name of await folders(path.join(dir,shard))){
          const label=name+"@"+shard;
          if(!valid.test(name)||label.length>80)continue;
          const saved=await fs.lstat(path.join(dir,shard,name,"SavedVariables")).catch(()=>null);
          if(saved?.isDirectory()&&!saved.isSymbolicLink())names.add(label);
          if(names.size>=256)return [...names].sort();
        }
      }
    }
  }
  return [...names].sort();
}

async function listRoutes(routes) {
  try { await localFolder(routes); }
  catch (error) { if (error.code === "ENOENT") return []; throw error; }
  const rows = [];
  for (const entry of await fs.readdir(routes, {withFileTypes:true})) {
    const name = entry.name;
    if (!entry.isFile() || !savedName.test(name) || reserved.test(name)) continue;
    const s = await fs.lstat(path.join(routes, name)).catch(() => null);
    if (s?.isFile() && s.nlink === 1 && s.size <= limit) rows.push({name, time:s.mtimeMs});
  }
  return rows.sort((a,b) => b.time-a.time || a.name.localeCompare(b.name)).slice(0,100);
}

async function readSaved(routes, name) {
  if (typeof name !== "string" || !savedName.test(name) || reserved.test(name))
    throw Error("Choose an exact saved route or trial name.");
  await localFolder(routes);
  // On Windows an alternate spelling or a short alias may open the same file.
  if (!(await fs.readdir(routes)).includes(name)) throw Error("Saved file not found.");
  const file = path.join(routes, name);
  const raw = await readLocal(file, await localFile(file,limit));
  const doc = JSON.parse(raw), trial = /\.trial\.json$/i.test(name);
  const plan = trial ? doc?.plan : doc;
  if ((trial && doc?.schema !== "taxi.blocked-trial/1") || plan?.schema !== "taxi.route-plan/1"
      || plan.executionEligible !== false || plan.requiresFreshQualification !== true)
    throw Error("Expected an offline route or trial matching its file type.");
  return raw;
}

async function localFile(file, max, optional=false) {
  let stat;
  try { stat = await fs.lstat(file, {bigint:true}); }
  catch (e) { if (optional && e.code === "ENOENT") return null; throw e; }
  if (!stat.isFile() || stat.nlink !== 1n || stat.size > max || path.relative(file, await fs.realpath(file)))
    throw Error("Expected a regular local file of at most "+(max>>20)+" MiB.");
  return stat;
}

async function readLocal(file, before) {
  const handle = await fs.open(file, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0));
  try {
    const stat = await handle.stat({bigint:true});
    if (!stat.isFile() || stat.nlink !== 1n || stat.dev !== before.dev || stat.ino !== before.ino || stat.size !== before.size)
      throw Error("Saved file changed while opening.");
    const bytes = Buffer.alloc(Number(stat.size)+1);
    let n=0;
    while (n < bytes.length) {
      const {bytesRead} = await handle.read(bytes, n, bytes.length-n, n);
      if (!bytesRead) break;
      n += bytesRead;
    }
    if (n !== bytes.length-1) throw Error("Saved file changed while reading.");
    return new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes.subarray(0,n));
  } finally { await handle.close(); }
}

// The editor checks route details and map identity, including unfinished edits.
const draftLimit = 1 << 20;
function checkedDraft(raw) {
  if (typeof raw !== "string" || Buffer.byteLength(raw) > draftLimit)
    throw Error("Expected a draft of at most 1 MiB.");
  const doc = JSON.parse(raw), plan = doc?.plan;
  if (plan?.schema !== "taxi.route-plan/1" || plan.executionEligible !== false ||
      plan.requiresFreshQualification !== true || !Array.isArray(plan.points) || plan.points.length > 500 ||
      Object.keys(doc).length !== 2 || !Number.isInteger(doc.selected) ||
      doc.selected < -1 || doc.selected >= plan.points.length)
    throw Error("Expected an offline editor draft.");
  return raw;
}

function draftStore(directory=null) {
  if (directory !== null && (!path.isAbsolute(directory) || /^[\\/]{2}/.test(directory)))
    throw Error("Expected a local draft folder.");
  const file = directory && path.join(directory, "draft.json");
  const temp = file + ".tmp";
  let pending = Promise.resolve(), owned, memory=null, closed=false;

  // An exclusive staging file serializes replace and clear across desktop windows.
  // A read, or even identical bytes saved by another window, never grants ownership.
  async function update(raw) {
    if (raw !== null) checkedDraft(raw);
    if (!file) { const changed = memory !== null || raw !== null; memory=raw; return changed; }
    if (raw === null && !owned) return false;
    await localFolder(directory);
    let handle;
    for (let retry=0; !handle; retry++) {
      try { handle = await fs.open(temp,"wx",0o600); }
      catch (e) {
        if (e.code !== "EEXIST") throw e;
        // Never take over a staged edit, even if the other window looks idle.
        if (retry >= 30) throw Error("Autosave busy. Save your route, close all editor windows, then move any leftover "+temp+" aside.");
        await new Promise(resolve => setTimeout(resolve,10));
      }
    }
    let committed=false;
    try {
      const prior = await localFile(file, draftLimit, true);
      if (raw === null) {
        if (!prior || prior.ino !== owned.ino || prior.dev !== owned.dev ||
            prior.mtimeNs !== owned.mtimeNs || prior.size !== owned.size) return false;
        await fs.unlink(file);
        owned = null;
      } else {
        await handle.writeFile(raw);
        await handle.sync();
        await handle.close();
        const next = await localFile(temp, draftLimit);
        await fs.rename(temp, file);
        committed=true;
        owned=next;
      }
      return true;
    } finally {
      await handle.close();
      if (!committed) await fs.unlink(temp);
    }
  }

  return {
    save(raw) {
      if (closed) return Promise.reject(Error("The planner is closed."));
      const job = pending.then(() => update(raw));
      pending = job.catch(() => {});
      return job;
    },
    async last() {
      await pending;
      if (!file) return memory;
      await localFolder(directory);
      const before = await localFile(file, draftLimit, true);
      return before ? checkedDraft(await readLocal(file,before)) : null;
    },
    close() { closed=true; return pending; }
  };
}

async function save(download, routes) {
  const name = download.suggestedFilename();
  const match = /^([\p{L}\p{N} ._-]{1,100})(\.(?:route|trial)\.json)$/u.exec(name);
  if (!match || !download.url().startsWith("blob:")) throw Error("Expected a local route or trial download.");
  const source = await download.path();
  if ((await fs.stat(source)).size > limit) throw Error("Download exceeds 2 MiB.");
  await fs.mkdir(routes, {recursive:true});
  await localFolder(routes);
  let base = match[1].replace(/^[ .]+|[ .]+$/g, "") || "Route";
  if (reserved.test(base)) base = "Taxi " + base;
  for (let i=1; i<=10000; i++) {
    const target = path.join(routes, base + (i===1 ? "" : " ("+i+")") + match[2]);
    try {
      await fs.copyFile(source, target, fs.constants.COPYFILE_EXCL);
      return target;
    } catch (error) { if (error.code !== "EEXIST") throw error; }
  }
  throw Error("Choose a new route name.");
}

async function launch(python, headless=true, persistDownloads=true, draftFolder=headless ? null : folder) {
  if (headless && draftFolder && !path.relative(folder,draftFolder))
    throw Error("Headless checks require a separate temporary draft folder.");
  const drafts = draftStore(draftFolder);
  const workspace = headless && draftFolder ? draftFolder : folder;
  if (headless && draftFolder) await localFolder(workspace);
  const routes = path.join(workspace, "routes");
  const engine = worker(python);
  if (!existsSync(python)) throw Error("Cannot find python.exe.");
  const executablePath = browsers.find(existsSync);
  if (!executablePath) throw Error("Chrome or Edge is required.");
  // Playwright owns and cleans up both the empty profile and download staging.
  // Keep its temporary directories under the private planner workspace.
  const {TEMP, TMP} = process.env;
  process.env.TEMP = process.env.TMP = qa;
  let context;
  try {
    const {chromium} = require(path.join(qa, "node_modules", "playwright-core"));
    context = await chromium.launchPersistentContext("", {
      executablePath, headless, chromiumSandbox:true, viewport:null, acceptDownloads:true,
      offline:true, serviceWorkers:"block", ignoreDefaultArgs:["--enable-automation", "about:blank"],
      args:["--app=about:blank", "--window-size=1480,960", "--host-resolver-rules=MAP * ~NOTFOUND",
            "--no-proxy-server", "--disable-quic"]
    });
  } finally {
    for (const [key,value] of Object.entries({TEMP,TMP})) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  }

  const page = context.pages()[0];
  const saves = new Set();
  async function close() {
    engine.stop();
    await Promise.allSettled([...saves, drafts.close()]);
    await context.close();
  }
  try {
    context.on("page", p => { if (p !== page) p.close().catch(() => {}); });
    await context.route("**/*", route => {
      const req = route.request();
      return req.url() === trusted && req.isNavigationRequest() && req.frame() === page.mainFrame()
        ? route.continue() : route.abort();
    });
    await context.routeWebSocket("**/*", socket => socket.close());
    page.on("framenavigated", frame => {
      if (frame === page.mainFrame() && frame.url() !== trusted) page.close().catch(() => {});
    });
    await page.exposeBinding("__taxiInvoke", ({page:sender,frame}, action, value) => {
      if (sender !== page || frame !== page.mainFrame() || frame.url() !== trusted)
        throw Error("Only the offline planner can use this command.");
      if (action === "run") return engine.run(value);
      if (action === "list") return listRoutes(routes);
      if (action === "read") return readSaved(routes, value);
      if (action === "saveDraft") return drafts.save(value);
      if (action === "lastDraft") return drafts.last();
      throw Error("Unknown offline command.");
    });
    await page.addInitScript(({url,roster}) => {
      if (window !== top || location.href !== url) return;
      Object.defineProperties(window, {
        taxiCharacters:{value:Object.freeze(roster)},
        taxiRunOffline:{value:text => window.__taxiInvoke("run", text)},
        taxiListRoutes:{value:() => window.__taxiInvoke("list")},
        taxiReadSaved:{value:name => window.__taxiInvoke("read", name)},
        taxiSaveDraft:{value:raw => window.__taxiInvoke("saveDraft", raw)},
        taxiLastDraft:{value:() => window.__taxiInvoke("lastDraft")}
      });
    }, {url:trusted,roster:await characters()});
    page.on("download", download => {
      if (!persistDownloads || page.url() !== trusted) return;
      const requested = download.suggestedFilename();
      const job = save(download, routes)
        .then(path => ({path,requested}), error => ({error:error.message,requested}))
        .then(detail => page.evaluate(d => dispatchEvent(new CustomEvent("taxi-download", {detail:d})), detail))
        .catch(() => {}).finally(() => saves.delete(job));
      saves.add(job);
    });
    await page.goto(trusted, {waitUntil:"domcontentloaded", timeout:60000});
    await page.waitForFunction(() => window.taxiReady && typeof window.taxiRunOffline === "function",
      null, {timeout:30000});
    return {page, close};
  } catch (error) {
    await close();
    throw error;
  }
}

async function main([python, flag, ...rest]) {
  if (rest.length || (flag !== undefined && flag !== "--check"))
    throw Error("Usage: node scripts/prototype_host.cjs PYTHON_EXE [--check]");
  const check = flag === "--check";
  const {page, close} = await launch(python, check, !check);
  try {
    if (check) {
      const [download] = await Promise.all([
        page.waitForEvent("download", {timeout:10000}), page.locator("#save").click({timeout:10000})
      ]);
      const input = await fs.readFile(await download.path(),"utf8");
      const status = await page.evaluate(async text => {
        const {model} = await window.taxiRunOffline(text);
        if (!model.releasedAtEnd || model.gameInputSent !== false || model.executionEligible !== false)
          throw Error("Expected an inert released rehearsal.");
        return model.status;
      }, input);
      if (status !== "arrived") throw Error("The startup route did not arrive.");
      console.log("Offline prototype checked successfully.");
    } else if (!page.isClosed()) await page.waitForEvent("close", {timeout:0});
  } finally { await close(); }
}

module.exports = {launch, worker, save, listRoutes, readSaved, draftStore, characters};
if (require.main === module) main(process.argv.slice(2)).catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
