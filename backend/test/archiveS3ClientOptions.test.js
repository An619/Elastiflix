import {test} from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import {once} from "node:events";
import {S3Client, HeadBucketCommand} from "@aws-sdk/client-s3";
import {archiveS3ClientOptions} from "../src/archiveS3ClientOptions.js";

test("archive and replay share bounded transport settings and Ohio region", () => {
  const options = archiveS3ClientOptions();
  assert.equal(options.region, "us-east-2");
  assert.equal(options.maxAttempts, 2);
  assert.equal(options.ignoreConfiguredEndpointUrls, true);
  assert.deepEqual(options.requestHandler, {connectionTimeout: 5000, requestTimeout: 15000,
    socketTimeout: 15000, throwOnRequestTimeout: true});
  options.requestHandler.requestTimeout = 1;
  assert.equal(archiveS3ClientOptions().requestHandler.requestTimeout, 15000);
});

test("SDK aborts a stalled local HTTP response when request timeout is enforced", {timeout: 10000}, async () => {
  // No AWS connection. This intentionally hanging loopback server verifies
  // the SDK request-handler option, not retention or complete I/O cancellation.
  const server = http.createServer(() => {});
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const options = archiveS3ClientOptions();
  const client = new S3Client({...options, maxAttempts: 1,
    endpoint: `http://127.0.0.1:${server.address().port}`, forcePathStyle: true,
    credentials: {accessKeyId: "synthetic", secretAccessKey: "synthetic"},
    requestHandler: {...options.requestHandler, connectionTimeout: 1000, requestTimeout: 250, socketTimeout: 1000}});
  try {
    await assert.rejects(client.send(new HeadBucketCommand({Bucket: "synthetic-bucket"})), {name: "TimeoutError"});
  } finally {
    client.destroy();
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  }
});
