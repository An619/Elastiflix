// Offline evaluator for recorded external synthetic-search samples. It does not
// generate samples or monitor a live service. Consecutive failed slots only
// estimate outage duration; intermittent failures between probes are invisible.
// Each expected slot is one minute,
// anchored to the start of the declared demo window; a missing slot is a failure.
const MINUTE_MS = 60_000;
const MAX_WINDOW_MS = 24 * 60 * MINUTE_MS;
const MAX_DURATION_MS = 5_000;

function timestamp(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(value)) {
    throw new Error("timestamps must be UTC ISO strings with milliseconds");
  }
  const time = Date.parse(value);
  if (!Number.isFinite(time) || new Date(time).toISOString() !== value) throw new Error("invalid timestamp");
  return time;
}

/**
 * Window is [start, end); the final slot may be shorter than one minute.
 * Input is evidence produced elsewhere, not a substitute for an independent
 * monitor. A successful sample must have a valid result and finish within 5s.
 * Duplicate, off-schedule and out-of-window samples fail validation instead of
 * being silently ignored. Only aggregate data is returned, never search terms.
 */
export function evaluateDemoWindow({ start, end, samples } = {}) {
  const from = timestamp(start);
  const to = timestamp(end);
  if (to <= from || to - from > MAX_WINDOW_MS) throw new Error("invalid window duration");
  if (!Array.isArray(samples)) throw new Error("samples must be an array");
  const expected = Math.ceil((to - from) / MINUTE_MS);
  if (samples.length > expected) throw new Error("too many samples");
  const bySlot = new Map();
  for (const sample of samples) {
    if (!sample || typeof sample !== "object" || Array.isArray(sample)) throw new Error("invalid sample");
    const time = timestamp(sample.timestamp);
    const delta = time - from;
    if (delta < 0 || time >= to || delta % MINUTE_MS !== 0) throw new Error("sample outside scheduled slots");
    const slot = delta / MINUTE_MS;
    if (bySlot.has(slot)) throw new Error("duplicate sample");
    if (typeof sample.validResult !== "boolean") throw new Error("validResult must be boolean");
    if (sample.validResult && (!Number.isFinite(sample.durationMs) || sample.durationMs < 0)) {
      throw new Error("successful results need a nonnegative durationMs");
    }
    bySlot.set(slot, sample.validResult && sample.durationMs <= MAX_DURATION_MS);
  }
  let successful = 0;
  let missing = 0;
  let outageMs = 0;
  let longestOutageMs = 0;
  for (let slot = 0; slot < expected; slot++) {
    const slotMs = Math.min(MINUTE_MS, to - (from + slot * MINUTE_MS));
    if (!bySlot.has(slot)) missing++;
    if (bySlot.get(slot) === true) {
      successful++;
      outageMs = 0;
    } else {
      outageMs += slotMs;
      longestOutageMs = Math.max(longestOutageMs, outageMs);
    }
  }
  const failed = expected - successful;
  const availabilityMet = successful * 100 >= expected * 99;
  const sampledOutageMet = longestOutageMs <= 5 * MINUTE_MS;
  return {
    expected, successful, failed, missing,
    availabilityPercent: (successful / expected) * 100,
    longestFailedSlotsMs: longestOutageMs, availabilityMet, sampledOutageMet,
    sampledCriteriaMet: availabilityMet && sampledOutageMet,
  };
}
