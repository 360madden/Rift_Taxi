/* Offline desktop shell. The fixed planner page never supplies an executable,
 * a path or command-line arguments. Chrome and Python use local pipes only. */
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
  const before = await fs.lstat(file, {bigint:true});
  if (!before.isFile() || before.nlink !== 1n || before.size > limit || path.relative(file, await fs.realpath(file)))
    throw Error("Expected a regular local file of at most 2 MiB.");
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
    const raw = new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes.subarray(0,n));
    const doc = JSON.parse(raw), trial = /\.trial\.json$/i.test(name);
    const plan = trial ? doc?.plan : doc;
    if ((trial && doc?.schema !== "taxi.blocked-trial/1") || plan?.schema !== "taxi.route-plan/1"
        || plan.executionEligible !== false || plan.requiresFreshQualification !== true)
      throw Error("Expected an offline route or trial matching its file type.");
    return raw;
  } finally { await handle.close(); }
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

async function launch(python, headless=true, persistDownloads=true) {
  const routes = path.join(folder, "routes");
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
    await Promise.allSettled([...saves]);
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
      throw Error("Unknown offline command.");
    });
    await page.addInitScript(url => {
      if (window !== top || location.href !== url) return;
      Object.defineProperties(window, {
        taxiRunOffline:{value:text => window.__taxiInvoke("run", text)},
        taxiListRoutes:{value:() => window.__taxiInvoke("list")},
        taxiReadSaved:{value:name => window.__taxiInvoke("read", name)}
      });
    }, trusted);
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

module.exports = {launch, worker, save, listRoutes, readSaved};
if (require.main === module) main(process.argv.slice(2)).catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
