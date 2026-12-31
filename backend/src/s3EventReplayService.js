// Offline composition only: no resources, connections or timers are created
// until a caller explicitly starts the returned service. Not a deployment entry
// point; ownership, distributed singleton and operational controls are absent.
import { ListObjectsV2Command, GetObjectCommand, PutObjectCommand } from "@aws-sdk/client-s3";
import { createS3EventArchiveSource } from "./s3EventArchiveSource.js";
import { createS3ReplayMarkerStore } from "./s3ReplayMarkerStore.js";
import { createEventReplayService } from "./eventReplayService.js";

/** The caller supplies an already configured SDK client and a broker connector.
 * Marker generation and buckets must be chosen intentionally; credentials and
 * region must be separately constrained. The same account owner is required for
 * both buckets. IAM/KMS, lifecycle, startup, monitoring, singleton enforcement,
 * durable consumers and shutdown remain the operator's responsibility.
 * This composition performs no AWS preflight and is not production-ready.
 */
export function createS3EventReplayService({client, connect, archiveBucket, markerBucket,
  expectedBucketOwner, kmsKeyId, generation, maxPages, workerOptions, supervisorOptions}) {
  const source = createS3EventArchiveSource({client, ListObjectsV2Command, GetObjectCommand,
    bucket:archiveBucket, expectedBucketOwner, ...(maxPages === undefined ? {} : {maxPages})});
  const markers = createS3ReplayMarkerStore({client, GetObjectCommand, PutObjectCommand,
    bucket:markerBucket, expectedBucketOwner, kmsKeyId, generation});
  return createEventReplayService({source, markers, connect, workerOptions, supervisorOptions});
}
