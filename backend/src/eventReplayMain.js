// Explicitly invoked replay candidate; never started by public search.
// No exception text, endpoints, object names or credentials are logged.
import {S3Client} from "@aws-sdk/client-s3";
import amqp from "amqplib";
import {eventReplayConfig} from "./eventReplayConfig.js";
import {archiveS3ClientOptions} from "./archiveS3ClientOptions.js";
import {createS3EventReplayService} from "./s3EventReplayService.js";
import {drainEventReplayService} from "./eventReplayService.js";

let service,client,timer,stopping=false,lastFailure=null;
function emit(event) {console.log(JSON.stringify({service:"event-replay",event}));}
async function shutdown(code) {
  if (stopping) return;
  stopping=true;clearInterval(timer);
  emit(code ? "halting" : "stopping");
  // Deadline bounds waiting, not underlying I/O; an interrupted publication
  // may duplicate and a marker is not proof of downstream consumption.
  const force=setTimeout(()=>process.exit(code),7000);force.unref();
  if (service) {
    const result=await drainEventReplayService({service,timeoutMs:5000});
    if (result.state !== "settled") {emit("drain_incomplete");code=1;}
  }
  client?.destroy();
  process.exitCode=code;
}
try {
  const config=eventReplayConfig();
  client=new S3Client(archiveS3ClientOptions());
  service=createS3EventReplayService({client,connect:()=>amqp.connect(config.rabbitUrl,
    {ca:config.rabbitCA,rejectUnauthorized:true,timeout:10000}),archiveBucket:config.archiveBucket,
    markerBucket:config.markerBucket,expectedBucketOwner:config.expectedBucketOwner,
    kmsKeyId:config.kmsKeyId,generation:config.generation});
  process.once("SIGTERM",()=>void shutdown(0));process.once("SIGINT",()=>void shutdown(0));
  timer=setInterval(()=>{
    const s=service.status();
    if (s.worker.stalled || s.broker.stalled) {emit("stalled");void shutdown(1);return;}
    if (["invalid","marker_conflict"].includes(s.worker.lastFailure)) {emit("record_blocked");void shutdown(1);return;}
    const issue=s.worker.lastFailure || (s.broker.consecutiveFailures ? "broker" : null);
    if (issue !== lastFailure) {emit(issue ? "retrying" : "recovered");lastFailure=issue;}
  },1000);
  service.start();emit("started");
} catch {emit("configuration_or_startup_failed");void shutdown(1);}
