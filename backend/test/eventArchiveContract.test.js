import { test } from "node:test";
import assert from "node:assert/strict";
import { archiveDelivery } from "../src/eventArchiveContract.js";

const id = "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0cf";
const body = Buffer.from(JSON.stringify({ eventId: id, schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z" }));

// In-memory stand-in only: verifies orchestration, not AWS/RabbitMQ behavior.
function fakeStore() {
  const objects = new Map();
  return {
    objects,
    async putIfAbsent({ key, body: bytes, sha256 }) {
      if (objects.has(key)) return { created: false, sha256: objects.get(key).sha256 };
      objects.set(key, { body: Buffer.from(bytes), sha256 });
      return { created: true };
    },
  };
}

test("archives before acknowledging", async () => {
  const store = fakeStore();
  let acks = 0;
  const result = await archiveDelivery({ body, store, acknowledge: async () => {
    assert.equal(store.objects.size, 1);
    acks++;
  } });
  assert.equal(acks, 1);
  assert.equal(result.duplicate, false);
  assert.deepEqual(store.objects.get(result.key).body, body);
});

test("retries after lost ack use the same object and then acknowledge", async () => {
  const store = fakeStore();
  await assert.rejects(archiveDelivery({ body, store, acknowledge: async () => { throw new Error("connection lost"); } }));
  let acks = 0;
  const result = await archiveDelivery({ body, store, acknowledge: async () => { acks++; } });
  assert.equal(result.duplicate, true);
  assert.equal(store.objects.size, 1);
  assert.equal(acks, 1);
});

test("store failure does not acknowledge", async () => {
  let acks = 0;
  await assert.rejects(archiveDelivery({ body, store: { async putIfAbsent() { throw new Error("unavailable"); } }, acknowledge: async () => { acks++; } }));
  assert.equal(acks, 0);
});

test("same event ID with different bytes fails closed", async () => {
  const store = fakeStore();
  await archiveDelivery({ body, store, acknowledge: async () => {} });
  let acks = 0;
  const altered = Buffer.from(JSON.stringify({ eventId: id, schemaVersion: 1, count: 2, timestamp: "2026-01-01T00:00:00.000Z" }));
  await assert.rejects(archiveDelivery({ body: altered, store, acknowledge: async () => { acks++; } }), /event ID conflict/);
  assert.equal(acks, 0);
  assert.deepEqual([...store.objects.values()][0].body, body);
});

test("ambiguous storage responses never acknowledge", async () => {
  let acks = 0;
  await assert.rejects(archiveDelivery({ body, store: { async putIfAbsent() { return {}; } }, acknowledge: async () => { acks++; } }), /ambiguous/);
  assert.equal(acks, 0);
});

test("rejects invalid JSON, IDs and overlarge payloads without storing", async () => {
  const store = fakeStore();
  let acks = 0;
  for (const invalid of [Buffer.from("not JSON"), Buffer.from('{"eventId":"../other"}'), Buffer.alloc(64 * 1024 + 1), Buffer.alloc(0)]) {
    await assert.rejects(archiveDelivery({ body: invalid, store, acknowledge: async () => { acks++; } }));
  }
  assert.equal(store.objects.size, 0);
  assert.equal(acks, 0);
});


test("rejects raw or extra fields before store and acknowledgement", async () => {
  const store = fakeStore(); let acks = 0;
  const payload = JSON.parse(body.toString()); payload.term = "private synthetic term";
  await assert.rejects(archiveDelivery({ body: Buffer.from(JSON.stringify(payload)), store, acknowledge: async () => { acks++; } }), /schema/);
  assert.equal(store.objects.size, 0); assert.equal(acks, 0);
});

test("rejects duplicate JSON keys and noncanonical payloads before persistence", async () => {
  const store = fakeStore(); let acks = 0;
  const duplicate = Buffer.from(`{"eventId":"${id}","schemaVersion":1,"count":"private synthetic text","count":1,"timestamp":"2026-01-01T00:00:00.000Z"}`);
  const padded = Buffer.from(` ${body.toString()}`);
  for (const candidate of [duplicate, padded]) {
    await assert.rejects(archiveDelivery({ body: candidate, store, acknowledge: async () => { acks++; } }), /noncanonical/);
  }
  assert.equal(store.objects.size, 0); assert.equal(acks, 0);
});
