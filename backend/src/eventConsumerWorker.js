// Opt-in scheduling candidate; caller owns the dedicated channel, store,
// pre-provisioned queue, monitoring, shutdown and reconnection decisions.
import { performance } from "node:perf_hooks";
import { createEventArchiveConsumer } from "./eventArchiveConsumer.js";

/** A single-flight poller that HALTS on any get/store/ack error or unexpected
 * result. It never loops on a poison delivery, closes a channel, or requeues a
 * message itself. The operator must alert, close the channel to requeue any
 * unacknowledged delivery, diagnose and explicitly restart with a fresh worker.
 * Hung I/O remains in flight and cannot be cancelled; status reports a stall.
 * A broker acknowledgement may be ambiguous and redelivery requires a durable,
 * idempotent store. No archive retention or end-to-end delivery is implied.
 */
export function createEventConsumerWorker({channel, store, idleMs = 1000, activeMs = 10, stalledMs = 30000,
  setTimer = setTimeout, clearTimer = clearTimeout, now = () => performance.now(), onHalt = () => {}}) {
  if (!Number.isSafeInteger(idleMs) || idleMs < 10 || idleMs > 60000 ||
      !Number.isSafeInteger(activeMs) || activeMs < 1 || activeMs > 60000 ||
      !Number.isSafeInteger(stalledMs) || stalledMs < 1 || stalledMs > 3600000 ||
      typeof setTimer !== "function" || typeof clearTimer !== "function" || typeof now !== "function" || typeof onHalt !== "function") {
    throw new Error("invalid event consumer worker configuration");
  }
  const consumer = createEventArchiveConsumer({channel, store});
  let started = false, stopped = false, halted = false, inFlight = false, timer = null, startedAt = null;
  let lastFailure = null;
  function schedule(delay) {
    if (!started || stopped || halted || inFlight || timer !== null) return;
    timer = setTimer(() => {timer = null; void attempt();}, delay);
  }
  async function attempt() {
    if (!started || stopped || halted || inFlight) return;
    inFlight = true; startedAt = now();
    let outcome;
    try {outcome = await consumer.step();} catch {outcome = {state:"halted", phase:"worker"};}
    finally {inFlight = false; startedAt = null;}
    // Record a failure even when stop was requested while the step was pending.
    if (outcome?.state !== "archived" && outcome?.state !== "empty") {
      halted = true;
      lastFailure = ["broker_get", "invalid_delivery", "archive", "ack", "worker"].includes(outcome?.phase) ? outcome.phase : "worker";
      try { onHalt(lastFailure); } catch { /* observer failure must not restart polling */ }
    }
    if (!stopped && !halted) schedule(outcome.state === "empty" ? idleMs : activeMs);
  }
  function start() {
    if (stopped || halted) throw new Error("event consumer worker cannot restart");
    if (!started) {started = true; schedule(0);}
  }
  function stop() {
    if (!stopped) {stopped = true; if (timer !== null) clearTimer(timer); timer = null; consumer.stop();}
    return status();
  }
  function status() {
    const elapsed = inFlight ? now() - startedAt : 0;
    const {archived, duplicates, failures, empty} = consumer.status();
    return {started, stopped, halted, inFlight,
      stalled: inFlight && (!Number.isFinite(elapsed) || elapsed >= stalledMs),
      lastFailure, archived, duplicates, failures, empty};
  }
  return {start, stop, status};
}
