// Schedules bounded full-scan reconciliation; adapters own external resources.
import { performance } from "node:perf_hooks";

/** Repeated scans catch objects inserted behind earlier listing positions. A
 * source error discards the iterator and restarts a full scan after backoff.
 * Record or marker conflicts block progress until corrected. The worker never
 * deletes archive objects; a crash between publish and marker can duplicate.
 * Consumers must durably deduplicate their own side effects. Scans and S3/KMS
 * requests cost money; configure and approve cadence before deployment.
 */
export function createEventReplayWorker({createReconciler, scanIntervalMs = 900000, stepDelayMs = 250,
  retryMs = 5000, maxRetryMs = 60000, stalledMs = 30000,
  setTimer = setTimeout, clearTimer = clearTimeout, now = () => performance.now()}) {
  if (typeof createReconciler !== "function" || !Number.isSafeInteger(scanIntervalMs) || scanIntervalMs < 1000 || scanIntervalMs > 86400000 ||
      !Number.isSafeInteger(stepDelayMs) || stepDelayMs < 1 || stepDelayMs > 60000 ||
      !Number.isSafeInteger(retryMs) || retryMs < 1 || !Number.isSafeInteger(maxRetryMs) || maxRetryMs < retryMs || maxRetryMs > 3600000 ||
      !Number.isSafeInteger(stalledMs) || stalledMs < 1 || stalledMs > 3600000 ||
      typeof setTimer !== "function" || typeof clearTimer !== "function" || typeof now !== "function") throw new Error("invalid replay worker configuration");
  let running = false, stopped = false, timer = null, inFlight = false, startedAt = null;
  let reconciler = null, scansCompleted = 0, failures = 0, consecutiveFailures = 0, lastFailure = null;
  let idle = Promise.resolve(), resolveIdle = null, lastStoppedStep = null;
  function schedule(delay) {
    if (!running || stopped || inFlight || timer !== null) return;
    timer = setTimer(() => {timer = null; void attempt();}, delay);
  }
  function backoff() {return Math.min(maxRetryMs, retryMs * 2 ** Math.min(Math.max(0, consecutiveFailures - 1), 32));}
  async function attempt() {
    if (!running || stopped || inFlight) return;
    inFlight = true; startedAt = now();
    idle = new Promise(resolve => {resolveIdle = resolve;});
    let result;
    try {
      if (!reconciler) {
        reconciler = createReconciler();
        if (!reconciler || typeof reconciler.step !== "function" || typeof reconciler.stop !== "function") throw new Error("invalid reconciler");
      }
      result = await reconciler.step(1);
    } catch {
      reconciler = null; result = {state: "retry", phase: "worker"};
    } finally {inFlight = false; startedAt = null; resolveIdle(); resolveIdle = null;}
    if (stopped || !running) {
      // Preserve a sanitized outcome for an operator draining an in-flight step.
      const states = ["complete", "limit", "stopped", "retry", "source_failed", "busy"];
      const phases = ["source", "invalid", "marker_read", "marker_conflict", "publish", "marker_write", "worker"];
      lastStoppedStep = {state: states.includes(result?.state) ? result.state : "unknown",
        phase: phases.includes(result?.phase) ? result.phase : null};
      return;
    }
    if (result?.state === "complete") {
      scansCompleted++; consecutiveFailures = 0; lastFailure = null; reconciler = null; schedule(scanIntervalMs);
    } else if (result?.state === "limit") {
      consecutiveFailures = 0; lastFailure = null; schedule(stepDelayMs);
    } else {
      if (result?.phase === "source" || result?.state === "source_failed") reconciler = null;
      failures++; consecutiveFailures++;
      lastFailure = ["source", "invalid", "marker_read", "marker_conflict", "publish", "marker_write"].includes(result?.phase) ? result.phase : "worker";
      schedule(backoff());
    }
  }
  function start() {if (stopped) throw new Error("replay worker cannot restart"); if (!running) {running = true; schedule(0);}}
  function stop() {
    if (!stopped) {
      stopped = true; running = false;
      if (timer !== null) clearTimer(timer);
      timer = null;
      try {reconciler?.stop();} catch { /* never expose adapter error */ }
    }
    return status();
  }
  function status() {
    const elapsed = inFlight ? now() - startedAt : 0;
    return {running, stopped, inFlight, stalled: inFlight && (!Number.isFinite(elapsed) || elapsed >= stalledMs),
      scansCompleted, failures, consecutiveFailures, lastFailure, lastStoppedStep};
  }
  // Observe completion of the current step only; this does not cancel hung I/O.
  function whenIdle() {return idle;}
  return {start, stop, status, whenIdle};
}
