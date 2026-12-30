import { test, mock } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
process.env.SEARCH_EVENT_MODE = "archive";
process.env.EVENT_ARCHIVE_BUCKET = "synthetic-bucket";
process.env.EVENT_ARCHIVE_KMS_KEY_ID = "synthetic-key";
process.env.EVENT_ARCHIVE_EXPECTED_BUCKET_OWNER = "123456789012";
process.env.EVENT_ARCHIVE_REGION = "us-east-2";
process.env.RABBITMQ_URL = "amqp://synthetic";
delete process.env.REDIS_URL; delete process.env.REDIS_HOST;
let storageStarted, brokerStarted; const began = new Promise(resolve => {storageStarted = resolve;});
const brokerPending = new Promise(resolve => {brokerStarted = resolve;});
class PutObjectCommand {constructor(input) {this.input = input;}}
class HeadObjectCommand {constructor(input) {this.input = input;}}
class S3Client {async send() {storageStarted(); return new Promise(() => {});}}
mock.module("@aws-sdk/client-s3", {namedExports: {S3Client, PutObjectCommand, HeadObjectCommand}});
mock.module("amqplib", {defaultExport: {connect: () => {brokerStarted(); return new Promise(() => {});}}});
mock.module("../src/SearchConnector.js", {defaultExport: {onSearch: async () => ({results:[],totalResults:0})}});

test("hung archive and broker do not block search; bounded buffer reports rejected events", {timeout: 15000}, async () => {
  const {app} = await import("../src/Backend.js");
  // Allow the asynchronously initialized runtime to be ready, without waiting
  // for the intentionally hung broker handshake.
  await brokerPending;
  const payload = {state:{searchTerm:"synthetic-private-overflow"}, queryConfig:{}};
  assert.equal((await request(app).post("/api/search").send(payload)).status, 200);
  await began;
  for (let i = 0; i < 256; i++) assert.equal((await request(app).post("/api/search").send(payload)).status, 200);
  const scrape = await request(app).get("/metrics");
  assert.match(scrape.text, /^elastiflix_archive_event_accepted_total 256$/m);
  assert.match(scrape.text, /^elastiflix_archive_event_rejected_total 1$/m);
  assert.match(scrape.text, /^elastiflix_archive_event_pending 256$/m);
  assert.doesNotMatch(scrape.text, /synthetic-private-overflow|synthetic-key/);
});
