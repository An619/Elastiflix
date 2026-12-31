// No network I/O; values returned here may contain secrets and must never be logged.
import {readFileSync} from "node:fs";
const ROOT="/run/secrets/elastiflix";
const bucketPattern=/^(?!\d+\.\d+\.\d+\.\d+$)[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$/;
function bucket(value) {return typeof value === "string" && bucketPattern.test(value) && !value.includes("..");}
function file(readFile,path,max) {
  let value;
  try {value=readFile(path,"utf8");} catch {throw new Error("event replay secret unavailable");}
  if (typeof value !== "string" || !value.length || value.length>max || value.includes("\0")) throw new Error("invalid event replay secret");
  return value;
}
export function eventReplayConfig({env=process.env,readFile=readFileSync}={}) {
  if (env.EVENT_REPLAY_ENABLED !== "true" || env.EVENT_REPLAY_REGION !== "us-east-2") throw new Error("event replay not enabled for Ohio");
  const {EVENT_REPLAY_ARCHIVE_BUCKET:archiveBucket,EVENT_REPLAY_MARKER_BUCKET:markerBucket,
    EVENT_REPLAY_EXPECTED_BUCKET_OWNER:owner,EVENT_REPLAY_KMS_KEY_ARN:kmsKeyId,
    EVENT_REPLAY_GENERATION:generation,EVENT_REPLAY_RABBITMQ_USER:user}=env;
  if (!bucket(archiveBucket) || !bucket(markerBucket) || !/^\d{12}$/.test(owner ?? "") ||
      typeof kmsKeyId !== "string" || !new RegExp(`^arn:aws:kms:us-east-2:${owner}:key/[0-9a-fA-F-]{36}$`).test(kmsKeyId) ||
      typeof generation !== "string" || !/^[a-z0-9][a-z0-9-]{0,62}$/.test(generation) ||
      typeof user !== "string" || !/^[A-Za-z0-9._-]{1,128}$/.test(user)) throw new Error("invalid event replay configuration");
  let rabbit;
  try {rabbit=new URL(env.EVENT_REPLAY_RABBITMQ_HOST);} catch {throw new Error("invalid event replay broker endpoint");}
  if (rabbit.protocol !== "amqps:" || !rabbit.hostname || rabbit.username || rabbit.password || rabbit.search || rabbit.hash ||
      (rabbit.pathname !== "/" && rabbit.pathname !== "")) throw new Error("invalid event replay broker endpoint");
  const password=file(readFile,`${ROOT}/event-replay-rabbitmq-password`,4096).replace(/\r?\n$/, "");
  const rabbitCA=file(readFile,`${ROOT}/rabbitmq-ca.crt`,65536);
  if (!password || /[\r\n]/.test(password) || !rabbitCA.includes("-----BEGIN CERTIFICATE-----")) throw new Error("invalid event replay secret");
  rabbit.username=user;rabbit.password=password;
  return {archiveBucket,markerBucket,expectedBucketOwner:owner,kmsKeyId,generation,rabbitUrl:rabbit.href,rabbitCA};
}
