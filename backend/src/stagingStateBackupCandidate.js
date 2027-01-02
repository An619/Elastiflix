// Unwired candidate only: no CLI, AWS client creation, lock acquisition or scheduling.
// Never use with real state until the separate AWS, identity and recovery gates pass.
import { createHash } from "node:crypto";

const SOURCE_KEY = "eks/staging/terraform.tfstate";
const TARGET_PREFIX = "state-backups/eks-staging/";
const MAX_BYTES = 1024 * 1024;
const validVersion = value => typeof value === "string" && value !== "null" && /^[\x21-\x7e]{1,1024}$/.test(value);
const sha256 = data => createHash("sha256").update(data).digest("base64");

async function readExact(response, expectedVersion) {
  const body = response?.Body;
  if (response?.VersionId !== expectedVersion || !Number.isSafeInteger(response?.ContentLength) ||
      response.ContentLength < 1 || response.ContentLength > MAX_BYTES ||
      !body || typeof body[Symbol.asyncIterator] !== "function") {
    body?.destroy?.();
    throw new Error("invalid versioned object");
  }
  const chunks = []; let total = 0;
  try {
    for await (const chunk of body) {
      if (!(chunk instanceof Uint8Array)) throw new Error("invalid object stream");
      total += chunk.byteLength;
      if (total > response.ContentLength || total > MAX_BYTES) throw new Error("oversized object stream");
      chunks.push(Buffer.from(chunk));
    }
    if (total !== response.ContentLength) throw new Error("short object stream");
    return Buffer.concat(chunks, total);
  } catch {
    body.destroy?.();
    throw new Error("object stream failed");
  } finally {
    for (const chunk of chunks) chunk.fill(0);
  }
}

/**
 * The caller must coordinate source locking and establish the exact source
 * version before invoking this. Inject a separately reviewed one-attempt SDK
 * client and command constructors; this function cannot enforce SDK retry,
 * endpoint, credential, timeout, IAM or bucket controls. Any failure once the
 * PUT begins is an ambiguous potential write. Do not automatically retry or
 * delete: reconcile the exact candidate key/version under a reviewed procedure.
 * A successful point-in-time byte check is not a restore or independent backup.
 */
export async function copyStagingStateVersion({client, GetObjectCommand, PutObjectCommand,
  primaryBucket, recoveryBucket, expectedAccount, sourceVersion, backupId}) {
  if (!client || typeof client.send !== "function" || typeof GetObjectCommand !== "function" ||
      typeof PutObjectCommand !== "function" || !/^\d{12}$/.test(expectedAccount ?? "") ||
      !/^elastiflix-staging-state-[a-z0-9]{12,32}$/.test(primaryBucket ?? "") ||
      !/^elastiflix-staging-recovery-[a-z0-9]{12,32}$/.test(recoveryBucket ?? "") ||
      !validVersion(sourceVersion) || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(backupId ?? "")) {
    throw new Error("invalid synthetic backup candidate configuration");
  }
  const targetKey = `${TARGET_PREFIX}${backupId}.tfstate`;
  let source, copy, stage = "source_read";
  try {
    source = await readExact(await client.send(new GetObjectCommand({Bucket:primaryBucket, Key:SOURCE_KEY,
      VersionId:sourceVersion, ExpectedBucketOwner:expectedAccount})), sourceVersion);
    const checksum = sha256(source);
    stage = "put_started"; // From here onward a failed request may have written an object.
    const put = await client.send(new PutObjectCommand({Bucket:recoveryBucket, Key:targetKey,
      ExpectedBucketOwner:expectedAccount, Body:source, ContentLength:source.length,
      IfNoneMatch:"*", ServerSideEncryption:"AES256", ChecksumSHA256:checksum}));
    if (!validVersion(put?.VersionId)) throw new Error("missing destination version");
    stage = "verification";
    copy = await readExact(await client.send(new GetObjectCommand({Bucket:recoveryBucket, Key:targetKey,
      VersionId:put.VersionId, ExpectedBucketOwner:expectedAccount})), put.VersionId);
    if (copy.length !== source.length || sha256(copy) !== checksum) throw new Error("verification mismatch");
    // This record contains sensitive identifiers and a digest; protect it and
    // do not print or commit it. State bytes are never returned.
    return {targetKey, targetVersion:put.VersionId, sourceVersion, sha256:checksum};
  } catch {
    throw new Error(`state backup candidate failed: ${stage}`);
  } finally {
    source?.fill(0);
    copy?.fill(0);
  }
}
