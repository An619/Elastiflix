// Opt-in S3 storage adapter. This file is not wired to the demo or a worker.
// Inject an AWS SDK v3 S3Client and its PutObjectCommand/HeadObjectCommand
// constructors from the eventual worker, after the integration is reviewed.

function isPreconditionFailed(error) {
  return error?.$metadata?.httpStatusCode === 412 || error?.name === "PreconditionFailed";
}

export function createS3EventArchiveStore({ client, PutObjectCommand, HeadObjectCommand, bucket, kmsKeyId, expectedBucketOwner }) {
  if (!client || typeof client.send !== "function" || typeof PutObjectCommand !== "function" ||
      typeof HeadObjectCommand !== "function" || typeof bucket !== "string" || !bucket.trim() ||
      typeof kmsKeyId !== "string" || !kmsKeyId.trim() || !/^\d{12}$/.test(expectedBucketOwner ?? "")) {
    throw new Error("incomplete event archive configuration");
  }

  return {
    async putIfAbsent({ key, body, sha256 }) {
      if (typeof key !== "string" || !/^search-events\/v1\/[0-9a-f-]+\.json$/.test(key) ||
          !Buffer.isBuffer(body) || !/^[0-9a-f]{64}$/.test(sha256 ?? "")) {
        throw new Error("invalid archive object");
      }
      const common = { Bucket: bucket, Key: key, ExpectedBucketOwner: expectedBucketOwner };
      try {
        await client.send(new PutObjectCommand({
          ...common,
          Body: body,
          ContentType: "application/json",
          IfNoneMatch: "*",
          ChecksumSHA256: Buffer.from(sha256, "hex").toString("base64"),
          ServerSideEncryption: "aws:kms",
          SSEKMSKeyId: kmsKeyId,
          Metadata: { sha256 },
        }));
        return { created: true };
      } catch (error) {
        // Only a definite conditional-write failure permits a duplicate check.
        // Timeouts, 409 conflicts, authorization and encryption errors remain
        // failures; the caller must not acknowledge and may retry later.
        if (!isPreconditionFailed(error)) throw error;
      }
      // Ask S3 for its stored checksum, not only caller-controlled user metadata.
      // This adapter writes single-part objects; multipart/composite or legacy
      // objects without a matching full checksum fail closed for manual review.
      const existing = await client.send(new HeadObjectCommand({...common, ChecksumMode: "ENABLED"}));
      const expectedChecksum = Buffer.from(sha256, "hex").toString("base64");
      if (existing?.ContentLength !== body.length || existing?.ChecksumSHA256 !== expectedChecksum ||
          (existing?.ChecksumType !== undefined && existing.ChecksumType !== "FULL_OBJECT") ||
          existing?.Metadata?.sha256 !== sha256) throw new Error("event archive duplicate mismatch");
      return { created: false, sha256 };
    },
  };
}
