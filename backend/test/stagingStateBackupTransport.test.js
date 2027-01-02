// Synthetic loopback SDK transport only; no real S3, IAM, TLS or state.
import {test} from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import {createHash} from "node:crypto";
import {S3Client, GetObjectCommand, PutObjectCommand} from "@aws-sdk/client-s3";
import {copyStagingStateVersion} from "../src/stagingStateBackupCandidate.js";

test("SDK sends versioned reads and conditional encrypted PUT for synthetic backup",{timeout:20000},async t=>{
  const state=Buffer.from('{"synthetic":true}'), calls=[];
  const server=http.createServer((req,res)=>{
    const parts=[];
    req.on("data",chunk=>parts.push(chunk));
    req.on("end",()=>{
      const url=new URL(req.url,"http://localhost");
      calls.push({method:req.method,path:url.pathname,version:url.searchParams.get("versionId"),headers:req.headers,body:Buffer.concat(parts)});
      if(req.method==="GET") {
        const version=calls.length===1 ? "source-version" : "destination-version";
        res.writeHead(200,{"content-length":String(state.length),"x-amz-version-id":version});res.end(state);return;
      }
      if(req.method==="PUT") {res.writeHead(200,{"x-amz-version-id":"destination-version"});res.end();return;}
      res.writeHead(500);res.end();
    });
  });
  await new Promise((resolve,reject)=>{server.once("error",reject);server.listen(0,"127.0.0.1",resolve);});
  const client=new S3Client({region:"us-east-2",endpoint:`http://127.0.0.1:${server.address().port}`,
    forcePathStyle:true,credentials:{accessKeyId:"synthetic",secretAccessKey:"synthetic"},maxAttempts:1});
  t.after(async()=>{client.destroy();await new Promise(resolve=>server.close(resolve));});
  const record=await copyStagingStateVersion({client,GetObjectCommand,PutObjectCommand,
    primaryBucket:"elastiflix-staging-state-abcdefghijkl",recoveryBucket:"elastiflix-staging-recovery-abcdefghijkl",
    expectedAccount:"123456789012",sourceVersion:"source-version",backupId:"12345678-1234-4123-8123-123456789abc"});
  assert.deepEqual(calls.map(c=>c.method),["GET","PUT","GET"]);
  assert.equal(calls[0].version,"source-version");assert.equal(calls[2].version,"destination-version");
  assert.equal(calls[1].headers["if-none-match"],"*");
  assert.equal(calls[1].headers["x-amz-server-side-encryption"],"AES256");
  assert.equal(calls[1].headers["x-amz-checksum-sha256"],createHash("sha256").update(state).digest("base64"));
  assert.deepEqual(calls[1].body,state);
  for(const call of calls) assert.equal(call.headers["x-amz-expected-bucket-owner"],"123456789012");
  assert.equal(record.targetVersion,"destination-version");
});
