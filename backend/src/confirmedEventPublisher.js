// Dedicated-channel publisher for the future versioned event queue. Not wired
// to Backend.js or a live broker. The caller owns connection, channel lifecycle,
// queue provisioning, retry, monitoring and error handling.
import { parseCanonicalSearchEvent } from "./searchEventSchema.js";

/**
 * Uses one exclusively owned AMQP ConfirmChannel. The caller must verify and
 * provision the durable `search_events_v2` queue separately; never redeclare,
 * purge or mutate an existing queue here. A success requires a broker confirm
 * without a mandatory return. AMQP ordering of returns before confirms and the
 * channel's actual configuration must be tested against the deployed broker.
 * `sendToQueue` returning false signals stream backpressure, NOT a negative
 * confirm: with one operation in flight, we still wait for its callback.
 * A missing confirm remains pending until the channel closes or is disposed;
 * callers must monitor stalls without starting overlapping attempts. Ambiguous
 * failures can result in duplicate delivery, so consumers must deduplicate.
 */
export function createConfirmedEventPublisher({ channel, queue }) {
  if (!channel || typeof channel.sendToQueue !== "function" || typeof channel.on !== "function" ||
      typeof channel.removeListener !== "function" || typeof channel.waitForConfirms !== "function" ||
      queue !== "search_events_v2") {
    throw new Error("invalid confirmed event publisher configuration");
  }
  let closed = false;
  let active = null;
  let confirmed = 0, failed = 0, returned = 0, busy = 0;

  function settle(value) {
    if (!active) return;
    const operation = active;
    active = null;
    if (value) confirmed++; else failed++;
    operation.resolve(value);
  }
  function onReturn() {
    // This channel is exclusively owned by this publisher. Any mandatory
    // return while an event is active fails closed, without logging its body.
    if (active && !active.returned) { returned++; active.returned = true; }
  }
  function onError() { closed = true; settle(false); }
  function onClose() {
    closed = true;
    settle(false);
    channel.removeListener("return", onReturn);
    channel.removeListener("error", onError);
    channel.removeListener("close", onClose);
  }
  channel.on("return", onReturn);
  channel.on("error", onError);
  channel.on("close", onClose);

  function publish(body) {
    const event = parseCanonicalSearchEvent(body);
    if (closed || !event) return Promise.resolve(false);
    if (active) { busy++; return Promise.resolve(false); }
    // Copy caller-owned bytes before handing them to an asynchronous adapter.
    const copy = Buffer.from(body);
    return new Promise(resolve => {
      const operation = { resolve };
      active = operation;
      try {
        channel.sendToQueue(queue, copy, {
          persistent: true, mandatory: true, contentType: "application/json", messageId: event.eventId,
        }, error => {
          // A late callback from a returned/closed operation cannot settle a
          // newer event occupying the slot.
          if (active === operation) settle(!error && !operation.returned);
        });
      } catch {
        // The send outcome may be ambiguous; do not reuse this channel.
        closed = true;
        if (active === operation) settle(false);
      }
    });
  }

  function status() { return { closed, inFlight: active !== null, confirmed, failed, returned, busy }; }

  function dispose() {
    closed = true;
    settle(false);
    channel.removeListener("return", onReturn);
    // Keep the error/close handlers until channel closure to avoid an
    // unhandled EventEmitter error during shutdown. The owner MUST close the
    // channel and retain its own independent error monitoring.
  }
  return { publish, status, dispose };
}
