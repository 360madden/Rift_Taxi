/* Exercise the real offline planner window, CPU rehearsal and editor.
 * From the repository root run
 * node scripts/check_prototype.cjs (Get-Command python.exe).Source
 * after building the private page. Temporary profile, no saved files.
 */
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs/promises");
const {launch}=require("./prototype_host.cjs");

async function check(python){
  const {page,close}=await launch(python,true,false);
  try{
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    page.setDefaultTimeout(12000);
    await page.setViewportSize({width:1280,height:720});
    const el=id=>page.locator("#"+id), click=id=>el(id).click();
    const text=id=>el(id).textContent(), row=i=>page.locator(".way").nth(i);
    const mode=name=>page.locator('[data-mode="'+name+'"]').click();
    const action=name=>page.locator('[data-action="'+name+'"]').click();
    const idle=()=>el("running").waitFor({state:"hidden"});
    const run=async()=>{await click("run-offline");await idle()};
    const example=async name=>{
      await click("examples");
      await page.locator("#modal-content .operation").filter({hasText:name}).click();
      await idle();
    };
    assert.equal(await page.evaluate(()=>navigator.onLine),false);
    await click("fit");
    assert.equal(await text("count"),"7");
    // Blurring one field must not remove the next row from under the mouse.
    await row(1).click();await el("point-name").fill("Approach A");await row(3).click();
    assert.equal(await el("point-name").inputValue(),"Guard post");
    await el("radius").fill("12");await row(4).click();
    assert.equal(await el("point-name").inputValue(),"Low road");
    await row(3).click();await el("radius-drag").press("End");
    assert.equal(await el("radius").inputValue(),"50");
    await click("undo");assert.equal(await el("radius").inputValue(),"12");
    await run();
    assert.match(await text("model-status"),/arrived.*1 strike/);

    // Replace a playing model with an empty route. Start from Edit, remove
    // the lone point, then construct and correct a route using the map.
    await click("new");await el("draft-name").fill("Test patrol");await mode("select");
    assert.equal(await text("title"),"Test patrol");
    const box=await el("map").boundingBox();
    const xy=(u,v)=>[box.x+box.width*u,box.y+box.height*v];
    const add=(u,v)=>page.mouse.click(...xy(u,v));
    const drag=async(a,b,c,d)=>{
      await page.mouse.move(...xy(a,b));await page.mouse.down();
      await page.mouse.move(...xy(c,d),{steps:6});await page.mouse.up();
    };
    await add(.19,.6);assert.equal(await text("count"),"1");
    assert.ok(await el("finish-drawing").isHidden());
    await click("remove");await mode("select");
    await add(.19,.6);await add(.38,.34);await add(.64,.44);await add(.82,.60);
    await click("finish-drawing");
    // Pull a guide out of a line. Cancelling a second gesture or undoing
    // the first must leave all original waypoints and the viewport intact.
    const straight=await text("distance");
    await drag(.51,.39,.52,.55);
    assert.equal(await text("count"),"5");
    assert.notEqual(await text("distance"),straight);
    await click("undo");assert.equal(await text("distance"),straight);
    await drag(.51,.39,-.06,.57);assert.equal(await text("count"),"4");
    await add(.51,.39);
    assert.equal(await text("count"),"5");
    const length=await text("distance");
    await drag(.51,.39,-.08,.5);
    assert.equal(await text("distance"),length);
    await drag(.51,.39,.53,.5);
    assert.notEqual(await text("distance"),length);
    await click("undo");assert.equal(await text("distance"),length);
    await click("remove");assert.equal(await text("count"),"4");
    await row(1).click();await action("stop");
    await page.locator('[data-action="fight"]').press("Enter");
    assert.ok(await el("radius").isVisible());
    await run();assert.match(await text("model-status"),/arrived.*2 \/ 2 stops.*1 strike/);

    // Moving B across the diagonal of a rectangle is valid, even though
    // changing only X would hit A and changing only Z would hit C.
    await click("new");
    for (const [x,z] of [[7170,3045],[7180,3045],[7180,3050]]){
      await click("add-coord");await el("add-x").fill(String(x));
      await el("add-z").fill(String(z));await el("add-y").fill("871.7");await click("apply");
    }
    await row(1).click();await el("px").fill("7170");await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");await page.keyboard.press("Control+a");
    await page.keyboard.type("3050");await page.keyboard.press("Enter");
    const xz=()=>Promise.all(["px","pz"].map(id=>el(id).inputValue()));
    assert.deepEqual(await xz(),["7170","3050"]);
    await click("undo");assert.deepEqual(await xz(),["7180","3045"]);
    await el("px").fill("7178");await el("px").press("Escape");
    assert.deepEqual(await xz(),["7180","3045"]);
    await el("py").press("Control+a");await page.keyboard.type("871e");
    await page.keyboard.press("Tab");await page.keyboard.press("Tab");
    assert.equal(await el("py").inputValue(),"871.7");
    assert.match(await text("notice"),/valid Y/);
    await el("remove").press("Enter");assert.equal(await text("count"),"2");

    // Same route, different settings. A test must never attach to an
    // independently opened bare route just because the points match.
    await example("Silverwood");await click("test-block");await click("apply");await idle();
    assert.match(await text("model-status"),/arrived.*22 strikes/);
    await example("Guardian Bridge");await run();
    await example("Silverwood");
    assert.equal((await text("run-offline")).trim(),"Run route");
    assert.ok(await el("clear-test").isHidden());
    await example("Guardian Bridge");assert.ok(await el("model").isVisible());
    await click("model");assert.equal(await text("model"),"Show run");
    await click("model");assert.ok(await el("model-status").isVisible());
    await example("Continuous");
    assert.match(await text("model-status"),/arrived.*55 strikes/);
    await click("model-status");await page.locator("#compare-defense button").last().click();
    assert.match(await text("trial-result"),/stopped/);
    await click("close");await run();
    assert.match(await text("model-status"),/arrived.*55 strikes/);
    await example("Two mountain posts");
    await click("test-block");
    assert.equal(await el("trial-first").inputValue(),"18");
    assert.equal(await el("trial-mode").inputValue(),"three");
    assert.ok(await el("trial-pressure").isChecked());
    await el("trial-mode").selectOption("four");await click("apply");await idle();
    await click("model-status");assert.match(await text("trial-reason"),/23 HP projected/);
    await click("close");await click("clear-test");await run();
    assert.match(await text("model-status"),/arrived.*2 strikes/);

    // Use a temporary download and the host's isolated browser context.
    const [download]=await Promise.all([page.waitForEvent("download"),click("save")]);
    const raw=await fs.readFile(await download.path(),"utf8");
    const plan=JSON.parse(raw);
    assert.equal(plan.name,"Two mountain posts");
    assert.equal(plan.executionEligible,false);
    assert.equal(plan.points.length,36);
    assert.deepEqual(errors,[]);
    console.log("Offline window passed waypoint editing, rerouting, combat, replay switching and route export.");
  }finally{await close()}
}

check(process.argv[2]).catch(error=>{console.error(error);process.exitCode=1});
