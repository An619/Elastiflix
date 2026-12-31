import { test } from "node:test";
import assert from "node:assert/strict";
import { localCorsEnabled } from "../src/localCors.js";

process.env.LOCAL = "false";
process.env.PUBLIC_HOST = "example.local";
delete process.env.REDIS_URL; delete process.env.REDIS_HOST;
delete process.env.RABBITMQ_URL; delete process.env.RABBITMQ_HOST;
const {app} = await import("../src/Backend.js");
const {default: request} = await import("supertest");

test("local CORS is enabled only by explicit true or 1", () => {
  for (const value of [undefined, null, "", "0", "false", "no", "off", "unexpected"]) assert.equal(localCorsEnabled(value), false);
  for (const value of ["1", "true", "TRUE", " true "]) assert.equal(localCorsEnabled(value), true);
});

test("LOCAL=false does not reflect a development origin", async () => {
  const res=await request(app).get("/healthz").set("Origin", "http://example.local:3000");
  assert.equal(res.status,200);
  assert.equal(res.headers["access-control-allow-origin"],undefined);
});
