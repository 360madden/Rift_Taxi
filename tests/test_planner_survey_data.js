/* Exercise browser-format expansion using inert synthetic input only.
 * Run node --test tests/test_planner_survey_data.js from Taxi.
 */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
const {deflateSync}=require("node:zlib");
require("../rift_taxi/planner/survey_data.js");

const status=()=>({textContent:"Idle",hidden:true});
function source(data){
  return {textContent:JSON.stringify(data),remove(){this.removed=true}};
}
function pack(rows){
  const raw=Buffer.from(JSON.stringify(rows));
  return {format:"deflate",payload:deflateSync(raw).toString("base64"),size:raw.length};
}

test("unpack the exact terrain and inert names, release the embedded copy",async()=>{
  const terrain=[{heights:[1.2345,null,-3.995],invalidCells:[0]}];
  const features=Array.from({length:1000},(_,id)=>({id,kind:"trunk",name:"</script>•Α"}));
  const input=source({packedSurvey:pack([terrain,features]),mapSha256:"a"}),label=status();
  const result=await readPlannerData(input,label);
  assert.equal(input.removed,true);
  assert.deepEqual(label,status());
  assert.deepEqual(result,{terrain,features,mapSha256:"a"});
  assert.deepEqual(await readPlannerData(source({terrain,features}),label),{terrain,features});
});

test("a broken pack never silently falls back to an obstacle-free plan",async()=>{
  const part=pack([[{heights:Array(1000).fill(5)}],[]]);
  for(const bad of [{size:part.size+1},{size:part.size-1},{payload:"invalid"},{format:"unrecognized"}]){
    const label=status();
    await assert.rejects(readPlannerData(source({packedSurvey:{...part,...bad}}),label));
    assert.equal(label.hidden,false);
    assert.match(label.textContent,/could not be read/);
  }
});
