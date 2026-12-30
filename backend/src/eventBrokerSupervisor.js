// Archive-mode broker reconnect supervisor. It never declares, alters, purges,
// or deletes the separately provisioned queue. The connection is dedicated.
import { performance } from "node:perf_hooks";

/** One connection attempt / active channel at a time. Failures use capped
 * exponential retry. Hung connection, channel or close calls are not cancelled:
 * status reports stalls rather than silently starting overlapping attempts.
 * Queue existence is not evidence of durable configuration or retention.
 * Late/ambiguous publishes may duplicate; consumers must be idempotent.
 */
export function createEventBrokerSupervisor({connect, attach, detach, retryMs = 1000, maxRetryMs = 30000,
  stalledMs = 30000, setTimer = setTimeout, clearTimer = clearTimeout, now = () => performance.now()}) {
  if (typeof connect !== "function" || typeof attach !== "function" || typeof detach !== "function" ||
      !Number.isSafeInteger(retryMs) || retryMs < 1 || !Number.isSafeInteger(maxRetryMs) || maxRetryMs < retryMs || maxRetryMs > 3600000 ||
      !Number.isSafeInteger(stalledMs) || stalledMs < 1 || stalledMs > 3600000 ||
      typeof setTimer !== "function" || typeof clearTimer !== "function" || typeof now !== "function") {
    throw new Error("invalid broker supervisor configuration");
  }
  let started = false, stopped = false, inFlight = false, startedAt = null;
  let active = null, closing = false, timer = null, failures = 0, consecutiveFailures = 0;
  function schedule(delay) {
    if (!started || stopped || inFlight || closing || active || timer !== null) return;
    timer = setTimer(() => {timer = null; void attempt();}, delay);
  }
  function backoff() {return Math.min(maxRetryMs, retryMs * 2 ** Math.min(Math.max(0, consecutiveFailures - 1), 32));}
  // Swallow only the close error, never log a broker's error text. A pending
  // close remains a single in-flight cleanup, so reconnect cannot overlap it.
  async function closeConnection(connection) {
    if (!connection || typeof connection.close !== "function") return;
    try {await connection.close();} catch { /* closed or connection lost */ }
  }
  function breakActive(entry) {
    if (entry.broken) return;
    entry.broken = true;
    if (entry.attached) { try {detach(entry.channel);} catch {} entry.attached = false; }
    if (active !== entry) return; // an opening attempt cleans itself up
    active = null;
    failures++; consecutiveFailures++;
    closing = true; startedAt = now();
    void closeConnection(entry.connection).finally(() => {closing = false; startedAt = null; schedule(backoff());});
  }
  async function attempt() {
    if (stopped || !started || inFlight || active || closing) return;
    inFlight = true; startedAt = now();
    const entry = {connection: null, channel: null, attached: false, broken: false};
    try {
      entry.connection = await connect();
      if (!entry.connection || typeof entry.connection.on !== "function" || typeof entry.connection.createConfirmChannel !== "function") throw new Error("invalid connection");
      entry.connection.on("error", () => breakActive(entry));
      entry.connection.on("close", () => breakActive(entry));
      if (stopped || entry.broken) throw new Error("connection closed");
      entry.channel = await entry.connection.createConfirmChannel();
      if (!entry.channel || typeof entry.channel.on !== "function" || typeof entry.channel.checkQueue !== "function") throw new Error("invalid channel");
      entry.channel.on("error", () => breakActive(entry));
      entry.channel.on("close", () => breakActive(entry));
      if (stopped || entry.broken) throw new Error("channel closed");
      // Passive existence check only. Queue policy must be verified separately.
      await entry.channel.checkQueue("search_events_v2");
      if (stopped || entry.broken) throw new Error("connection unavailable");
      attach(entry.channel); entry.attached = true;
      // Reentrant close/error during attach must not leave a stale publisher.
      if (stopped || entry.broken) throw new Error("connection unavailable");
      active = entry; consecutiveFailures = 0;
    } catch {
      if (entry.attached) {try {detach(entry.channel);} catch {} entry.attached = false;}
      if (!stopped) {failures++; consecutiveFailures++;}
      // Wait for cleanup before retry; a hung close is a visible stall.
      await closeConnection(entry.connection);
    } finally {
      inFlight = false; startedAt = null;
      if (!active) schedule(backoff());
    }
  }
  function start() {
    if (stopped) throw new Error("broker supervisor cannot restart");
    if (!started) {started = true; schedule(0);}
  }
  function stop() {
    if (!stopped) {
      stopped = true;
      if (timer !== null) clearTimer(timer);
      timer = null;
      if (active) {
        const entry = active;
        active = null; entry.broken = true;
        if (entry.attached) {try {detach(entry.channel);} catch {} entry.attached = false;}
        closing = true; startedAt = now();
        void closeConnection(entry.connection).finally(() => {closing = false; startedAt = null;});
      }
    }
    return status();
  }
  function status() {
    const elapsed = inFlight || closing ? now() - startedAt : 0;
    return {started, stopped, active: active !== null, connecting: inFlight, closing,
      retryScheduled: timer !== null, failures, consecutiveFailures,
      stalled: (inFlight || closing) && (!Number.isFinite(elapsed) || elapsed >= stalledMs)};
  }
  return {start, stop, status};
}
