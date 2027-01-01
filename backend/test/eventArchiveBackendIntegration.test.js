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
const operations = []; let checked, published, rechecked, republished;
const queueChecked = new Promise(resolve => {checked = resolve;});
const confirmed = new Promise(resolve => {published = resolve;});
const queueRechecked = new Promise(resolve => {rechecked = resolve;});
const reconfirmed = new Promise(resolve => {republished = resolve;});
class PutObjectCommand {constructor(input) {this.input = input;}}
class HeadObjectCommand {constructor(input) {this.input = input;}}
let s3Options;
class S3Client {
  constructor(options) {s3Options = options;}
  async send(command) {operations.push(["archive", command]); return {};}
}
mock.module("@aws-sdk/client-s3", {namedExports: {S3Client, PutObjectCommand, HeadObjectCommand}});
class Channel extends EventEmitter {
  constructor(number) {super(); this.number = number;}
  async checkQueue(queue) {assert.equal(queue, "search_events_v2"); (this.number === 0 ? checked : rechecked)();}
  waitForConfirms() {}
  sendToQueue(queue, body, options, callback) {
    operations.push(["publish", {queue, body: Buffer.from(body), options}]);
    callback(null); (this.number === 0 ? published : republished)(); return true;
  }
}
const connections = [];
mock.module("amqplib", {defaultExport: {connect: async () => {
  const number = connections.length, channel = new Channel(number);
  const connection = Object.assign(new EventEmitter(), {async createConfirmChannel() {return channel;}, async close() {}});
  connections.push(connection); return connection;
}}});
mock.module("../src/SearchConnector.js", {defaultExport: {onSearch: async () => ({results:[{title:"Synthetic"}],totalResults:1})}});

test("opt-in search remains public and archives before a confirmed versioned publish", {timeout: 20000}, async () => {
  const {app} = await import("../src/Backend.js");
  await queueChecked; await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(s3Options, {region: "us-east-2", maxAttempts: 2, ignoreConfiguredEndpointUrls: true,
    requestHandler: {connectionTimeout: 5000, requestTimeout: 15000, socketTimeout: 15000, throwOnRequestTimeout: true}});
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

test("archive mode reconnects after broker closure and dispatches later searches", {timeout: 20000}, async () => {
  const {app} = await import("../src/Backend.js");
  connections[0].emit("close");
  await queueRechecked; await new Promise(resolve => setImmediate(resolve));
  const response = await request(app).post("/api/search").send({state: {searchTerm: "synthetic-reconnect-private"}, queryConfig:{}});
  assert.equal(response.status, 200);
  await reconfirmed; await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(operations.map(x => x[0]), ["archive", "publish", "archive", "publish"]);
  const scrape = await request(app).get("/metrics");
  assert.match(scrape.text, /^elastiflix_archive_broker_connected 1$/m);
  assert.match(scrape.text, /^elastiflix_archive_broker_failures_total 1$/m);
  assert.match(scrape.text, /^elastiflix_archive_event_dispatched_total 2$/m);
  assert.doesNotMatch(scrape.text, /synthetic-reconnect-private/);
});
