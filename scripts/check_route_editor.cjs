/* Optional offline, headless browser check. From Taxi root, run
 * node scripts/check_route_editor.cjs PATH_TO_HTML PATH_TO_CHROMIUM
 * with a local playwright-core module on NODE_PATH. Run against the empty
 * or full planner. A new temporary browser context isolates draft storage.
 * No network, installed browser profile or game is involved. */
"use strict";
const {chromium}=require("playwright-core");
const path=require("node:path");
const {pathToFileURL}=require("node:url");
const assert=require("node:assert/strict");
const fs=require("node:fs/promises");

async function check(page,file){
  page.setDefaultTimeout(5000);
  // The private world edition can be tens of MB on a cold local disk.
  page.setDefaultNavigationTimeout(30000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("console",m=>{if(m.type()==="error")errors.push(m.text())});
  await page.route(/^https?:/,route=>{errors.push("External resource");return route.abort()});
  await page.goto(pathToFileURL(path.resolve(file)).href);
  await page.waitForFunction(()=>window.taxiReady,null,{timeout:30000});
  const el=id=>page.locator("#"+id);
  const click=id=>el(id).click(),text=id=>el(id).textContent();
  const press=key=>page.keyboard.press(key);
  const fill=(id,value)=>el(id).fill(String(value));
  const download=async()=>{
    const [d]=await Promise.all([page.waitForEvent("download"),click("save")]);
    return JSON.parse(await fs.readFile(await d.path(),"utf8"));
  };
  const open=async plan=>{
    await el("file").setInputFiles({name:"test.route.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(plan))});
  };
  const add=async (x,y,z,type)=>{
    await click("add-coord");await fill("add-x",x);await fill("add-y",y);await fill("add-z",z);
    if(type)await el("add-type").selectOption(type);
    await click("apply");await el("modal").waitFor({state:"hidden"});
  };
  await click("new");await fill("route-name","Round trip");
  await el("intent").selectOption("travel_and_defend");await click("apply");
  await add(7220,875,3050);await add(7229,875,3050,"stop");
  await fill("pz",3052);await press("Tab");
  assert.equal(await el("py").inputValue(),"875","manual Y survives a horizontal edit");
  const saved=await download();
  assert.equal(saved.executionEligible,false);
  assert.equal(saved.intent,"travel_and_defend");
  assert.deepEqual(saved.points[1].xyz,[7229,875,3052]);
  await click("new");await click("apply");
  await open(saved);
  await page.waitForFunction(()=>document.getElementById("count").textContent==="2");
  assert.deepEqual(await download(),saved);
  await add(7234,875,3052,"fight");
  let badDownload=false;
  const unexpected=()=>badDownload=true;
  page.on("download",unexpected);
  await fill("radius",99);await press("Control+s");
  await page.waitForFunction(()=>document.querySelector("#notice").textContent.includes("rejected"));
  assert.equal(badDownload,false,"a rejected edit must not save stale data");
  page.off("download",unexpected);
  await fill("radius",12);await press("Enter");await add(7240,875,3052,"draw");
  const extended=await download();
  assert.equal(extended.points[1].kind,"hard_stop","previous destination must still stop");
  assert.equal(extended.points[2].radius,12);
  assert.equal(extended.points[3].kind,"destination");
  await el("speed").selectOption("8");await click("play");
  for(const action of ["Required stop","Fight area"]){
    await page.waitForFunction(()=>document.querySelector("#play").textContent==="Continue");
    assert.ok((await text("play-info")).includes(action));
    await click("play");
  }
  await page.waitForFunction(()=>document.querySelector("#play").textContent==="Replay");
  await click("rewind");
  await open({...extended,executionEligible:true});
  await page.waitForFunction(()=>document.querySelector("#notice").textContent.startsWith("Could not open"));
  assert.deepEqual(await download(),extended);
  await click("new");await click("apply");await page.reload();
  await page.waitForFunction(()=>window.taxiReady,null,{timeout:30000});
  await click("recent");await page.locator("#recent-list button").first().click();
  assert.deepEqual(await download(),extended);
  // Draw a new polyline in screen coordinates. Pan and delete remain undoable
  // where appropriate. A marker drag is recorded once, even over many frames.
  await click("fit");await click("new");await click("apply");
  const map=await el("map").boundingBox();
  const xy=(u,v)=>[map.x+u*map.width,map.y+v*map.height];
  const point=(u,v)=>page.mouse.click(...xy(u,v));
  await point(.25,.3);await point(.75,.3);await point(.75,.7);
  await press("v");await point(.5,.3);
  assert.equal(await text("count"),"4");
  const beforeDrag=await download();
  await page.mouse.move(...xy(.5,.3));await page.mouse.down();
  await page.mouse.move(...xy(.5,.55),{steps:5});await page.mouse.up();
  const afterDrag=await download();
  assert.notDeepEqual(beforeDrag.points[1],afterDrag.points[1]);
  await click("undo");assert.deepEqual(await download(),beforeDrag);
  await click("redo");assert.deepEqual(await download(),afterDrag);
  await click("remove");assert.equal(await text("count"),"3");
  await press("Control+z");assert.equal(await text("count"),"4");
  await press("Control+f");await fill("query","7224, 3050");await press("Enter");
  assert.equal(await el("modal").isVisible(),false);
  // One freehand gesture adds only travel guides and is undone as a unit.
  await click("new");await click("apply");await press("t");
  await page.mouse.move(...xy(.18,.32));await page.mouse.down();
  for(const [u,v] of [[.4,.32],[.6,.62],[.82,.32]])await page.mouse.move(...xy(u,v),{steps:8});
  await page.mouse.up();assert.equal(await text("count"),"4");
  await click("undo");assert.equal(await text("count"),"0");
  await click("redo");await click("actions");await click("return");
  assert.equal(await text("count"),"7");await click("undo");
  await page.evaluate(plan=>{
    const bag=new DataTransfer();
    bag.items.add(new File([JSON.stringify(plan)],"fixture.route.json",{type:"application/json"}));
    document.getElementById("map").dispatchEvent(new DragEvent("drop",{dataTransfer:bag,bubbles:true,cancelable:true}));
  },extended);
  await page.waitForFunction(()=>document.querySelector("#fights").textContent==="1");
  assert.deepEqual(await download(),extended);
  if(!await el("inspect-bridge").evaluate(node=>node.hidden)){
    // The pinned private pack has an observed deck that must stay distinct
    // from automatic waypoint Y and a rock suitable for a short detour.
    await click("layers");await click("inspect-bridge");
    await page.mouse.move(...xy(.5,.5));
    await page.waitForFunction(()=>document.getElementById("deck-measure").textContent.includes("876."));
    assert.match(await text("coords"),/Y —/);await click("deck-close");
    if(!await el("load-crossing").evaluate(node=>node.hidden)){
      await click("layers");await click("load-crossing");
      assert.match(await text("model-status"),/arrived/);
      assert.doesNotMatch(await text("check-label"),/to review/);
      await click("checks");assert.match(await text("items"),/deck triangles/);
      await press("Escape");await click("undo");
      assert.deepEqual(await download(),extended);
    }
    await click("new");await click("apply");
    await add(7155,"",3066);await add(7165,"",3066,"fight");
    await click("suggest");
    // The tree-enabled pack puts a physical sapling at the old fight.
    // Never substitute a different fight location without an edit.
    const blocked=await el("proposal").isHidden();
    if(blocked){
      assert.match(await text("notice"),/clear of mapped footprints/);
      assert.equal(await el("px").inputValue(),"7165");
      assert.equal(await text("count"),"2");
      await fill("px",7168);await fill("pz",3064);await press("Tab");
      await click("suggest");
    }
    await click("accept-detour");
    assert.equal(await text("count"),blocked?"6":"4");
    assert.equal(await el("action").locator("[data-action=fight]").getAttribute("aria-pressed"),"true");
    assert.doesNotMatch(await text("check-label"),/to review/);
    // Verify the downloaded trial stays separate from the original route.
    // Guides either side of a mandatory stop must not share a selector.
    await click("new");await el("intent").selectOption("travel_and_defend");await click("apply");
    await add(7200,875,3040);await add(7199,875,3040,"draw");await add(7180,875,3040,"draw");
    await add(7180,875,3048,"draw");await add(7200,875,3048,"fight");
    await add(7210,875,3048,"draw");await add(7220,875,3048,"draw");
    const original=await download();
    await click("actions");await click("blocked-trial");
    assert.equal(await el("trial-first").locator("option").count(),3);
    await el("trial-first").selectOption("2");
    assert.equal(await el("trial-last").locator("option").count(),2);
    assert.equal(await el("trial-last").inputValue(),"3");
    assert.match(await text("trial-caption"),/20.0 units blocked/);
    assert.equal(await el("trial-back").isDisabled(),true);
    await click("trial-add");
    assert.equal(await el("trial-first").inputValue(),"5");
    assert.equal(await el("trial-add").isDisabled(),true);
    assert.match(await text("trial-caption"),/3–4, 6/);
    await click("trial-back");
    assert.equal(await el("trial-first").inputValue(),"2");
    assert.equal(await el("trial-last").inputValue(),"3");
    await click("trial-add");
    await el("trial-mode").selectOption("travel");
    assert.equal(await el("trial-pressure").isVisible(),false);
    await el("trial-mode").selectOption("three");
    await el("trial-pressure").check();
    const [d]=await Promise.all([page.waitForEvent("download"),click("apply")]);
    assert.ok(d.suggestedFilename().endsWith(".trial.json"));
    assert.deepEqual(JSON.parse(await fs.readFile(await d.path(),"utf8")),
      {schema:"taxi.blocked-trial/1",plan:original,firstGuide:3,lastGuide:4,mode:"three",extraDamage:true,
        additionalSections:[{firstGuide:6,lastGuide:6}]});
    assert.deepEqual(await download(),original);
  }
  await require("./check_trips.cjs").checkTrips(page,false);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const [, ,file,executablePath]=process.argv;
  if(!file||!executablePath)throw Error("Supply generated HTML and Chromium executable paths");
  const browser=await chromium.launch({executablePath,headless:true,
    args:["--disable-background-networking","--disable-sync","--no-first-run"]});
  try{
    await check(await browser.newPage({viewport:{width:1440,height:900},acceptDownloads:true}),file);
    console.log("Offline browser route editing, download, recovery and stops passed");
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
