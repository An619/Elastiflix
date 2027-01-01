import {test,mock} from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
import {parseCanonicalSearchEvent} from "../src/searchEventSchema.js";
process.env.SEARCH_EVENT_MODE="archive";
process.env.EVENT_ARCHIVE_BUCKET="synthetic-bucket";
process.env.EVENT_ARCHIVE_KMS_KEY_ID="synthetic-key";
process.env.EVENT_ARCHIVE_EXPECTED_BUCKET_OWNER="123456789012";
process.env.EVENT_ARCHIVE_REGION="us-east-2";
process.env.RABBITMQ_URL="amqp://synthetic";
process.env.REDIS_URL="redis://synthetic";
const events=[],cache=new Map();let runtimeStarted;
const started=new Promise(resolve=>{runtimeStarted=resolve;});
const runtime={start(){runtimeStarted();},enqueue(body){events.push(Buffer.from(body));return {accepted:true};},
  attach(){},detach(){},status(){return {worker:{buffer:{pending:0,failures:0,dispatched:0}}};}};
mock.module("../src/eventArchiveRuntime.js",{namedExports:{createEventArchiveRuntime:()=>runtime,drainEventArchiveRuntime:async()=>({state:"drained"})}});
mock.module("../src/eventBrokerSupervisor.js",{namedExports:{createEventBrokerSupervisor:()=>({start(){},status(){return {active:false,stalled:false,failures:0};}})}});
class S3Client {async send(){return {};}}
class PutObjectCommand {} class HeadObjectCommand {}
mock.module("@aws-sdk/client-s3",{namedExports:{S3Client,PutObjectCommand,HeadObjectCommand}});
const redis={isReady:true,on(){},async connect(){},async get(key){return cache.get(key)??null;},async setEx(key,ttl,value){cache.set(key,value);}};
mock.module("redis",{namedExports:{createClient:()=>redis}});
const connector={async onSearch(state){if(state.searchTerm==="synthetic-fail")throw Error("private");return {results:[{title:"synthetic"}],totalResults:1};},
  async onAutocomplete(){return {results:["synthetic"]};}};
for (const name of ["SearchConnector","RerankConnector","SemanticConnector","HybridConnector"]) {
  mock.module(`../src/${name}.js`,{defaultExport:connector});
}

test("archive mode captures successful search modes and cache hits exactly once without terms",{timeout:5000},async()=>{
  const {app}=await import("../src/Backend.js");await started;
  const query={state:{searchTerm:"synthetic-private"},queryConfig:{}};
  assert.equal((await request(app).post("/api/search").send(query)).status,200);
  assert.equal((await request(app).post("/api/search").send(query)).status,200);
  for (const path of ["/api/rerank/search","/api/semantic/search","/api/hybrid/search"])
    assert.equal((await request(app).post(path).send(query)).status,200);
  assert.equal(events.length,5);assert.equal(cache.size,1);
  assert.equal(new Set(events.map(body=>parseCanonicalSearchEvent(body)?.eventId)).size,5);
  for (const body of events) {
    assert.equal(parseCanonicalSearchEvent(body)?.count,1);
    assert.doesNotMatch(body.toString(),/synthetic-private|synthetic-bucket|synthetic-key/);
  }
  assert.equal((await request(app).post("/api/search").send({state:{searchTerm:"synthetic-fail"},queryConfig:{}})).status,500);
  assert.equal((await request(app).post("/api/search").send({state:{searchTerm:12},queryConfig:{}})).status,400);
  assert.equal((await request(app).post("/api/search").send({state:{searchTerm:""},queryConfig:{}})).status,200);
  assert.equal((await request(app).post("/api/autocomplete").send(query)).status,200);
  assert.equal(events.length,5);
  const scrape=(await request(app).get("/metrics")).text;
  assert.match(scrape,/^elastiflix_archive_event_accepted_total 5$/m);
  assert.doesNotMatch(scrape,/synthetic-private|synthetic-fail/);
});
