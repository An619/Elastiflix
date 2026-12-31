import { test } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
delete process.env.ES_SECURITY_MODE;
delete process.env.REDIS_URL;delete process.env.REDIS_HOST;delete process.env.RABBITMQ_URL;delete process.env.RABBITMQ_HOST;
const {app}=await import("../src/Backend.js");
test("legacy mode never claims verified TLS readiness",async()=>{
  assert.equal((await request(app).get("/readyz")).status,503);
  assert.equal((await request(app).get("/healthz")).status,200);
});
