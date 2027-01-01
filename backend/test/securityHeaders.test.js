import { test } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
import { app } from "../src/Backend.js";

function secure(res, api) {
  assert.equal(res.headers["x-powered-by"], undefined);
  assert.equal(res.headers["x-content-type-options"], "nosniff");
  assert.equal(res.headers["x-frame-options"], "DENY");
  assert.equal(res.headers["referrer-policy"], "no-referrer");
  if (api) assert.equal(res.headers["cache-control"], "no-store");
}

test("security headers cover health, missing API routes, preflight and JSON errors", async () => {
  let res = await request(app).get("/healthz");
  assert.equal(res.status, 200); secure(res, false);
  res = await request(app).get("/api/not-a-route");
  assert.equal(res.status, 404); secure(res, true);
  res = await request(app).post("/API/SEARCH").send({state: {searchTerm: "x".repeat(257)}});
  assert.equal(res.status, 400); secure(res, true);
  res = await request(app).options("/api/search");
  secure(res, true);
  res = await request(app).post("/api/search").set("content-type", "application/json").send('{"bad":');
  assert.equal(res.status, 400); secure(res, true);
  res = await request(app).post("/api/search").send({state: {searchTerm: "x".repeat(33000)}});
  assert.equal(res.status, 413); secure(res, true);
});
