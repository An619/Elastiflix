// Configuration for an opt-in, dedicated event consumer. No network I/O.
import {readFileSync} from "node:fs";
const ROOT = "/run/secrets/elastiflix";
const FILES = Object.freeze({key:`${ROOT}/event-consumer-es-api-key`, esCA:`${ROOT}/elasticsearch-http-ca.crt`,
  rabbitPassword:`${ROOT}/event-consumer-rabbitmq-password`, rabbitCA:`${ROOT}/rabbitmq-ca.crt`});

function endpoint(input, protocol) {
  let url;
  try {url = new URL(input);} catch {throw new Error("invalid event consumer endpoint");}
  if (url.protocol !== protocol || !url.hostname || url.username || url.password || url.search || url.hash ||
      (url.pathname !== "/" && url.pathname !== "")) throw new Error("invalid event consumer endpoint");
  return url;
}
function readBounded(readFile, path, max) {
  let value;
  try {value=readFile(path, "utf8");} catch {throw new Error("event consumer secret unavailable");}
  if (typeof value !== "string" || value.length === 0 || value.length > max || value.includes("\0")) {
    throw new Error("invalid event consumer secret");
  }
  return value;
}
/** Explicitly selected mode, fixed mount paths, no environment secret fallback.
 * Returns sensitive values for client construction; never log this object.
 * No queue, index, IAM or Kubernetes resources are created here.
 */
export function eventConsumerConfig({env=process.env,readFile=readFileSync}={}) {
  if (env.EVENT_CONSUMER_ENABLED !== "true") throw new Error("event consumer not explicitly enabled");
  const es=endpoint(env.EVENT_CONSUMER_ES_HOST,"https:"), rabbit=endpoint(env.EVENT_CONSUMER_RABBITMQ_HOST,"amqps:");
  const index=env.EVENT_CONSUMER_ES_INDEX;
  if (typeof index !== "string" || !/^elastiflix-search-events-v1-[a-z0-9][a-z0-9-]{0,62}$/.test(index)) throw new Error("invalid event consumer index");
  const user=env.EVENT_CONSUMER_RABBITMQ_USER;
  if (typeof user !== "string" || !/^[A-Za-z0-9._-]{1,128}$/.test(user)) throw new Error("invalid event consumer broker user");
  const apiKey=readBounded(readFile,FILES.key,4096).replace(/\r?\n$/, "");
  const password=readBounded(readFile,FILES.rabbitPassword,4096).replace(/\r?\n$/, "");
  const esCA=readBounded(readFile,FILES.esCA,65536), rabbitCA=readBounded(readFile,FILES.rabbitCA,65536);
  if (!/^[A-Za-z0-9+/=_-]+$/.test(apiKey) || !password || /[\r\n]/.test(password) ||
      !esCA.includes("-----BEGIN CERTIFICATE-----") || !rabbitCA.includes("-----BEGIN CERTIFICATE-----")) throw new Error("invalid event consumer secret");
  rabbit.username=user; rabbit.password=password;
  return {esHost:es.href, index, apiKey, esCA, rabbitUrl:rabbit.href, rabbitCA};
}
