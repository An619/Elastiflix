import { test } from "node:test";
import assert from "node:assert/strict";
import { createEventArchiveReconciler } from "../src/eventArchiveReconciler.js";

const record = n => {
  const eventId = `c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c${n}`;
  return { key: `search-events/v1/${eventId}.json`, body: Buffer.from(JSON.stringify({eventId, schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z"})) };
};
const source = records => ({ async *[Symbol.asyncIterator]() { yield* records; } });
const markerStore = () => {
  const map = new Map();
  return { map, async read({eventId}) { return map.get(eventId) ?? null; }, async create({eventId, sha256}) {
    if (map.has(eventId)) return {created: false, ...map.get(eventId)};
    map.set(eventId, {sha256}); return {created: true};
  } };
};

test("bounded full scans skip recorded objects and find later insertion behind previous position", async () => {
  const markers = markerStore(), sent = [];
  const publish = async b => { sent.push(b.toString()); return true; };
  const a = record(1), b = record(2);
  const first = createEventArchiveReconciler({ source: source([b]), markers, publish });
  assert.deepEqual(await first.step(1), {state: "limit", processed: 1});
  assert.deepEqual(await first.step(1), {state: "complete", processed: 0});
  const second = createEventArchiveReconciler({ source: source([a,b]), markers, publish });
  assert.deepEqual(await second.step(5), {state: "complete", processed: 2});
  assert.equal(sent.length, 2);
  assert.equal(second.status().skipped, 1);
});

test("ambiguous marker write causes retry and possible duplicate, not false completion", async () => {
  const store = markerStore(); let calls = 0, publishes = 0;
  const markers = { read: store.read, async create(x) { if (++calls === 1) throw Error("private"); return store.create(x); } };
  const worker = createEventArchiveReconciler({ source: source([record(1)]), markers, publish: async () => { publishes++; return true; } });
  assert.deepEqual(await worker.step(2), {state: "retry", phase: "marker_write"});
  assert.equal(worker.status().hasPending, true);
  assert.equal((await worker.step(2)).state, "complete");
  assert.equal(publishes, 2);
  assert.doesNotMatch(JSON.stringify(worker.status()), /private/);
});

test("refuses invalid records and mismatched markers, retaining blocker", async () => {
  const markers = markerStore();
  const invalid = {...record(1), key: "private"};
  const bad = createEventArchiveReconciler({ source: source([invalid]), markers, publish: async () => { throw Error(); } });
  assert.equal((await bad.step(3)).phase, "invalid");
  assert.equal((await bad.step(3)).phase, "invalid");
  const conflict = createEventArchiveReconciler({ source: source([record(1)]), markers: { ...markers, read: async () => ({sha256: "bad"}) }, publish: async () => { throw Error(); } });
  assert.equal((await conflict.step(2)).phase, "marker_conflict");
});

test("publish failures remain pending; concurrent step is blocked; stop after confirm records marker", async () => {
  const markers = markerStore(); let resolve;
  const worker = createEventArchiveReconciler({ source: source([record(1)]), markers, publish: () => new Promise(r => {resolve = r;}) });
  const pending = worker.step(2);
  await new Promise(r => setImmediate(r));
  assert.equal((await worker.step(1)).state, "busy");
  worker.stop(); resolve(true);
  assert.equal((await pending).state, "stopped");
  assert.equal(markers.map.size, 1);
  assert.equal((await worker.step(1)).state, "stopped");
  const failed = createEventArchiveReconciler({ source: source([record(2)]), markers, publish: async () => false });
  assert.equal((await failed.step(1)).phase, "publish");
  assert.equal(failed.status().hasPending, true);
});

test("source exceptions require a new full scan; validates limits", async () => {
  const worker = createEventArchiveReconciler({source: { async *[Symbol.asyncIterator]() { throw Error("private"); } }, markers: markerStore(), publish: async () => true});
  await assert.rejects(worker.step(0));
  assert.equal((await worker.step(1)).phase, "source");
  assert.equal((await worker.step(1)).state, "source_failed");
  assert.doesNotMatch(JSON.stringify(worker.status()), /private/);
});
