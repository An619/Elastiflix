// Disposable localhost-only RabbitMQ TLS drill. Synthetic credentials via stdin.
import amqp from "amqplib";
import {eventArchiveBrokerTLS} from "../src/eventArchiveBrokerTLS.js";
import {createConfirmedEventPublisher} from "../src/confirmedEventPublisher.js";

let connection, channel, publisher;
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const assert=(condition)=>{if (!condition) throw Error("synthetic check failed");};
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
  const deadline=Date.now()+120000;
  while (!connection) {
    try {connection=await amqp.connect(config.url,config.options);}
    catch {if(Date.now()>=deadline)throw Error("broker startup timeout");await pause(1000);}
  }
  connection.on("error",()=>{});
  channel=await connection.createConfirmChannel();channel.on("error",()=>{});
  await channel.assertQueue("search_events_v2",{durable:true});
  publisher=createConfirmedEventPublisher({channel,queue:"search_events_v2"});
  const event=Buffer.from(JSON.stringify({eventId:"c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1",schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
  assert(await publisher.publish(event));
  const delivery=await channel.get("search_events_v2",{noAck:false});
  assert(delivery && delivery.content.equals(event));channel.ack(delivery);
  await rejectTls(config.url,{rejectUnauthorized:true,timeout:10000},
    ["DEPTH_ZERO_SELF_SIGNED_CERT","SELF_SIGNED_CERT_IN_CHAIN","UNABLE_TO_VERIFY_LEAF_SIGNATURE"]);
  await rejectTls(config.url,{...config.options,servername:"wrong.invalid"},["ERR_TLS_CERT_ALTNAME_INVALID"]);
  const wrong=new URL(config.url);wrong.password="wrong-"+password;
  let denied=false;
  try {const bad=await amqp.connect(wrong.href,config.options);try {await bad.close();} catch {}}
  catch (error) {denied=/ACCESS_REFUSED|403/.test(String(error?.message));}
  assert(denied);
  console.log("PASS: private-CA AMQPS confirmed a synthetic event; wrong CA, hostname and credentials were rejected.");
} catch {
  console.error("FAIL: disposable AMQPS drill failed; credentials and error details suppressed.");process.exitCode=1;
} finally {
  publisher?.dispose();
  try {await channel?.close();} catch {}
  try {await connection?.close();} catch {}
}
