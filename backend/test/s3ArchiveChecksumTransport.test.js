// Local HTTP server with synthetic data only: verifies SDK request/response
// shape, not AWS, bucket/KMS policies, TLS or S3 durability.
import { test } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { createHash } from "node:crypto";
import { S3Client, PutObjectCommand, HeadObjectCommand } from "@aws-sdk/client-s3";
import { createS3EventArchiveStore } from "../src/s3EventArchiveStore.js";
import { archiveDelivery } from "../src/eventArchiveContract.js";

test("SDK requests stored checksum on a conditional archive duplicate", { timeout: 20000 }, async t => {
  const event = Buffer.from(JSON.stringify({eventId:"c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1",
    schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
  const digest = createHash("sha256").update(event).digest();
  const calls = []; let writes = 0;
  const server = http.createServer((req, res) => {
    calls.push({method:req.method,headers:req.headers});
    req.resume();
    req.on("end", () => {
      if (req.method === "PUT") {
        writes++;
        if (writes === 1) {res.writeHead(200);res.end();return;}
        res.writeHead(412,{"content-type":"application/xml"});
        res.end("<Error><Code>PreconditionFailed</Code><Message>synthetic</Message></Error>");return;
      }
      if (req.method === "HEAD") {
        res.writeHead(200, {"content-length":String(event.length),
          "x-amz-meta-sha256":digest.toString("hex"), "x-amz-checksum-sha256":digest.toString("base64"),
          "x-amz-checksum-type":"FULL_OBJECT"});res.end();return;
      }
      res.writeHead(500);res.end();
    });
  });
  await new Promise((resolve,reject)=>{server.once("error",reject);server.listen(0,"127.0.0.1",resolve);});
  const client = new S3Client({region:"us-east-2",endpoint:`http://127.0.0.1:${server.address().port}`,
    forcePathStyle:true,credentials:{accessKeyId:"synthetic",secretAccessKey:"synthetic"},maxAttempts:1});
  t.after(async()=>{client.destroy();await new Promise(resolve=>server.close(resolve));});
  const store = createS3EventArchiveStore({client,PutObjectCommand,HeadObjectCommand,
    bucket:"synthetic-bucket",kmsKeyId:"synthetic-key",expectedBucketOwner:"123456789012"});
  let acknowledgements = 0;
  const send=()=>archiveDelivery({body:event,store,acknowledge:async()=>{acknowledgements++;}});
  assert.equal((await send()).duplicate,false);
  assert.equal((await send()).duplicate,true);
  assert.equal(acknowledgements,2);
  assert.deepEqual(calls.map(call=>call.method),["PUT","PUT","HEAD"]);
  assert.equal(calls[2].headers["x-amz-checksum-mode"],"ENABLED");
  assert.equal(calls[0].headers["x-amz-checksum-sha256"],digest.toString("base64"));
  assert.equal(calls[0].headers["if-none-match"],"*");
});
