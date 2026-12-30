// Composes the offline candidates; not wired into the public application.
// Adapters, their credentials, lifecycle, retries, retention and monitoring
// remain the caller's responsibility. This is NOT a durable ingestion queue.
import { archiveDelivery } from "./eventArchiveContract.js";
import { createConfirmedEventPublisher } from "./confirmedEventPublisher.js";
import { createEventDispatchPrototype } from "./eventDispatchPrototype.js";
import { createEventDispatchWorkerPrototype } from "./eventDispatchWorkerPrototype.js";

/**
 * enqueue() is synchronous and bounded; archive and publishing happen outside
 * the search path. A process crash before archive confirmation loses pending
 * events. After archive confirmation, replay is necessary if dispatch stops.
 * Replay may duplicate an event already delivered through this path, so the
 * consumer must durably deduplicate eventId. Nothing here creates a broker
 * queue, configures storage retention, or starts a connection.
 *
 * stop() immediately stops accepting/scheduling work but does not drain or
 * close the channel: an in-flight archive/publish may still complete. The owner
 * must monitor status, choose a shutdown policy, then close the channel. Do not
 * infer safe teardown from stop().
 */
export function createEventPipelinePrototype({ store, channel, maxEvents, maxBytes, workerOptions = {} }) {
  if (!store || typeof store.putIfAbsent !== "function") throw new Error("invalid event archive store");
  // Validate the buffer before attaching channel listeners so invalid buffer
  // options cannot leave an error listener behind on a caller-owned channel.
  let publisher;
  const buffer = createEventDispatchPrototype({
    maxEvents, maxBytes,
    archive: async body => {
      await archiveDelivery({body, store, acknowledge: async () => {}});
      return true;
    },
    publish: body => publisher.publish(body),
  });
  // Validate worker options before attaching publisher listeners as well.
  const worker = createEventDispatchWorkerPrototype({ ...workerOptions, buffer });
  publisher = createConfirmedEventPublisher({ channel, queue: "search_events_v2" });
  return {
    start: worker.start,
    enqueue: worker.enqueue,
    status: () => ({ worker: worker.status(), publisher: publisher.status() }),
    beginDrain: worker.beginDrain,
    stop: worker.stop,
    // Only call after the owner has decided how to handle in-flight work.
    disposePublisher: publisher.dispose,
  };
}
