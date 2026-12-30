import { test, mock } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";

process.env.RABBITMQ_URL = "amqp://synthetic-broker:5672";
delete process.env.REDIS_URL;
delete process.env.REDIS_HOST;
let queueReady, queueStarted;
const asserting = new Promise(resolve => { queueStarted = resolve; });
const pending = new Promise(resolve => { queueReady = resolve; });
const listeners = {};
const sent = [];
const channel = {
  on() {},
  assertQueue() { queueStarted(); return pending; },
  sendToQueue(_queue, message) { sent.push(message.toString()); return true; },
};
const connection = {
  on(event, callback) { listeners[event] = callback; },
  async createChannel() { return channel; },
};
mock.module("amqplib", { defaultExport: { connect: async () => connection } });
const connector = { onSearch: async () => ({ results: [{ title: "Synthetic" }], totalResults: 1 }) };
mock.module("../src/SearchConnector.js", { defaultExport: connector });

test("search continues before queue assertion and after broker disconnect", { timeout: 5000 }, async () => {
  const { app } = await import("../src/Backend.js");
  await asserting;
  const payload = { state: { searchTerm: "synthetic-broker-failure" }, queryConfig: {} };
  assert.equal((await request(app).post("/api/search").send(payload)).status, 200);
  assert.equal(sent.length, 0, "an unasserted queue must not receive publishes");
  queueReady({});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal((await request(app).post("/api/search").send(payload)).status, 200);
  assert.equal(sent.length, 1);
  assert.doesNotMatch(sent[0], /synthetic-broker-failure/);
  listeners.close();
  assert.equal((await request(app).post("/api/search").send(payload)).status, 200);
  assert.equal(sent.length, 1, "closed channel is not used");
  const observed = await request(app).get("/metrics");
  assert.match(observed.text, /^elastiflix_legacy_event_channel_ready 0$/m);
  assert.match(observed.text, /^elastiflix_legacy_event_unavailable_total 2$/m);
  assert.match(observed.text, /^elastiflix_legacy_event_attempts_total 1$/m);
  assert.doesNotMatch(observed.text, /synthetic-broker-failure/);
});
