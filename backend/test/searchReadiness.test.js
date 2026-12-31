import { test } from "node:test";
import assert from "node:assert/strict";
import { createSearchReadiness } from "../src/searchReadiness.js";
const good = () => ({timed_out:false,_shards:{failed:0,successful:1},hits:{hits:[]}});

test("only complete successful term-free searches are ready", async()=>{
  let calls=0;
  const client={async performRequest(query){calls++;assert.deepEqual(query,{size:0,track_total_hits:false,query:{match_all:{}}});return good();}};
  const probe=createSearchReadiness({client,cacheMs:0});assert.equal(await probe.check(),true);assert.equal(calls,1);
  for(const response of [{}, {...good(),timed_out:true}, {...good(),_shards:{failed:1,successful:1}},
    {...good(),_shards:{failed:0,successful:0}}, {...good(),hits:{} }]) {
    assert.equal(await createSearchReadiness({client:{async performRequest(){return response;}},cacheMs:0}).check(),false);
  }
  assert.equal(await createSearchReadiness({client:{async performRequest(){throw Error("sensitive");}},cacheMs:0}).check(),false);
});

test("concurrent probes share a request and briefly cache a result",async()=>{
  let resolve,calls=0,time=0;
  const probe=createSearchReadiness({client:{performRequest(){calls++;return new Promise(r=>{resolve=r;});}},cacheMs:100,now:()=>time});
  const one=probe.check(),two=probe.check();await Promise.resolve();resolve(good());
  assert.deepEqual(await Promise.all([one,two]),[true,true]);assert.equal(calls,1);
  time=99;assert.equal(await probe.check(),true);assert.equal(calls,1);
  time=100;const three=probe.check();await Promise.resolve();resolve(good());assert.equal(await three,true);assert.equal(calls,2);
});

test("a hung dependency times out, does not overlap and later recovers",async()=>{
  let release,calls=0;
  const probe=createSearchReadiness({client:{performRequest(){calls++;return new Promise(r=>{release=r;});}},timeoutMs:10,cacheMs:0});
  assert.equal(await probe.check(),false);assert.equal(await probe.check(),false);assert.equal(calls,1);
  release(good());await new Promise(r=>setImmediate(r));
  const pending=probe.check();await Promise.resolve();release(good());assert.equal(await pending,true);assert.equal(calls,2);
});
