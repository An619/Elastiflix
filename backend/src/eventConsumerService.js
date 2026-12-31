// Explicitly operated, single-session consumer composition. No connections,
// timers, queue creation or infrastructure changes occur before start().
import { createEventConsumerWorker } from "./eventConsumerWorker.js";

/**
 * A dedicated connection/channel consumes a pre-existing queue into an injected
 * idempotent store. A failure halts permanently and closes the connection to
 * requeue unacknowledged deliveries. There is no automatic poison-message loop,
 * reconnect, distributed singleton, retention policy or production entrypoint.
 * start/close can hang; callers must monitor status and bound their own wait.
 * stop may interrupt an in-flight operation; ambiguous acks require idempotence.
 */
export function createEventConsumerService({connect, store, workerOptions = {}}) {
  if (typeof connect !== "function" || !store || typeof store.putIfAbsent !== "function" ||
      !workerOptions || typeof workerOptions !== "object" || Array.isArray(workerOptions) ||
      Object.hasOwn(workerOptions, "onHalt")) throw new Error("invalid consumer service configuration");
  let started = false, stopped = false, connecting = false, connection = null, channel = null;
  let worker = null, failure = null, closing = false, closePromise = null;
  function close() {
    if (!connection || closePromise) return closePromise;
    const target = connection;
    closing = true;
    closePromise = Promise.resolve().then(() => target.close()).catch(() => {}).finally(() => {closing = false;});
    return closePromise;
  }
  function halt(phase) {
    if (!failure) failure = phase;
    stopped = true;
    worker?.stop();
    void close();
  }
  async function start() {
    if (started || stopped) throw new Error("consumer service cannot restart");
    started = true; connecting = true;
    try {
      connection = await connect();
      if (!connection || typeof connection.on !== "function" || typeof connection.close !== "function" ||
          typeof connection.createChannel !== "function") throw new Error("invalid connection");
      connection.on("error", () => {if (!stopped) halt("connection");});
      connection.on("close", () => {if (!stopped) halt("connection");});
      if (stopped) {void close(); return;}
      channel = await connection.createChannel();
      if (!channel || typeof channel.on !== "function" || typeof channel.checkQueue !== "function") throw new Error("invalid channel");
      channel.on("error", () => {if (!stopped) halt("channel");});
      channel.on("close", () => {if (!stopped) halt("channel");});
      if (stopped) {void close(); return;}
      await channel.checkQueue("search_events_v2");
      if (stopped) {void close(); return;}
      worker = createEventConsumerWorker({...workerOptions, channel, store, onHalt: halt});
      worker.start();
    } catch {
      halt("startup");
    } finally {connecting = false;}
  }
  function stop() {
    stopped = true;
    worker?.stop();
    void close();
    return status();
  }
  function status() {return {started, stopped, connecting, closing, failure, worker: worker?.status() ?? null};}
  return {start, stop, status};
}
