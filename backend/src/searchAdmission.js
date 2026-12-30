// Per-process in-flight search-work cap, not an identity-based rate limiter,
// distributed quota or DDoS protection. A disconnected HTTP client must not
// release its slot while the backend operation is still running.
export function createSearchAdmission(maxInFlight = 16) {
  if (!Number.isSafeInteger(maxInFlight) || maxInFlight < 1 || maxInFlight > 128) {
    throw new Error("invalid search admission limit");
  }
  let active = 0;
  return handler => async (req, res, next) => {
    if (active >= maxInFlight) {
      res.set("Retry-After", "1");
      return res.status(503).json({ error: "search_busy" });
    }
    active += 1;
    try {
      return await handler(req, res, next);
    } catch (error) {
      return next(error);
    } finally {
      active -= 1;
    }
  };
}
