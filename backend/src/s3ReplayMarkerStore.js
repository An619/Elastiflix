// Offline candidate, not connected to AWS or the application. A durable marker
// records broker-confirmed publication, NOT consumer processing or deduplication.
const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const SHA = /^[0-9a-f]{64}$/;
const GENERATION = /^[a-z0-9][a-z0-9-]{0,62}$/;
const MAX_MARKER_BYTES = 512;

async function readBody(response) {
  const stream = response?.Body;
  if (!stream || typeof stream[Symbol.asyncIterator] !== "function" ||
      (response.ContentLength !== undefined && (!Number.isSafeInteger(response.ContentLength) ||
        response.ContentLength < 0 || response.ContentLength > MAX_MARKER_BYTES))) {
    stream?.destroy?.();
    throw new Error("invalid replay marker stream");
  }
  const chunks = []; let length = 0;
  try {
    for await (const chunk of stream) {
      if (!(chunk instanceof Uint8Array)) throw new Error("invalid replay marker bytes");
      length += chunk.byteLength;
      if (length > MAX_MARKER_BYTES) throw new Error("replay marker too large");
      chunks.push(Buffer.from(chunk));
    }
  } catch (error) { stream.destroy?.(); throw error; }
  if (response.ContentLength !== undefined && response.ContentLength !== length) throw new Error("truncated replay marker");
  return Buffer.concat(chunks, length);
}

/**
 * Isolates immutable markers by explicitly selected replay generation. Marker
 * lifecycle must outlive the associated replay; generation changes require an
 * intentional rebuild. Restrict access so only trusted writers can create
 * markers; protect marker integrity and prevent premature deletion. Replays are at-least
 * once: a crash after publish and before marker write, or concurrent workers,
 * can duplicate delivery. A consumer must deduplicate atomically with its own
 * side effects. Conditional S3 semantics, IAM, SSE-KMS, consistency and bucket
 * policy need real verification. This adapter does not provision any resources.
 */
export function createS3ReplayMarkerStore({client, GetObjectCommand, PutObjectCommand, bucket, expectedBucketOwner, kmsKeyId, generation}) {
  if (!client || typeof client.send !== "function" || typeof GetObjectCommand !== "function" || typeof PutObjectCommand !== "function" ||
      typeof bucket !== "string" || !bucket.trim() || !/^\d{12}$/.test(expectedBucketOwner ?? "") ||
      typeof kmsKeyId !== "string" || !kmsKeyId.trim() || typeof generation !== "string" || !GENERATION.test(generation)) {
    throw new Error("invalid replay marker configuration");
  }
  const common = {Bucket: bucket, ExpectedBucketOwner: expectedBucketOwner};
  function keyFor(eventId) {
    if (typeof eventId !== "string" || !ID.test(eventId)) throw new Error("invalid marker event ID");
    return `search-event-replay/v1/${generation}/${eventId}.json`;
  }
  async function read({eventId}) {
    const Key = keyFor(eventId);
    let response;
    try { response = await client.send(new GetObjectCommand({...common, Key})); }
    catch (error) {
      // NoSuchBucket, access errors and generic HTTP 404 are not evidence that
      // a marker is absent. Only an explicit NoSuchKey can permit a publish.
      if (error?.name === "NoSuchKey") return null;
      throw error;
    }
    const bytes = await readBody(response);
    let record;
    try { record = JSON.parse(bytes.toString("utf8")); } catch { throw new Error("invalid replay marker"); }
    if (!record || typeof record !== "object" || Array.isArray(record) || record.eventId !== eventId ||
        record.schemaVersion !== 1 || typeof record.sha256 !== "string" || !SHA.test(record.sha256) ||
        !bytes.equals(Buffer.from(JSON.stringify({eventId, schemaVersion: 1, sha256: record.sha256})))) {
      throw new Error("invalid replay marker");
    }
    return {sha256: record.sha256};
  }
  async function create({eventId, sha256}) {
    const Key = keyFor(eventId);
    if (typeof sha256 !== "string" || !SHA.test(sha256)) throw new Error("invalid marker checksum");
    const Body = Buffer.from(JSON.stringify({eventId, schemaVersion: 1, sha256}));
    try {
      await client.send(new PutObjectCommand({...common, Key, Body, ContentType: "application/json",
        IfNoneMatch: "*", ServerSideEncryption: "aws:kms", SSEKMSKeyId: kmsKeyId}));
      return {created: true};
    } catch (error) {
      if (error?.name !== "PreconditionFailed" && error?.$metadata?.httpStatusCode !== 412) throw error;
    }
    const existing = await read({eventId});
    if (existing === null) throw new Error("replay marker disappeared after conflict");
    return {created: false, sha256: existing.sha256};
  }
  return {read, create};
}
