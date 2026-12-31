import { test } from "node:test";
import assert from "node:assert/strict";
import { drainEventReplayService } from "../src/eventReplayService.js";

function timers() {
  let fn, cleared=false;
  return {setTimer(callback, delay){assert.equal(delay,50);fn=callback;return 7;},clearTimer(id){assert.equal(id,7);cleared=true;},fire(){fn();},cleared:()=>cleared};
}

test("settled means only that drain completed; timeout timer is cleared",async()=>{
  const t=timers();let stops=0;
  const service={async drain(){},stop(){stops++;}};
  assert.deepEqual(await drainEventReplayService({service,timeoutMs:50,...t}),{state:"settled"});
  assert.equal(stops,0);assert.equal(t.cleared(),true);
});

test("timeout forces stop but does not claim to cancel pending I/O",async()=>{
  const t=timers();let stops=0,release;
  const service={drain(){return new Promise(r=>{release=r;});},stop(){stops++;}};
  const pending=drainEventReplayService({service,timeoutMs:50,...t});
  await Promise.resolve();t.fire();
  assert.deepEqual(await pending,{state:"timed_out"});assert.equal(stops,1);assert.equal(t.cleared(),true);
  release();await Promise.resolve();
});

test("errors are sanitized and force stop; invalid config is rejected",async()=>{
  const t=timers();let stops=0;
  const service={drain(){throw Error("private");},stop(){stops++;throw Error("private");}};
  const result=await drainEventReplayService({service,timeoutMs:50,...t});
  assert.deepEqual(result,{state:"unavailable"});assert.equal(stops,1);assert.equal(t.cleared(),true);
  await assert.rejects(drainEventReplayService({service,timeoutMs:0}));
  assert.doesNotMatch(JSON.stringify(result),/private/);
});
