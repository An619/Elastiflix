import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createS3EventArchiveStore } from "../src/s3EventArchiveStore.js";
import { archiveDelivery } from "../src/eventArchiveContract.js";

class PutObjectCommand { constructor(input) { this.input = input; } }
class HeadObjectCommand { constructor(input) { this.input = input; } }
const owner = "123456789012"; // test fixture, never used with AWS
const event = Buffer.from(JSON.stringify({ eventId: "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0cf", schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z" }));
const digest = createHash("sha256").update(event).digest("hex");
const args = { PutObjectCommand, HeadObjectCommand, bucket: "example-test-bucket", kmsKeyId: "test-key", expectedBucketOwner: owner };

function fakeS3() {
  const objects = new Map();
  const calls = [];
  return {
    objects, calls,
    async send(command) {
      calls.push(command);
      if (command instanceof PutObjectCommand) {
        if (objects.has(command.input.Key)) throw Object.assign(new Error("exists"), { $metadata: { httpStatusCode: 412 } });
        objects.set(command.input.Key, { body: Buffer.from(command.input.Body), sha256: command.input.Metadata.sha256 });
        return {};
      }
      if (command instanceof HeadObjectCommand && objects.has(command.input.Key)) {
        assert.equal(command.input.ChecksumMode, "ENABLED");
        const object = objects.get(command.input.Key);
        return { Metadata: { sha256: object.sha256 }, ContentLength: object.body.length,
          ChecksumSHA256: createHash("sha256").update(object.body).digest("base64"), ChecksumType: "FULL_OBJECT" };
      }
      throw new Error("missing object");
    },
  };
}

function store(client) { return createS3EventArchiveStore({ ...args, client }); }

test("conditionally writes with checksum, KMS encryption and expected owner before ack", async () => {
  const client = fakeS3();
  let acks = 0;
  await archiveDelivery({ body: event, store: store(client), acknowledge: async () => { assert.equal(client.objects.size, 1); acks++; } });
  const request = client.calls[0].input;
  assert.equal(request.IfNoneMatch, "*");
  assert.equal(request.ServerSideEncryption, "aws:kms");
  assert.equal(request.SSEKMSKeyId, "test-key");
  assert.equal(request.ExpectedBucketOwner, owner);
  assert.equal(request.ChecksumSHA256, Buffer.from(digest, "hex").toString("base64"));
  assert.equal(request.Metadata.sha256, digest);
  assert.equal(acks, 1);
});

test("conditional duplicate checks stored digest and acknowledges without overwrite", async () => {
  const client = fakeS3();
  const adapter = store(client);
  await archiveDelivery({ body: event, store: adapter, acknowledge: async () => {} });
  const result = await archiveDelivery({ body: event, store: adapter, acknowledge: async () => {} });
  assert.equal(result.duplicate, true);
  assert.equal(client.calls.length, 3);
  assert.ok(client.calls[2] instanceof HeadObjectCommand);
  assert.equal(client.objects.size, 1);
});

test("conditional duplicate with mismatched metadata never acknowledges", async () => {
  const client = fakeS3();
  const adapter = store(client);
  await archiveDelivery({ body: event, store: adapter, acknowledge: async () => {} });
  [...client.objects.values()][0].sha256 = "0".repeat(64);
  let acks = 0;
  await assert.rejects(archiveDelivery({ body: event, store: adapter, acknowledge: async () => { acks++; } }), /duplicate mismatch/);
  assert.equal(acks, 0);
});

test("forged matching metadata and mismatched object checksum never acknowledge", async () => {
  const client = fakeS3(), adapter = store(client);
  await archiveDelivery({ body: event, store: adapter, acknowledge: async () => {} });
  const object = [...client.objects.values()][0];
  object.body = Buffer.from(event); object.body[0] ^= 1;
  let acks = 0;
  await assert.rejects(archiveDelivery({body: event, store: adapter, acknowledge: async () => {acks++;}}), /duplicate mismatch/);
  assert.equal(acks, 0);
});

test("missing checksum, wrong length or composite checksum fail closed", async () => {
  const checksum = Buffer.from(digest, "hex").toString("base64");
  for (const head of [
    {Metadata:{sha256:digest},ContentLength:event.length},
    {Metadata:{sha256:digest},ContentLength:event.length+1,ChecksumSHA256:checksum},
    {Metadata:{sha256:digest},ContentLength:event.length,ChecksumSHA256:checksum,ChecksumType:"COMPOSITE"},
  ]) {
    const client = {async send(command) {
      if (command instanceof PutObjectCommand) throw Object.assign(Error("exists"), {name:"PreconditionFailed"});
      assert.equal(command.input.ChecksumMode, "ENABLED"); return head;
    }};
    let acks = 0;
    await assert.rejects(archiveDelivery({body:event, store:store(client), acknowledge:async()=>{acks++;}}), /duplicate mismatch/);
    assert.equal(acks, 0);
  }
});

test("network, 409, permission and HEAD failures do not acknowledge", async () => {
  for (const error of [new Error("network"), Object.assign(new Error("conflict"), { $metadata: { httpStatusCode: 409 } }), Object.assign(new Error("denied"), { $metadata: { httpStatusCode: 403 } })]) {
    let acks = 0;
    const client = { async send() { throw error; } };
    await assert.rejects(archiveDelivery({ body: event, store: store(client), acknowledge: async () => { acks++; } }));
    assert.equal(acks, 0);
  }
  let acks = 0;
  const client = { async send(command) {
    if (command instanceof PutObjectCommand) throw Object.assign(new Error("exists"), { name: "PreconditionFailed" });
    throw new Error("head unavailable");
  } };
  await assert.rejects(archiveDelivery({ body: event, store: store(client), acknowledge: async () => { acks++; } }));
  assert.equal(acks, 0);
});

test("rejects incomplete configuration and unsafe keys", async () => {
  assert.throws(() => createS3EventArchiveStore({ ...args, client: fakeS3(), expectedBucketOwner: "" }), /configuration/);
  assert.throws(() => createS3EventArchiveStore({ ...args, client: fakeS3(), kmsKeyId: "" }), /configuration/);
  await assert.rejects(store(fakeS3()).putIfAbsent({ key: "../elsewhere", body: event, sha256: digest }), /invalid archive/);
});
