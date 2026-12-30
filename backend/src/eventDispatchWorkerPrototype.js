// Offline scheduler prototype only. Not connected to Backend.js, AWS or a
// broker. Pending events remain volatile until the injected archive confirms.
import { performance } from "node:perf_hooks";

/** Schedule one bounded-buffer dispatch attempt at a time with capped backoff.
 * enqueue never awaits storage or a broker. A hung attempt is reported as
 * stalled but is NOT duplicated or cancelled; the slot remains occupied until
 * it settles. stop() stops scheduling and refuses new events, but does not
 * promise a drain or durability. This worker cannot prove safe teardown.
 */
export function createEventDispatchWorkerPrototype({
  buffer, retryMs = 1000, maxRetryMs = 30000, stalledMs = 30000,
  setTimer = setTimeout, clearTimer = clearTimeout, now = () => performance.now(),
}) {
  if (!buffer || typeof buffer.enqueue !== "function" || typeof buffer.processNext !== "function" ||
      typeof buffer.status !== "function" || typeof buffer.closeForEnqueue !== "function" ||
      !Number.isSafeInteger(retryMs) || retryMs < 1 || retryMs > 60000 ||
      !Number.isSafeInteger(maxRetryMs) || maxRetryMs < retryMs || maxRetryMs > 3600000 ||
      !Number.isSafeInteger(stalledMs) || stalledMs < 1 || stalledMs > 3600000 ||
      typeof setTimer !== "function" || typeof clearTimer !== "function" || typeof now !== "function") {
    throw new Error("invalid dispatch worker configuration");
  }
  let running = false;
  let stopped = false;
  let draining = false;
  let timer = null;
  let inFlight = false;
  let startedAt = null;
  let attempts = 0;
  let consecutiveFailures = 0;
  let lastFailurePhase = null;
  let closedRejections = 0;

  function schedule(delay) {
    if (!running || timer !== null || inFlight) return;
    timer = setTimer(() => {
      timer = null;
      // attempt catches its own failures. Payloads and error messages are never
      // logged or passed into status, metrics or timers.
      void attempt();
    }, delay);
  }

  function backoff() {
    // Cap exponent before multiplication to avoid numerical overflow.
    return Math.min(maxRetryMs, retryMs * 2 ** Math.min(consecutiveFailures - 1, 32));
  }

  async function attempt() {
    if (!running || inFlight) return;
    inFlight = true;
    startedAt = now();
    attempts++;
    let outcome;
    try {
      outcome = await buffer.processNext();
    } catch {
      outcome = { state: "retry", phase: "worker" };
    } finally {
      inFlight = false;
      startedAt = null;
    }
    if (!running) return;
    if (outcome?.state === "delivered") {
      consecutiveFailures = 0;
      lastFailurePhase = null;
      // One empty check after the last delivery prevents a race with enqueue.
      schedule(0);
    } else if (outcome?.state === "empty") {
      consecutiveFailures = 0;
      lastFailurePhase = null;
      // An enqueue can occur while an async empty check is settling. Recheck
      // synchronously after releasing the in-flight flag so it is not stranded.
      try {
        const pending = buffer.status().pending;
        if (!Number.isSafeInteger(pending) || pending < 0) throw new Error("invalid pending count");
        if (pending > 0) schedule(0);
      } catch {
        consecutiveFailures = 1;
        lastFailurePhase = "worker";
        schedule(backoff());
      }
    } else {
      consecutiveFailures++;
      lastFailurePhase = ["archive", "publish"].includes(outcome?.phase) ? outcome.phase : "worker";
      schedule(backoff());
    }
  }

  function start() {
    if (stopped) throw new Error("dispatch worker cannot restart after stop");
    if (!running) {
      running = true;
      schedule(0);
    }
  }

  function enqueue(body) {
    if (stopped || draining) {
      closedRejections++;
      return { accepted: false, reason: "closed" };
    }
    const result = buffer.enqueue(body);
    if (result?.accepted) schedule(0);
    return result;
  }

  function status() {
    let snapshot = null;
    try {
      const source = buffer.status();
      // Do not expose arbitrary fields, payloads or adapter error strings from
      // a misbehaving injected buffer. Unknown values remain visibly unknown.
      snapshot = {};
      for (const field of ["pending", "pendingBytes", "awaitingArchive", "awaitingPublish", "rejected", "failures", "delivered"]) {
        snapshot[field] = Number.isSafeInteger(source?.[field]) && source[field] >= 0 ? source[field] : null;
      }
      for (const field of ["accepting", "inFlight", "degraded"]) {
        snapshot[field] = typeof source?.[field] === "boolean" ? source[field] : null;
      }
    } catch { snapshot = null; /* never echo an adapter error */ }
    const elapsed = inFlight ? Math.max(0, now() - startedAt) : 0;
    // Only a local buffer observation, never proof of end-to-end retention,
    // absence of previous loss, or safety to delete a broker or archive.
    const bufferDrained = draining && running && !stopped && !inFlight &&
      snapshot !== null && snapshot.accepting === false && snapshot.inFlight === false &&
      snapshot.pending === 0 && snapshot.pendingBytes === 0 &&
      snapshot.awaitingArchive === 0 && snapshot.awaitingPublish === 0;
    return {
      running, stopped, draining, bufferDrained, inFlight, stalled: inFlight && (!Number.isFinite(elapsed) || elapsed >= stalledMs),
      attempts, consecutiveFailures, lastFailurePhase, closedRejections,
      buffer: snapshot,
    };
  }

  // Continue existing retries, but refuse all new events immediately. The
  // caller must stop traffic first, enforce its own deadline, monitor failures,
  // and decide what to do if a dependency hangs. Never auto-destroy resources.
  function beginDrain() {
    if (!running || stopped) throw new Error("dispatch worker must be running to drain");
    if (!draining) {
      buffer.closeForEnqueue();
      draining = true;
      schedule(0);
    }
    return status();
  }

  function stop() {
    if (!stopped) {
      running = false;
      stopped = true;
      if (timer !== null) clearTimer(timer);
      timer = null;
      buffer.closeForEnqueue();
    }
    return status();
  }

  return { start, enqueue, status, beginDrain, stop };
}
