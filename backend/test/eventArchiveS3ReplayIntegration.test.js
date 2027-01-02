// Offline integration of real adapters and SDK command constructors with a
// synthetic S3/broker. This test never sends requests to AWS or RabbitMQ.
import { test } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { createHash } from "node:crypto";
import { Readable } from "node:stream";
import { GetObjectCommand, PutObjectCommand, HeadObjectCommand, ListObjectsV2Command } from "@aws-sdk/client-s3";
import { archiveDelivery } from "../src/eventArchiveContract.js";
import { createS3EventArchiveStore } from "../src/s3EventArchiveStore.js";
import { createS3EventReplayService } from "../src/s3EventReplayService.js";

const id="c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1";
const body=Buffer.from(JSON.stringify({eventId:id,schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function clock() {
  const jobs=new Map(); let next=0;
  return {setTimer(fn,delay){const id=++next;jobs.set(id,{fn,delay});return id;},clearTimer(id){jobs.delete(id);},now:()=>0,
    async run(){assert.equal(jobs.size,1);const [id,job]=jobs.entries().next().value;jobs.delete(id);job.fn();await flush();}};
}
function fakeS3() {
  const objects=new Map(), requests=[]; let loseMarkerResponse=true;
  return {objects,requests,async send(command){
    const x=command.input; requests.push(command);
    assert.equal(x.Bucket,"synthetic"); assert.equal(x.ExpectedBucketOwner,"123456789012");
    if (command instanceof ListObjectsV2Command) {
      assert.equal(x.Prefix,"search-events/v1/");
      return {IsTruncated:false,Contents:[...objects.keys()].filter(key=>key.startsWith(x.Prefix)).map(Key=>({Key}))};
    }
    if (command instanceof GetObjectCommand || command instanceof HeadObjectCommand) {
      const value=objects.get(x.Key);
      if (!value) throw Object.assign(new Error("not found"),{name:"NoSuchKey"});
      if (command instanceof HeadObjectCommand) {
        assert.equal(x.ChecksumMode, "ENABLED");
        return {Metadata:value.metadata,ContentLength:value.body.length,
          ChecksumSHA256:createHash("sha256").update(value.body).digest("base64"),ChecksumType:"FULL_OBJECT"};
      }
      return {Body:Readable.from([value.body]),ContentLength:value.body.length};
    }
    assert.ok(command instanceof PutObjectCommand);
    assert.equal(x.IfNoneMatch,"*"); assert.equal(x.ServerSideEncryption,"aws:kms");
    if(objects.has(x.Key)) throw Object.assign(new Error("exists"),{$metadata:{httpStatusCode:412}});
    objects.set(x.Key,{body:Buffer.from(x.Body),metadata:x.Metadata});
    if(x.Key.startsWith("search-event-replay/") && loseMarkerResponse) {
      loseMarkerResponse=false; throw Error("synthetic lost response");
    }
    return {};
  }};
}

test("archive and replay use SDK adapters; lost marker response is resolved by retry",async()=>{
  const client=fakeS3(), shared={client,bucket:"synthetic",expectedBucketOwner:"123456789012"};
  const store=createS3EventArchiveStore({...shared,PutObjectCommand,HeadObjectCommand,kmsKeyId:"synthetic-key"});
  let acknowledgements=0;
  assert.equal((await archiveDelivery({body,store,acknowledge:async()=>{acknowledgements++;}})).duplicate,false);
  assert.equal((await archiveDelivery({body,store,acknowledge:async()=>{acknowledgements++;}})).duplicate,true);
  assert.equal(acknowledgements,2);
  const brokerClock=clock(),workerClock=clock(),channel=new EventEmitter(); let publications=0;
  Object.assign(channel,{async checkQueue(name){assert.equal(name,"search_events_v2");},waitForConfirms(){},
    sendToQueue(queue,bytes,options,callback){assert.deepEqual(bytes,body);publications++;callback(null);return true;}});
  const conn=Object.assign(new EventEmitter(),{async createConfirmChannel(){return channel;},async close(){this.emit("close");channel.emit("close");}});
  const beforeStart=client.requests.length;
  const service=createS3EventReplayService({client,archiveBucket:"synthetic",markerBucket:"synthetic",expectedBucketOwner:"123456789012",kmsKeyId:"synthetic-key",generation:"test-1",connect:async()=>conn,
    workerOptions:{...workerClock,retryMs:1,stepDelayMs:1,scanIntervalMs:1000},supervisorOptions:brokerClock});
  assert.equal(service.status().started,false); assert.equal(client.requests.length,beforeStart);
  service.start();
  try {
    await brokerClock.run(); await workerClock.run();
    assert.equal(publications,1); assert.equal(service.status().worker.lastFailure,"marker_write");
    await workerClock.run(); assert.equal(publications,1);
    await workerClock.run(); assert.equal(service.status().worker.scansCompleted,1);
    await workerClock.run(); await workerClock.run();
    assert.equal(service.status().worker.scansCompleted,2); assert.equal(publications,1);
    assert.equal(client.objects.size,2);
    assert.doesNotMatch(JSON.stringify(service.status()),/synthetic lost response/);
  } finally {service.stop();await flush();}
});
