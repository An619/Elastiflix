import { test } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { createEventArchiveRuntime } from "../src/eventArchiveRuntime.js";
const event = Buffer.from(JSON.stringify({eventId:"c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1",schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
const flush = () => new Promise(r => setImmediate(r));
function timer() {
  const jobs = new Map(); let n = 0;
  return {setTimer(fn, delay) {const id = ++n; jobs.set(id,{fn,delay}); return id;}, clearTimer(id) {jobs.delete(id);}, now: () => 0,
    async run() {assert.equal(jobs.size, 1); const [id, job] = jobs.entries().next().value; jobs.delete(id); job.fn(); await flush();}};
}
class Channel extends EventEmitter {
  sent = [];
  waitForConfirms() {}
  sendToQueue(queue, body, options, callback) {this.sent.push({queue, body: Buffer.from(body), options}); callback(null); return true;}
}

test("archives while broker is unavailable, then retries confirmation after channel attach", async () => {
  const clock = timer(); let archives = 0;
  const store = {async putIfAbsent() {archives++; return {created: true};}};
  const runtime = createEventArchiveRuntime({store, workerOptions: {...clock, retryMs: 5, maxRetryMs: 10}});
  runtime.start(); assert.equal(runtime.enqueue(event).accepted, true); await clock.run();
  assert.equal(archives, 1); assert.equal(runtime.status().worker.lastFailurePhase, "publish");
  const channel = new Channel(); runtime.attach(channel); await clock.run();
  assert.equal(archives, 1); assert.equal(channel.sent.length, 1);
  assert.equal(channel.sent[0].queue, "search_events_v2");
  assert.equal(channel.sent[0].options.mandatory, true);
  assert.deepEqual(channel.sent[0].body, event);
  assert.equal(runtime.status().worker.buffer.delivered, 1);
  runtime.stop(); channel.emit("close");
});

test("detach refuses stale channels and bounded buffer visibly rejects overflow", async () => {
  const clock = timer();
  const runtime = createEventArchiveRuntime({store: {async putIfAbsent() {return {created: true};}}, maxEvents: 1, workerOptions: clock});
  const channel = new Channel(), other = new Channel();
  runtime.attach(channel); runtime.detach(other);
  assert.throws(() => runtime.attach(other));
  runtime.start(); assert.equal(runtime.enqueue(event).accepted, true);
  assert.deepEqual(runtime.enqueue(event), {accepted:false, reason:"full"});
  await clock.run(); assert.equal(channel.sent.length, 1);
  runtime.detach(channel); channel.emit("close"); runtime.attach(other);
  runtime.stop(); other.emit("close");
  assert.throws(() => runtime.attach(new Channel()));
});

test("archive failure keeps event pending and never publishes", async () => {
  const clock = timer(), channel = new Channel();
  const runtime = createEventArchiveRuntime({store:{async putIfAbsent() {throw Error("private");}}, workerOptions: clock});
  runtime.attach(channel); runtime.start(); runtime.enqueue(event); await clock.run();
  assert.equal(runtime.status().worker.lastFailurePhase, "archive");
  assert.equal(channel.sent.length, 0);
  assert.doesNotMatch(JSON.stringify(runtime.status()), /private/);
  runtime.stop(); channel.emit("close");
});

test("bounded drain waits for local completion or reports timeout without claiming safe teardown", async () => {
  const {drainEventArchiveRuntime} = await import("../src/eventArchiveRuntime.js");
  let now = 0, polls = 0, began = 0;
  const runtime = {beginDrain() {began++;}, status() {return {worker: {bufferDrained: ++polls === 3, buffer: {pending: polls < 3 ? 1 : 0}}};}};
  const options = {runtime, timeoutMs: 100, pollMs: 10, now: () => now, sleep: async ms => {now += ms;}};
  assert.deepEqual(await drainEventArchiveRuntime(options), {state: "drained", pending: 0});
  assert.equal(began, 1);
  now = 0;
  const stalled = {...options, runtime: {beginDrain() {}, status() {return {worker: {bufferDrained: false, buffer: {pending: 2}}};}}};
  assert.deepEqual(await drainEventArchiveRuntime(stalled), {state: "timed_out", pending: 2});
  const broken = {...options, runtime: {beginDrain() {throw Error("private");}, status() {}}};
  assert.deepEqual(await drainEventArchiveRuntime(broken), {state: "unavailable", pending: null});
  await assert.rejects(drainEventArchiveRuntime({...options, timeoutMs: 0}));
});
