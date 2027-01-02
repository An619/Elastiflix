import {test} from "node:test";
import assert from "node:assert/strict";
import {Readable} from "node:stream";
import {createHash} from "node:crypto";
import {copyStagingStateVersion} from "../src/stagingStateBackupCandidate.js";

class GetObjectCommand { constructor(input) { this.input=input; } }
class PutObjectCommand { constructor(input) { this.input=input; } }
const input = {GetObjectCommand, PutObjectCommand, primaryBucket:"elastiflix-staging-state-abcdefghijkl",
  recoveryBucket:"elastiflix-staging-recovery-abcdefghijkl", expectedAccount:"123456789012",
  sourceVersion:"source+version/1=", backupId:"12345678-1234-4123-8123-123456789abc"};
const bytes=Buffer.from('{"synthetic":true}');
const checksum=createHash("sha256").update(bytes).digest("base64");
function client({source={}, put={}, target={}, putError=false}={}) {
  const calls=[]; let saved;
  return {calls, async send(command) {
    calls.push(command);
    if(command instanceof PutObjectCommand) {
      if(putError) throw Error("private provider error");
      saved=Buffer.from(command.input.Body);
      return {VersionId:"target-version",...put};
    }
    if(calls.length===1) return {VersionId:input.sourceVersion,ContentLength:bytes.length,Body:Readable.from([bytes]),...source};
    return {VersionId:"target-version",ContentLength:saved.length,Body:Readable.from([saved]),...target};
  }};
}

test("copies an explicit source version with conditional encryption and verifies returned version bytes", async()=>{
  const fake=client(); const record=await copyStagingStateVersion({...input,client:fake});
  assert.equal(fake.calls.length,3);
  const [get,put,verify]=fake.calls.map(c=>c.input);
  assert.deepEqual(get,{Bucket:input.primaryBucket,Key:"eks/staging/terraform.tfstate",VersionId:input.sourceVersion,ExpectedBucketOwner:input.expectedAccount});
  assert.equal(put.Key,`state-backups/eks-staging/${input.backupId}.tfstate`);
  assert.equal(put.IfNoneMatch,"*"); assert.equal(put.ServerSideEncryption,"AES256");
  assert.equal(put.ChecksumSHA256,checksum); assert.equal(put.ContentLength,bytes.length);
  assert.equal(verify.VersionId,"target-version"); assert.equal(verify.ExpectedBucketOwner,input.expectedAccount);
  assert.deepEqual(record,{targetKey:put.Key,targetVersion:"target-version",sourceVersion:input.sourceVersion,sha256:checksum});
  assert.equal(put.Body.every(byte=>byte===0),true); // best effort memory clearing after return
});

test("rejects bad configuration before any IO",async()=>{
  for(const update of [{sourceVersion:"null"},{backupId:"../bad"},{expectedAccount:"bad"},
    {primaryBucket:"existing-state"},{recoveryBucket:input.primaryBucket},{sourceVersion:"\nprivate"}]) {
    const fake=client(); await assert.rejects(copyStagingStateVersion({...input,...update,client:fake}),/invalid synthetic backup/);
    assert.equal(fake.calls.length,0);
  }
});

test("missing source version, invalid length or wrong version fail before put",async()=>{
  for(const source of [{VersionId:"other"},{VersionId:undefined},{ContentLength:0},
    {ContentLength:1048577},{ContentLength:bytes.length+1},{Body:Readable.from(["bad"])}]) {
    const fake=client({source});
    await assert.rejects(copyStagingStateVersion({...input,client:fake}),/source_read/);
    assert.equal(fake.calls.length,1);
  }
});

test("put failures and missing returned versions stop without automatic retry",async()=>{
  for(const options of [{putError:true},{put:{VersionId:undefined}},{put:{VersionId:"null"}}]) {
    const fake=client(options);
    await assert.rejects(copyStagingStateVersion({...input,client:fake}),error=>{
      assert.equal(error.message,"state backup candidate failed: put_started");
      assert.doesNotMatch(error.message,/private/); return true;
    });
    assert.equal(fake.calls.length,2);
  }
});

test("wrong target version, truncation or corrupted content fail after the possible write",async()=>{
  for(const target of [{VersionId:"other"},{ContentLength:bytes.length+1},
    {Body:Readable.from([Buffer.from('x'.repeat(bytes.length))])}]) {
    const fake=client({target});
    await assert.rejects(copyStagingStateVersion({...input,client:fake}),/verification/);
    assert.equal(fake.calls.length,3);
  }
});
