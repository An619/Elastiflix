// Only for the disposable local Docker harness. Synthetic credentials via stdin.
import amqp from "amqplib";
import { Client } from "@elastic/elasticsearch";
import { createConfirmedEventPublisher } from "../src/confirmedEventPublisher.js";
import { createEventReplayService } from "../src/eventReplayService.js";
import { createEventConsumerApplication } from "../src/eventConsumerApplication.js";

let connection, admin, liveChannel, livePublisher, service, consumerService;
const delay = ms => new Promise(resolve => setTimeout(resolve,ms));
const ensure = (condition, message) => {if (!condition) throw new Error(message);};
async function waitFor(predicate, timeoutMs) {
  const end = Date.now() + timeoutMs;
  while (!predicate()) {if (Date.now() >= end) throw new Error("test timeout"); await delay(50);}
}
try {
  let raw="";
  for await (const chunk of process.stdin) {raw+=chunk; if(raw.length>32000) throw Error("input too large");}
  const {esPort, apiKey, ca, index, rabbitPort, username, password} = JSON.parse(raw);
  ensure(Number.isInteger(esPort) && esPort>0 && esPort<65536 && Number.isInteger(rabbitPort) && rabbitPort>0 && rabbitPort<65536 &&
    /^[a-zA-Z0-9+/=_-]+$/.test(apiKey) && typeof ca === "string" && ca.includes("BEGIN CERTIFICATE") &&
    /^elastiflix-search-events-v1-[0-9a-f]{32}$/.test(index) && /^test_[0-9a-f]{32}$/.test(username) && /^[0-9a-f]{64}$/.test(password),"invalid configuration");
  const rabbitUrl=`amqp://${username}:${password}@127.0.0.1:${rabbitPort}`;
  const deadline=Date.now()+120000;
  while(!connection) {
    try {connection=await amqp.connect(rabbitUrl,{timeout:3000});}
    catch {if(Date.now()>=deadline) throw Error("broker timeout"); await delay(1000);}
  }
  connection.on("error",()=>{});
  admin=await connection.createChannel(); admin.on("error",()=>{});
  await admin.assertQueue("search_events_v2",{durable:true});
  liveChannel=await connection.createConfirmChannel(); liveChannel.on("error",()=>{});
  livePublisher=createConfirmedEventPublisher({channel:liveChannel,queue:"search_events_v2"});
  const createConsumer=()=>createEventConsumerApplication({
    client:new Client({node:`https://127.0.0.1:${esPort}`,auth:{apiKey},tls:{ca},maxRetries:0,requestTimeout:10000}),index,
    connect:()=>amqp.connect(rabbitUrl,{timeout:3000}),
    workerOptions:{idleMs:100,activeMs:5,stalledMs:10000}});
  const eventId="c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1";
  const body=Buffer.from(JSON.stringify({eventId,schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
  ensure(await livePublisher.publish(body)===true,"live confirm failed");
  livePublisher.dispose(); await liveChannel.close(); liveChannel=null; livePublisher=null;
  const markersMap=new Map();
  const markers={async read({eventId:id}) {return markersMap.get(id) ?? null;}, async create({eventId:id,sha256}) {
    if(markersMap.has(id)) return {created:false,...markersMap.get(id)};
    markersMap.set(id,{sha256}); return {created:true};
  }};
  // Deliberately in-memory: this drill does not simulate durable S3 or marker storage.
  const source={async *[Symbol.asyncIterator]() {yield {key:`search-events/v1/${eventId}.json`,body};}};
  service=createEventReplayService({source,markers,connect:()=>amqp.connect(rabbitUrl,{timeout:3000}),
    workerOptions:{scanIntervalMs:1000,stepDelayMs:10,retryMs:20,maxRetryMs:100},
    supervisorOptions:{retryMs:50,maxRetryMs:200}});
  service.start();
  await waitFor(()=>markersMap.size===1 && service.status().worker.scansCompleted>=1,30000);
  service.stop();
  await waitFor(()=>!service.status().broker.closing && !service.status().worker.inFlight,5000);
  // Exercise the real consumer composition, including index preflight. Each
  // instance owns its Elasticsearch client and separate broker connection.
  consumerService=createConsumer();
  await consumerService.start();
  ensure(!consumerService.status().failure && !consumerService.status().consumer.failure && consumerService.status().consumer.worker,"consumer startup failed");
  await waitFor(()=>consumerService.status().consumer.worker.archived>=2 || consumerService.status().consumer.worker.halted,30000);
  consumerService.stop();
  await waitFor(()=>!consumerService.status().consumer.worker.inFlight && !consumerService.status().consumer.closing,5000);
  const result=consumerService.status().consumer.worker;
  ensure(!result.halted && result.archived===2 && result.duplicates===1,"scheduled duplicate handling failed");
  ensure((await admin.checkQueue("search_events_v2")).messageCount===0,"synthetic queue was not drained");
  // A poison delivery must halt and return unacknowledged; clean up ONLY this
  // test's dedicated queue after checking it was requeued.
  liveChannel=await connection.createConfirmChannel(); liveChannel.on("error",()=>{});
  const poison=Buffer.from('{"term":"synthetic-private-marker"}');
  // Deliberately bypass the application's schema-validating publisher to model
  // a malformed external delivery; this channel is test-only and dedicated.
  await new Promise((resolve,reject)=>liveChannel.sendToQueue("search_events_v2",poison,
    {persistent:true},error=>error ? reject(error) : resolve()));
  await liveChannel.close(); liveChannel=null;
  consumerService=createConsumer();
  await consumerService.start();
  ensure(!consumerService.status().failure && !consumerService.status().consumer.failure && consumerService.status().consumer.worker,"consumer restart failed");
  await waitFor(()=>consumerService.status().consumer.worker.halted,30000);
  await waitFor(()=>!consumerService.status().consumer.closing,5000);
  ensure(consumerService.status().consumer.failure==="archive","poison did not halt at validation");
  const returned=await admin.get("search_events_v2",{noAck:false});
  ensure(returned && returned.content.equals(poison),"poison not returned to dedicated queue");
  admin.ack(returned);
  ensure((await admin.checkQueue("search_events_v2")).messageCount===0,"synthetic queue was not drained");
  console.log("PASS: confirmed live and replayed events reached RabbitMQ; the consumer passed index preflight and indexed one unique synthetic record over verified TLS. Poison delivery halted and was requeued.");
} catch {
  console.error("FAIL: disposable event replay stack drill failed; credentials and raw errors suppressed.");
  process.exitCode=1;
} finally {
  consumerService?.stop(); service?.stop(); livePublisher?.dispose();
  try {await liveChannel?.close();} catch {}
  try {await admin?.close();} catch {}
  try {await connection?.close();} catch {}
}
