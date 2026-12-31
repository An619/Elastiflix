// Explicitly invoked worker; never imported by the public search application.
// Fixed status messages only: do not print credentials, endpoint or exceptions.
import {Client} from "@elastic/elasticsearch";
import amqp from "amqplib";
import {eventConsumerConfig} from "./eventConsumerConfig.js";
import {createEventConsumerApplication} from "./eventConsumerApplication.js";

let app, timer, stopping=false;
function emit(event) {console.log(JSON.stringify({service:"event-consumer",event}));}
function shutdown(code) {
  if (stopping) return;
  stopping=true; clearInterval(timer); app?.stop(); emit(code ? "halted" : "stopping");
  // Bound the process lifetime; termination does not prove pending I/O was saved.
  setTimeout(()=>process.exit(code),5000).unref();
  process.exitCode=code;
}
try {
  const config=eventConsumerConfig();
  const client=new Client({node:config.esHost,auth:{apiKey:config.apiKey},tls:{ca:config.esCA,rejectUnauthorized:true},
    maxRetries:0,requestTimeout:10000});
  app=createEventConsumerApplication({client,index:config.index,
    connect:()=>amqp.connect(config.rabbitUrl,{ca:config.rabbitCA,rejectUnauthorized:true,timeout:10000})});
  process.once("SIGTERM",()=>shutdown(0));process.once("SIGINT",()=>shutdown(0));
  // Monitor even while start awaits I/O. Orchestration must alert and restart
  // only after human review; a poison message would otherwise create a loop.
  const startupDeadline=performance.now()+30000;
  timer=setInterval(()=>{
    const state=app.status();
    if (state.failure || state.consumer.failure || state.consumer.worker?.halted) shutdown(1);
    else if (!state.consumer.worker && performance.now()>=startupDeadline) {emit("startup_stalled");shutdown(1);}
    else if (state.consumer.worker?.stalled) {emit("stalled");shutdown(1);}
  },1000);
  await app.start();
  if (app.status().failure || app.status().consumer.failure) shutdown(1);
  else if (!stopping) emit("started");
} catch {
  emit("configuration_or_startup_failed");
  shutdown(1);
}
