/* Exercise the real offline planner window, CPU rehearsal and editor.
 * From the repository root run
 * node scripts/check_prototype.cjs (Get-Command python.exe).Source
 * after building the private page. Only a temporary workspace receives
 * draft, route and trial files. The actual routes folder is untouched.
 */
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs/promises");
const path=require("node:path");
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
    const selected=()=>page.locator(".way[aria-selected=true] .point-name").textContent();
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
    assert.equal(await text("save-state"),"Example");
    await click("fit");
    assert.equal(await text("count"),"7");
    // A wrong height in a travel guide can block the whole span before
    // the next fight. Point the user to that guide, not the fight stop.
    await row(1).click();await el("py").fill("874.7162");await row(3).click();await run();
    assert.equal(await selected(),"Approach");
    assert.match(await text("play-info"),/Approach.*Saved Y.*Surface Y/);
    assert.equal(await text("fix-issue"),"Use terrain height");
    await click("checks");assert.match(await text("items"),/Approach.*Saved Y/);await click("close");
    await click("find");await page.locator('[data-scope="review"]').click();
    assert.equal(await page.locator("#matches>div").count(),1);await el("query").press("Enter");
    assert.equal(await selected(),"Approach");
    await click("fix-issue");assert.ok(await el("auto-y").isChecked());
    await run();assert.match(await text("model-status"),/arrived/);
    await click("undo");assert.equal(await el("py").inputValue(),"874.7162");
    await click("undo");await click("fit");
    // A search result and keyboard focus must select the same waypoint as
    // the Delete action. Tab exits the entire list in one keystroke.
    await row(1).click();await page.keyboard.press("Control+f");
    await el("query").fill("Guard post");await page.keyboard.press("Enter");
    assert.equal(await selected(),"Guard post");
    assert.equal(await page.locator(".way[tabindex='0']").count(),1);
    await page.keyboard.press("Delete");
    assert.equal(await text("fights"),"0");
    assert.equal(await row(1).locator(".point-name").textContent(),"Approach");
    await click("undo");await click("fit");
    await row(0).click();await page.keyboard.press("End");assert.equal(await selected(),"Lookout");
    await page.keyboard.press("Home");await page.keyboard.press("ArrowDown");
    assert.equal(await selected(),"Approach");await page.keyboard.press("Tab");
    assert.ok(!await page.locator(".way:focus").count());

    // Type while the real worker is still calculating. A native edit
    // fires the field's change event on Tab, unlike assigning .value.
    await page.evaluate(()=>{
      document.getElementById("run-offline").click();
      const input=document.getElementById("point-name");
      input.focus();input.select();
    });
    await page.keyboard.insertText("Keep this edit");
    await idle();
    assert.equal(await el("point-name").inputValue(),"Keep this edit");
    assert.match(await text("notice"),/Run again/);
    await page.keyboard.press("Tab");assert.equal(await selected(),"Keep this edit");
    await click("undo");
    // Blurring one field must not remove the next row from under the mouse.
    await row(1).click();await el("point-name").fill("Approach A");await row(3).click();
    assert.equal(await el("point-name").inputValue(),"Guard post");
    await el("radius").fill("12");await row(4).click();
    assert.equal(await el("point-name").inputValue(),"Low road");
    await row(3).click();await el("radius-drag").press("End");
    assert.equal(await el("radius").inputValue(),"50");
    await click("undo");assert.equal(await el("radius").inputValue(),"12");
    // The starter's guard post has a clear lower-right grip. Derive the
    // drag from the displayed map scale, without exposing editor internals.
    await click("center");
    const bounds=await el("map").boundingBox();
    const unit=await el("scale").evaluate(b=>parseFloat(b.style.width)/parseFloat(b.textContent));
    const ring=r=>[bounds.x+bounds.width/2+unit*r/Math.SQRT2,bounds.y+bounds.height/2+unit*r/Math.SQRT2];
    const pull=async (from,to)=>{
      await page.mouse.move(...ring(from));
      assert.match(await text("tooltip"),/resize fight area/);
      await page.mouse.down();await page.mouse.move(...ring(to),{steps:8});
      assert.equal(await el("radius-drag").inputValue(),String(to));
    };
    await pull(12,8);await page.mouse.up();assert.equal(await el("radius").inputValue(),"8");
    await pull(8,14);await page.keyboard.press("Escape");await page.mouse.up();
    assert.equal(await el("radius").inputValue(),"8");
    await pull(8,10);await page.mouse.move(bounds.x-8,bounds.y+160);await page.mouse.up();
    assert.equal(await el("radius").inputValue(),"8");
    await click("undo");assert.equal(await el("radius").inputValue(),"12");
    assert.equal(await text("count"),"7");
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
    await click("add-coord");
    const paste=pair=>el("add-x").evaluate((field,pair)=>{
      // Local clipboard event only. Never read or replace the user's clipboard.
      const clipboardData=new DataTransfer();clipboardData.setData("text/plain",pair);
      field.dispatchEvent(new ClipboardEvent("paste",{clipboardData,cancelable:true}));
    },pair);
    for(const [i,pair] of ["7170, 3045","7180 3045","7180,3050"].entries()){
      assert.equal(await page.evaluate(()=>document.activeElement.id),"add-x");
      assert.equal(await el("add-y").inputValue(),"");
      await paste(pair);await el("add-y").fill("871.7");
      if(i===0)await click("add-next");
      else if(i===1)await page.keyboard.press("Shift+Enter");
      else await click("apply");
      assert.equal(await text("count"),String(i+1));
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
    await click("rename");assert.ok(await el("add-next").isHidden());await click("cancel");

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
    await example("Silver Landing to Sanctum");
    assert.equal(await text("count"),"15");
    await run();assert.match(await text("model-status"),/arrived.*2 \/ 2 stops/);
    await example("Tree detour");
    assert.equal(await text("count"),"2");
    assert.match(await text("model-status"),/arrived.*1 \/ 1 stops · 0 strikes · 2 detours/);
    assert.ok(await el("fix-issue").isHidden());
    // The automatic detours can now reach the clearing, but the steep
    // exit still fails. Repair both flagged legs in one undoable edit.
    await example("Forest fight");assert.equal(await text("fix-issue"),"Find detours");
    assert.match(await text("model-status"),/Leg 2 → 3.*slope/);
    await click("fix-issue");
    await page.waitForFunction(()=>document.querySelector("#detour-check").dataset.state==="pass");
    assert.equal(await text("count"),"3");
    assert.equal(await text("accept-detour"),"Use detours");
    // The extra Sanctum inventory reaches across X=7424. Its trunk
    // changes the exit from one guide to four. Keep the authored fight
    // fixed and check the entire repaired route in either installation.
    const expanded=await page.locator('#survey-zone option[value="Meridian"]').count();
    await click("accept-detour");assert.equal(await text("count"),expanded?"8":"5");
    await click("model");assert.match(await text("model-status"),/arrived.*2 \/ 2 stops.*1 strike/);
    await row(2).click();assert.equal(await selected(),"Clearing");
    assert.equal(await el("pz").inputValue(),"3002");assert.equal(await el("radius").inputValue(),"8");
    await click("undo");assert.equal(await text("count"),"3");
    await example("Long ridge detour");await click("fix-issue");await idle();
    await page.waitForFunction(()=>document.querySelector("#detour-check").dataset.state==="pass");
    await click("accept-detour");assert.equal(await text("count"),"18");
    await click("model");assert.match(await text("model-status"),/arrived/);
    await example("Continuous");
    assert.match(await text("model-status"),/arrived.*55 strikes/);
    await click("model-status");await page.locator("#compare-defense button").last().click();
    assert.match(await text("trial-result"),/stopped/);
    await click("close");await run();
    assert.match(await text("model-status"),/arrived.*55 strikes/);
    await example("Two mountain posts");
    await click("find");await page.locator('[data-scope="fights"]').click();
    assert.equal(await page.locator("#matches>div").count(),2);
    await el("query").press("ArrowDown");await el("query").press("Enter");
    assert.equal(await selected(),"Western post");
    await click("find");await el("query").fill("#18");await el("query").press("Enter");
    assert.equal(await selected(),"Halfway post");
    // Invalid searches cannot leave a previous result active or disable
    // the submit button in a later, unrelated form.
    await click("find");await el("query").fill("#500");
    assert.ok(await el("apply").isDisabled());await el("query").press("Escape");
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
    // The near-ground tree mesh adds an optional guide after the post.
    assert.equal(plan.points.length,plan.points.at(-2).name==="North of the tree"?37:36);
    await checkLegs(page);
    assert.deepEqual(errors,[]);
    console.log("Offline window passed waypoint editing, rerouting, combat, replay switching and route export.");
  }finally{await close()}
}

// Use the two mapped kiosks where a straight stroke and a steered journey
// have different outcomes. The worker only sees a proposed copy until the
// user accepts it. Test cancellation both before and after its reply.
async function checkLegs(page){
  const el=id=>page.locator("#"+id),click=id=>el(id).click();
  const text=id=>el(id).textContent();
  const leg=async(...points)=>{
    await click("new");await click("add-coord");
    for(const [i,[x,z,y]] of points.entries()){
      await el("add-x").fill(String(x));await el("add-z").fill(String(z));
      if(y!==undefined)await el("add-y").fill(String(y));
      await click(i===points.length-1?"apply":"add-next");
    }
    await click("finish-drawing");
  };
  const done=async()=>page.waitForFunction(()=>!document.getElementById("run-offline").disabled);
  const checkPreview=async (state,count=2)=>{
    await el("proposal").waitFor({state:"visible"});await done();
    assert.equal(await text("count"),String(count));
    assert.equal(await el("detour-check").getAttribute("data-state"),state);
  };
  // A verified bridge interior cannot be inferred from the bank heights.
  await leg([7215,3051],[7350,3051]);await click("run-offline");await done();
  assert.match(await text("model-status"),/Surface unknown/);
  assert.equal(await text("fix-issue"),"Edit leg");
  await click("fix-issue");assert.ok(await el("model-status").isHidden());
  await leg([7394,3021],[7394,3045]);
  await click("suggest");await click("decline-detour");await done();
  assert.equal(await text("count"),"2");assert.ok(await el("proposal").isHidden());
  await click("suggest");await checkPreview("pass");
  assert.match(await text("detour-check"),/Simulation arrived/);
  await click("accept-detour");assert.equal(await text("count"),"4");
  await click("model");assert.match(await text("model-status"),/arrived/);
  await click("undo");assert.equal(await text("count"),"2");
  // Careful steering now clears the original proposal on this steep
  // bank. Keep the full-route alternate-path test on a different slope.
  await leg([7392,2990],[7392,3014]);await click("run-offline");await done();
  assert.match(await text("model-status"),/Leg 1 → 2.*slope/);
  await page.setViewportSize({width:750,height:640});
  await click("fix-issue");await checkPreview("pass");
  assert.match(await text("detour-check"),/Tighter turns · arrived/);
  assert.match(await text("proposal"),/4 guides/);
  await click("accept-detour");assert.equal(await text("count"),"6");
  await click("run-offline");await done();assert.match(await text("model-status"),/arrived/);
  await click("undo");assert.equal(await text("count"),"2");
  await leg([7389,3015],[7389,3039]);await click("run-offline");await done();
  assert.match(await text("model-status"),/Leg 1 → 2.*slope/);
  await click("fix-issue");await checkPreview("pass");
  assert.match(await text("detour-check"),/Alternate path · arrived/);
  assert.ok((await el("proposal").boundingBox()).height<90);
  await click("accept-detour");assert.equal(await text("count"),"6");
  await click("run-offline");await done();assert.match(await text("model-status"),/arrived/);
  await click("undo");assert.equal(await text("count"),"2");
  // An unrelated incorrect starting height still blocks the entire plan.
  await leg([7388,3021,1200],[7394,3021],[7394,3045]);
  await click("suggest");await checkPreview("warn",3);
  assert.match(await text("detour-check"),/Blocked near #1/);
  assert.equal(await text("accept-detour"),"Keep as draft");
  await click("decline-detour");assert.equal(await text("count"),"3");
  await page.setViewportSize({width:1280,height:720});
  await leg([7096,3020],[7098,3020]);await click("run-offline");await done();
  assert.match(await text("model-status"),/80\.47% slope/);
  await click("fix-issue");await checkPreview("pass");
  await click("accept-detour");await click("run-offline");await done();
  assert.match(await text("model-status"),/arrived/);
  // Same authored coordinates on both passes. The turn helper must not
  // erase or relabel the first, legitimately refused hillside trajectory.
  await leg([7183,2938],[7187,2949],[7187,2955],[7185,2959],[7183,2962]);
  await click("run-offline");await done();
  assert.match(await text("model-status"),/Tighter turns · arrived/);
  await click("model-status");
  const buttons=page.locator("#compare-defense button");
  await buttons.last().click();assert.match(await text("trial-result"),/blocked/);
  await buttons.first().click();assert.match(await text("trial-result"),/arrived/);
  await click("close");
  // A path around the kiosk starts with a one-unit turn beside a trunk.
  // Ordinary steering clips the tree. Check the proposed shape and the
  // original refusal independently and retain one-step undo.
  await leg([7394,2948],[7394,2972]);await click("suggest");await checkPreview("pass");
  assert.match(await text("detour-check"),/Tighter turns · arrived/);
  assert.match(await text("proposal"),/2 guides/);
  await click("accept-detour");assert.equal(await text("count"),"4");
  await click("model");assert.match(await text("model-status"),/Tighter turns · arrived/);
  await click("model-status");await buttons.last().click();
  assert.match(await text("trial-result"),/blocked/);
  assert.match(await text("trial-reason"),/tree/i);
  await click("close");await click("undo");assert.equal(await text("count"),"2");
  // Direct travel requires two automatic detours around measured low
  // tree surfaces. A single authored guide clears both without recovery.
  await leg([7423,2978],[7423,3002]);await click("run-offline");await done();
  assert.match(await text("model-status"),/arrived.*2 detours/);
  await click("suggest");await checkPreview("pass");
  await click("accept-detour");assert.equal(await text("count"),"3");
  await click("run-offline");await done();assert.match(await text("model-status"),/arrived/);
  assert.doesNotMatch(await text("model-status"),/detour/);
  // The first footprint on this line is not the obstacle hit in motion.
  // Keep both authored endpoints until the user accepts the adjustment.
  const approach=[7080.1993,3008.5275],log=[7080.1993,3032.5275];
  await click("add-coord");await el("add-x").fill(String(log[0]));await el("add-z").fill(String(log[1]));
  assert.match(await text("coordinate-hint"),/Tree clearance/);
  await el("add-x").fill("7273.6876");await el("add-z").fill("2999.9224");
  assert.match(await text("coordinate-hint"),/Possible water/);
  await el("add-z").fill("");assert.doesNotMatch(await text("coordinate-hint"),/Possible water/);
  await click("cancel");
  await leg(approach,log);await click("run-offline");await done();
  assert.match(await text("model-status"),/Leg 1 → 2 · Tree/);
  await click("fix-issue");await checkPreview("pass");
  assert.equal(await text("accept-detour"),"Move destination");
  assert.equal(await el("px").inputValue(),String(log[0]));
  await click("decline-detour");assert.equal(await text("count"),"2");
  // Typing invalidates the offer before blur, even if a second input
  // device activates the former button without transferring focus.
  await click("suggest");await checkPreview("pass");await el("px").fill("7084.5");
  assert.ok(await el("proposal").isHidden());
  await page.evaluate(()=>document.getElementById("accept-detour").click());
  assert.equal(await el("px").inputValue(),"7084.5");
  assert.equal(await text("count"),"2");
  await el("px").press("Escape");
  await click("suggest");await checkPreview("pass");await click("accept-detour");
  assert.equal(await el("px").inputValue(),"7078.1993");
  await click("model");assert.match(await text("model-status"),/arrived/);
  await click("undo");assert.equal(await el("px").inputValue(),String(log[0]));
  await leg(log,approach);await click("suggest");await checkPreview("pass");
  assert.equal(await text("accept-detour"),"Move start");await click("accept-detour");
  assert.equal(await el("pz").inputValue(),"3031.0275");
  // An authored Y, even if equal to the ground sample, is not an editable
  // recovery target. Never reinterpret it as an automatic destination.
  await leg(approach,[...log,889.2074]);await click("suggest");
  assert.ok(await el("proposal").isHidden());assert.equal(await text("count"),"2");
  // A height-mapped riverbed near a fallen tree isn't a walking route.
  // Even supplying the exact bed heights must not grant approval.
  await leg([7273.6876,2975.9224],[7273.6876,2999.9224]);
  assert.equal(await text("run-offline"),"Preview trip");
  assert.match(await text("play-info"),/Possible water/);
  await click("suggest");assert.ok(await el("proposal").isHidden());
  await leg([7273.6876,2975.9224,818.2529],[7273.6876,2999.9224,818.0503]);
  await click("run-offline");await done();assert.match(await text("model-status"),/blocked/i);
  // The first local proposal reaches the far side in nine seconds with
  // eight guides. Keep the shorter four-guide route after rehearsing it.
  await leg([7035,2830],[7057,2846]);await click("suggest");await checkPreview("pass");
  assert.match(await text("detour-check"),/Alternate path · arrived · 6\.3 s/);
  await click("accept-detour");assert.equal(await text("count"),"6");
  await click("model");assert.match(await text("model-status"),/arrived/);
  // Dry slopes on each side of the approach require longer searches.
  for(const [a,b,guides] of [
    [[7060,2839],[7158,2834],1],
    [[6960,2890],[6960,3160],6],
    [[6930,3030],[7190,3035],13]]){
    await leg(a,b);await click("run-offline");await done();
    assert.equal(await text("fix-issue"),"Find detour");
    await click("fix-issue");await checkPreview("pass");
    assert.equal(await text("accept-detour"),"Use detour");
    await click("accept-detour");assert.equal(await text("count"),String(2+guides));
    assert.equal(await el("pz").inputValue(),String(b[1]));
    await click("model");assert.match(await text("model-status"),/arrived/);
  }
  // Projected guides that fail the final steering check cannot be
  // committed in bulk. The original route must stay intact.
  await leg([7423,2978],[7423,3002],[7423,3020]);
  await page.locator(".way").nth(1).click();await page.locator('[data-action="fight"]').click();
  await click("checks");await click("fix-all");await checkPreview("warn",3);
  assert.ok(await el("accept-detour").isDisabled());await click("decline-detour");
  assert.equal(await text("count"),"3");assert.equal(await text("fights"),"1");
}

// Exercise real persistence in three different, empty browser profiles.
// A localStorage-only implementation would lose the first waypoint here.
async function checkRecovery(python){
  const qa=path.resolve(__dirname,"../artifacts/route-planner/qa");
  const dir=await fs.mkdtempDisposable(path.join(qa,"save-check-"));
  const session=async exercise=>{
    const {page,close}=await launch(python,true,true,dir.path);
    try{
      page.setDefaultTimeout(10000);
      const el=id=>page.locator("#"+id);
      const status=text=>page.waitForFunction(value=>document.getElementById("save-state").textContent===value,text);
      const add=async (x,y)=>{
        const b=await el("map").boundingBox();
        await page.mouse.click(b.x+x*b.width,b.y+y*b.height);
      };
      await exercise(page,el,id=>el(id).click(),status,add);
    }finally{await close()}
  };
  try{
    await session(async(page,el,click,status,add)=>{
      await click("new");await el("draft-name").fill("North path");await add(.33,.53);
      await status("Draft saved");assert.equal(await el("count").textContent(),"1");
    });
    await session(async(page,el,click,status,add)=>{
      assert.equal(await el("title").textContent(),"North path");
      assert.equal(await el("count").textContent(),"1");
      await add(.66,.41);await add(.78,.57);await click("finish-drawing");await status("Draft saved");
      await click("new");await click("open");await click("resume-draft");
      assert.equal(await el("count").textContent(),"3");
      await click("save");await status("Saved");
      assert.equal(await page.evaluate(()=>window.taxiLastDraft()),null);
      await click("test-block");await click("save-trial");
      await page.waitForFunction(()=>document.querySelector("#save-trial").textContent.includes("Test saved"));
    });
    await session(async(page,el,click)=>{
      assert.equal(await el("title").textContent(),"Silverwood patrol");
      await click("open");
      const rows=page.locator("#recent-list button");
      await rows.filter({hasText:"Test with route"}).click();
      // File reads are asynchronous. Wait for the installed test, not a
      // spinner that may still be hidden while the file is being read.
      await el("clear-test").waitFor({state:"visible"});
      await click("open");await rows.filter({hasText:/North pathRoute /}).click();
      await page.waitForFunction(()=>document.querySelector("#clear-test").hidden);
      assert.equal(await el("count").textContent(),"3");
      await click("run-offline");await el("running").waitFor({state:"hidden"});
      assert.match(await el("model-status").textContent(),/arrived/);
      // Save the trip in this isolated folder. The main check deliberately
      // disables host writes and only receives a single browser download.
      const errors=[];
      page.on("pageerror",error=>errors.push(error.message));
      await require("./check_trips.cjs").checkTrips(page,true);
      assert.deepEqual(errors,[]);
    });
    console.log("Draft recovery, saved routes and blocked tests passed across three launches.");
  }finally{await dir.remove()}
}

check(process.argv[2]).then(()=>checkRecovery(process.argv[2]))
  .catch(error=>{console.error(error);process.exitCode=1});
