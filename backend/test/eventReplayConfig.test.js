import {test} from "node:test";
import assert from "node:assert/strict";
import {eventReplayConfig} from "../src/eventReplayConfig.js";
const env={EVENT_REPLAY_ENABLED:"true",EVENT_REPLAY_REGION:"us-east-2",EVENT_REPLAY_ARCHIVE_BUCKET:"archive-test",
  EVENT_REPLAY_MARKER_BUCKET:"marker-test",EVENT_REPLAY_EXPECTED_BUCKET_OWNER:"123456789012",
  EVENT_REPLAY_KMS_KEY_ARN:"arn:aws:kms:us-east-2:123456789012:key/01234567-89ab-cdef-0123-456789abcdef",
  EVENT_REPLAY_GENERATION:"generation-1",EVENT_REPLAY_RABBITMQ_USER:"replay",EVENT_REPLAY_RABBITMQ_HOST:"amqps://rabbit.test:5671"};
const readFile=p=>p.endsWith("-password") ? "pass@word\n" : "-----BEGIN CERTIFICATE-----\nCA\n-----END CERTIFICATE-----";
test("replay opts in to Ohio, fixed mounts and TLS with exact owner KMS",()=>{
  const paths=[];const c=eventReplayConfig({env,readFile:p=>{paths.push(p);return readFile(p);}});
  assert.equal(c.expectedBucketOwner,"123456789012");assert.equal(new URL(c.rabbitUrl).password,"pass%40word");
  assert.deepEqual(paths,["/run/secrets/elastiflix/event-replay-rabbitmq-password","/run/secrets/elastiflix/rabbitmq-ca.crt"]);
  for (const change of [{EVENT_REPLAY_ENABLED:"false"},{EVENT_REPLAY_REGION:"us-east-1"},{EVENT_REPLAY_ARCHIVE_BUCKET:"bad..name"},
    {EVENT_REPLAY_EXPECTED_BUCKET_OWNER:"000"},{EVENT_REPLAY_KMS_KEY_ARN:"arn:aws:kms:us-east-2:999999999999:key/01234567-89ab-cdef-0123-456789abcdef"},
    {EVENT_REPLAY_GENERATION:"../bad"},{EVENT_REPLAY_RABBITMQ_HOST:"amqp://broker.test"},
    {EVENT_REPLAY_RABBITMQ_HOST:"amqps://foo:bar@broker.test"}]) assert.throws(()=>eventReplayConfig({env:{...env,...change},readFile}));
  assert.throws(()=>eventReplayConfig({env,readFile:()=>{throw Error("sensitive");}}),/unavailable/);
});
test("standalone replay remains disabled by default with sanitized errors",async()=>{
  const {spawnSync}=await import("node:child_process");
  const result=spawnSync(process.execPath,["src/eventReplayMain.js"],{cwd:process.cwd(),
    env:{...process.env,EVENT_REPLAY_ENABLED:"false",EVENT_REPLAY_RABBITMQ_HOST:"secret-value"},encoding:"utf8",timeout:10000});
  assert.equal(result.status,1);assert.match(result.stdout,/configuration_or_startup_failed/);
  assert.doesNotMatch(result.stdout+result.stderr,/secret-value/);
});
