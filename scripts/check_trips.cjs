/* Shared browser exercise for the two private offline builds. No profile,
 * published route, real character, or saved user capture is needed. */
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs/promises");
async function checkTrips(page,desktop){
  const el=id=>page.locator("#"+id),click=id=>el(id).click(),text=id=>el(id).textContent();
  if(await el("zones").isHidden())return;
  const rows=page.locator("#trip-results .trip-row");
  const select=async name=>rows.filter({hasText:name}).first().click();
  const find=async name=>{await el("trip-search").fill(name);await el("trip-search").press("Enter")};
  const open=async raw=>el("file").setInputFiles({
    name:"offline.json",mimeType:"application/json",buffer:Buffer.from(raw)});
  const startTitle=await text("title");
  await page.keyboard.press("g");
  await el("trip-picker").waitFor({state:"visible"});
  assert.match(await text("trip-context"),/14 zones · 229 places/);
  await select("Freemarch");await select("Eliam Fields");
  assert.equal(await text("apply"),"Start here");
  await click("cancel");assert.equal(await text("title"),startTitle);
  await click("zones");await click("trip-routes");
  if(desktop){
    const world=page.locator('[data-trip-scope="outline"]');
    await world.press("Enter");
    assert.ok(await world.evaluate(b=>b===document.activeElement));
    assert.match(await text("trip-safety"),/Map preview only/);
  }
  await select("Sanctum to Stillmoor");
  assert.match(await text("trip-details"),/6 zones · 18 points/);
  assert.match(await text("trip-safety"),/Map preview only/);
  await click("apply");
  assert.equal(await text("count"),"18");
  await el("scrub").press("End");
  assert.match(await text("play-info"),/Map preview only · End of outline/);
  await click("rewind");
  assert.equal(await page.locator("#route-zones button").count(),6);
  await page.locator("#route-zones button").filter({hasText:"Gloamwood"}).first().click();
  assert.equal(await el("point-name").inputValue(),"Silkweb Outpost");
  if(desktop){
    assert.equal(await text("run-offline"),"Preview trip");
    assert.ok(await el("test-block").isDisabled());
    await click("run-offline");assert.match(await text("play-info"),/Map preview only/);
    assert.ok(await el("model-status").isHidden());await click("rewind");
  }
  // Later surveys give this final place a height. Preserve it without
  // inventing one for the unverified shoreline along this same outline.
  await page.locator(".way").last().click();
  const finishHeight=await el("py").inputValue();
  const [download]=await Promise.all([page.waitForEvent("download"),click("save")]);
  const raw=await fs.readFile(await download.path(),"utf8"),doc=JSON.parse(raw);
  assert.equal(doc.points.at(-1).name,"Zareph's Return");
  assert.equal(doc.points.at(-1).xyz[1],finishHeight?Number(finishHeight):null);
  assert.equal(doc.points.find(p=>p.name==="Argent Glade").xyz[1],null);
  assert.equal(doc.executionEligible,false);
  await click("undo");assert.equal(await text("title"),startTitle);
  await open(raw);await page.waitForFunction(()=>document.querySelector("#title").textContent==="Sanctum to Stillmoor");
  await click("zones");await find("Granite Falls");await el("trip-extend").check();await click("apply");
  assert.equal(await text("count"),"19");
  await click("undo");assert.equal(await text("count"),"18");
  await click("zones");await find("Silver Landing");await find("Sanctum quest hub");
  assert.equal(await page.locator(".trip-chip").count(),2);
  if(desktop){
    await click("trip-fight");assert.equal(await page.locator(".trip-chip").count(),15);
    await click("apply");assert.ok(await el("defend").isChecked());
    assert.equal(await text("fights"),"1");
    await click("undo");
    await click("zones");await find("Silver Landing");await find("Sanctum quest hub");
    await click("trip-guides");assert.match(await text("trip-safety"),/Travel only/);
    await click("trip-reverse");assert.match(await text("trip-title"),/^Sanctum to Silver Landing/);
    await click("apply");assert.ok(!await el("defend").isChecked());
    assert.equal(await text("fights"),"0");
    await click("run-offline");await el("running").waitFor({state:"hidden"});
    assert.match(await text("model-status"),/arrived.*1 \/ 1 stops.*0 strikes/);
    await click("undo");
  }else await click("cancel");
  await click("layers");await click("survey-extent");
  assert.ok(await el("coverage-legend").isVisible());
  const survey=await el("survey-zone").isVisible();
  if(survey){
    // Coverage browsing can frame a region without replacing the current
    // draft or inventing a floor under an elevated portal.
    const options=await el("survey-zone").locator("option").allTextContents();
    for(const name of ["Freemarch","Silverwood","Scarwood Reach","Stillmoor","Shimmersand",
      "Gloamwood","Stonefield","Ember Isle"])assert.ok(options.includes(name),name);
    const title=await text("title");
    await el("survey-zone").selectOption({label:"Ember Isle"});
    assert.ok(await el("partial-key").isVisible());
    assert.equal(await text("title"),title);
    await el("survey-zone").selectOption({label:"Freemarch"});
  }
  await click("hide-coverage");
  assert.ok(await el("coverage-legend").isHidden());
  if(await el("review-layer").count()){
    await click("layers");
    if(await el("review-layer").isVisible()){
      assert.equal(await el("review-marks").isChecked(),false);
      await click("review-marks");await click("review-marks");
    }
    await click("layers");
  }
  if(survey&&desktop){
    // This low pin stays where the source put it. Select it only to
    // preview a separate checked trail that ends on the bank.
    const before=await text("title");
    await click("zones");await el("trip-search").fill("Kelari Refuge quest hub");
    assert.match(await text("trip-results"),/Possible water · Trail \d+(\.\d)? u away/);
    await el("trip-search").press("Enter");
    assert.equal(await text("trip-trails"),"Preview nearby trail");
    await click("trip-trails");assert.match(await text("trip-safety"),/end .* u from pin/);
    assert.match(await text("trip-title"),/to Kelari Refuge/);
    await click("cancel");assert.equal(await text("title"),before);
    await click("zones");await el("trip-search").fill("Hillcrest");
    assert.match(await text("trip-results"),/Hillcrest \(1694, 3203\)/);
    assert.match(await text("trip-results"),/Hillcrest \(2130, 2905\)/);
    await click("trip-routes");
    const trees=page.locator('[data-trip-scope="trees"]');
    if(await trees.count()){
      await trees.click();assert.equal(await rows.count(),15);
      await select("Seersage Camp");
      assert.match(await text("trip-safety"),/clips a tree/);
      assert.ok(await el("trip-fight").isHidden());
      await click("trip-reverse");assert.match(await text("trip-title"),/reverse/);
      await click("trip-unguided");
      assert.equal(await page.locator("#trip-stops .trip-chip").count(),2);
      assert.match(await text("trip-safety"),/automatic tree avoidance/);
      await click("trip-guides");assert.match(await text("trip-safety"),/clips a tree/);
      await click("trip-unguided");
      await click("apply");await click("run-offline");
      await el("running").waitFor({state:"hidden"});
      assert.match(await text("model-status"),/arrived.*1 \/ 1 stops.*0 strikes.*detour/);
      await click("undo");assert.equal(await text("title"),before);
      await click("zones");await click("trip-routes");
    }
    await page.locator('[data-trip-scope="fight"]').click();
    await select("via Granite Falls");
    assert.match(await text("trip-safety"),/Travel only/);
    await click("trip-fight");await click("trip-reverse");
    assert.match(await text("trip-safety"),/Fight at Granite Falls/);
    await click("cancel");assert.equal(await text("title"),before);
  }
  await click("zones");await click("trip-adventure");
  const island=await rows.filter({hasText:"Farhall via Ember Watch"}).count();
  assert.equal(await rows.count(),desktop?9+island:8);
  if(desktop&&survey){
    const before=await text("title");
    await select("Guard post practice");
    assert.equal(await el("practice-mode").inputValue(),"pursuit-group");
    for(const [mode,expected] of [
      ["pursuit-group","2 kills · 5 strikes · 1 group credit"],["pursuit","3 kills · 7 strikes"],
      ["group","2 kills · 6 strikes · 1 group credit"],["solo","3 kills · 7 strikes"]
    ]){
      await el("practice-mode").selectOption(mode);
      await click("practice-run");
      await el("practice-end").waitFor({state:"visible",timeout:65000});
      assert.equal(await el("practice-key").count(),Number(mode.startsWith("pursuit")));
      assert.ok(await el("apply").isDisabled());
      await click("practice-end");
      assert.equal(await text("trip-title"),"Adventure complete");
      assert.ok((await text("trip-safety")).includes(expected));
      assert.equal(await page.locator("#objective-progress .done").count(),3);
      assert.equal(await text("title"),before);
    }
    // Seek across the journal change in both directions. At the rally
    // point only the first quest is complete, even though all rows are green.
    for(const mode of ["chain-group","chain"]){
      await el("practice-mode").selectOption(mode);
      await click("practice-run");
      await el("practice-end").waitFor({state:"visible",timeout:65000});
      const stages=await el("adventure-seek").evaluate(seek=>{
        const titles=[],actions=[];
        for(let i=0;i<=Number(seek.max);i++){
          seek.value=String(i);
          seek.dispatchEvent(new Event("input"));
          const title=document.getElementById("trip-title").textContent;
          if(title!==titles.at(-1))titles.push(title);
          const note=document.getElementById("trip-safety").textContent;
          if(/^(Collecting supplies|Lighting the beacon|Group collected)/.test(note))actions.push(note);
        }
        return {titles,actions};
      });
      assert.deepEqual(stages.titles.slice(-4),["Patrol complete","Collect signal supplies",
        "Light the beacon","Adventure complete"]);
      assert.equal(stages.actions.filter(s=>s==="Collecting supplies").length,mode==="chain"?2:1);
      assert.equal(stages.actions.at(-1),"Lighting the beacon");
      assert.match(await text("trip-details"),/2\/2 · Signal for help/);
      assert.match(await text("trip-safety"),/2 quests/);
      assert.deepEqual(await page.locator("#objective-progress .done").allTextContents(),["Supplies 2/2","Beacon 1/1"]);
      await el("adventure-seek").press("Home");
      assert.match(await text("trip-details"),/1\/2 · Road patrol/);
      assert.equal(await el("practice-restart").count(),0);
      assert.equal(await text("title"),before);
    }
    await click("practice-back");assert.ok(await el("practice-end").count()===0);
    assert.ok(await el("apply").isEnabled());
    // Regular quests reuse the checked trails. Walk every displayed change
    // in order so an early boss, a skipped credit or an extra IA regroup
    // cannot hide behind a correct summary. Seeking also stops autoplay.
    await click("trip-quests");
    assert.equal(await rows.count(),9+island);
    await select("Guard post practice");
    assert.equal(await el("quest-mode").inputValue(),"wolves");
    assert.equal(await el("quest-progress").inputValue(),"0");
    assert.ok(await el("practice-mode").isHidden());
    assert.ok(await el("practice-back").isHidden());
    for(const [mode,credited,progress,summary] of [
      ["wolves","0",["Wolves 0/3","Wolves 1/3","Wolves 2/3","Wolves 3/3"],"4 kills · 9 strikes"],
      ["raiders","1",["Raiders 1/2","Raiders 2/2"],"2 kills · 5 strikes"],
      ["wolves","4",["Wolves 3/3"],"0 kills · 0 strikes"]
    ]){
      await el("quest-mode").selectOption(mode);
      await el("quest-progress").selectOption(credited);
      await click("practice-run");
      await el("practice-end").waitFor({state:"visible",timeout:65000});
      assert.ok(await el("practice-key").isVisible());
      assert.ok(await el("apply").isDisabled());
      const changes=await el("adventure-seek").evaluate(seek=>{
        const observed=[];
        for(let i=0;i<=Number(seek.max);i++){
          seek.value=String(i);
          seek.dispatchEvent(new Event("input"));
          const counts=Array.from(document.querySelectorAll("#objective-progress span"),s=>s.textContent);
          if(counts.join()!==observed.at(-1)?.join())observed.push(counts);
        }
        return observed;
      });
      const boss=mode==="wolves"?"Alpha":"Chief";
      const expected=credited==="4"?[]:progress.map(label=>[label,boss+" 0/1"]);
      expected.push([progress.at(-1),boss+" 1/1"]);
      assert.deepEqual(changes,expected);
      assert.equal(await text("trip-title"),"Quest complete");
      assert.ok((await text("trip-safety")).includes(summary));
      assert.equal(await page.locator("#objective-progress .done").count(),2);
      if(mode==="wolves"&&credited==="0"){
        // Restart from the very first confirmed kill. The worker must
        // re-run the trail without fighting the credited wolf again.
        await el("adventure-seek").evaluate(seek=>{
          for(let i=0;i<=Number(seek.max);i++){
            seek.value=String(i);seek.dispatchEvent(new Event("input"));
            if(document.getElementById("practice-restart").textContent==="Restart at 1/4")break;
          }
        });
        assert.equal(await text("practice-restart"),"Restart at 1/4");
        await click("practice-restart");
        await el("practice-end").waitFor({state:"visible",timeout:65000});
        assert.equal(await el("quest-progress").inputValue(),"1");
        assert.deepEqual(await page.locator("#objective-progress span").allTextContents(),["Wolves 1/3","Alpha 0/1"]);
        await click("practice-end");
        assert.equal(await text("trip-title"),"Quest complete");
        assert.match(await text("trip-safety"),/3 kills · 7 strikes/);
      }
      assert.equal(await text("title"),before);
    }
    // Manual names must work with an empty installation too. Same name
    // on two shards must not share timing, journal or a running replay.
    const player=el("practice-player"),interval=el("practice-interval");
    const addPlayer=async name=>{
      await player.selectOption("+");
      await el("practice-name").fill(name);await click("practice-add");
      assert.equal(await player.inputValue(),name);
    };
    await addPlayer("Demo@East");
    await interval.selectOption("2");
    await el("quest-progress").selectOption("3");
    await addPlayer("Demo@West");
    assert.equal(await el("quest-progress").inputValue(),"0");
    assert.equal(await interval.inputValue(),"1");
    await player.selectOption("Demo@East");
    assert.equal(await el("quest-progress").inputValue(),"3");
    assert.equal(await interval.inputValue(),"2");
    await click("practice-run");
    await el("practice-end").waitFor({state:"visible",timeout:65000});
    assert.match(await text("trip-details"),/Demo@East/);
    await click("practice-end");
    assert.match(await text("trip-safety"),/1 kill · 3 strikes/);
    await player.selectOption("Demo@West");
    assert.equal(await el("practice-end").count(),0);
    assert.equal(await el("quest-progress").inputValue(),"0");
    await click("trip-adventure");await select("Guard post practice");
    assert.equal(await player.inputValue(),"Demo@West");
    await player.selectOption("");
    assert.ok(await el("quest-mode").isHidden());
    assert.ok(await el("practice-mode").isVisible());
    assert.equal(await el("practice-key").count(),0);
  }
  if(island){
    await select("Farhall via Ember Watch");
    assert.ok(await el("trip-both").isVisible());
    await click("trip-both");
    assert.match(await text("trip-title"),/Farhall .*via Ember Watch/);
    await click("trip-adventure");await select("Ember Watch practice");
    const complete=await rows.filter({hasText:"Ember Watch practice"}).filter({hasText:"2 checked legs"}).count();
    assert.equal(await el("trip-both").isVisible(),!!complete);
    if(complete){
      await click("trip-both");
      assert.match(await text("trip-title"),/Talos Landing .*Atia .*via Ember Watch/);
      await click("trip-fight");
      assert.match(await text("trip-safety"),/Fight at Ember Watch/);
      assert.match(await text("trip-details"),/5 travel stops/);
      assert.deepEqual(await page.locator("#trip-stops .trip-stop").allTextContents(),
        ["Talos Landing","Ember Watch","North bank","South bank","Atia"]);
      await click("apply");
      assert.equal(await text("fights"),"1");
      await click("run-offline");await el("running").waitFor({state:"hidden",timeout:65000});
      assert.match(await text("model-status"),/arrived.*(\d+) \/ \1 stops · 1 strike/);
      await click("undo");await click("zones");await click("trip-adventure");
    }
  }
  await select("King's Retreat practice");
  assert.equal(await el("trip-safety").getAttribute("data-state"),"target");
  if(survey){
    assert.match(await text("trip-safety"),/Start.*Object clearance/);
    const before=await text("title");
    await click("trip-area");
    assert.equal(await el("survey-zone").inputValue(),"Freemarch");
    assert.equal(await text("title"),before);
    await click("hide-coverage");
    await click("zones");await click("trip-adventure");await select("King's Retreat practice");
    if(desktop){
      assert.equal(await text("trip-trails"),"Preview nearby trail");
      await click("trip-trails");
      assert.equal(await el("trip-search").inputValue(),"Freemarch");
      assert.ok(await rows.count()>=1);
      assert.match(await text("trip-safety"),/from pin/);
      // An approach must never be exported as the actual hub. Verify
      // the destination and its reverse against the installed worker.
      const forward=await text("trip-title");
      await click("trip-reverse");assert.notEqual(await text("trip-title"),forward);
      await click("apply");
      assert.equal(await text("zone"),"Freemarch");
      await click("run-offline");await el("running").waitFor({state:"hidden"});
      assert.match(await text("model-status"),/arrived.*1 \/ 1 stops/);
      await click("undo");assert.equal(await text("title"),before);
      // An exact episode leg can open the matching route. Travel does
      // not gain combat automatically. The longer trail has a separate
      // checked variant and a real mandatory stop in each direction.
      await click("zones");await click("trip-adventure");await select("Broken Vale practice");
      assert.equal(await text("trip-trails"),"Preview checked trail");
      await click("trip-trails");
      assert.equal(await text("trip-title"),"Phoenix Rise to Broken Vale");
      assert.ok(await el("trip-fight").isHidden());
      await select("via Broken Vale");
      assert.equal(await text("trip-fight"),"With fight");
      await click("trip-fight");
      assert.match(await text("trip-safety"),/Fight at Broken Vale · Auto-defend on/);
      assert.equal(await page.locator(".trip-pin.battle").count(),1);
      assert.equal(await page.locator(".trip-stop.battle").textContent(),"Broken Vale");
      await click("trip-expand");
      assert.ok(await page.locator(".trip-chip").count()>7);
      await click("trip-reverse");
      assert.match(await text("trip-title"),/^Wolfsbane .*Phoenix Rise via Broken Vale/);
      assert.equal(await text("trip-fight"),"Travel only");
      await click("apply");
      assert.ok(await el("defend").isChecked());
      assert.equal(await text("fights"),"1");
      await click("run-offline");await el("running").waitFor({state:"hidden"});
      assert.match(await text("model-status"),/arrived.*2 \/ 2 stops · 1 strike/);
      await click("undo");assert.equal(await text("title"),before);
      await click("zones");await click("trip-adventure");await select("Broken Vale practice");
      await click("trip-both");assert.match(await text("trip-title"),/^Phoenix Rise .*via Broken Vale/);
      assert.match(await text("trip-safety"),/Travel only/);
      assert.equal(await page.locator(".trip-stop").nth(1).textContent(),"Broken Vale");
      assert.equal(await text("trip-fight"),"With fight");
      await click("cancel");assert.equal(await text("title"),before);
      await click("zones");await click("trip-adventure");await select("King's Retreat practice");
    }
  }
  await click("adventure-next");await click("adventure-next");
  assert.ok(await el("apply").isDisabled());
  assert.equal(await el("trip-safety").getAttribute("data-state"),"combat");
  assert.ok(await el("trip-trails").isHidden());
  assert.ok(await el("trip-both").isHidden());
  assert.equal(await page.locator(".trip-pin.goal").count(),0);
  await click("adventure-next");await click("adventure-next");
  assert.match(await text("trip-title"),/Kelari Refuge/);
  await click("adventure-next");await click("adventure-next");
  assert.equal(await el("trip-safety").getAttribute("data-state"),"complete");
  assert.ok(await el("apply").isDisabled());
  await click("adventure-play");
  await page.waitForFunction(()=>document.getElementById("adventure-seek").value==="1");
  await click("adventure-play");
  if(desktop){
    await select("Guard post practice");await click("apply");
    assert.equal(await text("count"),"2");assert.equal(await text("fights"),"0");
    assert.ok(!await el("defend").isChecked());
    await click("run-offline");await el("running").waitFor({state:"hidden"});
    assert.match(await text("model-status"),/arrived.*0 strikes/);
  }else await click("cancel");
  const previous=await text("title");
  const captured=JSON.stringify({schema:"taxi.adventure/1",mapId:"telara-world",name:"<i>Snapshot</i>",
    frames:[{time:0,zoneId:null,xyz:[3000,null,3000],alive:true,instance:true,combat:false,quest:null}]});
  await open(captured);
  await el("trip-safety").waitFor({state:"visible"});
  assert.equal(await el("trip-safety").getAttribute("data-state"),"instance");
  assert.ok(await el("apply").isDisabled());
  assert.equal(await page.locator("#trip-picker i").count(),0);await click("cancel");
  await open(captured.replace('"time":0','"time":1,"time":0'));
  await page.waitForFunction(()=>document.getElementById("notice").textContent.includes("duplicate"));
  assert.ok(await el("modal").isHidden());assert.equal(await text("title"),previous);
}
module.exports={checkTrips};
