// Offline prototype. The injected source must enumerate durable event payloads;
// no S3 listing, durable publish checkpoint or process-restart recovery is wired.
// Do not use as an unattended production replay worker.

/**
 * Enqueue at most `limit` payloads from an injected asynchronous iterable.
 * Nothing is deleted or marked delivered here: enqueuing into volatile memory
 * is not a durable publish. A full or invalid buffer stops replay so an
 * operator can address the problem. Source/listing errors propagate. The real
 * system needs durable per-event delivery state, reconciliation across new
 * arrivals and an idempotent consumer; lexicographic object-list checkpoints
 * alone can miss newly inserted keys that sort earlier.
 */
export async function replayPendingPrototype({ source, buffer, limit }) {
  if (!source || typeof source[Symbol.asyncIterator] !== "function" ||
      !buffer || typeof buffer.enqueue !== "function" || !Number.isSafeInteger(limit) || limit < 1) {
    throw new Error("invalid replay configuration");
  }
  let enqueued = 0;
  for await (const body of source) {
    const result = buffer.enqueue(body);
    if (!result?.accepted) return { state: "stopped", reason: result?.reason ?? "invalid result", enqueued };
    enqueued++;
    if (enqueued >= limit) return { state: "limit", enqueued };
  }
  return { state: "complete", enqueued };
}
