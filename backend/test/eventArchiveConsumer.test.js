import { test } from "node:test";
import assert from "node:assert/strict";
import { createEventArchiveConsumer } from "../src/eventArchiveConsumer.js";
const id = "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1";
const event = count => Buffer.from(JSON.stringify({eventId: id, schemaVersion: 1, count, timestamp: "2026-01-01T00:00:00.000Z"}));
function fakeStore() {
  const objects = new Map();
  return {objects, async putIfAbsent({key, sha256, body}) {
    if (objects.has(key)) return {created: false, sha256: objects.get(key).sha256};
    objects.set(key, {sha256, body: Buffer.from(body)}); return {created: true};
  }};
}
function fakeChannel(contents, onAck = () => {}) {
  const calls = [], messages = contents.map(content => ({content}));
  return {calls, async get(queue, options) {calls.push(["get", queue, options]); return messages.shift() ?? false;},
    ack(message) {calls.push(["ack", message]); return onAck(message);}};
}

test("archives before manually acknowledging and safely handles a duplicate redelivery", async () => {
  const store = fakeStore();
  const channel = fakeChannel([event(1), event(1)], () => assert.equal(store.objects.size, 1));
  const worker = createEventArchiveConsumer({channel, store});
  assert.deepEqual(await worker.step(), {state: "archived", duplicate: false});
  assert.deepEqual(await worker.step(), {state: "archived", duplicate: true});
  assert.deepEqual(await worker.step(), {state: "empty"});
  assert.deepEqual(channel.calls[0], ["get", "search_events_v2", {noAck: false}]);
  assert.equal(channel.calls.filter(x => x[0] === "ack").length, 2);
  assert.equal(worker.status().archived, 2); assert.equal(worker.status().duplicates, 1);
});

test("conflicting or invalid payloads halt without acknowledgement", async () => {
  const store = fakeStore(), channel = fakeChannel([event(1), event(2)]);
  const worker = createEventArchiveConsumer({channel, store});
  await worker.step();
  assert.deepEqual(await worker.step(), {state: "halted", phase: "archive"});
  assert.equal(channel.calls.filter(x => x[0] === "ack").length, 1);
  assert.deepEqual(await worker.step(), {state: "halted"});
  assert.equal(channel.calls.filter(x => x[0] === "get").length, 2);
  const malformedChannel = fakeChannel([Buffer.from('{"term":"private"}')]);
  const malformed = createEventArchiveConsumer({channel: malformedChannel, store});
  assert.equal((await malformed.step()).phase, "archive");
  assert.equal(malformedChannel.calls.filter(x => x[0] === "ack").length, 0);
  assert.doesNotMatch(JSON.stringify(malformed.status()), /private/);
});

test("archive or ack failure halts; retry on a fresh consumer can deduplicate an ambiguous ack", async () => {
  const store = fakeStore(), channel = fakeChannel([event(1)], () => {throw Error("private");});
  const worker = createEventArchiveConsumer({channel, store});
  assert.deepEqual(await worker.step(), {state: "halted", phase: "ack"});
  assert.equal(store.objects.size, 1);
  const retry = createEventArchiveConsumer({channel: fakeChannel([event(1)]), store});
  assert.deepEqual(await retry.step(), {state: "archived", duplicate: true});
  const noStore = createEventArchiveConsumer({channel: fakeChannel([event(1)]), store: {async putIfAbsent() {throw Error("private");}}});
  assert.deepEqual(await noStore.step(), {state: "halted", phase: "archive"});
  assert.doesNotMatch(JSON.stringify(noStore.status()), /private/);
});

test("single flight and stop leave already acquired work visible until it settles", async () => {
  let release; const store = fakeStore();
  const channel = {get: () => new Promise(r => {release = r;}), ack() {}};
  const worker = createEventArchiveConsumer({channel, store});
  const pending = worker.step();
  assert.deepEqual(await worker.step(), {state: "busy"});
  assert.equal(worker.stop().inFlight, true);
  release({content: event(1)});
  assert.equal((await pending).state, "archived");
  assert.equal(worker.status().inFlight, false);
  assert.equal((await worker.step()).state, "stopped");
});

test("broker failures and invalid configuration fail closed", async () => {
  assert.throws(() => createEventArchiveConsumer({channel: {}, store: fakeStore()}));
  assert.throws(() => createEventArchiveConsumer({channel: fakeChannel([]), store: fakeStore(), queue: "search_events"}));
  const broken = createEventArchiveConsumer({channel: {async get() {throw Error("private");}, ack() {}}, store: fakeStore()});
  assert.deepEqual(await broken.step(), {state: "halted", phase: "broker_get"});
  assert.doesNotMatch(JSON.stringify(broken.status()), /private/);
  const invalid = createEventArchiveConsumer({channel: {async get() {return {};}, ack() {}}, store: fakeStore()});
  assert.equal((await invalid.step()).phase, "invalid_delivery");
});
