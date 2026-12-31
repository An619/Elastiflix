import { test, mock } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
process.env.ES_SECURITY_MODE="tls";
delete process.env.REDIS_URL;delete process.env.REDIS_HOST;delete process.env.RABBITMQ_URL;delete process.env.RABBITMQ_HOST;
let calls=0;
mock.module("../src/elasticsearchConnectorOptions.js",{namedExports:{elasticsearchConnectorOptions:()=>({apiClient:{async performRequest(body){
  calls++;assert.equal(body.size,0);return {timed_out:false,_shards:{failed:0,successful:1},hits:{hits:[]}};
}}})}});
for(const name of ["SearchConnector","SemanticConnector","HybridConnector","RerankConnector"]) {
  mock.module(`../src/${name}.js`,{defaultExport:{}});
}
const {app}=await import("../src/Backend.js");
test("readiness uses the protected search probe while liveness stays independent",async()=>{
  assert.equal((await request(app).get("/healthz")).status,200);assert.equal(calls,0);
  const response=await request(app).get("/readyz");assert.equal(response.status,200);assert.equal(response.text,"READY");assert.equal(calls,1);
});
