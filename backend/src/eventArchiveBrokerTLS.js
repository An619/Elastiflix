// Explicit private-CA AMQPS configuration for archive-mode publishing.
// Returned values contain credentials; never log or serialize them.
import {readFileSync} from "node:fs";
const ROOT="/run/secrets/elastiflix";
function read(readFile,path,max) {
  let value;
  try {value=readFile(path,"utf8");} catch {throw new Error("archive broker mount unavailable");}
  if (typeof value!=="string" || !value.length || value.length>max || value.includes("\0")) throw new Error("invalid archive broker mount");
  return value;
}
export function eventArchiveBrokerTLS({env=process.env,readFile=readFileSync}={}) {
  if (env.EVENT_ARCHIVE_BROKER_TLS !== "true") throw new Error("archive broker TLS not enabled");
  let endpoint;
  try {endpoint=new URL(env.EVENT_ARCHIVE_BROKER_HOST);} catch {throw new Error("invalid archive broker endpoint");}
  if (endpoint.protocol!=="amqps:" || !endpoint.hostname || endpoint.username || endpoint.password ||
      endpoint.search || endpoint.hash || (endpoint.pathname!=="/" && endpoint.pathname!=="")) {
    throw new Error("invalid archive broker endpoint");
  }
  const user=env.EVENT_ARCHIVE_BROKER_USER;
  if (typeof user!=="string" || !/^[A-Za-z0-9._-]{1,128}$/.test(user)) throw new Error("invalid archive broker user");
  const password=read(readFile,`${ROOT}/rabbitmq-password`,4096).replace(/\r?\n$/,"");
  const ca=read(readFile,`${ROOT}/rabbitmq-ca.crt`,65536);
  if (!password || /[\r\n]/.test(password) || !ca.includes("-----BEGIN CERTIFICATE-----")) throw new Error("invalid archive broker mount");
  endpoint.username=user;endpoint.password=password;
  return {url:endpoint.href,options:{ca,rejectUnauthorized:true,timeout:10000}};
}
