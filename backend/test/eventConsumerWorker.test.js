import { test } from "node:test";
import assert from "node:assert/strict";
import { createEventConsumerWorker } from "../src/eventConsumerWorker.js";
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function clock() {
  const jobs=new Map(); let n=0,time=0;
  return {setTimer(fn,delay){const id=++n;jobs.set(id,{fn,delay});return id;},clearTimer(id){jobs.delete(id);},now:()=>time,
    delays:()=>[...jobs.values()].map(job=>job.delay),advance(ms){time+=ms;},
    async run(){assert.equal(jobs.size,1);const [id,job]=jobs.entries().next().value;jobs.delete(id);job.fn();await flush();}};
}
const body=Buffer.from(JSON.stringify({eventId:"c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1",schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
function store() {const map=new Map();return {async putIfAbsent({key,sha256}){if(map.has(key))return {created:false,sha256:map.get(key)};map.set(key,sha256);return {created:true};}};}

test("polls one message at a time, acks duplicates and sleeps when idle",async()=>{
  const c=clock(),messages=[{content:body},{content:body}],acks=[];
  const channel={async get(queue,options){assert.equal(queue,"search_events_v2");assert.deepEqual(options,{noAck:false});return messages.shift()??false;},ack(message){acks.push(message);}};
  const worker=createEventConsumerWorker({channel,store:store(),idleMs:100,activeMs:5,...c});
  worker.start();await c.run();assert.deepEqual(c.delays(),[5]);await c.run();await c.run();
  assert.deepEqual(c.delays(),[100]);assert.equal(acks.length,2);assert.equal(worker.status().duplicates,1);
  worker.stop();assert.deepEqual(c.delays(),[]);assert.throws(()=>worker.start());
});

test("invalid events halt without ack or repeated polling; error details remain private",async()=>{
  const c=clock();let acks=0,calls=0;
  const worker=createEventConsumerWorker({channel:{async get(){calls++;return {content:Buffer.from('{"term":"private"}')};},ack(){acks++;}},store:store(),...c});
  worker.start();await c.run();assert.equal(worker.status().halted,true);assert.equal(worker.status().lastFailure,"archive");
  assert.equal(acks,0);assert.equal(calls,1);assert.deepEqual(c.delays(),[]);assert.doesNotMatch(JSON.stringify(worker.status()),/private/);
  assert.throws(()=>worker.start());worker.stop();
});

test("hung work is visible and stopping does not schedule overlapping calls",async()=>{
  const c=clock();let release,calls=0;
  const worker=createEventConsumerWorker({channel:{get(){calls++;return new Promise(r=>{release=r;});},ack(){}},store:store(),stalledMs:10,...c});
  worker.start();await c.run();c.advance(10);assert.equal(worker.status().stalled,true);worker.stop();
  release(false);await flush();assert.equal(worker.status().inFlight,false);assert.equal(calls,1);assert.deepEqual(c.delays(),[]);
});

test("ack failure during shutdown remains visible and does not retry",async()=>{
  const c=clock();let release;
  const channel={get(){return new Promise(r=>{release=r;});},ack(){throw Error("sensitive");}};
  const worker=createEventConsumerWorker({channel,store:store(),...c});
  worker.start();await c.run();worker.stop();release({content:body});await flush();
  assert.equal(worker.status().lastFailure,"ack");assert.equal(worker.status().halted,true);assert.deepEqual(c.delays(),[]);
});
