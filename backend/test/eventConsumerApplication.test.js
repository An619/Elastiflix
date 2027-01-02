import {test} from "node:test";
import assert from "node:assert/strict";
import {EventEmitter} from "node:events";
import {eventConsumerConfig} from "../src/eventConsumerConfig.js";
import {createEventConsumerApplication} from "../src/eventConsumerApplication.js";
const index="elastiflix-search-events-v1-test";
const env={EVENT_CONSUMER_ENABLED:"true",EVENT_CONSUMER_ES_HOST:"https://es.test:9200",
  EVENT_CONSUMER_RABBITMQ_HOST:"amqps://rabbit.test:5671",EVENT_CONSUMER_ES_INDEX:index,EVENT_CONSUMER_RABBITMQ_USER:"consumer"};
const readFile=path=>path.endsWith("-api-key") ? "a2V5\n" : path.endsWith("-password") ? "pass@word\n" : "-----BEGIN CERTIFICATE-----\nCA\n-----END CERTIFICATE-----\n";
const flush=()=>new Promise(resolve=>setImmediate(resolve));
test("explicit opt-in, TLS endpoints and fixed secret mounts only",()=>{
  let paths=[];const c=eventConsumerConfig({env,readFile:(p)=>{paths.push(p);return readFile(p);}});
  assert.equal(c.esHost,"https://es.test:9200/");assert.equal(new URL(c.rabbitUrl).password,"pass%40word");
  assert.equal(paths.length,4);assert.ok(paths.every(p=>p.startsWith("/run/secrets/elastiflix/")));
  for (const change of [{EVENT_CONSUMER_ENABLED:"false"},{EVENT_CONSUMER_ES_HOST:"http://es.test"},
    {EVENT_CONSUMER_ES_HOST:"https://user:pass@es.test"},{EVENT_CONSUMER_RABBITMQ_HOST:"amqp://rabbit.test"},
    {EVENT_CONSUMER_RABBITMQ_HOST:"amqps://rabbit.test/vhost"},{EVENT_CONSUMER_ES_INDEX:"alias"},
    {EVENT_CONSUMER_RABBITMQ_USER:"bad@user"}]) assert.throws(()=>eventConsumerConfig({env:{...env,...change},readFile}));
  assert.throws(()=>eventConsumerConfig({env,readFile:()=>{throw Error("sensitive");}}),/unavailable/);
  assert.throws(()=>eventConsumerConfig({env,readFile:p=>p.endsWith("-password")?"pw\nprivate":readFile(p)}));
});
function metadata() {return {[index]:{aliases:{}, mappings:{dynamic:"strict", properties:{
  eventId:{type:"keyword"},schemaVersion:{type:"integer"},count:{type:"long"},
  timestamp:{type:"date"},sha256:{type:"keyword"}}}}};}
function fixture(result=metadata()) {
  let connections=0, closed=0, channelClosed=0;const jobs=new Map();let id=0;
  const channel=Object.assign(new EventEmitter(),{async checkQueue(){},async get(){return false;},ack(){}});
  const connection=Object.assign(new EventEmitter(),{async createChannel(){return channel;},async close(){channelClosed++;}});
  const client={indices:{async get({index:i}){assert.equal(i,index);return result;}},async close(){closed++;},async create(){},async get(){}};
  const app=createEventConsumerApplication({client,index,connect:async()=>{connections++;return connection;},
    workerOptions:{setTimer(fn){const n=++id;jobs.set(n,fn);return n;},clearTimer(n){jobs.delete(n);}}});
  return {app,counts:()=>({connections,closed,channelClosed,jobs:jobs.size})};
}
test("preflights exact concrete index before connecting and stops its clients",async()=>{
  const f=fixture();assert.equal(f.counts().connections,0);await f.app.start();assert.equal(f.counts().connections,1);
  assert.equal(f.counts().jobs,1);f.app.stop();await flush();assert.deepEqual(f.counts(),{connections:1,closed:1,channelClosed:1,jobs:0});
  await assert.rejects(f.app.start());
});
test("missing, alias-resolved or failed index preflight prevents broker connection",async()=>{
  const badType=metadata();badType[index].mappings.properties.count.type="keyword";
  const extraField=metadata();extraField[index].mappings.properties.term={type:"text"};
  const fieldOption=metadata();fieldOption[index].mappings.properties.eventId.copy_to="term";
  const alias=metadata();alias[index].aliases={other:{}};
  const noStrict=metadata();noStrict[index].mappings.dynamic="true";
  const extraMapping=metadata();extraMapping[index].mappings.dynamic_templates=[];
  for (const result of [{},{"different-index":{}},{...metadata(),extra:{}},
    {[index]:{}},badType,extraField,fieldOption,alias,noStrict,extraMapping]) {
    const f=fixture(result);await f.app.start();await flush();assert.equal(f.app.status().failure,"index_preflight");
    assert.equal(f.counts().connections,0);assert.equal(f.counts().closed,1);
  }
});
test("metadata errors fail closed without exposing adapter details",async()=>{
  let connections=0,closed=0;
  const client={indices:{async get(){throw Error("sensitive index detail");}},async create(){},async get(){},async close(){closed++;}};
  const app=createEventConsumerApplication({client,index,connect:async()=>{connections++;}});
  await app.start();await flush();
  assert.equal(connections,0);assert.equal(closed,1);assert.equal(app.status().failure,"index_preflight");
  assert.doesNotMatch(JSON.stringify(app.status()),/sensitive index detail/);
});
test("stop while preflight is pending never opens broker",async()=>{
  let release, connections=0,closed=0;
  const client={indices:{get:()=>new Promise(r=>{release=r;})},async create(){},async get(){},async close(){closed++;}};
  const app=createEventConsumerApplication({client,index,connect:async()=>{connections++;}});
  const starting=app.start();app.stop();release(metadata());await starting;await flush();
  assert.equal(connections,0);assert.equal(closed,1);assert.equal(app.status().stopped,true);
});

test("intentional stop while preflight rejects does not report a false failure",async()=>{
  let reject,connections=0,closed=0;
  const client={indices:{get:()=>new Promise((_,r)=>{reject=r;})},async create(){},async get(){},async close(){closed++;}};
  const app=createEventConsumerApplication({client,index,connect:async()=>{connections++;}});
  const starting=app.start();app.stop();reject(Error("closed"));await starting;await flush();
  assert.equal(connections,0);assert.equal(closed,1);assert.equal(app.status().failure,null);
  assert.equal(app.status().stopped,true);assert.equal(app.status().checking,false);
});

test("standalone consumer fails closed when not enabled without exposing environment",async()=>{
  const {spawnSync}=await import("node:child_process");
  const result=spawnSync(process.execPath,["src/eventConsumerMain.js"],{cwd:process.cwd(),
    env:{...process.env,EVENT_CONSUMER_ENABLED:"false",EVENT_CONSUMER_RABBITMQ_HOST:"secret-value"},encoding:"utf8",timeout:10000});
  assert.equal(result.status,1);assert.match(result.stdout,/configuration_or_startup_failed/);
  assert.doesNotMatch(result.stdout+result.stderr,/secret-value/);
});
