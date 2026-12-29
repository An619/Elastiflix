// Prototype only: storage and delivery adapters are injected and this module is
// not wired into the application or a live queue. See the retention design.
import { createHash } from "node:crypto";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const MAX_EVENT_BYTES = 64 * 1024;

/**
 * Archive one event before acknowledging its delivery.
 *
 * store.putIfAbsent receives {key, body, sha256} and must atomically create an
 * immutable object, or return the checksum of the existing object as
 * {created: false, sha256}. It must not overwrite on conflict. A response of
 * {created: true} means the durable store has confirmed creation. Network
 * errors, checksum mismatches, and ambiguous results throw without acking.
 * The consumer must reconnect/requeue unacknowledged deliveries. Deduplication
 * requires the producer to reuse the same ID and exact bytes on every retry.
 *
 * This helper does not configure S3, encryption, expiration, durable
 * publishing, a consumer, or any backing service. Do not treat passing unit
 * tests as proof of persistence or recovery in AWS.
 */
export async function archiveDelivery({ body, store, acknowledge }) {
  if (!Buffer.isBuffer(body) || body.length === 0 || body.length > MAX_EVENT_BYTES) {
    throw new Error("invalid event size");
  }
  let event;
  try {
    event = JSON.parse(body.toString("utf8"));
  } catch {
    throw new Error("invalid event JSON");
  }
  if (!event || Array.isArray(event) || typeof event !== "object" ||
      typeof event.eventId !== "string" || !UUID.test(event.eventId)) {
    throw new Error("invalid event ID");
  }
  if (!store || typeof store.putIfAbsent !== "function" || typeof acknowledge !== "function") {
    throw new Error("missing archive adapter");
  }

  const sha256 = createHash("sha256").update(body).digest("hex");
  const key = `search-events/v1/${event.eventId.toLowerCase()}.json`;
  const result = await store.putIfAbsent({ key, body, sha256 });
  if (!result || (result.created !== true && result.created !== false)) {
    throw new Error("ambiguous archive result");
  }
  if (result.created === false && result.sha256 !== sha256) {
    throw new Error("event ID conflict");
  }
  await acknowledge();
  return { key, duplicate: !result.created };
}
