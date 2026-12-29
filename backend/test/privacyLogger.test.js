import { test } from "node:test";
import assert from "node:assert/strict";
import { logged } from "../src/logger.js";

test("search logs omit raw input and arbitrary error messages for all search types", async () => {
  const original = process.stdout.write;
  const lines = [];
  process.stdout.write = function (chunk) { lines.push(String(chunk)); return true; };
  try {
    for (const type of ["lexical", "semantic", "hybrid", "rerank"]) {
      const req = { method: "POST", path: "/api/search", body: { state: { searchTerm: "synthetic-private-query", current: "synthetic-private-query" }, queryConfig: {} } };
      const res = { status(code) { this.code = code; return this; }, json(value) { this.value = value; } };
      await logged(type, async () => ({ totalResults: 1, results: [] }))(req, res);
      assert.equal(res.value.totalResults, 1);
      await logged(type, async () => { throw new Error("synthetic-private-query"); })(req, res);
      assert.equal(res.code, 500);
    }
  } finally { process.stdout.write = original; }
  assert.equal(lines.length, 8);
  for (const line of lines) {
    assert.doesNotMatch(line, /synthetic-private-query/);
    assert.equal(Object.hasOwn(JSON.parse(line), "query"), false);
  }
});
