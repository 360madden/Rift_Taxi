/* Offline playback must not lose credit, selection or strike observations
 * while compressing a long walk. No DOM or private map required. */
"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
require("../rift_taxi/planner/adventure_practice.js");

test("long searches keep attack, release and group changes in the right order",()=>{
  const frames=Array.from({length:600},(_,i)=>({index:i,state:"search",action:"move",task:"scouts"}));
  frames[101].action="select";
  frames[102].state="approach";
  frames[103].action="release";
  frames[104].action="attack";
  frames[105].action="clear";
  frames[105].update="group";
  frames[106].task="leader";
  const highlights=TaxiPractice.highlights(frames);
  assert.ok(highlights.length<50);
  assert.deepEqual(highlights.slice(0,1),[frames[0]]);
  assert.equal(highlights.at(-1),frames.at(-1));
  assert.deepEqual(highlights.filter(e=>e.index>=101&&e.index<=106),frames.slice(101,107));
  assert.match(TaxiPractice.describe(frames[105]),/Group finished/);
});
test("a simulated defeat is distinct from task credit",()=>{
  assert.match(TaxiPractice.describe({action:"attack",strikes:2,health:0},"Scout"),/Defeated/);
  assert.match(TaxiPractice.describe({update:"kill",task:"leader"}),/Finding the captain/);
  assert.match(TaxiPractice.describe({state:"complete"},null,{kills:2,strikes:6,groupCredits:1}),/1 group credit/);
});
