import {test} from "node:test";
import assert from "node:assert/strict";
import {S3Client, HeadBucketCommand} from "@aws-sdk/client-s3";

test("S3 SDK ignores inherited endpoint overrides with the archive client's setting", async () => {
  const previous = {global: process.env.AWS_ENDPOINT_URL, service: process.env.AWS_ENDPOINT_URL_S3};
  process.env.AWS_ENDPOINT_URL = "http://127.0.0.1:9876";
  process.env.AWS_ENDPOINT_URL_S3 = "http://127.0.0.1:9877";
  let hostname;
  const handler = {handle: async request => {
    hostname = request.hostname;
    return {response: {statusCode: 200, headers: {}, body: undefined}};
  }};
  const client = new S3Client({region: "us-east-2", maxAttempts: 2, ignoreConfiguredEndpointUrls: true,
    credentials: {accessKeyId: "synthetic", secretAccessKey: "synthetic"}, requestHandler: handler});
  try {
    await client.send(new HeadBucketCommand({Bucket: "synthetic-bucket"}));
    assert.equal(hostname, "synthetic-bucket.s3.us-east-2.amazonaws.com");
  } finally {
    client.destroy();
    for (const [name, value] of [["AWS_ENDPOINT_URL", previous.global], ["AWS_ENDPOINT_URL_S3", previous.service]]) {
      if (value === undefined) delete process.env[name]; else process.env[name] = value;
    }
  }
});
