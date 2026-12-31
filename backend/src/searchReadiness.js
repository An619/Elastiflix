// Readiness is separate from liveness and optional cache/event dependencies.
// One bounded synthetic, term-free search at a time; no payloads are logged.
import { performance } from "node:perf_hooks";
import { createOptionalDependencyGate } from "./optionalDependencyGate.js";

export function createSearchReadiness({client, timeoutMs = 2000, cacheMs = 1000, now = () => performance.now()}) {
  if (!client || typeof client.performRequest !== "function" || !Number.isSafeInteger(timeoutMs) ||
      timeoutMs < 1 || timeoutMs > 10000 || !Number.isSafeInteger(cacheMs) || cacheMs < 0 || cacheMs > 10000 || typeof now !== "function") {
    throw new Error("invalid search readiness configuration");
  }
  const run = createOptionalDependencyGate(timeoutMs);
  let inFlight = null, last = false, lastAt = null;
  async function check() {
    const current = now();
    if (lastAt !== null && Number.isFinite(current) && current >= lastAt && current - lastAt < cacheMs) return last;
    if (inFlight) return inFlight;
    inFlight = (async () => {
      const result = await run(() => client.performRequest({size: 0, track_total_hits: false, query: {match_all: {}}}));
      const value = result.value;
      last = result.ok && value?.timed_out === false && Number.isSafeInteger(value?._shards?.failed) &&
        value._shards.failed === 0 && Number.isSafeInteger(value._shards.successful) && value._shards.successful > 0 &&
        Array.isArray(value?.hits?.hits);
      const finished = now(); lastAt = Number.isFinite(finished) ? finished : null;
      return last;
    })();
    try {return await inFlight;} finally {inFlight = null;}
  }
  return {check};
}
