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

async function save(download, routes) {
  const name = download.suggestedFilename();
  const match = /^([\p{L}\p{N} ._-]{1,100})(\.(?:route|trial)\.json)$/u.exec(name);
  if (!match || !download.url().startsWith("blob:")) throw Error("Expected a local route or trial download.");
  const source = await download.path();
  if ((await fs.stat(source)).size > limit) throw Error("Download exceeds 2 MiB.");
  await fs.mkdir(routes, {recursive:true});
  if (path.relative(routes, await fs.realpath(routes))) throw Error("The routes folder must be local.");
  let base = match[1].replace(/^[ .]+|[ .]+$/g, "") || "Route";
  if (/^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]) *(\.|$)/i.test(base)) base = "Taxi " + base;
  for (let i=1; i<=10000; i++) {
    const target = path.join(routes, base + (i===1 ? "" : " ("+i+")") + match[2]);
    try {
      await fs.copyFile(source, target, fs.constants.COPYFILE_EXCL);
      return target;
    } catch (error) { if (error.code !== "EEXIST") throw error; }
  }
  throw Error("Choose a new route name.");
}

async function launch(python, headless=true) {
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
    await page.exposeBinding("__taxiInvoke", ({page:sender,frame}, text) => {
      if (sender !== page || frame !== page.mainFrame() || frame.url() !== trusted)
        throw Error("Only the offline planner can run a rehearsal.");
      return engine.run(text);
    });
    await page.addInitScript(url => {
      if (window === top && location.href === url)
        Object.defineProperty(window, "taxiRunOffline", {value:text => window.__taxiInvoke(text)});
    }, trusted);
    page.on("download", download => {
      if (page.url() !== trusted) return;
      const job = save(download, path.join(folder, "routes"))
        .then(path => ({path}), error => ({error:error.message}))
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
  const {page, close} = await launch(python, flag === "--check");
  try {
    if (flag === "--check") {
      const input = await fs.readFile(path.join(folder,"TrialSplit.trial.json"),"utf8");
      const status = await page.evaluate(async text => {
        const {model} = await window.taxiRunOffline(text);
        if (!model.releasedAtEnd || model.gameInputSent !== false || model.executionEligible !== false)
          throw Error("Expected an inert released rehearsal.");
        return model.status;
      }, input);
      if (status !== "arrived") throw Error("TrialSplit did not arrive.");
      console.log("Offline prototype checked successfully.");
    } else if (!page.isClosed()) await page.waitForEvent("close", {timeout:0});
  } finally { await close(); }
}

module.exports = {launch, worker, save};
if (require.main === module) main(process.argv.slice(2)).catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
