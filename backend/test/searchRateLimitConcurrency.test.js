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
process.env.SEARCH_RATE_LIMIT_BURST="10";
mock.module("../src/searchRateLimit.js",{namedExports:{searchRateLimitConfig,
  createSearchRateLimit:options=>createSearchRateLimit({...options,now:()=>0})}});
let ready;
const allStarted = new Promise(resolve=>{ready=resolve;});
const pending=[];
const connector={onSearch:()=>new Promise(resolve=>{pending.push(resolve);if(pending.length===10) ready();}),
  onAutocomplete:async()=>({autocompletedResults:[]})};
for (const module of ["SearchConnector","SemanticConnector","HybridConnector","RerankConnector"]) {
  mock.module(`../src/${module}.js`,{defaultExport:connector});
}
const {app}=await import("../src/Backend.js");

test("synthetic ten-request burst admits all ten and rejects the next search",{timeout:20000},async()=>{
  const jobs=[];
  try {
    for(let i=0;i<10;i++) jobs.push(request(app).post("/api/search").send({state:{},queryConfig:{}}).then(result=>result));
    await allStarted;
    const rejected=await request(app).post("/api/search").send({state:{},queryConfig:{}});
    assert.equal(rejected.status,429);
    assert.equal((await request(app).get("/healthz")).status,200);
  } finally {
    for(const resolve of pending) resolve({results:[],totalResults:0});
    const responses=await Promise.all(jobs);
    assert.equal(responses.length,10);
    for(const response of responses) assert.equal(response.status,200);
  }
});
