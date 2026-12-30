// Idempotent event projection, not an archive or retention policy. The caller
// owns verified TLS, scoped credentials, connection lifecycle and index setup.
import { createHash } from "node:crypto";
import { parseCanonicalSearchEvent } from "./searchEventSchema.js";

/**
 * Implements archiveDelivery's conditional-write interface using Elasticsearch
 * create-only documents. All consumers of a given logical event stream MUST
 * write the SAME pre-created concrete index: aliases, rollover, data streams,
 * separate indices and premature deletion break ID-based deduplication. Index
 * and source archival retention must be coordinated. Require a dedicated role
 * scoped to create and realtime document GET; never permit arbitrary updates.
 * A 409 is a duplicate only if realtime GET retrieves exactly the same canonical
 * event and checksum from that concrete index. All other outcomes fail closed.
 *
 * Indexing is not a snapshot, long-term archive, proof of search refresh or
 * atomic protection for additional side effects. An ambiguous response may be
 * retried with the same bytes and ID. The caller must pre-create the index
 * and prevent Elasticsearch auto-creation using cluster configuration and
 * least-privilege credentials; a create request can otherwise create an index.
 */
export function createElasticsearchEventIndexStore({client, index}) {
  if (!client || typeof client.create !== "function" || typeof client.get !== "function" ||
      typeof index !== "string" || !/^elastiflix-search-events-v1-[a-z0-9][a-z0-9-]{0,62}$/.test(index)) {
    throw new Error("invalid event index store configuration");
  }
  return {
    async putIfAbsent({key, body, sha256}) {
      const event = parseCanonicalSearchEvent(body);
      if (!event || typeof sha256 !== "string" || !/^[0-9a-f]{64}$/.test(sha256)) throw new Error("invalid event record");
      const eventId = event.eventId.toLowerCase();
      if (key !== `search-events/v1/${eventId}.json` || createHash("sha256").update(body).digest("hex") !== sha256) {
        throw new Error("invalid event record");
      }
      const document = {eventId: event.eventId, schemaVersion: event.schemaVersion, count: event.count, timestamp: event.timestamp, sha256};
      try {
        const result = await client.create({index, id: eventId, document, refresh: false});
        if (result?._index !== index || result?._id !== eventId || result?.result !== "created") throw new Error("ambiguous event index result");
        return {created: true};
      } catch (error) {
        if (error?.meta?.statusCode !== 409 && error?.statusCode !== 409) throw error;
      }
      const result = await client.get({index, id: eventId, realtime: true});
      const source = result?._source;
      if (result?._index !== index || result?._id !== eventId || result?.found !== true ||
          !source || typeof source !== "object" || Array.isArray(source) ||
          Object.keys(source).sort().join(",") !== "count,eventId,schemaVersion,sha256,timestamp" ||
          source.sha256 !== sha256) throw new Error("event index conflict");
      const restored = Buffer.from(JSON.stringify({eventId: source.eventId, schemaVersion: source.schemaVersion,
        count: source.count, timestamp: source.timestamp}));
      if (!restored.equals(body) || !parseCanonicalSearchEvent(restored)) throw new Error("event index conflict");
      return {created: false, sha256};
    },
  };
}
