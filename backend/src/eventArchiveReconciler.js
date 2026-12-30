// Injected-adapter reconciliation for immutable term-free event archives.
// Not wired to the application or AWS. It never deletes archive objects.
import { createHash } from "node:crypto";
import { parseCanonicalSearchEvent } from "./searchEventSchema.js";

/**
 * source is a full-scan asynchronous iterable of {key, body} records.
 * markers.read({eventId}) returns null if definitely absent, or {sha256}.
 * markers.create({eventId, sha256}) atomically creates an immutable marker
 * after a confirmed publish; it returns {created:true}, or a pre-existing
 * marker {created:false, sha256}. Ambiguous results are failures.
 * publish(body) must return true only after a routable broker confirmation.
 *
 * No cursor is persisted: instantiate a fresh full scan on restart or after a
 * source error. A caller must continue each bounded step until complete and
 * schedule repeated full scans to catch objects inserted behind the iterator.
 * A crash after broker confirmation and before marker creation may duplicate a
 * message; downstream consumers MUST be idempotent. Do not run multiple active
 * reconcilers without accepting and handling duplicates. This module does not
 * establish retention, AWS semantics, a worker lease or exactly-once delivery.
 */
export function createEventArchiveReconciler({ source, markers, publish }) {
  if (!source || typeof source[Symbol.asyncIterator] !== "function" || !markers ||
      typeof markers.read !== "function" || typeof markers.create !== "function" || typeof publish !== "function") {
    throw new Error("invalid archive reconciler configuration");
  }
  const iterator = source[Symbol.asyncIterator]();
  if (!iterator || typeof iterator.next !== "function") throw new Error("invalid archive source");
  let current = null;
  let inFlight = false, complete = false, stopped = false, sourceFailed = false;
  let scanned = 0, published = 0, skipped = 0, failures = 0, lastFailure = null;

  function state() {
    return { inFlight, complete, stopped, sourceFailed, hasPending: current !== null,
      scanned, published, skipped, failures, lastFailure };
  }
  function failure(phase) {
    failures++;
    lastFailure = phase;
    return { state: "retry", phase };
  }
  function stop() { stopped = true; return state(); }

  async function step(limit) {
    if (!Number.isSafeInteger(limit) || limit < 1 || limit > 1000) throw new Error("invalid reconciliation limit");
    if (inFlight) return { state: "busy" };
    if (stopped) return { state: "stopped" };
    if (sourceFailed) return { state: "source_failed" };
    if (complete) return { state: "complete" };
    inFlight = true;
    let processed = 0;
    try {
      while (processed < limit) {
        if (stopped) return { state: "stopped", processed };
        if (current === null) {
          let result;
          try { result = await iterator.next(); } catch {
            sourceFailed = true;
            return failure("source");
          }
          if (!result || typeof result.done !== "boolean") {
            sourceFailed = true;
            return failure("source");
          }
          if (result.done) { complete = true; lastFailure = null; return { state: "complete", processed }; }
          const body = Buffer.isBuffer(result.value?.body) ? Buffer.from(result.value.body) : null;
          const event = parseCanonicalSearchEvent(body);
          const eventId = event?.eventId.toLowerCase();
          const expected = eventId && `search-events/v1/${eventId}.json`;
          if (!event || result.value?.key !== expected) {
            // Keep a blocker instead of silently skipping a corrupt record.
            current = { invalid: true };
            return failure("invalid");
          }
          current = { body, eventId, sha256: createHash("sha256").update(body).digest("hex") };
        }
        if (current.invalid) return failure("invalid");
        if (stopped) return { state: "stopped", processed };
        let existing;
        try { existing = await markers.read({ eventId: current.eventId }); } catch { return failure("marker_read"); }
        if (existing !== null && (typeof existing !== "object" || existing.sha256 !== current.sha256)) {
          return failure("marker_conflict");
        }
        if (existing === null) {
          if (stopped) return { state: "stopped", processed };
          let confirmed;
          try { confirmed = await publish(Buffer.from(current.body)); } catch { return failure("publish"); }
          if (confirmed !== true) return failure("publish");
          // Finish recording a confirmed publish even if stop() was requested
          // during the publish. It cannot cancel a broker-side effect.
          let result;
          try { result = await markers.create({ eventId: current.eventId, sha256: current.sha256 }); } catch { return failure("marker_write"); }
          if (!result || (result.created !== true && result.created !== false)) return failure("marker_write");
          if (result.created === false && result.sha256 !== current.sha256) return failure("marker_conflict");
          published++;
        } else {
          skipped++;
        }
        scanned++;
        processed++;
        current = null;
        lastFailure = null;
      }
      return { state: stopped ? "stopped" : "limit", processed };
    } finally {
      inFlight = false;
    }
  }
  return { step, status: state, stop };
}
