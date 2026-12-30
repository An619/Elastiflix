import { test } from "node:test";
import assert from "node:assert/strict";
import { elasticsearchConnectorOptions as options } from "../src/elasticsearchConnectorOptions.js";

const keyPath = "/run/secrets/elastiflix/elasticsearch-api-key";
const caPath = "/run/secrets/elastiflix/elasticsearch-http-ca.crt";
const secure = { ES_SECURITY_MODE: "tls", ES_HOST: "https://elasticsearch:9200", ES_INDEX: "movies", ES_API_KEY_FILE: keyPath, ES_CA_FILE: caPath };
const readFile = (path) => path === keyPath ? "test-key\n" : "test-ca";

test("legacy defaults remain explicit compatibility only", () => {
  assert.deepEqual(options({ env: {} }), { host: "http://localhost:9200", index: "elastiflix-movies", apiKey: undefined });
  assert.equal(options({ env: {}, timeoutMs: 30000 }).connectionOptions.requestTimeout, 30000);
});

test("TLS options select a custom transport without exposing key in connector options", () => {
  const result = options({ env: secure, readFile });
  assert.equal(result.index, "movies");
  assert.equal(typeof result.apiClient.performRequest, "function");
  assert.equal(result.apiKey, undefined);
});

test("TLS mode fails closed on bad mode, mounts, insecure endpoint and invalid secrets", () => {
  for (const changes of [
    { ES_SECURITY_MODE: "TLS" }, { ES_HOST: "" }, { ES_HOST: "http://elasticsearch:9200" },
    { ES_API_KEY_FILE: "" }, { ES_API_KEY_FILE: "/etc/passwd" }, { ES_CA_FILE: "/etc/passwd" },
  ]) assert.throws(() => options({ env: { ...secure, ...changes, ES_API_KEY: "fallback" }, readFile }));
  assert.throws(() => options({ env: secure, readFile: () => { throw new Error("sensitive path details"); } }), /^Error: Elasticsearch TLS mounts unavailable$/);
  assert.throws(() => options({ env: { ...secure, ES_API_KEY: "fallback" }, readFile: (path) => path === keyPath ? "" : "ca" }));
});
