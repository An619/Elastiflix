// Standalone composition for an explicitly operated replay worker. Nothing in
// this module creates AWS resources, a broker queue, a consumer or a lease.
import { createConfirmedEventPublisher } from "./confirmedEventPublisher.js";
import { createEventBrokerSupervisor } from "./eventBrokerSupervisor.js";
import { createEventArchiveReconciler } from "./eventArchiveReconciler.js";
import { createEventReplayWorker } from "./eventReplayWorker.js";

/**
 * source must provide a fresh complete async scan on each iteration; markers
 * must durably and conditionally record confirms in a replay-generation scope.
 * The caller must provision a durable versioned queue and durable idempotent
 * consumers before starting this service, and must control worker concurrency,
 * retention and generation lifecycle. No singleton or distributed lease is
 * supplied. Multiple workers and ambiguous confirms can produce duplicates.
 * S3/listing/marker costs and actual AWS semantics require separate review.
 * stop() closes immediately and can interrupt in-flight work. drain() stops
 * scheduling and waits for the current step before closing the broker; it can
 * wait indefinitely on hung I/O and does not prove durable consumer completion.
 * A caller must set its own shutdown deadline and handle possible duplicates.
 */
export function createEventReplayService({source, markers, connect, workerOptions = {}, supervisorOptions = {}}) {
  if (!source || typeof source[Symbol.asyncIterator] !== "function" || !markers ||
      typeof markers.read !== "function" || typeof markers.create !== "function" || typeof connect !== "function") {
    throw new Error("invalid replay service configuration");
  }
  let publisher = null, activeChannel = null;
  const supervisor = createEventBrokerSupervisor({...supervisorOptions, connect,
    attach(channel) {
      if (activeChannel) throw new Error("replay publisher already attached");
      const candidate = createConfirmedEventPublisher({channel, queue: "search_events_v2"});
      publisher = candidate; activeChannel = channel;
    },
    detach(channel) {
      if (channel !== activeChannel) return;
      publisher.dispose(); publisher = null; activeChannel = null;
    },
  });
  const worker = createEventReplayWorker({...workerOptions,
    createReconciler: () => createEventArchiveReconciler({source, markers,
      publish: body => publisher ? publisher.publish(body) : Promise.resolve(false)}),
  });
  let started = false, stopped = false, draining = false, drainPromise = null;
  function start() {
    if (stopped) throw new Error("replay service cannot restart");
    if (!started) {started = true; supervisor.start(); worker.start();}
  }
  function stop() {
    stopped = true; worker.stop(); supervisor.stop();
    return status();
  }
  function drain() {
    if (!drainPromise) {
      draining = true; stopped = true; worker.stop();
      drainPromise = worker.whenIdle().then(() => {supervisor.stop(); draining = false; return status();});
    }
    return drainPromise;
  }
  function status() {return {started, stopped, draining, worker: worker.status(), broker: supervisor.status(), publisher: publisher?.status() ?? null};}
  return {start, stop, drain, status};
}

/** Bound the caller's wait, not the underlying I/O. A settled result means only
 * that drain() settled; inspect service status, including lastStoppedStep and
 * broker closing, and do not interpret it as a durable delivery guarantee.
 * On timeout/error request immediate stop; operations may still finish later.
 */
export async function drainEventReplayService({service, timeoutMs = 5000, setTimer = setTimeout, clearTimer = clearTimeout}) {
  if (!service || typeof service.drain !== "function" || typeof service.stop !== "function" ||
      !Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 30000 ||
      typeof setTimer !== "function" || typeof clearTimer !== "function") {
    throw new Error("invalid replay drain configuration");
  }
  let timer;
  try {
    const timeout = new Promise(resolve => {timer = setTimer(() => resolve("timed_out"), timeoutMs);});
    const work = Promise.resolve().then(() => service.drain()).then(() => "settled", () => "unavailable");
    const state = await Promise.race([work, timeout]);
    if (state !== "settled") {try {service.stop();} catch { /* forced stop also failed */ }}
    return {state};
  } catch {
    try {service.stop();} catch { /* forced stop also failed */ }
    return {state: "unavailable"};
  } finally {
    if (timer !== undefined) {try {clearTimer(timer);} catch { /* no payloads in status */ }}
  }
}
