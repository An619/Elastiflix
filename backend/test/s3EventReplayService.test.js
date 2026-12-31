import { test } from "node:test";
import assert from "node:assert/strict";
import { createS3EventReplayService } from "../src/s3EventReplayService.js";

test("composition fails closed on incomplete settings before any connection",()=>{
  let calls=0;
  const valid={client:{send(){calls++;}},connect(){calls++;},archiveBucket:"archive",markerBucket:"marker",
    expectedBucketOwner:"123456789012",kmsKeyId:"key",generation:"generation-1"};
  for(const invalid of [{archiveBucket:""},{markerBucket:""},{expectedBucketOwner:""},{kmsKeyId:""},
    {generation:"../invalid"},{connect:null},{maxPages:0}]) {
    assert.throws(()=>createS3EventReplayService({...valid,...invalid}));
  }
  const service=createS3EventReplayService(valid);
  assert.equal(service.status().started,false);
  assert.equal(calls,0); service.stop();
});
