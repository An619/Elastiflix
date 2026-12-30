import { test, mock } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import request from "supertest";

process.env.SEARCH_EVENT_MODE = "archive";
process.env.EVENT_ARCHIVE_BUCKET = "synthetic-bucket";
process.env.EVENT_ARCHIVE_KMS_KEY_ID = "synthetic-key";
process.env.EVENT_ARCHIVE_EXPECTED_BUCKET_OWNER = "123456789012";
process.env.EVENT_ARCHIVE_REGION = "us-east-2";
process.env.RABBITMQ_URL = "amqp://synthetic";
delete process.env.REDIS_URL; delete process.env.REDIS_HOST;
const operations = []; let checked, published;
const queueChecked = new Promise(resolve => {checked = resolve;});
const confirmed = new Promise(resolve => {published = resolve;});
class PutObjectCommand {constructor(input) {this.input = input;}}
class HeadObjectCommand {constructor(input) {this.input = input;}}
class S3Client {async send(command) {operations.push(["archive", command]); return {};}}
mock.module("@aws-sdk/client-s3", {namedExports: {S3Client, PutObjectCommand, HeadObjectCommand}});
class Channel extends EventEmitter {
  async checkQueue(queue) {assert.equal(queue, "search_events_v2"); checked();}
  waitForConfirms() {}
  sendToQueue(queue, body, options, callback) {
    operations.push(["publish", {queue, body: Buffer.from(body), options}]);
    callback(null); published(); return true;
  }
}
const channel = new Channel();
const connection = Object.assign(new EventEmitter(), {async createConfirmChannel() {return channel;}, async close() {}});
mock.module("amqplib", {defaultExport: {connect: async () => connection}});
mock.module("../src/SearchConnector.js", {defaultExport: {onSearch: async () => ({results:[{title:"Synthetic"}],totalResults:1})}});

test("opt-in search remains public and archives before a confirmed versioned publish", {timeout: 5000}, async () => {
  const {app} = await import("../src/Backend.js");
  await queueChecked; await new Promise(resolve => setImmediate(resolve));
  const response = await request(app).post("/api/search").send({state: {searchTerm: "synthetic-private-term"}, queryConfig:{}});
  assert.equal(response.status, 200);
  await confirmed; await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(operations.map(x => x[0]), ["archive", "publish"]);
  const put = operations[0][1].input, delivery = operations[1][1];
  assert.equal(put.IfNoneMatch, "*"); assert.equal(put.ServerSideEncryption, "aws:kms");
  assert.equal(delivery.queue, "search_events_v2"); assert.equal(delivery.options.mandatory, true);
  assert.deepEqual(put.Body, delivery.body);
  assert.doesNotMatch(delivery.body.toString(), /synthetic-private-term/);
  const scrape = await request(app).get("/metrics");
  assert.match(scrape.text, /^elastiflix_archive_event_accepted_total 1$/m);
  assert.match(scrape.text, /^elastiflix_archive_event_dispatched_total 1$/m);
  assert.doesNotMatch(scrape.text, /synthetic-private-term|synthetic-key/);
});
