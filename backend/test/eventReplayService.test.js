import { test } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { createEventReplayService } from "../src/eventReplayService.js";
import { createEventArchiveConsumer } from "../src/eventArchiveConsumer.js";
import { createElasticsearchEventIndexStore } from "../src/elasticsearchEventIndexStore.js";
const flush = () => new Promise(resolve=>setImmediate(resolve));
function clock() {
  const jobs=new Map(); let n=0;
  return {setTimer(fn,delay) {const id=++n; jobs.set(id,{fn,delay}); return id;}, clearTimer(id) {jobs.delete(id);}, now:()=>0,
    async run() {assert.equal(jobs.size,1); const [id,job]=jobs.entries().next().value; jobs.delete(id); job.fn(); await flush();},
    count:()=>jobs.size};
}
const id="c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1", index="elastiflix-search-events-v1-test";
const body=Buffer.from(JSON.stringify({eventId:id,schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
const record={key:`search-events/v1/${id}.json`,body};
class ConfirmChannel extends EventEmitter {
  sent=[];
  async checkQueue(queue) {assert.equal(queue,"search_events_v2");}
  waitForConfirms() {}
  sendToQueue(queue,bytes,options,callback) {this.sent.push(Buffer.from(bytes)); callback(null);return true;}
}

test("scheduled replay records confirms and a duplicate-safe consumer indexes one event", async () => {
  const workerClock=clock(), brokerClock=clock(), channel=new ConfirmChannel();
  const conn=Object.assign(new EventEmitter(),{async createConfirmChannel(){return channel;},async close(){this.emit("close");channel.emit("close");}});
  const markerMap=new Map();
  const markers={async read({eventId}) {return markerMap.get(eventId) ?? null;},
    async create({eventId,sha256}) {markerMap.set(eventId,{sha256});return {created:true};}};
  const source={async *[Symbol.asyncIterator](){yield record;}};
  const service=createEventReplayService({source,markers,connect:async()=>conn,
    workerOptions:{...workerClock,scanIntervalMs:1000,stepDelayMs:1},supervisorOptions:brokerClock});
  service.start(); await brokerClock.run(); await workerClock.run();
  assert.equal(channel.sent.length,1); assert.equal(markerMap.size,1);
  await workerClock.run(); assert.equal(service.status().worker.scansCompleted,1);
  const docs=new Map();
  const client={async create({index,id,document}) {if(docs.has(id)) throw {meta:{statusCode:409}}; docs.set(id,document);return {_index:index,_id:id,result:"created"};},
    async get({index,id}) {return {_index:index,_id:id,found:true,_source:docs.get(id)};}};
  const store=createElasticsearchEventIndexStore({client,index});
  const messages=[body,channel.sent[0]].map(content=>({content})); let acked=0;
  const consumer=createEventArchiveConsumer({channel:{async get(){return messages.shift() ?? false;},ack(){acked++;}},store});
  assert.deepEqual(await consumer.step(),{state:"archived",duplicate:false});
  assert.deepEqual(await consumer.step(),{state:"archived",duplicate:true});
  assert.equal(acked,2); assert.equal(docs.size,1);
  service.stop(); await flush(); assert.equal(workerClock.count(),0); assert.equal(service.status().stopped,true);
});

test("unavailable broker retains replay work and schedules retries without logging payloads", async () => {
  const workerClock=clock(), brokerClock=clock();
  const source={async *[Symbol.asyncIterator](){yield record;}};
  const markers={async read(){return null;},async create(){throw Error("must not mark");}};
  const service=createEventReplayService({source,markers,connect:async()=>{throw Error("synthetic-private");},
    workerOptions:{...workerClock,retryMs:5},supervisorOptions:{...brokerClock,retryMs:5}});
  service.start(); await brokerClock.run(); await workerClock.run();
  assert.equal(service.status().worker.lastFailure,"publish");
  assert.equal(service.status().broker.failures,1);
  assert.doesNotMatch(JSON.stringify(service.status()),/synthetic-private/);
  service.stop(); assert.throws(()=>service.start());
});

test("ambiguous marker write replays the confirmed event and the consumer deduplicates it", async () => {
  const workerClock=clock(), brokerClock=clock(), channel=new ConfirmChannel();
  const conn=Object.assign(new EventEmitter(),{async createConfirmChannel(){return channel;},async close(){this.emit("close");channel.emit("close");}});
  let marker=null, writes=0;
  const markers={async read(){return marker;},async create({sha256}) {
    writes++;
    if (writes===1) throw Error("synthetic marker outage");
    marker={sha256}; return {created:true};
  }};
  const source={async *[Symbol.asyncIterator](){yield record;}};
  const service=createEventReplayService({source,markers,connect:async()=>conn,
    workerOptions:{...workerClock,retryMs:1,stepDelayMs:1},supervisorOptions:brokerClock});
  service.start();
  try {
    await brokerClock.run(); await workerClock.run();
    assert.equal(channel.sent.length,1);
    assert.equal(service.status().worker.lastFailure,"marker_write");
    assert.equal(marker,null);
    await workerClock.run();
    assert.equal(channel.sent.length,2);
    assert.ok(marker);
    await workerClock.run();
    assert.equal(service.status().worker.scansCompleted,1);
    const docs=new Map();
    const client={async create({index,id,document}) {if(docs.has(id)) throw {meta:{statusCode:409}};docs.set(id,document);return {_index:index,_id:id,result:"created"};},
      async get({index,id}) {return {_index:index,_id:id,found:true,_source:docs.get(id)};}};
    const store=createElasticsearchEventIndexStore({client,index});
    const messages=channel.sent.map(content=>({content})); let acked=0;
    const consumer=createEventArchiveConsumer({channel:{async get(){return messages.shift() ?? false;},ack(){acked++;}},store});
    assert.deepEqual(await consumer.step(),{state:"archived",duplicate:false});
    assert.deepEqual(await consumer.step(),{state:"archived",duplicate:true});
    assert.equal(acked,2); assert.equal(docs.size,1);
  } finally {service.stop(); await flush();}
});

test("drain keeps the broker available until an in-flight confirmed publish is marked", async () => {
  const workerClock=clock(), brokerClock=clock(), channel=new ConfirmChannel();
  let confirm, closed=false, marker=null;
  channel.sendToQueue=(queue,bytes,options,callback)=>{confirm=callback; return true;};
  const conn=Object.assign(new EventEmitter(),{async createConfirmChannel(){return channel;},async close(){closed=true;this.emit("close");channel.emit("close");}});
  const source={async *[Symbol.asyncIterator](){yield record;}};
  const markers={async read(){return null;},async create({sha256}){marker={sha256};return {created:true};}};
  const service=createEventReplayService({source,markers,connect:async()=>conn,workerOptions:workerClock,supervisorOptions:brokerClock});
  service.start(); await brokerClock.run(); await workerClock.run();
  assert.equal(typeof confirm,"function");
  const draining=service.drain();
  assert.equal(service.drain(),draining);
  assert.equal(service.status().draining,true); assert.equal(closed,false);
  assert.throws(()=>service.start());
  confirm(null); await draining; await flush();
  assert.ok(marker); assert.equal(closed,true); assert.equal(service.status().draining,false);
  assert.equal(workerClock.count(),0);
});

test("immediate stop can force broker closure while a drain waits on hung I/O", async () => {
  const workerClock=clock(), brokerClock=clock(), channel=new ConfirmChannel();
  let release,closed=false;
  const conn=Object.assign(new EventEmitter(),{async createConfirmChannel(){return channel;},async close(){closed=true;this.emit("close");channel.emit("close");}});
  const source={async *[Symbol.asyncIterator](){await new Promise(r=>{release=r;});yield record;}};
  const markers={async read(){return null;},async create(){throw Error("unexpected");}};
  const service=createEventReplayService({source,markers,connect:async()=>conn,workerOptions:workerClock,supervisorOptions:brokerClock});
  service.start(); await brokerClock.run(); await workerClock.run();
  const draining=service.drain(); assert.equal(closed,false);
  service.stop(); assert.equal(closed,true);
  release(); await draining;
  assert.equal(service.status().draining,false); assert.equal(channel.sent.length,0);
});

test("drain reports a sanitized marker failure instead of suggesting success", async () => {
  const workerClock=clock(), brokerClock=clock(), channel=new ConfirmChannel(); let confirm;
  channel.sendToQueue=(queue,bytes,options,callback)=>{confirm=callback;return true;};
  const conn=Object.assign(new EventEmitter(),{async createConfirmChannel(){return channel;},async close(){this.emit("close");channel.emit("close");}});
  const source={async *[Symbol.asyncIterator](){yield record;}};
  const markers={async read(){return null;},async create(){throw Error("private marker details");}};
  const service=createEventReplayService({source,markers,connect:async()=>conn,workerOptions:workerClock,supervisorOptions:brokerClock});
  service.start(); await brokerClock.run(); await workerClock.run();
  const draining=service.drain(); confirm(null); const result=await draining;
  assert.deepEqual(result.worker.lastStoppedStep,{state:"retry",phase:"marker_write"});
  assert.doesNotMatch(JSON.stringify(result),/private marker details/);
});
