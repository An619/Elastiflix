import { test } from "node:test";
import assert from "node:assert/strict";
import { createEventDispatchPrototype } from "../src/eventDispatchPrototype.js";
import { replayPendingPrototype } from "../src/eventReplayPrototype.js";

const event = (n) => Buffer.from(JSON.stringify({ eventId: `c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c${n}`, schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z" }));
const makeBuffer = (maxEvents = 5) => createEventDispatchPrototype({ maxEvents, maxBytes: 1024, archive: async () => true, publish: async () => true });
async function* source(items) { for (const item of items) yield item; }

test("replay queues durable copies and only the dispatcher confirms publication", async () => {
  const buffer = makeBuffer();
  assert.deepEqual(await replayPendingPrototype({ source: source([event("1"), event("2")]), buffer, limit: 10 }), { state: "complete", enqueued: 2 });
  assert.equal(buffer.status().delivered, 0);
  await buffer.processNext();
  await buffer.processNext();
  assert.equal(buffer.status().delivered, 2);
});

test("replay stops at bounded queue and does not claim rejected item was sent", async () => {
  const buffer = makeBuffer(1);
  assert.deepEqual(await replayPendingPrototype({ source: source([event("1"), event("2")]), buffer, limit: 10 }), { state: "stopped", reason: "full", enqueued: 1 });
  assert.equal(buffer.status().pending, 1);
  assert.equal(buffer.status().delivered, 0);
  assert.equal(buffer.status().degraded, true);
});

test("limit stops replay before unbounded enqueue", async () => {
  const buffer = makeBuffer();
  assert.deepEqual(await replayPendingPrototype({ source: source([event("1"), event("2")]), buffer, limit: 1 }), { state: "limit", enqueued: 1 });
  assert.equal(buffer.status().pending, 1);
});

test("source failure propagates and queued item is not marked delivered", async () => {
  const buffer = makeBuffer();
  async function* broken() { yield event("1"); throw new Error("source unavailable"); }
  await assert.rejects(replayPendingPrototype({ source: broken(), buffer, limit: 10 }), /source unavailable/);
  assert.equal(buffer.status().pending, 1);
  assert.equal(buffer.status().delivered, 0);
});
