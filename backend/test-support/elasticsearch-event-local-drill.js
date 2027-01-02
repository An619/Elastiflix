// Invoked only by the disposable Docker security harness; input is synthetic.
// Never point this at an existing cluster or production data.
import { Client } from "@elastic/elasticsearch";
import { createHash } from "node:crypto";
import { createElasticsearchEventIndexStore } from "../src/elasticsearchEventIndexStore.js";
import { isExpectedEventIndex } from "../src/eventIndexPreflight.js";

let client;
const ensure = (condition, error) => {if (!condition) throw new Error(error);};
try {
  let raw = "";
  for await (const chunk of process.stdin) {raw += chunk; if (raw.length > 32000) throw new Error("invalid input");}
  const {port, apiKey, ca, index} = JSON.parse(raw);
  ensure(Number.isInteger(port) && port > 0 && port < 65536 && /^[a-zA-Z0-9+/=_-]+$/.test(apiKey) &&
    typeof ca === "string" && ca.includes("BEGIN CERTIFICATE") &&
    /^elastiflix-search-events-v1-[0-9a-f]{32}$/.test(index), "invalid input");
  client = new Client({node:`https://127.0.0.1:${port}`, auth:{apiKey}, tls:{ca}, maxRetries:0, requestTimeout:10000});
  // Exercise the same metadata response and scoped identity the consumer needs.
  ensure(isExpectedEventIndex(await client.indices.get({index}),index),"event index preflight failed");
  const store = createElasticsearchEventIndexStore({client,index});
  const event = (digit, count) => {
    const eventId = `c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c${digit}`;
    const body = Buffer.from(JSON.stringify({eventId,schemaVersion:1,count,timestamp:"2026-01-01T00:00:00.000Z"}));
    return {key:`search-events/v1/${eventId}.json`,body,sha256:createHash("sha256").update(body).digest("hex")};
  };
  const first = event(1,1);
  ensure((await store.putIfAbsent(first)).created === true,"first write failed");
  ensure((await store.putIfAbsent(first)).created === false,"duplicate not detected");
  let rejected = false;
  try {await store.putIfAbsent(event(1,2));} catch {rejected = true;}
  ensure(rejected,"conflicting ID accepted");
  const parallel = await Promise.all([store.putIfAbsent(event(2,1)),store.putIfAbsent(event(2,1))]);
  ensure(parallel.filter(item => item.created).length === 1 && parallel.filter(item => !item.created).length === 1,"concurrent duplicate failed");
  console.log("PASS: verified-TLS event index preflight passed; indexing created two unique records, rejected an ID conflict and deduplicated concurrent writes.");
} catch {
  console.error("FAIL: disposable event-index drill failed; credentials and raw errors suppressed.");
  process.exitCode = 1;
} finally {try {await client?.close();} catch {}}
