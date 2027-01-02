import { test } from "node:test";
import assert from "node:assert/strict";
import https from "node:https";
import { setDefaultResultOrder } from "node:dns";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createHash } from "node:crypto";
import { Client } from "@elastic/elasticsearch";
import { createElasticsearchEventIndexStore } from "../src/elasticsearchEventIndexStore.js";
import { isExpectedEventIndex } from "../src/eventIndexPreflight.js";

test("official Elasticsearch client uses verified HTTPS for create and duplicate check against a synthetic server", async t => {
  if (spawnSync("openssl",["version"],{stdio:"ignore"}).status !== 0) {t.skip("OpenSSL required");return;}
  setDefaultResultOrder("ipv4first");
  const dir = mkdtempSync(join(tmpdir(),"elastiflix-event-tls-"));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  const key = join(dir,"key.pem"), crt = join(dir,"cert.pem");
  const cert = spawnSync("openssl",["req","-x509","-newkey","rsa:2048","-nodes","-days","1","-keyout",key,"-out",crt,"-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost"],{stdio:"ignore"});
  assert.equal(cert.status,0);
  const index = "elastiflix-search-events-v1-test", id = "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1";
  const body = Buffer.from(JSON.stringify({eventId:id,schemaVersion:1,count:1,timestamp:"2026-01-01T00:00:00.000Z"}));
  const args = {key:`search-events/v1/${id}.json`,body,sha256:createHash("sha256").update(body).digest("hex")};
  let saved = null, calls = 0, unexpectedMapping = false;
  const server = https.createServer({key:readFileSync(key),cert:readFileSync(crt)},(req,res)=>{
    calls++; res.setHeader("x-elastic-product","Elasticsearch"); res.setHeader("content-type","application/json");
    if (req.headers.authorization !== "ApiKey synthetic-key") {res.writeHead(401); res.end(JSON.stringify({error:"denied",status:401})); return;}
    const path = req.url.split("?")[0];
    if (req.method === "GET" && path === `/${index}`) {
      const properties={eventId:{type:"keyword"},schemaVersion:{type:"integer"},count:{type:"long"},
        timestamp:{type:"date"},sha256:{type:"keyword"}};
      if (unexpectedMapping) properties.extra={type:"text"};
      res.end(JSON.stringify({[index]:{aliases:{},mappings:{dynamic:"strict",properties},settings:{}}})); return;
    }
    if (req.method === "PUT" && path === `/${index}/_create/${id}`) {
      let data=""; req.on("data",chunk=>{data+=chunk;}); req.on("end",()=>{
        if (saved) {res.writeHead(409);res.end(JSON.stringify({error:{type:"version_conflict_engine_exception",reason:"conflict"},status:409}));return;}
        saved=JSON.parse(data);res.writeHead(201);res.end(JSON.stringify({_index:index,_id:id,result:"created"}));
      }); return;
    }
    if (req.method === "GET" && path === `/${index}/_doc/${id}` && saved) {
      res.end(JSON.stringify({_index:index,_id:id,found:true,_source:saved})); return;
    }
    res.writeHead(404);res.end(JSON.stringify({error:"not found",status:404}));
  });
  await new Promise((resolve,reject)=>{server.once("error",reject);server.listen(0,"127.0.0.1",resolve);});
  const client = new Client({node:`https://localhost:${server.address().port}`, auth:{apiKey:"synthetic-key"}, tls:{ca:readFileSync(crt)}, maxRetries:0, requestTimeout:3000});
  t.after(async()=>{await client.close();await new Promise(resolve=>server.close(resolve));});
  assert.equal(isExpectedEventIndex(await client.indices.get({index}),index),true);
  unexpectedMapping = true;
  assert.equal(isExpectedEventIndex(await client.indices.get({index}),index),false);
  unexpectedMapping = false;
  const store = createElasticsearchEventIndexStore({client,index});
  assert.deepEqual(await store.putIfAbsent(args),{created:true});
  assert.deepEqual(await store.putIfAbsent(args),{created:false,sha256:args.sha256});
  assert.equal(calls,5);
  const wrong = new Client({node:`https://localhost:${server.address().port}`, auth:{apiKey:"synthetic-key"}, maxRetries:0, requestTimeout:3000});
  try {await assert.rejects(createElasticsearchEventIndexStore({client:wrong,index}).putIfAbsent(args));} finally {await wrong.close();}
  assert.equal(calls,5,"untrusted TLS must not reach HTTP handler");
});
