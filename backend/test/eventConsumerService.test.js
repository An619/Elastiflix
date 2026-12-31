import {test} from "node:test";
import assert from "node:assert/strict";
import {EventEmitter} from "node:events";
import {createEventConsumerService} from "../src/eventConsumerService.js";
const flush = () => new Promise(resolve => setImmediate(resolve));
const body = Buffer.from(JSON.stringify({eventId:"c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1",schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
function fixture({payload=body, failStore=false}={}) {
  const jobs = new Map(); let next=0, closed=0, acks=0, puts=0;
  const channel = Object.assign(new EventEmitter(), {async checkQueue(q){assert.equal(q,"search_events_v2");},
    async get(q, opts){assert.equal(q,"search_events_v2");assert.equal(opts.noAck,false); return {content:payload};},
    ack(){acks++;}});
  const connection = Object.assign(new EventEmitter(), {async createChannel(){return channel;}, async close(){closed++;}});
  const store = {async putIfAbsent(){puts++; if(failStore) throw Error("private data");return {created:true};}};
  const service=createEventConsumerService({connect:async()=>connection,store,workerOptions:{
    setTimer(fn){const id=++next;jobs.set(id,fn);return id;},clearTimer(id){jobs.delete(id);}}});
  return {service,connection,channel, run:async()=>{assert.equal(jobs.size,1);const [id,fn]=jobs.entries().next().value;jobs.delete(id);fn();await flush();},
    counts:()=>({closed,acks,puts,jobs:jobs.size})};
}
test("starts only on request, passively checks queue and acknowledges after store",async()=>{
  const f=fixture();assert.deepEqual(f.counts(),{closed:0,acks:0,puts:0,jobs:0});
  await f.service.start();await f.run();assert.equal(f.counts().puts,1);assert.equal(f.counts().acks,1);
  f.service.stop();await flush();assert.equal(f.counts().closed,1);assert.equal(f.counts().jobs,0);
  await assert.rejects(f.service.start());
});
test("poison payload or failed store halts once, closes and never acknowledges",async()=>{
  for(const options of [{payload:Buffer.from('{"term":"secret"}')},{failStore:true}]) {
    const f=fixture(options);await f.service.start();await f.run();await flush();
    assert.equal(f.service.status().failure,"archive");assert.equal(f.service.status().worker.halted,true);
    assert.equal(f.counts().closed,1);assert.equal(f.counts().acks,0);assert.equal(f.counts().jobs,0);
    assert.doesNotMatch(JSON.stringify(f.service.status()),/secret|private/);
  }
});
test("connection failure stops worker, closes once and does not reconnect",async()=>{
  const f=fixture();await f.service.start();f.connection.emit("error",Error("private"));f.channel.emit("close");
  await flush();assert.equal(f.service.status().failure,"connection");assert.equal(f.counts().closed,1);assert.equal(f.counts().jobs,0);
});
test("stop during unresolved connect closes late connection without opening channel",async()=>{
  let resolve, closed=0, created=0;
  const connection=Object.assign(new EventEmitter(),{async close(){closed++;},async createChannel(){created++;}});
  const service=createEventConsumerService({connect:()=>new Promise(r=>{resolve=r;}),store:{async putIfAbsent(){}}});
  const starting=service.start();service.stop();resolve(connection);await starting;await flush();
  assert.equal(closed,1);assert.equal(created,0);assert.equal(service.status().stopped,true);
});

test("intentional shutdown close does not report a broker failure",async()=>{
  const f=fixture();await f.service.start();f.service.stop();f.connection.emit("close");f.channel.emit("close");
  await flush();assert.equal(f.service.status().failure,null);assert.equal(f.counts().closed,1);
});

test("service and create-only event projection deduplicate a redelivery",async()=>{
  const {createElasticsearchEventIndexStore}=await import("../src/elasticsearchEventIndexStore.js");
  const docs=new Map(), jobs=new Map(); let next=0,acks=0,closed=0;
  const index="elastiflix-search-events-v1-test";
  const client={async create({index,id,document}) {if(docs.has(id))throw {meta:{statusCode:409}};
    docs.set(id,document);return {_index:index,_id:id,result:"created"};},
    async get({index,id}){return {_index:index,_id:id,found:true,_source:docs.get(id)};}};
  const messages=[{content:body},{content:body}];
  const channel=Object.assign(new EventEmitter(),{async checkQueue(){},async get(){return messages.shift() ?? false;},ack(){acks++;}});
  const connection=Object.assign(new EventEmitter(),{async createChannel(){return channel;},async close(){closed++;}});
  const service=createEventConsumerService({connect:async()=>connection,store:createElasticsearchEventIndexStore({client,index}),
    workerOptions:{setTimer(fn){const id=++next;jobs.set(id,fn);return id;},clearTimer(id){jobs.delete(id);}}});
  async function run(){assert.equal(jobs.size,1);const [id,fn]=jobs.entries().next().value;jobs.delete(id);fn();await flush();}
  await service.start();await run();await run();
  assert.equal(acks,2);assert.equal(docs.size,1);assert.equal(service.status().worker.duplicates,1);
  service.stop();await flush();assert.equal(closed,1);assert.equal(jobs.size,0);
});

test("missing queue halts without processing and closes dedicated connection",async()=>{
  const f=fixture();f.channel.checkQueue=async()=>{throw Error("private error");};
  await f.service.start();await flush();assert.equal(f.service.status().failure,"startup");
  assert.equal(f.service.status().worker,null);assert.equal(f.counts().closed,1);assert.equal(f.counts().acks,0);
  assert.doesNotMatch(JSON.stringify(f.service.status()),/private/);
});
