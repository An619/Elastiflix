// Unwired archive consumer candidate. The caller owns the broker channel,
// connection, queue, archive store, retry/backoff and shutdown lifecycle.
import { archiveDelivery } from "./eventArchiveContract.js";

/**
 * Pull one delivery per step from the separately provisioned versioned queue.
 * The dedicated channel must use manual acknowledgement and must not be shared
 * with another consumer. An archive store is injected; it must implement the
 * immutable conditional-write contract of archiveDelivery. Ack follows only a
 * confirmed create or checksum-matching duplicate. An ID conflict, malformed
 * event, failed get/store/ack or ambiguous result halts the worker. The owner
 * must close the channel to return any unacknowledged message to the broker and
 * resolve poison messages; blindly retrying would create a hot loop. No queue
 * is declared, purged or deleted here.
 *
 * stop() prevents new steps but cannot cancel a pending get/store/ack. A step
 * already in progress finishes its archive/ack attempt; its inFlight status
 * remains visible. A broker acknowledgement can be ambiguous on connection
 * failure and the message can be redelivered: the store must be idempotent.
 * This consumer only archives; it does not atomically deduplicate separate
 * downstream side effects, configure 30-day retention, or prevent loss before
 * a message reaches a durable archive.
 */
export function createEventArchiveConsumer({channel, store, queue = "search_events_v2"}) {
  if (!channel || typeof channel.get !== "function" || typeof channel.ack !== "function" ||
      !store || typeof store.putIfAbsent !== "function" || queue !== "search_events_v2") {
    throw new Error("invalid event archive consumer configuration");
  }
  let inFlight = false, stopped = false, halted = false;
  let archived = 0, duplicates = 0, failures = 0, empty = 0, lastFailure = null;
  function status() { return {inFlight, stopped, halted, archived, duplicates, failures, empty, lastFailure}; }
  function stop() { stopped = true; return status(); }
  function fail(phase) { halted = true; failures++; lastFailure = phase; return {state: "halted", phase}; }
  async function step() {
    if (inFlight) return {state: "busy"};
    if (stopped) return {state: "stopped"};
    if (halted) return {state: "halted"};
    inFlight = true;
    try {
      let message;
      try { message = await channel.get(queue, {noAck: false}); }
      catch { return fail("broker_get"); }
      if (message === false) { empty++; return {state: "empty"}; }
      if (!message || !Buffer.isBuffer(message.content)) return fail("invalid_delivery");
      let ackAttempted = false;
      try {
        const result = await archiveDelivery({body: message.content, store, acknowledge: async () => {
          ackAttempted = true;
          await channel.ack(message);
        }});
        archived++;
        if (result.duplicate) duplicates++;
        lastFailure = null;
        return {state: "archived", duplicate: result.duplicate};
      } catch {
        return fail(ackAttempted ? "ack" : "archive");
      }
    } finally { inFlight = false; }
  }
  return {step, stop, status};
}
