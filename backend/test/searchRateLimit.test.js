import {test} from "node:test";
import assert from "node:assert/strict";
import {createSearchRateLimit, searchRateLimitConfig} from "../src/searchRateLimit.js";

test("rate limit is explicit opt-in and rejects incomplete or unsafe settings",()=>{
  assert.equal(searchRateLimitConfig({}),null);
  assert.equal(searchRateLimitConfig({SEARCH_RATE_LIMIT_ENABLED:"false"}),null);
  const env={SEARCH_RATE_LIMIT_ENABLED:"true",SEARCH_RATE_LIMIT_PER_SECOND:"5",SEARCH_RATE_LIMIT_BURST:"10"};
  assert.deepEqual(searchRateLimitConfig(env),{perSecond:5,burst:10});
  for (const bad of [
    {...env,SEARCH_RATE_LIMIT_ENABLED:"TRUE"}, {...env,SEARCH_RATE_LIMIT_PER_SECOND:"0"},
    {...env,SEARCH_RATE_LIMIT_PER_SECOND:"1e2"}, {...env,SEARCH_RATE_LIMIT_PER_SECOND:"10001"},
    {...env,SEARCH_RATE_LIMIT_BURST:"100001"}, {...env,SEARCH_RATE_LIMIT_BURST:undefined},
  ]) assert.throws(()=>searchRateLimitConfig(bad),/invalid search rate limit/);
});

test("burst drains, refills at bounded rate and backward clock cannot create tokens",()=>{
  let time=1000;const take=createSearchRateLimit({perSecond:2,burst:2,now:()=>time});
  assert.equal(take().allowed,true);assert.equal(take().allowed,true);
  assert.deepEqual(take(),{allowed:false,retryAfter:1});
  time=1499;assert.equal(take().allowed,false);
  time=1500;assert.equal(take().allowed,true);
  time=1200;assert.equal(take().allowed,false);
  time=2000;assert.equal(take().allowed,true);
  time=100000;assert.equal(take().allowed,true);assert.equal(take().allowed,true);assert.equal(take().allowed,false);
});

test("bad clocks fail closed and invalid constructor options fail",()=>{
  let time=NaN;const take=createSearchRateLimit({perSecond:1,burst:1,now:()=>time});
  assert.equal(take().allowed,false);time=0;assert.equal(take().allowed,true);time=Infinity;assert.equal(take().allowed,false);
  assert.throws(()=>createSearchRateLimit({perSecond:0,burst:1}));
  assert.throws(()=>createSearchRateLimit({perSecond:1,burst:1,now:null}));
});
