// Disposable localhost-only RabbitMQ TLS drill. Synthetic credentials via stdin.
import amqp from "amqplib";
import {eventArchiveBrokerTLS} from "../src/eventArchiveBrokerTLS.js";
import {createConfirmedEventPublisher} from "../src/confirmedEventPublisher.js";
import {eventReplayConfig} from "../src/eventReplayConfig.js";
import {eventConsumerConfig} from "../src/eventConsumerConfig.js";
import {createS3EventArchiveStore} from "../src/s3EventArchiveStore.js";
import {archiveDelivery} from "../src/eventArchiveContract.js";
import {createS3EventReplayService} from "../src/s3EventReplayService.js";
import {drainEventReplayService} from "../src/eventReplayService.js";
import {createEventConsumerApplication} from "../src/eventConsumerApplication.js";
import {ListObjectsV2Command,GetObjectCommand,PutObjectCommand,HeadObjectCommand} from "@aws-sdk/client-s3";
import {Readable} from "node:stream";
import {createHash} from "node:crypto";

let connection, channel, publisher, replay, consumer;
// Fixed non-sensitive categories only; do not log exceptions or endpoints.
let phase="input";
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const assert=(condition)=>{if (!condition) throw Error("synthetic check failed");};
async function waitFor(predicate,timeoutMs) {
  const deadline=Date.now()+timeoutMs;
  while(!predicate()) {if(Date.now()>=deadline)throw Error("synthetic check timed out");await pause(25);}
}
// Real SDK command objects against an intentionally in-memory fake; NOT S3.
function fakeS3() {
  const objects=new Map();
  return {objects,async send(command) {
    const x=command.input;assert(x.Bucket==="synthetic-bucket" && x.ExpectedBucketOwner==="123456789012");
    if(command instanceof ListObjectsV2Command) return {IsTruncated:false,
      Contents:[...objects.keys()].filter(key=>key.startsWith(x.Prefix)).map(Key=>({Key}))};
    if(command instanceof GetObjectCommand || command instanceof HeadObjectCommand) {
      const item=objects.get(x.Key);if(!item)throw Object.assign(new Error("synthetic missing"),{name:"NoSuchKey"});
      if(command instanceof HeadObjectCommand) {
        assert(x.ChecksumMode==="ENABLED");
        return {Metadata:item.metadata,ContentLength:item.body.length,
          ChecksumSHA256:createHash("sha256").update(item.body).digest("base64"),ChecksumType:"FULL_OBJECT"};
      }
      return {Body:Readable.from([item.body]),ContentLength:item.body.length};
    }
    assert(command instanceof PutObjectCommand && x.IfNoneMatch==="*" && x.ServerSideEncryption==="aws:kms");
    if(objects.has(x.Key))throw Object.assign(new Error("synthetic conflict"),{$metadata:{httpStatusCode:412}});
    objects.set(x.Key,{body:Buffer.from(x.Body),metadata:x.Metadata});return {};
  }};
}
async function rejectTls(url,options,allowed) {
  let connected;
  try {connected=await amqp.connect(url,options);}
  catch (error) {assert(allowed.includes(error?.code));return;}
  try {await connected.close();} catch {}
  throw Error("unexpected TLS success");
}
try {
  let raw="";
  for await (const chunk of process.stdin) {raw+=chunk;if(raw.length>32000)throw Error("oversized input");}
  const {port,user,password,ca}=JSON.parse(raw);
  assert(Number.isInteger(port) && port>0 && port<65536 && /^test_[0-9a-f]{32}$/.test(user) &&
    /^[0-9a-f]{64}$/.test(password) && typeof ca==="string" && ca.includes("BEGIN CERTIFICATE"));
  const env={EVENT_ARCHIVE_BROKER_TLS:"true",EVENT_ARCHIVE_BROKER_HOST:`amqps://127.0.0.1:${port}`,
    EVENT_ARCHIVE_BROKER_USER:user};
  const config=eventArchiveBrokerTLS({env,readFile:path=>path.endsWith("-password")?password:ca});
  phase="broker_connection";
  const deadline=Date.now()+120000;
  while (!connection) {
    try {connection=await amqp.connect(config.url,config.options);}
    catch {if(Date.now()>=deadline)throw Error("broker startup timeout");await pause(1000);}
  }
  connection.on("error",()=>{});
  phase="publisher_setup";
  channel=await connection.createConfirmChannel();channel.on("error",()=>{});
  await channel.assertQueue("search_events_v2",{durable:true});
  publisher=createConfirmedEventPublisher({channel,queue:"search_events_v2"});
  const event=Buffer.from(JSON.stringify({eventId:"c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1",schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
  phase="publish_confirm";
  assert(await publisher.publish(event));
  const delivery=await channel.get("search_events_v2",{noAck:false});
  assert(delivery && delivery.content.equals(event));channel.ack(delivery);
  phase="wrong_ca";
  await rejectTls(config.url,{rejectUnauthorized:true,timeout:10000},
    ["DEPTH_ZERO_SELF_SIGNED_CERT","SELF_SIGNED_CERT_IN_CHAIN","UNABLE_TO_VERIFY_LEAF_SIGNATURE"]);
  phase="wrong_hostname";
  await rejectTls(config.url,{...config.options,servername:"wrong.invalid"},["ERR_TLS_CERT_ALTNAME_INVALID"]);
  phase="wrong_credentials";
  const wrong=new URL(config.url);wrong.password="wrong-"+password;
  let denied=false;
  try {const bad=await amqp.connect(wrong.href,config.options);try {await bad.close();} catch {}}
  catch (error) {denied=/ACCESS_REFUSED|403/.test(String(error?.message));}
  assert(denied);
  console.log("PASS: private-CA AMQPS confirmed a synthetic event; wrong CA, hostname and credentials were rejected.");

  // Exercise the actual replay and consumer compositions over real local AMQPS,
  // but use in-memory fake S3 and ES adapters. No AWS or real data is involved.
  phase="replay_configuration";
  const owner="123456789012", key="arn:aws:kms:us-east-2:123456789012:key/01234567-89ab-cdef-0123-456789abcdef";
  const files=path=>path.endsWith("-password")?password:path.endsWith("-api-key")?"c3ludGhldGlj":ca;
  const replayConfig=eventReplayConfig({env:{EVENT_REPLAY_ENABLED:"true",EVENT_REPLAY_REGION:"us-east-2",
    EVENT_REPLAY_ARCHIVE_BUCKET:"synthetic-bucket",EVENT_REPLAY_MARKER_BUCKET:"synthetic-bucket",
    EVENT_REPLAY_EXPECTED_BUCKET_OWNER:owner,EVENT_REPLAY_KMS_KEY_ARN:key,EVENT_REPLAY_GENERATION:"synthetic-1",
    EVENT_REPLAY_RABBITMQ_HOST:`amqps://127.0.0.1:${port}`,EVENT_REPLAY_RABBITMQ_USER:user},readFile:files});
  const s3=fakeS3();
  const store=createS3EventArchiveStore({client:s3,PutObjectCommand,HeadObjectCommand,bucket:"synthetic-bucket",kmsKeyId:key,expectedBucketOwner:owner});
  phase="archive";
  await archiveDelivery({body:event,store,acknowledge:async()=>{}});
  assert((await archiveDelivery({body:event,store,acknowledge:async()=>{}})).duplicate);
  assert(await publisher.publish(event));
  replay=createS3EventReplayService({client:s3,archiveBucket:replayConfig.archiveBucket,markerBucket:replayConfig.markerBucket,
    expectedBucketOwner:owner,kmsKeyId:key,generation:replayConfig.generation,
    connect:()=>amqp.connect(replayConfig.rabbitUrl,{ca:replayConfig.rabbitCA,rejectUnauthorized:true,timeout:10000}),
    workerOptions:{scanIntervalMs:60000,stepDelayMs:10,retryMs:50,maxRetryMs:500},supervisorOptions:{retryMs:50,maxRetryMs:500}});
  phase="replay_scan";
  replay.start();
  await waitFor(()=>replay.status().worker.scansCompleted>=1,30000);
  phase="replay_drain";
  assert((await drainEventReplayService({service:replay,timeoutMs:5000})).state==="settled");
  phase="consumer_configuration";
  const consumerConfig=eventConsumerConfig({env:{EVENT_CONSUMER_ENABLED:"true",EVENT_CONSUMER_ES_HOST:"https://synthetic.invalid:9200",
    EVENT_CONSUMER_ES_INDEX:"elastiflix-search-events-v1-synthetic",EVENT_CONSUMER_RABBITMQ_HOST:`amqps://127.0.0.1:${port}`,
    EVENT_CONSUMER_RABBITMQ_USER:user},readFile:files});
  const documents=new Map();
  const es={indices:{async get({index}){return {[index]:{aliases:{},mappings:{dynamic:"strict",properties:{
    eventId:{type:"keyword"},schemaVersion:{type:"integer"},count:{type:"long"},timestamp:{type:"date"},sha256:{type:"keyword"}}}}};}},async close(){},
    async create({index,id,document}) {if(documents.has(id))throw {meta:{statusCode:409}};
      documents.set(id,document);return {_index:index,_id:id,result:"created"};},
    async get({index,id}) {return {_index:index,_id:id,found:true,_source:documents.get(id)};}};
  consumer=createEventConsumerApplication({client:es,index:consumerConfig.index,
    connect:()=>amqp.connect(consumerConfig.rabbitUrl,{ca:consumerConfig.rabbitCA,rejectUnauthorized:true,timeout:10000}),
    workerOptions:{idleMs:100,activeMs:5}});
  phase="consumer_startup";
  await consumer.start();
  assert(!consumer.status().failure && consumer.status().consumer.worker);
  phase="consumer_processing";
  await waitFor(()=>consumer.status().consumer.worker.archived>=2 || consumer.status().consumer.worker.halted,30000);
  phase="consumer_shutdown";
  consumer.stop();
  await waitFor(()=>!consumer.status().consumer.worker.inFlight && !consumer.status().consumer.closing,5000);
  phase="consumer_verification";
  assert(!consumer.status().consumer.worker.halted && consumer.status().consumer.worker.duplicates===1 && documents.size===1);
  console.log("PASS: replay and consumer used AMQPS; a synthetic live event and replay produced one fake-index record.");
} catch {
  console.error(`FAIL: AMQPS_STAGE=${phase}; credentials and error details suppressed.`);process.exitCode=1;
} finally {
  consumer?.stop(); replay?.stop(); publisher?.dispose();
  try {await channel?.close();} catch {}
  try {await connection?.close();} catch {}
}
