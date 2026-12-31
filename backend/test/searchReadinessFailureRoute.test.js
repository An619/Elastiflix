import { test, mock } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
process.env.ES_SECURITY_MODE="tls";
delete process.env.REDIS_URL;delete process.env.REDIS_HOST;delete process.env.RABBITMQ_URL;delete process.env.RABBITMQ_HOST;
mock.module("../src/elasticsearchConnectorOptions.js",{namedExports:{elasticsearchConnectorOptions:()=>({apiClient:{async performRequest(){throw Error("private dependency details");}}})}});
for(const name of ["SearchConnector","SemanticConnector","HybridConnector","RerankConnector"]) mock.module(`../src/${name}.js`,{defaultExport:{}});
const {app}=await import("../src/Backend.js");
test("dependency failure makes readiness fail without restarting liveness or exposing errors",async()=>{
  const response=await request(app).get("/readyz");assert.equal(response.status,503);assert.equal(response.text,"NOT READY");
  assert.doesNotMatch(response.text,/private/);assert.equal((await request(app).get("/healthz")).status,200);
});
