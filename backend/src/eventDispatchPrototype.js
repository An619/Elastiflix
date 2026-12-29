// Offline prototype only. This in-memory buffer is NOT durable across a process
// or node crash and is not wired into Backend.js. See the retention design.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const MAX_EVENT_BYTES = 64 * 1024;

/**
 * enqueue is synchronous and never waits for storage or RabbitMQ. The caller
 * must report rejected events and must schedule retry attempts outside the HTTP
 * response path. archive and publish are injected async adapters; each must
 * return true only after confirmed success. Publish may run again after an
 * ambiguous error, so consumers must handle duplicates. Memory is intentionally
 * bounded: overflow rejects the new event and marks the buffer degraded.
 *
 * processNext performs one attempt, with at most one in flight. It leaves an
 * unconfirmed item in the buffer and reports which phase needs retrying. The
 * caller is responsible for backoff, alerting, shutdown and reconciliation.
 * No object in this class persists across restart, and this code alone does not
 * meet the 30-day retention or zero-loss goal.
 */
export function createEventDispatchPrototype({ maxEvents, maxBytes, archive, publish }) {
  if (!Number.isSafeInteger(maxEvents) || maxEvents < 1 || !Number.isSafeInteger(maxBytes) || maxBytes < 1 ||
      typeof archive !== "function" || typeof publish !== "function") {
    throw new Error("invalid dispatch configuration");
  }
  const pending = [];
  let bytes = 0;
  let running = false;
  let rejected = 0;
  let failures = 0;
  let delivered = 0;
  let accepting = true;

  function enqueue(body) {
    if (!accepting) return reject("closed");
    if (!Buffer.isBuffer(body) || body.length === 0 || body.length > MAX_EVENT_BYTES) return reject("invalid");
    let event;
    try { event = JSON.parse(body.toString("utf8")); } catch { return reject("invalid"); }
    if (!event || typeof event !== "object" || Array.isArray(event) ||
        typeof event.eventId !== "string" || !UUID.test(event.eventId)) return reject("invalid");
    if (pending.length >= maxEvents || bytes + body.length > maxBytes) return reject("full");
    const copy = Buffer.from(body);
    pending.push({ body: copy, archived: false });
    bytes += copy.length;
    return { accepted: true };
  }

  function reject(reason) {
    rejected++;
    return { accepted: false, reason };
  }

  async function processNext() {
    if (running) return { state: "busy" };
    if (pending.length === 0) return { state: "empty" };
    running = true;
    const item = pending[0];
    try {
      if (!item.archived) {
        try {
          if (await archive(Buffer.from(item.body)) !== true) throw new Error("archive not confirmed");
          item.archived = true;
        } catch {
          failures++;
          return { state: "retry", phase: "archive" };
        }
      }
      try {
        if (await publish(Buffer.from(item.body)) !== true) throw new Error("publish not confirmed");
      } catch {
        failures++;
        return { state: "retry", phase: "publish" };
      }
      pending.shift();
      bytes -= item.body.length;
      delivered++;
      return { state: "delivered" };
    } finally {
      running = false;
    }
  }

  function status() {
    const awaitingArchive = pending.filter((item) => !item.archived).length;
    return {
      accepting,
      pending: pending.length,
      pendingBytes: bytes,
      awaitingArchive,
      awaitingPublish: pending.length - awaitingArchive,
      inFlight: running,
      rejected,
      failures,
      delivered,
      // Rejections and failures require operator review; this prototype has no
      // reset and does not hide an event loss just because the queue drains.
      degraded: rejected > 0 || failures > 0,
    };
  }

  // Refuse new events during a planned drain. Existing events stay available
  // to processNext; the caller must not destroy resources based on this alone.
  function closeForEnqueue() { accepting = false; }

  return { enqueue, processNext, status, closeForEnqueue };
}
