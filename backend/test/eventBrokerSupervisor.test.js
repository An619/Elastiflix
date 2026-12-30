import { test } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { createEventBrokerSupervisor } from "../src/eventBrokerSupervisor.js";
const flush = () => new Promise(resolve => setImmediate(resolve));
function clock() {
  let time = 0, next = 0; const jobs = new Map();
  return {setTimer(fn, delay) {let id = ++next; jobs.set(id,{fn,delay}); return id;}, clearTimer(id) {jobs.delete(id);}, now: () => time,
    delays: () => [...jobs.values()].map(x => x.delay), advance(ms) {time += ms;},
    async run() {assert.equal(jobs.size, 1); let [id, job] = jobs.entries().next().value; jobs.delete(id); time += job.delay; job.fn(); await flush();}};
}
function broker() {
  const channel = Object.assign(new EventEmitter(), {async checkQueue(queue) {assert.equal(queue, "search_events_v2");}});
  const connection = Object.assign(new EventEmitter(), {async createConfirmChannel() {return channel;}, async close() {this.emit("close");}});
  return {channel, connection};
}

test("retries connection failures with backoff, attaches once, and reconnects after channel loss", async () => {
  const c = clock(), first = broker(), second = broker(); let tries = 0; const attached = [], detached = [];
  const supervisor = createEventBrokerSupervisor({connect: async () => {tries++; if (tries < 3) throw Error("private"); return tries === 3 ? first.connection : second.connection;},
    attach: ch => attached.push(ch), detach: ch => detached.push(ch), retryMs: 5, maxRetryMs: 10, ...c});
  supervisor.start(); await c.run(); assert.deepEqual(c.delays(), [5]);
  await c.run(); assert.deepEqual(c.delays(), [10]); await c.run();
  assert.equal(supervisor.status().active, true); assert.deepEqual(attached, [first.channel]);
  first.channel.emit("error", Error("private")); first.channel.emit("close"); await flush();
  assert.deepEqual(detached, [first.channel]); assert.deepEqual(c.delays(), [5]);
  await c.run(); assert.deepEqual(attached, [first.channel, second.channel]);
  assert.equal(supervisor.status().active, true);
  assert.doesNotMatch(JSON.stringify(supervisor.status()), /private/);
  supervisor.stop(); await flush(); assert.deepEqual(detached, [first.channel, second.channel]);
});

test("hung connection or close stays single-flight and is reported stalled", async () => {
  const c = clock(); let attempts = 0;
  const supervisor = createEventBrokerSupervisor({connect: () => {attempts++; return new Promise(() => {});}, attach() {}, detach() {}, stalledMs: 10, ...c});
  supervisor.start(); await c.run(); c.advance(10);
  assert.equal(supervisor.status().stalled, true); assert.equal(attempts, 1); assert.deepEqual(c.delays(), []);
  supervisor.stop(); assert.equal(supervisor.status().connecting, true);
  const c2 = clock(), b = broker();
  b.connection.close = () => new Promise(() => {});
  const other = createEventBrokerSupervisor({connect: async () => b.connection, attach() {}, detach() {}, stalledMs: 10, ...c2});
  other.start(); await c2.run(); b.channel.emit("close"); await flush(); c2.advance(10);
  assert.equal(other.status().closing, true); assert.equal(other.status().stalled, true); assert.deepEqual(c2.delays(), []);
  other.stop();
});

test("stop during a pending connect closes late connection and never attaches", async () => {
  const c = clock(), b = broker(); let release, attached = 0, closed = 0;
  b.connection.close = async () => {closed++;};
  const supervisor = createEventBrokerSupervisor({connect: () => new Promise(r => {release = r;}), attach() {attached++;}, detach() {}, ...c});
  supervisor.start(); await c.run(); supervisor.stop(); release(b.connection); await flush();
  assert.equal(attached, 0); assert.equal(closed, 1); assert.deepEqual(c.delays(), []);
  assert.throws(() => supervisor.start(), /cannot restart/);
});

test("failed queue check closes connection and retries without changing queue", async () => {
  const c = clock(), b = broker(); let closed = 0;
  b.channel.checkQueue = async () => {throw Error("private");};
  b.connection.close = async () => {closed++;};
  const supervisor = createEventBrokerSupervisor({connect: async () => b.connection, attach() {assert.fail();}, detach() {}, retryMs: 5, ...c});
  supervisor.start(); await c.run(); assert.equal(closed, 1); assert.deepEqual(c.delays(), [5]); supervisor.stop();
});

test("close during attach detaches before any retry", async () => {
  const c = clock(), b = broker(); let detached = 0;
  const supervisor = createEventBrokerSupervisor({connect: async () => b.connection,
    attach() {b.channel.emit("close");}, detach() {detached++;}, retryMs: 5, ...c});
  supervisor.start(); await c.run(); assert.equal(detached, 1); assert.equal(supervisor.status().active, false);
  assert.deepEqual(c.delays(), [5]); supervisor.stop();
});
