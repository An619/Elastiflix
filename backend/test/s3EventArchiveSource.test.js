import { test } from "node:test";
import assert from "node:assert/strict";
import { Readable } from "node:stream";
import { createS3EventArchiveSource } from "../src/s3EventArchiveSource.js";
import { createEventArchiveReconciler } from "../src/eventArchiveReconciler.js";
class List {constructor(input) {this.input = input;}}
class Get {constructor(input) {this.input = input;}}
const id = "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1";
const key = `search-events/v1/${id}.json`;
const body = Buffer.from(JSON.stringify({eventId: id, schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z"}));
const options = client => ({client, ListObjectsV2Command: List, GetObjectCommand: Get, bucket: "synthetic", expectedBucketOwner: "123456789012"});
const collect = async iterable => {const result = []; for await (const item of iterable) result.push(item); return result;};

test("full scans paginate with expected owner and bounded object streams", async () => {
  const calls = [];
  const client = {async send(cmd) {
    calls.push(cmd);
    if (cmd instanceof Get) return {ContentLength: body.length, Body: Readable.from([body.subarray(0, 4), body.subarray(4)])};
    return cmd.input.ContinuationToken ? {IsTruncated: false, Contents: [{Key: key}]} : {IsTruncated: true, NextContinuationToken: "next"};
  }};
  const source = createS3EventArchiveSource(options(client));
  assert.deepEqual(await collect(source), [{key, body}]);
  assert.equal(calls[0].input.Prefix, "search-events/v1/");
  assert.equal(calls[1].input.ContinuationToken, "next");
  assert.ok(calls.every(cmd => cmd.input.ExpectedBucketOwner === "123456789012"));
  await collect(source); assert.equal(calls.length, 6);
});

test("repeated continuation, malformed pages, foreign keys and page limit fail closed", async () => {
  for (const page of [{}, {IsTruncated: "yes"}, {IsTruncated: true}, {IsTruncated: false, Contents: [{Key: "other/private"}]}]) {
    const source = createS3EventArchiveSource(options({async send() {return page;}}));
    await assert.rejects(collect(source));
  }
  const repeated = createS3EventArchiveSource(options({async send() {return {IsTruncated: true, NextContinuationToken: "same"};}}));
  await assert.rejects(collect(repeated), /continuation/);
  const limited = createS3EventArchiveSource({...options({async send() {return {IsTruncated: true, NextContinuationToken: "a"};}}), maxPages: 1});
  await assert.rejects(collect(limited), /limit/);
});

test("oversized, truncated, nonbinary and failed streams fail without yielding records", async () => {
  for (const response of [
    {ContentLength: 65537, Body: Readable.from([Buffer.alloc(1)])},
    {ContentLength: 2, Body: Readable.from([Buffer.alloc(1)])},
    {Body: Readable.from([Buffer.alloc(65537)])},
    {Body: Readable.from(["text"])},
    {Body: Readable.from((async function* () {yield Buffer.alloc(1); throw Error("private");})())},
  ]) {
    const client = {async send(cmd) {return cmd instanceof List ? {IsTruncated: false, Contents: [{Key: key}]} : response;}};
    await assert.rejects(collect(createS3EventArchiveSource(options(client))));
  }
});

test("listing failure requires a new reconciler scan and is sanitized", async () => {
  const source = createS3EventArchiveSource(options({async send() {throw Error("synthetic-private");}}));
  const worker = createEventArchiveReconciler({source, markers: {read() {}, create() {}}, publish() {}});
  assert.deepEqual(await worker.step(1), {state: "retry", phase: "source"});
  assert.equal((await worker.step(1)).state, "source_failed");
  assert.doesNotMatch(JSON.stringify(worker.status()), /private/);
});

test("rejects incomplete configuration", () => {
  assert.throws(() => createS3EventArchiveSource({...options({send() {}}), expectedBucketOwner: ""}));
  assert.throws(() => createS3EventArchiveSource({...options({send() {}}), maxPages: 0}));
});
