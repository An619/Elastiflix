// Optional, per-process aggregate token bucket. This is not per-client fairness,
// a distributed quota, a trusted-proxy mechanism or network DDoS protection.
import { performance } from "node:perf_hooks";

export function searchRateLimitConfig(env = process.env) {
  const enabled = env.SEARCH_RATE_LIMIT_ENABLED;
  if (enabled === undefined || enabled === "false") return null;
  if (enabled !== "true") throw new Error("invalid search rate limit configuration");
  const parse = (value, max) => {
    if (typeof value !== "string" || !/^[1-9][0-9]*$/.test(value)) throw new Error("invalid search rate limit configuration");
    const result = Number(value);
    if (!Number.isSafeInteger(result) || result > max) throw new Error("invalid search rate limit configuration");
    return result;
  };
  return {perSecond:parse(env.SEARCH_RATE_LIMIT_PER_SECOND,10000),burst:parse(env.SEARCH_RATE_LIMIT_BURST,100000)};
}

export function createSearchRateLimit({perSecond, burst, now = () => performance.now()}) {
  if (!Number.isSafeInteger(perSecond) || perSecond < 1 || perSecond > 10000 ||
      !Number.isSafeInteger(burst) || burst < 1 || burst > 100000 || typeof now !== "function") {
    throw new Error("invalid search rate limit configuration");
  }
  let tokens = burst, last = null;
  return () => {
    let current;
    try {current = now();} catch {return {allowed:false, retryAfter:1};}
    if (!Number.isFinite(current)) return {allowed:false, retryAfter:1};
    if (last === null) last = current;
    // A backwards clock never creates tokens; retain the previous high-water
    // mark until the clock catches up. No client-supplied identity is stored.
    if (current > last) {
      tokens = Math.min(burst, tokens + (current - last) * perSecond / 1000);
      last = current;
    }
    if (tokens >= 1) {tokens -= 1; return {allowed:true};}
    return {allowed:false, retryAfter:Math.max(1, Math.ceil((1 - tokens) / perSecond))};
  };
}
