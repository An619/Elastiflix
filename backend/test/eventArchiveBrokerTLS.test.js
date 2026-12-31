import {test} from "node:test";
import assert from "node:assert/strict";
import {eventArchiveBrokerTLS} from "../src/eventArchiveBrokerTLS.js";
const env={EVENT_ARCHIVE_BROKER_TLS:"true",EVENT_ARCHIVE_BROKER_HOST:"amqps://broker.test:5671",EVENT_ARCHIVE_BROKER_USER:"producer"};
const readFile=p=>p.endsWith("-password") ? "secret@synthetic\n" : "-----BEGIN CERTIFICATE-----\nsynthetic\n-----END CERTIFICATE-----";
test("archive broker TLS uses fixed secret mounts and verified AMQPS",()=>{
  const paths=[];const result=eventArchiveBrokerTLS({env,readFile:p=>{paths.push(p);return readFile(p);}});
  assert.equal(new URL(result.url).password,"secret%40synthetic");assert.equal(result.options.rejectUnauthorized,true);
  assert.deepEqual(paths,["/run/secrets/elastiflix/rabbitmq-password","/run/secrets/elastiflix/rabbitmq-ca.crt"]);
  for(const change of [{EVENT_ARCHIVE_BROKER_TLS:"false"},{EVENT_ARCHIVE_BROKER_HOST:"amqp://broker.test"},
    {EVENT_ARCHIVE_BROKER_HOST:"amqps://user:secret@broker.test"},{EVENT_ARCHIVE_BROKER_HOST:"amqps://broker.test/path"},
    {EVENT_ARCHIVE_BROKER_HOST:"amqps://broker.test/?x=y"},{EVENT_ARCHIVE_BROKER_USER:"bad@user"}])
    assert.throws(()=>eventArchiveBrokerTLS({env:{...env,...change},readFile}));
  assert.throws(()=>eventArchiveBrokerTLS({env,readFile:()=>{throw Error("sensitive");}}),/mount unavailable/);
  assert.throws(()=>eventArchiveBrokerTLS({env,readFile:p=>p.endsWith("-password")?"bad\nsecret":readFile(p)}));
});
