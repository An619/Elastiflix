import { test } from "node:test";
import assert from "node:assert/strict";
import { Readable } from "node:stream";
import { createHash } from "node:crypto";
import { createS3ReplayMarkerStore } from "../src/s3ReplayMarkerStore.js";
import { createEventArchiveReconciler } from "../src/eventArchiveReconciler.js";
class Get {constructor(input) {this.input = input;}}
class Put {constructor(input) {this.input = input;}}
const id = "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1", sha = "a".repeat(64);
const config = client => ({client, GetObjectCommand: Get, PutObjectCommand: Put, bucket: "synthetic", expectedBucketOwner: "123456789012", kmsKeyId: "synthetic-key", generation: "rebuild-1"});
const missing = () => Object.assign(new Error("private"), {name: "NoSuchKey"});
const conflict = () => Object.assign(new Error("private"), {$metadata: {httpStatusCode: 412}});
function memory() {
  const map = new Map(), calls = [];
  return {map, calls, async send(command) {
    calls.push(command); const {Key} = command.input;
    if (command instanceof Get) { if (!map.has(Key)) throw missing(); const value = map.get(Key); return {Body: Readable.from([value]), ContentLength: value.length}; }
    if (map.has(Key)) throw conflict();
    map.set(Key, Buffer.from(command.input.Body)); return {};
  }};
}

test("conditional encrypted markers are generation scoped and return existing checksum", async () => {
  const client = memory(), store = createS3ReplayMarkerStore(config(client));
  assert.equal(await store.read({eventId: id}), null);
  assert.deepEqual(await store.create({eventId: id, sha256: sha}), {created: true});
  assert.deepEqual(await store.read({eventId: id}), {sha256: sha});
  assert.deepEqual(await store.create({eventId: id, sha256: "b".repeat(64)}), {created: false, sha256: sha});
  const put = client.calls.find(x => x instanceof Put);
  assert.equal(put.input.Key, `search-event-replay/v1/rebuild-1/${id}.json`);
  assert.equal(put.input.IfNoneMatch, "*"); assert.equal(put.input.ServerSideEncryption, "aws:kms");
  assert.ok(client.calls.every(x => x.input.ExpectedBucketOwner === "123456789012"));
  const other = createS3ReplayMarkerStore({...config(client), generation: "rebuild-2"});
  assert.equal(await other.read({eventId: id}), null);
});

test("does not confuse permission or bucket errors with absent markers", async () => {
  for (const error of [{name: "NoSuchBucket"}, {name: "NotFound", $metadata: {httpStatusCode: 404}}, {name: "AccessDenied"}]) {
    const store = createS3ReplayMarkerStore(config({async send() {throw error;}}));
    await assert.rejects(store.read({eventId: id}));
  }
});

test("conflict with missing marker, ambiguous write and malformed marker all fail closed", async () => {
  const disappeared = createS3ReplayMarkerStore(config({async send(cmd) {if (cmd instanceof Put) throw conflict(); throw missing();}}));
  await assert.rejects(disappeared.create({eventId: id, sha256: sha}), /disappeared/);
  const ambiguous = createS3ReplayMarkerStore(config({async send() {throw Error("private");}}));
  await assert.rejects(ambiguous.create({eventId: id, sha256: sha}));
  for (const bytes of [Buffer.from("{}"), Buffer.alloc(513), Buffer.from(JSON.stringify({eventId: id, schemaVersion: 1, sha256: sha, extra: "private"}))]) {
    const malformed = createS3ReplayMarkerStore(config({async send() {return {Body: Readable.from([bytes])};}}));
    await assert.rejects(malformed.read({eventId: id}));
  }
  const truncated = createS3ReplayMarkerStore(config({async send() {return {ContentLength: 10, Body: Readable.from([Buffer.from("{}")] )};}}));
  await assert.rejects(truncated.read({eventId: id}));
});

test("reconciler skips matching marker and refuses conflicting marker", async () => {
  const body = Buffer.from(JSON.stringify({eventId: id, schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z"}));
  const digest = createHash("sha256").update(body).digest("hex"), client = memory();
  const markers = createS3ReplayMarkerStore(config(client)); let published = 0;
  const source = () => ({async *[Symbol.asyncIterator]() {yield {key: `search-events/v1/${id}.json`, body};}});
  await markers.create({eventId: id, sha256: digest});
  const first = createEventArchiveReconciler({source: source(), markers, publish: async () => {published++; return true;}});
  assert.equal((await first.step(2)).state, "complete"); assert.equal(first.status().skipped, 1); assert.equal(published, 0);
  const other = createS3ReplayMarkerStore({...config(client), generation: "conflict"});
  await other.create({eventId: id, sha256: sha});
  const second = createEventArchiveReconciler({source: source(), markers: other, publish: async () => {published++; return true;}});
  assert.equal((await second.step(1)).phase, "marker_conflict"); assert.equal(published, 0);
});

test("validates IDs, checksums, generations and configuration", async () => {
  const client = memory();
  for (const generation of ["../other", "", "A", "a/1"]) assert.throws(() => createS3ReplayMarkerStore({...config(client), generation}));
  const store = createS3ReplayMarkerStore(config(client));
  await assert.rejects(store.read({eventId: "../private"}));
  await assert.rejects(store.create({eventId: id, sha256: "private"}));
  assert.equal(client.calls.length, 0);
});
