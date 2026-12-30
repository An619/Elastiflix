import { readFileSync } from "node:fs";
import { createSecureElasticsearchTransport } from "./secureElasticsearchTransport.js";

// Fixed mount locations prevent environment configuration from turning startup
// into an arbitrary file-read mechanism. Contents are read once at startup.
const KEY_FILE = "/run/secrets/elastiflix/elasticsearch-api-key";
const CA_FILE = "/run/secrets/elastiflix/elasticsearch-http-ca.crt";

export function elasticsearchConnectorOptions({ env = process.env, readFile = readFileSync, timeoutMs = 10000 } = {}) {
  const mode = env.ES_SECURITY_MODE ?? "legacy";
  const host = env.ES_HOST || "http://localhost:9200";
  const index = env.ES_INDEX || "elastiflix-movies";
  if (mode === "legacy") {
    // Compatibility only: existing demo uses unauthenticated HTTP. Not suitable
    // for public deployment; no security claims are made for this mode.
    return { host, index, apiKey: env.ES_API_KEY, ...(timeoutMs === 30000 ? { connectionOptions: { requestTimeout: 30000 } } : {}) };
  }
  if (mode !== "tls") throw new Error("invalid Elasticsearch security mode");
  if (!env.ES_HOST || env.ES_API_KEY_FILE !== KEY_FILE || env.ES_CA_FILE !== CA_FILE) {
    throw new Error("Elasticsearch TLS requires HTTPS host and approved secret and CA mounts");
  }
  let apiKey, ca;
  try {
    apiKey = readFile(KEY_FILE, "utf8").replace(/\r?\n$/, "");
    ca = readFile(CA_FILE, "utf8");
  } catch {
    throw new Error("Elasticsearch TLS mounts unavailable");
  }
  // No environment-key fallback, even if the mount is empty or unreadable.
  return { index, apiClient: createSecureElasticsearchTransport({ host, index, apiKey, ca, timeoutMs }) };
}
