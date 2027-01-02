import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createBoundedShutdown} from '../src/boundedShutdown.js';

const tick=()=>new Promise(resolve=>setImmediate(resolve));
function setup(drain) {
  let timer, cleared=0, forced=0; const exits=[];
  const coordinator=createBoundedShutdown({drain,force:()=>forced++,finish:code=>exits.push(code),timeoutMs:100,
    setTimer:(callback,ms)=>{assert.equal(ms,100);timer=callback;return 4;},
    clearTimer:id=>{assert.equal(id,4);cleared++;}});
  return {coordinator,fire:()=>timer(),exits,get cleared(){return cleared;},get forced(){return forced;}};
}

test('successful drain runs once despite repeated signals',async()=>{
  const signals=[];const state=setup(async signal=>{signals.push(signal);});
  assert.equal(state.coordinator.begin('SIGTERM'),true);
  assert.equal(state.coordinator.begin('SIGINT'),false);
  await tick(); assert.deepEqual(signals,['SIGTERM']);assert.deepEqual(state.exits,[0]);
  assert.equal(state.cleared,1);state.fire();assert.deepEqual(state.exits,[0]);
});

test('deadline forces a single nonzero exit and ignores late completion',async()=>{
  let resolve;const state=setup(()=>new Promise(done=>{resolve=done;}));
  state.coordinator.begin('SIGTERM');await tick();state.fire();state.fire();
  assert.equal(state.forced,1);assert.deepEqual(state.exits,[1]);
  resolve();await tick();assert.deepEqual(state.exits,[1]);
});

test('an already-fired deadline prevents delayed cleanup from starting',async()=>{
  let calls=0;const state=setup(async()=>{calls++;});
  state.coordinator.begin('SIGTERM');state.fire();await tick();
  assert.equal(calls,0);assert.deepEqual(state.exits,[1]);
});

test('failed drain exits nonzero without exposing exception details',async()=>{
  const state=setup(async()=>{throw Error('sensitive');});
  state.coordinator.begin('SIGINT');await tick();
  assert.deepEqual(state.exits,[1]);assert.equal(state.forced,0);assert.equal(state.cleared,1);
});

test('invalid configuration is rejected',()=>{
  for(const timeoutMs of [0,60001,1.5])
    assert.throws(()=>createBoundedShutdown({drain(){},force(){},finish(){},timeoutMs}));
});
