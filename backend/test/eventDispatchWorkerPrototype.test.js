import { test } from "node:test";
import assert from "node:assert/strict";
import { createEventDispatchPrototype } from "../src/eventDispatchPrototype.js";
import { createEventDispatchWorkerPrototype } from "../src/eventDispatchWorkerPrototype.js";
import { archiveDelivery } from "../src/eventArchiveContract.js";

const event = n => Buffer.from(JSON.stringify({ eventId: `c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c${n}`,
  schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z" }));
const flush = () => new Promise(resolve => setImmediate(resolve));

function fakeClock() {
  let current = 0, id = 0;
  const jobs = new Map();
  return {
    now: () => current,
    setTimer: (fn, delay) => { const token = ++id; jobs.set(token, { fn, delay }); return token; },
    clearTimer: token => jobs.delete(token),
    delays: () => [...jobs.values()].map(job => job.delay),
    elapse: ms => { current += ms; },
    run: async () => {
      assert.equal(jobs.size, 1, "exactly one timer expected");
      const [token, job] = jobs.entries().next().value;
      jobs.delete(token);
      current += job.delay;
      job.fn();
      await flush();
    },
  };
}

function fixture({ archive = async () => true, publish = async () => true, ...options } = {}) {
  const clock = fakeClock();
  const buffer = createEventDispatchPrototype({ maxEvents: 2, maxBytes: 1024, archive, publish });
  const worker = createEventDispatchWorkerPrototype({ buffer, retryMs: 10, maxRetryMs: 20, stalledMs: 50, ...clock, ...options });
  return { clock, buffer, worker };
}

test("enqueue is nonblocking; retries use capped backoff and retain original bytes", async () => {
  const seen = [];
  let tries = 0;
  const { clock, worker } = fixture({
    archive: async body => { seen.push(["archive", body.toString()]); return ++tries >= 3; },
    publish: async body => { seen.push(["publish", body.toString()]); return true; },
  });
  worker.start();
  const original = event("1");
  const saved = original.toString();
  assert.equal(worker.enqueue(original).accepted, true);
  original.fill(0);
  assert.equal(seen.length, 0, "no archive or publish on the enqueue path");
  assert.deepEqual(clock.delays(), [0]);
  await clock.run();
  assert.deepEqual(clock.delays(), [10]);
  assert.equal(worker.status().lastFailurePhase, "archive");
  await clock.run();
  assert.deepEqual(clock.delays(), [20]);
  await clock.run();
  assert.deepEqual(seen.map(x => x[0]), ["archive", "archive", "archive", "publish"]);
  assert.ok(seen.every(x => x[1] === saved));
  assert.equal(worker.status().buffer.pending, 0);
  assert.equal(worker.status().consecutiveFailures, 0);
  await clock.run(); // empty check, then no polling
  assert.deepEqual(clock.delays(), []);
});

test("failed publish retries without repeating the confirmed archive", async () => {
  let archives = 0, publishes = 0;
  const { clock, worker } = fixture({ archive: async () => { archives++; return true; },
    publish: async () => { publishes++; if (publishes === 1) throw new Error("private detail"); return true; } });
  worker.start();
  worker.enqueue(event("1"));
  await clock.run();
  assert.equal(worker.status().lastFailurePhase, "publish");
  assert.equal(worker.status().buffer.awaitingPublish, 1);
  await clock.run();
  assert.equal(archives, 1);
  assert.equal(publishes, 2);
  assert.equal(worker.status().buffer.pending, 0);
  assert.doesNotMatch(JSON.stringify(worker.status()), /private detail/);
});

test("hung attempt is observable and remains single-flight even after stop", async () => {
  let release, attempts = 0;
  const { clock, worker } = fixture({ archive: () => { attempts++; return new Promise(resolve => { release = resolve; }); } });
  worker.start();
  worker.enqueue(event("1"));
  await clock.run();
  assert.equal(worker.status().inFlight, true);
  clock.elapse(50);
  assert.equal(worker.status().stalled, true);
  assert.equal(worker.enqueue(event("2")).accepted, true);
  assert.deepEqual(clock.delays(), []);
  const stopped = worker.stop();
  assert.equal(stopped.stopped, true);
  assert.equal(stopped.inFlight, true);
  assert.equal(stopped.buffer.pending, 2);
  assert.deepEqual(worker.enqueue(event("3")), { accepted: false, reason: "closed" });
  release(false);
  await flush();
  assert.equal(attempts, 1);
  assert.equal(worker.status().buffer.pending, 2);
  assert.deepEqual(clock.delays(), []);
  assert.throws(() => worker.start(), /cannot restart/);
});

test("stop cancels retries without pretending pending events were drained", async () => {
  const { clock, worker } = fixture({ archive: async () => false });
  worker.start();
  worker.enqueue(event("1"));
  await clock.run();
  assert.deepEqual(clock.delays(), [10]);
  const state = worker.stop();
  assert.equal(state.buffer.pending, 1);
  assert.equal(state.buffer.awaitingArchive, 1);
  assert.deepEqual(clock.delays(), []);
  assert.equal(worker.stop().buffer.pending, 1);
});

test("enqueue during an asynchronous empty result is not stranded", async () => {
  const clock = fakeClock();
  let release, pending = 0, calls = 0;
  const buffer = {
    enqueue() { pending++; return { accepted: true }; },
    processNext() { calls++; if (calls === 1) return new Promise(resolve => { release = resolve; }); pending--; return Promise.resolve({ state: "delivered" }); },
    status() { return { pending }; },
    closeForEnqueue() {},
  };
  const worker = createEventDispatchWorkerPrototype({ buffer, ...clock });
  worker.start();
  await clock.run();
  worker.enqueue(Buffer.from("synthetic"));
  release({ state: "empty" });
  await flush();
  assert.deepEqual(clock.delays(), [0]);
  await clock.run();
  assert.equal(pending, 0);
});

test("archive contract and worker permit duplicate-safe synthetic recovery without claiming a durable checkpoint", async () => {
  const saved = new Map();
  let creates = 0, duplicates = 0, acknowledgements = 0, publications = 0;
  const store = { async putIfAbsent({ key, sha256 }) {
    if (saved.has(key)) { duplicates++; return { created: false, sha256: saved.get(key) }; }
    saved.set(key, sha256); creates++; return { created: true };
  } };
  const archive = async body => {
    await archiveDelivery({ body, store, acknowledge: async () => { acknowledgements++; } });
    return true;
  };
  const first = fixture({ archive, publish: async () => false });
  first.worker.start();
  first.worker.enqueue(event("1"));
  await first.clock.run();
  assert.equal(first.worker.status().buffer.awaitingPublish, 1);
  assert.equal(saved.size, 1);
  first.worker.stop(); // volatile pending state must not be described as durable
  const restarted = fixture({ archive, publish: async () => { publications++; return true; } });
  restarted.worker.start();
  // Explicitly inject the same saved synthetic payload; no real source/listing
  // or durable publication checkpoint exists in this prototype.
  restarted.worker.enqueue(event("1"));
  await restarted.clock.run();
  assert.equal(creates, 1);
  assert.equal(duplicates, 1);
  assert.equal(acknowledgements, 2);
  assert.equal(publications, 1);
  assert.equal(restarted.worker.status().buffer.pending, 0);
});

test("status strips arbitrary injected fields and hides errors", async () => {
  const clock = fakeClock();
  const buffer = { enqueue: () => ({ accepted: true }), processNext: async () => { throw new Error("synthetic-private-error"); },
    status: () => ({ pending: 1, privateField: "synthetic-private-payload", rejected: "synthetic-private" }), closeForEnqueue() {} };
  const worker = createEventDispatchWorkerPrototype({ buffer, ...clock });
  worker.start();
  await clock.run();
  assert.equal(worker.status().lastFailurePhase, "worker");
  assert.equal(worker.status().buffer.rejected, null);
  assert.doesNotMatch(JSON.stringify(worker.status()), /synthetic-private/);
  worker.stop();
  assert.deepEqual(worker.enqueue(Buffer.from("anything")), { accepted: false, reason: "closed" });
  assert.equal(worker.status().closedRejections, 1);
});

test("full buffer rejects new events visibly while queued work remains bounded", async () => {
  const { clock, worker } = fixture();
  assert.equal(worker.enqueue(event("1")).accepted, true);
  assert.equal(worker.enqueue(event("2")).accepted, true);
  assert.deepEqual(worker.enqueue(event("3")), { accepted: false, reason: "full" });
  assert.equal(worker.status().buffer.pending, 2);
  assert.equal(worker.status().buffer.rejected, 1);
  assert.equal(worker.status().buffer.degraded, true);
  assert.deepEqual(clock.delays(), []);
  worker.start();
  await clock.run();
  await clock.run();
  assert.equal(worker.status().buffer.pending, 0);
  assert.equal(worker.status().buffer.degraded, true, "past rejection remains visible");
  worker.stop();
});

test("an unavailable buffer status retries without exposing adapter errors", async () => {
  const clock = fakeClock();
  const buffer = { enqueue: () => ({ accepted: true }), processNext: async () => ({ state: "empty" }),
    status: () => { throw new Error("synthetic-private"); }, closeForEnqueue() {} };
  const worker = createEventDispatchWorkerPrototype({ buffer, retryMs: 10, maxRetryMs: 20, ...clock });
  worker.start();
  await clock.run();
  assert.deepEqual(clock.delays(), [10]);
  assert.equal(worker.status().buffer, null);
  assert.equal(worker.status().lastFailurePhase, "worker");
  assert.doesNotMatch(JSON.stringify(worker.status()), /synthetic-private/);
  worker.stop();
});

test("invalid configuration fails before any adapter work", () => {
  const buffer = createEventDispatchPrototype({ maxEvents: 1, maxBytes: 1024, archive: async () => true, publish: async () => true });
  for (const options of [{ retryMs: 0 }, { retryMs: 2, maxRetryMs: 1 }, { stalledMs: 0 }, { maxRetryMs: 3600001 }]) {
    assert.throws(() => createEventDispatchWorkerPrototype({ buffer, ...options }), /invalid dispatch worker configuration/);
  }
});

test("beginDrain refuses new events while retrying and reports only locally drained work", async () => {
  let available = false;
  const {clock, worker} = fixture({archive: async () => available});
  assert.throws(() => worker.beginDrain(), /running/);
  worker.start(); worker.enqueue(event("1"));
  assert.equal(worker.beginDrain().bufferDrained, false);
  assert.deepEqual(worker.enqueue(event("2")), {accepted: false, reason: "closed"});
  await clock.run();
  assert.equal(worker.status().lastFailurePhase, "archive");
  assert.equal(worker.status().bufferDrained, false);
  available = true; await clock.run();
  assert.equal(worker.status().bufferDrained, true);
  assert.equal(worker.status().buffer.degraded, true, "earlier failures remain visible");
  assert.equal(worker.status().closedRejections, 1);
  assert.equal(worker.beginDrain().bufferDrained, true);
  assert.equal(worker.stop().bufferDrained, false);
});

test("drain remains false for a stalled operation and unknown buffer status", async () => {
  let release;
  const {clock, worker} = fixture({archive: () => new Promise(resolve => {release = resolve;})});
  worker.start(); worker.enqueue(event("1")); await clock.run();
  worker.beginDrain(); clock.elapse(50);
  assert.equal(worker.status().stalled, true);
  assert.equal(worker.status().bufferDrained, false);
  release(true); await flush();
  assert.equal(worker.status().bufferDrained, true);
  worker.stop();
  const c = fakeClock();
  const unknown = createEventDispatchWorkerPrototype({buffer: {enqueue() {}, processNext() {}, closeForEnqueue() {}, status() {throw Error("private");}}, ...c});
  unknown.start();
  assert.equal(unknown.beginDrain().bufferDrained, false);
  assert.doesNotMatch(JSON.stringify(unknown.status()), /private/);
  unknown.stop();
});
