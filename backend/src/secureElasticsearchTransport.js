// Explicit opt-in Search UI apiClient; not yet validated against real Elasticsearch.
// Never disable TLS verification.
import https from "node:https";

const INDEX = /^[a-z0-9][a-z0-9._-]{0,254}$/;
const API_KEY = /^[A-Za-z0-9+/=_-]+$/;
const MAX_RESPONSE_BYTES = 4 * 1024 * 1024;

/** Create a strict TLS/search API transport. Caller controls trusted CA and key.
 * apiKey is the Elasticsearch encoded API key, not a username/password pair.
 * It must be fetched from a reviewed secret mount, never frontend input.
 */
export function createSecureElasticsearchTransport({ host, index, apiKey, ca, timeoutMs = 10000 }) {
  let url;
  try { url = new URL(host); } catch { throw new Error("invalid Elasticsearch HTTPS endpoint"); }
  if (url.protocol !== "https:" || !url.hostname || url.username || url.password ||
      (url.pathname !== "/" && url.pathname !== "") || url.search || url.hash) {
    throw new Error("invalid Elasticsearch HTTPS endpoint");
  }
  if (typeof index !== "string" || !INDEX.test(index) || index.includes("..")) throw new Error("invalid Elasticsearch index");
  if (typeof apiKey !== "string" || !API_KEY.test(apiKey)) throw new Error("missing or invalid Elasticsearch API key");
  if (!(typeof ca === "string" || Buffer.isBuffer(ca)) || !ca.length) throw new Error("missing Elasticsearch CA certificate");
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 120000) throw new Error("invalid Elasticsearch timeout");
  const endpoint = new URL(`/${encodeURIComponent(index)}/_search`, url);

  return Object.freeze({
    performRequest(body) {
      return new Promise((resolve, reject) => {
        let payload;
        try { payload = JSON.stringify(body); } catch { reject(new Error("invalid search request")); return; }
        if (typeof payload !== "string") { reject(new Error("invalid search request")); return; }
        let request;
        try {
          request = https.request(endpoint, { method: "POST", ca, rejectUnauthorized: true,
            signal: AbortSignal.timeout(timeoutMs),
            headers: { "content-type": "application/json", "authorization": `ApiKey ${apiKey}` } }, response => {
            const parts = []; let length = 0; let tooLarge = false;
            response.on("data", chunk => {
              length += chunk.length;
              if (length > MAX_RESPONSE_BYTES) {
                tooLarge = true;
                reject(new Error("Elasticsearch response too large"));
                response.destroy(); request.destroy(); return;
              }
              parts.push(chunk);
            });
            response.on("error", () => reject(new Error("Elasticsearch response failed")));
            response.on("aborted", () => reject(new Error("Elasticsearch response failed")));
            response.on("end", () => {
              if (tooLarge) return;
              if (response.statusCode < 200 || response.statusCode >= 300) {
                reject(new Error(`Elasticsearch request failed (HTTP ${response.statusCode})`)); return;
              }
              try { resolve(JSON.parse(Buffer.concat(parts).toString("utf8"))); }
              catch { reject(new Error("invalid Elasticsearch response")); }
            });
          });
        } catch { reject(new Error("Elasticsearch connection failed")); return; }
        request.setTimeout(timeoutMs, () => request.destroy());
        request.on("error", () => reject(new Error("Elasticsearch connection failed")));
        request.end(payload);
      });
    }
  });
}
