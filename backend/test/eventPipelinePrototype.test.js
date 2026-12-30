import { test } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { createEventPipelinePrototype } from "../src/eventPipelinePrototype.js";
import { createConfirmedEventPublisher } from "../src/confirmedEventPublisher.js";
import { createEventArchiveReconciler } from "../src/eventArchiveReconciler.js";

const body = Buffer.from(JSON.stringify({eventId: "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1", schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z"}));
const flush = () => new Promise(r => setImmediate(r));
function clock() {
  const jobs = new Map(); let next = 0;
  return { setTimer(fn, delay) { const id = ++next; jobs.set(id, {fn, delay}); return id; },
    clearTimer(id) { jobs.delete(id); }, now: () => 0,
    delays: () => [...jobs.values()].map(x => x.delay),
    async run() { assert.equal(jobs.size, 1); const [id, job] = jobs.entries().next().value; jobs.delete(id); job.fn(); await flush(); } };
}
class Channel extends EventEmitter {
  sent = [];
  waitForConfirms() {}
  sendToQueue(queue, bytes, options, callback) { this.sent.push({queue, bytes: Buffer.from(bytes), options, callback}); return true; }
}
function fixture() {
  const objects = new Map(); let fail = false;
  const store = { async putIfAbsent({key, body, sha256}) {
    if (fail) throw new Error("private store detail");
    if (objects.has(key)) return {created: false, sha256: objects.get(key).sha256};
    objects.set(key, {key, body: Buffer.from(body), sha256}); return {created: true};
  } };
  const timer = clock(), channel = new Channel();
  const pipeline = createEventPipelinePrototype({store, channel, maxEvents: 1, maxBytes: 1024,
    workerOptions: {...timer, retryMs: 5, maxRetryMs: 10, stalledMs: 10}});
  return {objects, timer, channel, pipeline, setFail: value => {fail = value;}};
}
function close(f) { f.pipeline.stop(); f.pipeline.disposePublisher(); f.channel.emit("close"); }

test("composed pipeline archives before mandatory confirm, with bounded nonblocking enqueue", async () => {
  const f = fixture(); f.pipeline.start();
  assert.equal(f.pipeline.enqueue(body).accepted, true);
  assert.equal(f.pipeline.enqueue(body).reason, "full");
  assert.equal(f.objects.size, 0);
  await f.timer.run();
  assert.equal(f.objects.size, 1);
  assert.equal(f.channel.sent.length, 1);
  assert.deepEqual(f.channel.sent[0].bytes, body);
  assert.equal(f.channel.sent[0].options.mandatory, true);
  assert.equal(f.pipeline.status().worker.buffer.awaitingPublish, 1);
  f.channel.sent[0].callback(null); await flush();
  assert.equal(f.pipeline.status().worker.buffer.delivered, 1);
  close(f);
});

test("archive failure prevents publish; a returned message waits for confirm and retries", async () => {
  const f = fixture(); f.setFail(true); f.pipeline.start(); f.pipeline.enqueue(body);
  await f.timer.run();
  assert.equal(f.channel.sent.length, 0);
  assert.deepEqual(f.timer.delays(), [5]);
  assert.equal(f.pipeline.status().worker.lastFailurePhase, "archive");
  f.setFail(false); await f.timer.run();
  f.channel.emit("return", {content: Buffer.from("private")});
  assert.equal(f.pipeline.status().publisher.inFlight, true);
  f.channel.sent[0].callback(null); await flush();
  assert.equal(f.pipeline.status().worker.lastFailurePhase, "publish");
  assert.equal(f.objects.size, 1);
  await f.timer.run();
  assert.equal(f.channel.sent.length, 2);
  f.channel.sent[1].callback(null); await flush();
  assert.equal(f.pipeline.status().worker.buffer.delivered, 1);
  assert.doesNotMatch(JSON.stringify(f.pipeline.status()), /private/);
  close(f);
});

test("archived but unconfirmed work can be scanned and replayed after simulated restart", async () => {
  const f = fixture(); f.pipeline.start(); f.pipeline.enqueue(body); await f.timer.run();
  assert.equal(f.objects.size, 1);
  f.pipeline.stop(); f.pipeline.disposePublisher(); f.channel.emit("close"); await flush();
  assert.equal(f.pipeline.status().worker.buffer.pending, 1);
  const channel = new Channel();
  const publisher = createConfirmedEventPublisher({channel, queue: "search_events_v2"});
  const markersMap = new Map();
  const markers = {async read({eventId}) {return markersMap.get(eventId) ?? null;},
    async create({eventId, sha256}) {markersMap.set(eventId, {sha256}); return {created: true};}};
  const source = {async *[Symbol.asyncIterator]() {yield* f.objects.values();}};
  const replay = createEventArchiveReconciler({source, markers, publish: publisher.publish});
  const pending = replay.step(2); await flush();
  assert.equal(channel.sent.length, 1);
  assert.equal(markersMap.size, 0);
  channel.sent[0].callback(null);
  assert.equal((await pending).state, "complete");
  assert.equal(markersMap.size, 1);
  publisher.dispose(); channel.emit("close");
});

test("invalid setup doesn't attach listeners; shutdown reports undrained archive", async () => {
  const channel = new Channel();
  assert.throws(() => createEventPipelinePrototype({store: {putIfAbsent() {}}, channel, maxEvents: 0, maxBytes: 10}));
  assert.equal(channel.listenerCount("error"), 0);
  const f = fixture(); f.pipeline.start(); f.pipeline.enqueue(body);
  const stopped = f.pipeline.stop();
  assert.equal(stopped.buffer.awaitingArchive, 1);
  assert.equal(f.objects.size, 0);
  f.pipeline.disposePublisher(); f.channel.emit("close");
});

test("pipeline drain waits for broker confirmation before reporting its local buffer empty", async () => {
  const f = fixture(); f.pipeline.start(); f.pipeline.enqueue(body); f.pipeline.beginDrain();
  assert.equal(f.pipeline.enqueue(body).reason, "closed");
  await f.timer.run();
  assert.equal(f.pipeline.status().worker.bufferDrained, false);
  f.channel.sent[0].callback(null); await flush();
  assert.equal(f.pipeline.status().worker.bufferDrained, true);
  close(f);
});
