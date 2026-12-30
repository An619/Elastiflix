import { test } from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
import { app } from "../src/Backend.js";
import { validSearchRequest } from "../src/searchRequestValidation.js";

const normal = { state: { searchTerm: "synthetic", current: 1, resultsPerPage: 10, filters: [], sortField: "", sortDirection: "", sortList: [] },
  queryConfig: { search_fields: { title: { weight: 2 }, overview: {}, plot: {} }, result_fields: { title: { raw: { size: 100 } } },
    facets: { genres: { type: "value", size: 5 }, runtime: { type: "range", ranges: [{ from: 0, to: 60, name: "Short" }] } }, disjunctiveFacets: ["genres"] } };

test("accepts bounded UI search, facets, sorting, movie filters and autocomplete", () => {
  assert.equal(validSearchRequest(normal), true);
  assert.equal(validSearchRequest({ state: { current: 1, resultsPerPage: 15, sortList: [{ field: "release_date", direction: "desc" }] }, queryConfig: { filters: [{ field: "id", type: "all", values: ["123"] }], result_fields: { title: { snippet: {} } } } }), true);
  assert.equal(validSearchRequest({ state: { searchTerm: "ab" }, queryConfig: { results: { resultsPerPage: 5, result_fields: { title: { snippet: { size: 100, fallback: true } } } } } }, true), true);
  assert.equal(validSearchRequest({ state: { filters: [{ field: "runtime", type: "all", values: [{ from: 0, to: 60, name: "Short" }] }] }, queryConfig: {} }), true);
});

test("rejects complex, unbounded, unsafe or unexpected request input", () => {
  const cases = [
    { state: { searchTerm: "x".repeat(257) } },
    { state: { current: 500, resultsPerPage: 50 } }, { state: { resultsPerPage: 10000 } },
    { state: { filters: [{ field: "password", values: ["x"] }] } },
    { state: { sortList: [{ field: "secret", direction: "desc" }] } },
    { queryConfig: { search_fields: { secret: {} } } }, { queryConfig: { result_fields: { secret: { raw: {} } } } },
    { queryConfig: { facets: { genres: { type: "value", size: 10000 } } } },
    { queryConfig: { arbitrary: { script: "x" } } },
    { queryConfig: { filters: [{ field: "id", type: "all", values: Array(11).fill("1") }] } },
    JSON.parse('{"state":{"__proto__":{"polluted":true}}}'),
    { state: null }, { state: { searchTerm: 12 } }, { state: { current: -1 } },
  ];
  for (const input of cases) assert.equal(validSearchRequest(input), false, JSON.stringify(input));
  assert.equal(validSearchRequest({ queryConfig: { suggestions: { types: { secret: {} } } } }, true), false);
});

test("all anonymous search endpoints reject oversized and invalid payloads without reflecting input", async () => {
  for (const path of ["/api/search", "/api/semantic/search", "/api/hybrid/search", "/api/rerank/search", "/api/autocomplete"]) {
    const bad = await request(app).post(path).send({ state: { searchTerm: "private".repeat(50) } });
    assert.equal(bad.status, 400, path);
    assert.deepEqual(bad.body, { error: "invalid_search_request" });
    assert.doesNotMatch(bad.text, /private/);
    const large = await request(app).post(path).send({ state: { searchTerm: "x".repeat(33000) } });
    assert.equal(large.status, 413, path);
    assert.deepEqual(large.body, { error: "request_too_large" });
  }
});

test("malformed JSON receives a fixed, sanitized error", async () => {
  const res = await request(app).post("/api/search").set("content-type", "application/json").send('{"private":');
  assert.equal(res.status, 400);
  assert.deepEqual(res.body, { error: "invalid_json" });
});


test("unsupported JSON charset receives a sanitized error", async () => {
  const res = await request(app).post("/api/search").set("content-type", "application/json; charset=ascii").send('{}');
  assert.equal(res.status, 415);
  assert.deepEqual(res.body, { error: "unsupported_encoding" });
});
