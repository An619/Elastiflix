import { test, mock } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";

process.env.REDIS_URL = "redis://synthetic-cache:6379";
process.env.RABBITMQ_URL = "amqp://synthetic-broker:5672";
let resolveGet, getCalls = 0, writes = 0, redisOptions;
const never = new Promise(() => {});
const fakeCache = {
  isReady: false,
  on() {},
  connect() { return never; },
  get() { getCalls++; return new Promise(resolve => { resolveGet = resolve; }); },
  setEx() { writes++; return Promise.resolve(); },
  info() { return Promise.resolve("ok"); },
};
mock.module("redis", { namedExports: { createClient: options => { redisOptions = options; return fakeCache; } } });
mock.module("amqplib", { defaultExport: { connect: () => never } });
const connector = { onSearch: async () => ({ results: [{ title: "Synthetic" }], totalResults: 1 }), onAutocomplete: async () => ({ results: [] }) };
for (const name of ["SearchConnector", "SemanticConnector", "HybridConnector", "RerankConnector"]) {
  mock.module(`../src/${name}.js`, { defaultExport: connector });
}

test("stalled dependency handshakes and a hung cache do not block search", { timeout: 5000 }, async () => {
  const { app } = await import("../src/Backend.js");
  assert.equal(redisOptions.disableOfflineQueue, true);
  assert.equal((await request(app).get("/healthz")).status, 200);
  const payload = { state: { searchTerm: "synthetic-optional-test" }, queryConfig: {} };
  assert.equal((await request(app).post("/api/search").send(payload)).status, 200);
  fakeCache.isReady = true;
  const first = await request(app).post("/api/search").send(payload);
  assert.equal(first.status, 200);
  assert.equal(getCalls, 1);
  assert.equal((await request(app).post("/api/search").send(payload)).status, 200);
  assert.equal(getCalls, 1, "a stalled read retains the one cache slot");
  assert.equal(writes, 0, "writes cannot accumulate behind a stalled read");
  const metrics = await request(app).get("/metrics");
  assert.equal(metrics.status, 200);
  assert.match(metrics.text, /^elastiflix_redis_up 0$/m);
  resolveGet(null);
  await new Promise(resolve => setImmediate(resolve));
  const result = await request(app).get("/metrics");
  assert.match(result.text, /^elastiflix_redis_up 1$/m);
});
