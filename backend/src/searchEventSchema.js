// Strict privacy boundary for the offline archive and dispatch prototypes.
// This schema does not establish durable delivery or 30-day retention.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const FIELDS = ["count", "eventId", "schemaVersion", "timestamp"];
export function validSearchEvent(event) {
  if (!event || typeof event !== "object" || Array.isArray(event) ||
      Object.keys(event).sort().join(",") !== FIELDS.join(",") ||
      event.schemaVersion !== 1 || typeof event.eventId !== "string" || !UUID.test(event.eventId) ||
      !Number.isSafeInteger(event.count) || event.count < 0 ||
      typeof event.timestamp !== "string") return false;
  const date = new Date(event.timestamp);
  return Number.isFinite(date.getTime()) && date.toISOString() === event.timestamp;
}

// Canonical bytes prevent unvalidated duplicate JSON keys or hidden ignored
// fields from being copied into durable storage. Do not log rejected payloads.
export function parseCanonicalSearchEvent(body) {
  if (!Buffer.isBuffer(body) || body.length === 0 || body.length > 64 * 1024) return null;
  let event;
  try { event = JSON.parse(body.toString("utf8")); } catch { return null; }
  if (!validSearchEvent(event)) return null;
  const canonical = Buffer.from(JSON.stringify({
    eventId: event.eventId, schemaVersion: event.schemaVersion,
    count: event.count, timestamp: event.timestamp,
  }));
  return canonical.equals(body) ? event : null;
}
