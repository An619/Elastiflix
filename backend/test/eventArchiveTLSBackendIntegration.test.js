import {test,mock} from "node:test";
import assert from "node:assert/strict";
import {EventEmitter} from "node:events";
import request from "supertest";
process.env.SEARCH_EVENT_MODE="archive";
process.env.EVENT_ARCHIVE_BUCKET="synthetic-bucket";
process.env.EVENT_ARCHIVE_KMS_KEY_ID="synthetic-key";
process.env.EVENT_ARCHIVE_EXPECTED_BUCKET_OWNER="123456789012";
process.env.EVENT_ARCHIVE_REGION="us-east-2";
process.env.EVENT_ARCHIVE_BROKER_TLS="true";
process.env.RABBITMQ_URL="amqp://must-not-use";
delete process.env.REDIS_URL;delete process.env.REDIS_HOST;
let called,resolveConnect;const connected=new Promise(resolve=>{resolveConnect=resolve;});
class S3Client {async send(){return {};}}
class PutObjectCommand {constructor(input){this.input=input;}}
class HeadObjectCommand {constructor(input){this.input=input;}}
mock.module("@aws-sdk/client-s3",{namedExports:{S3Client,PutObjectCommand,HeadObjectCommand}});
mock.module("../src/eventArchiveBrokerTLS.js",{namedExports:{eventArchiveBrokerTLS:()=>({url:"amqps://synthetic",options:{ca:"synthetic",rejectUnauthorized:true,timeout:10000}})}});
mock.module("../src/SearchConnector.js",{defaultExport:{onSearch:async()=>({results:[],totalResults:0})}});
mock.module("amqplib",{defaultExport:{connect:async(...args)=>{
  called=args;resolveConnect();const channel=Object.assign(new EventEmitter(),{async checkQueue(){},waitForConfirms(){},sendToQueue(){}});
  return Object.assign(new EventEmitter(),{async createConfirmChannel(){return channel;},async close(){}});
}}});
test("archive mode selects verified TLS broker path without affecting anonymous search",{timeout:20000},async()=>{
  const {app}=await import("../src/Backend.js");await connected;
  assert.deepEqual(called,["amqps://synthetic",{ca:"synthetic",rejectUnauthorized:true,timeout:10000}]);
  const response=await request(app).post("/api/search").send({state:{searchTerm:"synthetic-private"},queryConfig:{}});
  assert.equal(response.status,200);
  assert.doesNotMatch((await request(app).get("/metrics")).text,/synthetic-private/);
});
