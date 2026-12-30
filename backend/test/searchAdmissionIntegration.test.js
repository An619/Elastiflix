import { test, mock } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";

let onFull, onFollowup;
const full = new Promise(resolve => { onFull = resolve; });
const followupStarted = new Promise(resolve => { onFollowup = resolve; });
const pending = [];
const fakeConnector = {
  onSearch: () => new Promise(resolve => { pending.push(resolve); if (pending.length === 16) onFull(); if (pending.length === 17) onFollowup(); }),
  onAutocomplete: () => new Promise(resolve => { pending.push(resolve); if (pending.length === 16) onFull(); if (pending.length === 17) onFollowup(); }),
};
for (const module of ["SearchConnector", "SemanticConnector", "HybridConnector", "RerankConnector"]) {
  mock.module(`../src/${module}.js`, { defaultExport: fakeConnector });
}
const { app } = await import("../src/Backend.js");

test("all search modes share admission; saturation leaves health available and later work recovers", { timeout: 15000 }, async () => {
  const paths = ["/api/search", "/api/semantic/search", "/api/hybrid/search", "/api/rerank/search", "/api/autocomplete"];
  const jobs = [];
  try {
    for (let i = 0; i < 16; i++) {
      jobs.push(request(app).post(paths[i % paths.length]).send({ state: {}, queryConfig: {} }).then(result => result));
    }
    await full;
    for (const path of paths) {
      const result = await request(app).post(path).send({ state: {}, queryConfig: {} });
      assert.equal(result.status, 503, path);
      assert.deepEqual(result.body, { error: "search_busy" });
      assert.equal(result.headers["retry-after"], "1");
    }
    assert.equal((await request(app).get("/healthz")).status, 200);
  } finally {
    for (const resolve of pending) resolve({ results: [], totalResults: 0 });
    const responses = await Promise.all(jobs);
    for (const response of responses) assert.equal(response.status, 200);
  }
  const followup = request(app).post("/api/search").send({ state: {}, queryConfig: {} }).then(result => result);
  await followupStarted;
  assert.equal(pending.length, 17);
  pending[16]({ results: [], totalResults: 0 });
  assert.equal((await followup).status, 200);
});
