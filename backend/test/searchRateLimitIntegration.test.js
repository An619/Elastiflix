import {test,mock} from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
import {createSearchRateLimit,searchRateLimitConfig} from "../src/searchRateLimit.js";

// Never connect test traffic to a user's optional services.
delete process.env.REDIS_HOST;
delete process.env.REDIS_URL;
process.env.SEARCH_EVENT_MODE="disabled";
process.env.ES_SECURITY_MODE="legacy";
process.env.SEARCH_RATE_LIMIT_ENABLED="true";
process.env.SEARCH_RATE_LIMIT_PER_SECOND="1";
process.env.SEARCH_RATE_LIMIT_BURST="2";
// Freeze the limiter clock so slow Windows CI cannot refill between requests.
mock.module("../src/searchRateLimit.js",{namedExports:{searchRateLimitConfig,
  createSearchRateLimit:options=>createSearchRateLimit({...options,now:()=>0})}});
const connector={onSearch:async()=>({results:[],totalResults:0}),onAutocomplete:async()=>({autocompletedResults:[]})};
for (const module of ["SearchConnector","SemanticConnector","HybridConnector","RerankConnector"]) {
  mock.module(`../src/${module}.js`,{defaultExport:connector});
}
const {app}=await import("../src/Backend.js");

test("search modes share a bounded budget; health and metrics remain available",{timeout:15000},async()=>{
  assert.equal((await request(app).post("/API/SEARCH/").send({})).status,200);
  assert.equal((await request(app).post("/api/autocomplete").send({})).status,200);
  const limited=await request(app).post("/api/hybrid/search?private=do-not-log").send({});
  assert.equal(limited.status,429);assert.deepEqual(limited.body,{error:"search_rate_limited"});
  assert.equal(limited.headers["retry-after"],"1");assert.equal(limited.headers["cache-control"],"no-store");
  assert.equal((await request(app).get("/healthz")).status,200);
  const metrics=await request(app).get("/metrics");assert.equal(metrics.status,200);
  assert.match(metrics.text,/^elastiflix_search_rate_limited_total 1$/m);
  assert.doesNotMatch(metrics.text,/do-not-log/);
});
