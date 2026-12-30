import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createElasticsearchEventIndexStore } from "../src/elasticsearchEventIndexStore.js";
import { createEventArchiveConsumer } from "../src/eventArchiveConsumer.js";
const index = "elastiflix-search-events-v1-test";
const id = "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1";
const body = n => Buffer.from(JSON.stringify({eventId:id,schemaVersion:1,count:n,timestamp:"2026-01-01T00:00:00.000Z"}));
const args = n => ({key:`search-events/v1/${id}.json`,body:body(n),sha256:createHash("sha256").update(body(n)).digest("hex")});
function client() {
  const docs = new Map(), calls = [];
  return {docs,calls, async create(input) {calls.push(["create",input]); if (docs.has(input.id)) throw {meta:{statusCode:409}};
    docs.set(input.id, input.document); return {_index:input.index,_id:input.id,result:"created"};},
    async get(input) {calls.push(["get",input]); return {_index:input.index,_id:input.id,found:true,_source:docs.get(input.id)};}};
}

test("create-only indexing accepts exact duplicates and fails closed on conflicts", async () => {
  const c = client(), store = createElasticsearchEventIndexStore({client:c,index});
  assert.deepEqual(await store.putIfAbsent(args(1)), {created:true});
  assert.deepEqual(await store.putIfAbsent(args(1)), {created:false,sha256:args(1).sha256});
  await assert.rejects(store.putIfAbsent(args(2)), /conflict/);
  assert.equal(c.docs.size,1); assert.equal(c.calls[0][1].refresh,false);
  assert.equal(c.calls[1][1].document.eventId,id);
  assert.equal(c.calls[2][1].realtime,true);
});

test("concurrent duplicate consumers acknowledge only one event record", async () => {
  const c = client(), store = createElasticsearchEventIndexStore({client:c,index}); let acks=0;
  const channel = () => ({async get() {return {content:body(1)};}, ack() {acks++;}});
  const a = createEventArchiveConsumer({channel:channel(),store});
  const b = createEventArchiveConsumer({channel:channel(),store});
  const results = await Promise.all([a.step(),b.step()]);
  assert.deepEqual(results.map(x=>x.duplicate).sort(), [false,true]);
  assert.equal(acks,2); assert.equal(c.docs.size,1);
});

test("ambiguous write can be retried but failure and wrong index are never acknowledged", async () => {
  const c = client(), baseCreate = c.create.bind(c); let first = true;
  c.create = async input => {const result = await baseCreate(input); if (first) {first=false; throw Error("private ambiguous");} return result;};
  const store = createElasticsearchEventIndexStore({client:c,index}); let ack=0;
  const channel = () => ({async get() {return {content:body(1)};}, ack() {ack++;}});
  const failed = createEventArchiveConsumer({channel:channel(),store});
  assert.equal((await failed.step()).phase,"archive"); assert.equal(ack,0);
  const retry = createEventArchiveConsumer({channel:channel(),store});
  assert.deepEqual(await retry.step(),{state:"archived",duplicate:true}); assert.equal(ack,1);
  const redirected = createElasticsearchEventIndexStore({index, client:{async create({id}) {return {_index:"other",_id:id,result:"created"};}, async get() {}}});
  await assert.rejects(redirected.putIfAbsent(args(1)), /ambiguous/);
});

test("rejects invalid records, unauthorized errors and forged conflict results", async () => {
  const c = client(), store = createElasticsearchEventIndexStore({client:c,index});
  await assert.rejects(store.putIfAbsent({...args(1),sha256:"b".repeat(64)}),/invalid/);
  await assert.rejects(store.putIfAbsent({...args(1),key:"search-events/v1/other.json"}),/invalid/);
  assert.equal(c.calls.length,0);
  const denied = createElasticsearchEventIndexStore({index,client:{async create() {throw {meta:{statusCode:403}};}, async get() {assert.fail();}}});
  await assert.rejects(denied.putIfAbsent(args(1)));
  await store.putIfAbsent(args(1)); c.docs.get(id).count=2;
  await assert.rejects(store.putIfAbsent(args(1)),/conflict/);
  c.docs.get(id).count=1; c.docs.get(id).extra="synthetic-private";
  await assert.rejects(store.putIfAbsent(args(1)),/conflict/);
  for (const bad of ["movies", "elastiflix-search-events-v1-../other", "elastiflix-search-events-v1-"]) {
    assert.throws(() => createElasticsearchEventIndexStore({client:c,index:bad}));
  }
});
