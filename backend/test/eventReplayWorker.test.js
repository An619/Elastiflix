import { test } from "node:test";
import assert from "node:assert/strict";
import { createEventReplayWorker } from "../src/eventReplayWorker.js";
import { createEventArchiveReconciler } from "../src/eventArchiveReconciler.js";
const flush = () => new Promise(resolve => setImmediate(resolve));
function clock() {
  let time = 0, next = 0; const jobs = new Map();
  return {setTimer(fn, delay) {const id = ++next; jobs.set(id,{fn,delay}); return id;}, clearTimer(id) {jobs.delete(id);}, now: () => time,
    delays: () => [...jobs.values()].map(x => x.delay), advance(ms) {time += ms;},
    async run() {assert.equal(jobs.size, 1); const [id, job] = jobs.entries().next().value; jobs.delete(id); time += job.delay; job.fn(); await flush();}};
}
const record = n => {const eventId = `c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c${n}`; return {key:`search-events/v1/${eventId}.json`, body:Buffer.from(JSON.stringify({eventId,schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}))};};
function markers() {const map = new Map(); return {async read({eventId}) {return map.get(eventId) ?? null;}, async create({eventId,sha256}) {map.set(eventId,{sha256}); return {created:true};}};}

test("repeated bounded full scans catch a newly inserted earlier key without republishing marked events", async () => {
  const c = clock(), store = markers(), records = [record(2)]; let published = 0, scans = 0;
  const worker = createEventReplayWorker({createReconciler: () => {scans++; const snapshot = [...records];
    return createEventArchiveReconciler({source:{async *[Symbol.asyncIterator]() {yield* snapshot;}}, markers:store, publish:async () => {published++; return true;}});},
    scanIntervalMs:1000, stepDelayMs:1, ...c});
  worker.start(); await c.run(); assert.equal(published,1); assert.deepEqual(c.delays(),[1]);
  await c.run(); assert.equal(worker.status().scansCompleted,1); assert.deepEqual(c.delays(),[1000]);
  records.unshift(record(1)); await c.run(); assert.equal(published,2); await c.run(); await c.run();
  assert.equal(worker.status().scansCompleted,2); assert.equal(published,2); assert.equal(scans,2);
  worker.stop(); assert.deepEqual(c.delays(),[]);
});

test("source failure restarts from a fresh scan and backoff is capped", async () => {
  const c = clock(); let scans = 0, calls = 0;
  const worker = createEventReplayWorker({createReconciler: () => {scans++; return {async step() {calls++; return {state:"retry",phase:"source"};}, stop() {}};},
    retryMs: 5, maxRetryMs:10, ...c});
  worker.start(); await c.run(); assert.deepEqual(c.delays(),[5]); await c.run(); assert.deepEqual(c.delays(),[10]);
  await c.run(); assert.deepEqual(c.delays(),[10]); assert.equal(scans,3); assert.equal(calls,3); worker.stop();
});

test("record failures retain the blocker and a hung step never overlaps", async () => {
  const c = clock(); let creations=0, calls=0, release;
  const reconciler = {step() {calls++; if (calls===1) return Promise.resolve({state:"retry",phase:"marker_conflict"}); return new Promise(r=>{release=r;});}, stop() {}};
  const worker = createEventReplayWorker({createReconciler: () => {creations++; return reconciler;}, retryMs:5, stalledMs:10, ...c});
  worker.start(); await c.run(); assert.equal(worker.status().lastFailure,"marker_conflict"); await c.run(); c.advance(10);
  assert.equal(worker.status().stalled,true); assert.equal(creations,1); assert.deepEqual(c.delays(),[]);
  worker.stop(); release({state:"complete"}); await flush(); assert.equal(worker.status().scansCompleted,0); assert.deepEqual(c.delays(),[]);
});

test("adapter failures are sanitized and configuration is bounded", async () => {
  const c = clock(); const worker = createEventReplayWorker({createReconciler: () => {throw Error("private");}, retryMs:5, ...c});
  worker.start(); await c.run(); assert.equal(worker.status().lastFailure,"worker");
  assert.doesNotMatch(JSON.stringify(worker.status()),/private/); worker.stop(); assert.throws(() => worker.start());
  assert.throws(() => createEventReplayWorker({createReconciler() {}, scanIntervalMs:1}));
});
