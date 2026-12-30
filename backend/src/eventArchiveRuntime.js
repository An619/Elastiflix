// Opt-in application bridge. Resources, lifecycle, IAM and retention must be
// independently provisioned and reviewed; this module creates none of them.
import { archiveDelivery } from "./eventArchiveContract.js";
import { createEventDispatchPrototype } from "./eventDispatchPrototype.js";
import { createEventDispatchWorkerPrototype } from "./eventDispatchWorkerPrototype.js";
import { createConfirmedEventPublisher } from "./confirmedEventPublisher.js";

/** Enqueue synchronously; archive then publish away from the search path.
 * Memory before archive confirmation is volatile. One failed publication blocks
 * subsequent buffered work; without reconnect the buffer can fill. Archived
 * but unpublished events require an independently operated replay service.
 * Consumers must deduplicate durable side effects. No delivery or retention
 * guarantee follows from the status counters or from a broker confirmation.
 */
export function createEventArchiveRuntime({store, maxEvents = 256, maxBytes = 1024 * 1024, workerOptions = {}}) {
  if (!store || typeof store.putIfAbsent !== "function") throw new Error("invalid archive runtime store");
  let publisher = null, activeChannel = null;
  const buffer = createEventDispatchPrototype({maxEvents, maxBytes,
    archive: async body => {await archiveDelivery({body, store, acknowledge: async () => {}}); return true;},
    publish: async body => publisher ? publisher.publish(body) : false,
  });
  const worker = createEventDispatchWorkerPrototype({...workerOptions, buffer});
  function attach(channel) {
    if (activeChannel || worker.status().stopped) throw new Error("archive publisher already attached or stopped");
    const candidate = createConfirmedEventPublisher({channel, queue: "search_events_v2"});
    activeChannel = channel;
    publisher = candidate;
  }
  function detach(channel) {
    if (channel !== activeChannel) return;
    publisher.dispose(); publisher = null; activeChannel = null;
  }
  function status() {return {worker: worker.status(), publisher: publisher?.status() ?? null};}
  function stop() {
    const snapshot = worker.stop();
    if (activeChannel) detach(activeChannel);
    return snapshot;
  }
  return {start: worker.start, enqueue: worker.enqueue, beginDrain: worker.beginDrain, stop, attach, detach, status};
}

/** Wait only for the local buffer to drain; this is not a data-retention or
 * teardown guarantee. The caller must stop HTTP ingress first and then call
 * stop() even after a timeout. In-flight I/O is not cancelled by this helper.
 */
export async function drainEventArchiveRuntime({runtime, timeoutMs = 5000, pollMs = 50,
  now = () => performance.now(), sleep = ms => new Promise(resolve => setTimeout(resolve, ms))}) {
  if (!runtime || typeof runtime.beginDrain !== "function" || typeof runtime.status !== "function" ||
      !Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 30000 ||
      !Number.isSafeInteger(pollMs) || pollMs < 1 || pollMs > timeoutMs || typeof now !== "function" || typeof sleep !== "function") {
    throw new Error("invalid archive drain configuration");
  }
  let deadline;
  try { deadline = now() + timeoutMs; runtime.beginDrain(); } catch { return {state: "unavailable", pending: null}; }
  while (true) {
    let worker;
    try { worker = runtime.status().worker; } catch { return {state: "unavailable", pending: null}; }
    const pending = Number.isSafeInteger(worker?.buffer?.pending) && worker.buffer.pending >= 0 ? worker.buffer.pending : null;
    if (worker?.bufferDrained === true) return {state: "drained", pending};
    const remaining = deadline - now();
    if (!Number.isFinite(remaining) || remaining <= 0) return {state: "timed_out", pending};
    await sleep(Math.min(pollMs, remaining));
  }
}
