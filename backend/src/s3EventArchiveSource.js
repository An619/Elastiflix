// Injected AWS SDK v3 adapter candidate. Not connected to production or AWS.
// A fresh invocation performs a full prefix scan; no persisted key cursor.
const PREFIX = "search-events/v1/";
const MAX_BODY = 64 * 1024;

async function readBounded(response) {
  if (response?.ContentLength !== undefined &&
      (!Number.isSafeInteger(response.ContentLength) || response.ContentLength < 0 || response.ContentLength > MAX_BODY)) {
    response.Body?.destroy?.();
    throw new Error("invalid archive object length");
  }
  const stream = response?.Body;
  if (!stream || typeof stream[Symbol.asyncIterator] !== "function") throw new Error("invalid archive object stream");
  const chunks = []; let size = 0;
  try {
    for await (const chunk of stream) {
      if (!(chunk instanceof Uint8Array)) throw new Error("invalid archive object chunk");
      size += chunk.byteLength;
      if (size > MAX_BODY) throw new Error("archive object too large");
      chunks.push(Buffer.from(chunk));
    }
  } catch (error) {
    stream.destroy?.();
    throw error;
  }
  if (response.ContentLength !== undefined && size !== response.ContentLength) throw new Error("archive object length mismatch");
  return Buffer.concat(chunks, size);
}

/** Each iteration is a fresh complete scan, bounded by maxPages and per-object
 * bytes. Listing/get errors, malformed pages, invalid continuation and deleted
 * objects fail the scan. Reconciler validates each key and canonical body; this
 * adapter must not silently omit unknown keys. Repeat complete scans because a
 * concurrent insertion may be behind the current listing position. Restrict
 * list/read credentials and verify real AWS behavior before deployment.
 */
export function createS3EventArchiveSource({client, ListObjectsV2Command, GetObjectCommand, bucket, expectedBucketOwner, maxPages = 100000}) {
  if (!client || typeof client.send !== "function" || typeof ListObjectsV2Command !== "function" ||
      typeof GetObjectCommand !== "function" || typeof bucket !== "string" || !bucket.trim() ||
      !/^\d{12}$/.test(expectedBucketOwner ?? "") || !Number.isSafeInteger(maxPages) || maxPages < 1 || maxPages > 1000000) {
    throw new Error("invalid archive source configuration");
  }
  return {
    async *[Symbol.asyncIterator]() {
      const common = {Bucket: bucket, ExpectedBucketOwner: expectedBucketOwner};
      let continuation; const seen = new Set();
      for (let pageNumber = 0; pageNumber < maxPages; pageNumber++) {
        const page = await client.send(new ListObjectsV2Command({ ...common, Prefix: PREFIX, MaxKeys: 1000,
          ...(continuation === undefined ? {} : {ContinuationToken: continuation}) }));
        if (!page || typeof page.IsTruncated !== "boolean" || (page.Contents !== undefined && !Array.isArray(page.Contents))) {
          throw new Error("invalid archive listing");
        }
        for (const object of page.Contents ?? []) {
          const key = object?.Key;
          if (typeof key !== "string" || !key.startsWith(PREFIX)) throw new Error("invalid archive key");
          const response = await client.send(new GetObjectCommand({...common, Key: key}));
          yield {key, body: await readBounded(response)};
        }
        if (!page.IsTruncated) return;
        const next = page.NextContinuationToken;
        if (typeof next !== "string" || !next || next.length > 8192 || seen.has(next)) throw new Error("invalid archive continuation");
        seen.add(next); continuation = next;
      }
      throw new Error("archive scan page limit reached");
    },
  };
}
