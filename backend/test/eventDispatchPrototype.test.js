import { test } from "node:test";
import assert from "node:assert/strict";
import { createEventDispatchPrototype } from "../src/eventDispatchPrototype.js";

const make = (n = "1") => Buffer.from(JSON.stringify({ eventId: `c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c${n}`, schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z" }));
const create = (options = {}) => createEventDispatchPrototype({ maxEvents: 2, maxBytes: 1024, archive: async () => true, publish: async () => true, ...options });

test("enqueue is immediate and storage and broker are not called on the search path", () => {
  let calls = 0;
  const buffer = create({ archive: async () => { calls++; return true; }, publish: async () => { calls++; return true; } });
  assert.deepEqual(buffer.enqueue(make()), { accepted: true });
  assert.equal(calls, 0);
  assert.equal(buffer.status().awaitingArchive, 1);
});

test("archives before publishing and removes only after confirmed publish", async () => {
  const order = [];
  const buffer = create({ archive: async () => { order.push("archive"); return true; }, publish: async () => { order.push("publish"); return true; } });
  buffer.enqueue(make());
  assert.deepEqual(await buffer.processNext(), { state: "delivered" });
  assert.deepEqual(order, ["archive", "publish"]);
  assert.equal(buffer.status().pending, 0);
  assert.equal(buffer.status().delivered, 1);
});

test("archive failures keep original event and later retries succeed", async () => {
  let available = false;
  let published = 0;
  const buffer = create({ archive: async () => available, publish: async () => { published++; return true; } });
  const original = make();
  buffer.enqueue(original);
  original.fill(0); // caller cannot change queued bytes after enqueue
  assert.deepEqual(await buffer.processNext(), { state: "retry", phase: "archive" });
  assert.equal(published, 0);
  assert.equal(buffer.status().pending, 1);
  available = true;
  assert.deepEqual(await buffer.processNext(), { state: "delivered" });
  assert.equal(published, 1);
  assert.equal(buffer.status().degraded, true); // failure is visible after drain
});

test("publish failure retries without repeating confirmed archive", async () => {
  let archives = 0, publishes = 0;
  const buffer = create({ archive: async () => { archives++; return true; }, publish: async () => { publishes++; if (publishes === 1) throw new Error("confirm lost"); return true; } });
  buffer.enqueue(make());
  assert.deepEqual(await buffer.processNext(), { state: "retry", phase: "publish" });
  assert.equal(buffer.status().awaitingPublish, 1);
  assert.deepEqual(await buffer.processNext(), { state: "delivered" });
  assert.equal(archives, 1);
  assert.equal(publishes, 2); // broker may have received both; deduplicate downstream
});

test("capacity exhaustion rejects new events and reports degraded status", () => {
  const buffer = create({ maxEvents: 1 });
  assert.equal(buffer.enqueue(make("1")).accepted, true);
  assert.deepEqual(buffer.enqueue(make("2")), { accepted: false, reason: "full" });
  assert.equal(buffer.status().pending, 1);
  assert.equal(buffer.status().rejected, 1);
  assert.equal(buffer.status().degraded, true);
});

test("byte limit, invalid input and closed buffer reject without invoking adapters", () => {
  const buffer = create({ maxBytes: 1 });
  assert.deepEqual(buffer.enqueue(make()), { accepted: false, reason: "full" });
  assert.deepEqual(buffer.enqueue(Buffer.from("not json")), { accepted: false, reason: "invalid" });
  buffer.closeForEnqueue();
  assert.deepEqual(buffer.enqueue(make()), { accepted: false, reason: "closed" });
  assert.equal(buffer.status().rejected, 3);
});

test("one in-flight attempt, while enqueue stays nonblocking", async () => {
  let release;
  const buffer = create({ archive: () => new Promise((resolve) => { release = resolve; }) });
  buffer.enqueue(make("1"));
  const first = buffer.processNext();
  assert.deepEqual(await buffer.processNext(), { state: "busy" });
  assert.equal(buffer.enqueue(make("2")).accepted, true);
  release(true);
  assert.deepEqual(await first, { state: "delivered" });
  assert.equal(buffer.status().pending, 1);
});

test("drain after close processes pending events but rejects new ones", async () => {
  const buffer = create();
  buffer.enqueue(make());
  buffer.closeForEnqueue();
  assert.equal(buffer.enqueue(make("2")).accepted, false);
  assert.deepEqual(await buffer.processNext(), { state: "delivered" });
  assert.deepEqual(await buffer.processNext(), { state: "empty" });
  assert.equal(buffer.status().accepting, false);
});

test("rejects noncanonical or duplicate-key payloads before enqueue", () => {
  const buffer = create();
  const duplicate = Buffer.from('{"eventId":"c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1","schemaVersion":1,"count":"private","count":1,"timestamp":"2026-01-01T00:00:00.000Z"}');
  assert.deepEqual(buffer.enqueue(duplicate), { accepted: false, reason: "invalid" });
  assert.deepEqual(buffer.enqueue(Buffer.concat([Buffer.from(" "), make()])), { accepted: false, reason: "invalid" });
  assert.equal(buffer.status().pending, 0);
});
