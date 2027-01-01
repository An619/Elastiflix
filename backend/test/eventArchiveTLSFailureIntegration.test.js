import {test,mock} from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
process.env.SEARCH_EVENT_MODE="archive";
process.env.EVENT_ARCHIVE_BUCKET="synthetic-bucket";
process.env.EVENT_ARCHIVE_KMS_KEY_ID="synthetic-key";
process.env.EVENT_ARCHIVE_EXPECTED_BUCKET_OWNER="123456789012";
process.env.EVENT_ARCHIVE_REGION="us-east-2";
process.env.EVENT_ARCHIVE_BROKER_TLS="true";
process.env.RABBITMQ_URL="amqp://must-not-use";
delete process.env.REDIS_URL;delete process.env.REDIS_HOST;
let connections=0,configAttempted;const ready=new Promise(resolve=>{configAttempted=resolve;});
class S3Client {async send(){return new Promise(()=>{});}}
class PutObjectCommand {constructor(input){this.input=input;}}
class HeadObjectCommand {constructor(input){this.input=input;}}
mock.module("@aws-sdk/client-s3",{namedExports:{S3Client,PutObjectCommand,HeadObjectCommand}});
mock.module("../src/eventArchiveBrokerTLS.js",{namedExports:{eventArchiveBrokerTLS:()=>{configAttempted();throw Error("private detail");}}});
mock.module("../src/SearchConnector.js",{defaultExport:{onSearch:async()=>({results:[],totalResults:0})}});
mock.module("amqplib",{defaultExport:{connect:async()=>{connections++;throw Error("must not connect");}}});
test("invalid archive TLS config never downgrades; anonymous search continues",{timeout:20000},async()=>{
  const {app}=await import("../src/Backend.js");await ready;await new Promise(resolve=>setImmediate(resolve));
  const response=await request(app).post("/api/search").send({state:{searchTerm:"private-synthetic"},queryConfig:{}});
  assert.equal(response.status,200);assert.equal(connections,0);
  assert.doesNotMatch((await request(app).get("/metrics")).text,/private-synthetic|private detail/);
});
