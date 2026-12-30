import { test } from "node:test";
import assert from "node:assert/strict";
import https from "node:https";
import { setDefaultResultOrder } from "node:dns";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import Connector from "@elastic/search-ui-elasticsearch-connector";
import { createSecureElasticsearchTransport as create } from "../src/secureElasticsearchTransport.js";
import { elasticsearchConnectorOptions } from "../src/elasticsearchConnectorOptions.js";

const defaults = { host: "https://localhost:9200", index: "movies", apiKey: "test-key", ca: "test-ca" };

test("secure transport rejects insecure or incomplete config", () => {
  for (const options of [
    { host: "http://localhost" }, { host: "https://user:pass@localhost" },
    { host: "https://localhost/base" }, { host: "https://localhost?x=1" },
    { index: "../other" }, { index: "movies/_all" }, { apiKey: "" },
    { apiKey: "unsafe key" }, { ca: "" }, { timeoutMs: 0 },
  ]) assert.throws(() => create({ ...defaults, ...options }));
});

test("real local HTTPS verifies CA, hostname, API key and actual connector flow", async (t) => {
  if (spawnSync("openssl", ["version"], { stdio: "ignore" }).status !== 0) {
    t.skip("OpenSSL is required for ephemeral local TLS test certificates"); return;
  }
  setDefaultResultOrder("ipv4first");
  const dir = mkdtempSync(join(tmpdir(), "elastiflix-tls-test-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  function cert(name, cn) {
    const key = join(dir, `${name}.key`), crt = join(dir, `${name}.crt`);
    const result = spawnSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
      "-keyout", key, "-out", crt, "-subj", `/CN=${cn}`, "-addext", `subjectAltName=DNS:${cn}`], { stdio: "ignore" });
    if (result.status !== 0) throw new Error("Failed to generate disposable TLS test certificate");
    return { key: readFileSync(key), cert: readFileSync(crt) };
  }
  const trusted = cert("trusted", "localhost"), wrong = cert("untrusted", "wrong.local");
  let calls = 0;
  const server = https.createServer(trusted, (req, res) => {
    calls++;
    if (req.headers.authorization !== "ApiKey local-test-key") { res.writeHead(401); res.end("denied"); return; }
    if (req.url !== "/movies/_search" || req.method !== "POST") { res.writeHead(404); res.end(); return; }
    let body = "";
    req.on("data", chunk => { body += chunk; });
    req.on("end", () => {
      const request = JSON.parse(body);
      if (request.test === "timeout") { setTimeout(() => res.end("{}"), 100).unref(); return; }
      if (request.test === "oversize") { res.end("x".repeat(4 * 1024 * 1024 + 1)); return; }
      if (request.test === "invalid-json") { res.end("not json"); return; }
      res.setHeader("content-type", "application/json");
      res.end(JSON.stringify({ hits: { total: { value: 1 }, hits: [{ _id: "1", _source: { title: "Synthetic" } }] } }));
    });
  });
  await new Promise((resolve, reject) => { server.once("error", reject); server.listen(0, "127.0.0.1", resolve); });
  t.after(() => new Promise(resolve => server.close(resolve)));
  const port = server.address().port;
  const config = { ...defaults, host: `https://localhost:${port}`, apiKey: "local-test-key", ca: trusted.cert };
  const transport = create(config);
  const result = await transport.performRequest({ query: { match_all: {} } });
  assert.equal(result.hits.total.value, 1);
  const env = { ES_SECURITY_MODE: "tls", ES_HOST: config.host, ES_INDEX: "movies",
    ES_API_KEY_FILE: "/run/secrets/elastiflix/elasticsearch-api-key",
    ES_CA_FILE: "/run/secrets/elastiflix/elasticsearch-http-ca.crt" };
  const connectorOptions = elasticsearchConnectorOptions({ env,
    readFile: path => path === env.ES_API_KEY_FILE ? "local-test-key\n" : trusted.cert.toString() });
  const connector = new Connector(connectorOptions);
  const response = await connector.onSearch({ searchTerm: "synthetic", current: 1, resultsPerPage: 1 }, { search_fields: { title: {} }, result_fields: { title: { raw: {} } } });
  assert.equal(response.results[0].title.raw, "Synthetic");
  const before = calls;
  await assert.rejects(create({ ...config, ca: wrong.cert }).performRequest({}), /connection failed/);
  await assert.rejects(create({ ...config, host: `https://127.0.0.1:${port}` }).performRequest({}), /connection failed/);
  assert.equal(calls, before, "failed TLS handshakes must not reach HTTP handler");
  await assert.rejects(create({ ...config, apiKey: "wrong-key" }).performRequest({}), /HTTP 401/);
  await assert.rejects(transport.performRequest({ test: "invalid-json" }), /invalid Elasticsearch response/);
  await assert.rejects(transport.performRequest({ test: "oversize" }), /Elasticsearch response too large/);
  await assert.rejects(create({ ...config, timeoutMs: 20 }).performRequest({ test: "timeout" }), /connection failed/);
});
