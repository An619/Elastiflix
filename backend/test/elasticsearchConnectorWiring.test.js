import { test } from "node:test";
import assert from "node:assert/strict";

test("all four connector modes use shared options; rerank receives longer deadline", async (t) => {
  const seen = [];
  t.mock.module("../src/elasticsearchConnectorOptions.js", { namedExports: {
    elasticsearchConnectorOptions: (options) => {
      const result = { marker: seen.length, timeoutMs: options?.timeoutMs };
      seen.push(result);
      return result;
    }
  } });
  // A minimal stand-in checks wiring without making network requests.
  t.mock.module("@elastic/search-ui-elasticsearch-connector", { defaultExport: class {
    constructor(options, postProcess) { this.options = options; this.postProcess = postProcess; }
  } });
  const search = (await import("../src/SearchConnector.js")).default;
  const hybrid = (await import("../src/HybridConnector.js")).default;
  const semantic = (await import("../src/SemanticConnector.js")).default;
  const rerank = (await import("../src/RerankConnector.js")).default;
  assert.equal(seen.length, 4);
  assert.equal(search.options, seen[0]);
  assert.equal(hybrid.options, seen[1]);
  assert.equal(semantic.options, seen[2]);
  assert.equal(rerank.options, seen[3]);
  assert.equal(rerank.options.timeoutMs, 30000);
  for (const connector of [hybrid, semantic, rerank]) assert.equal(typeof connector.postProcess, "function");
});
