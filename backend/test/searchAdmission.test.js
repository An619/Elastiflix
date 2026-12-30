import { test } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { createSearchAdmission } from "../src/searchAdmission.js";

function response() {
  const res = new EventEmitter();
  res.headers = {};
  res.set = (name, value) => { res.headers[name] = value; return res; };
  res.status = code => { res.statusCode = code; return res; };
  res.json = body => { res.body = body; return res; };
  return res;
}
function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

test("shared cap returns sanitized 503 and retains slot after client disconnect", async () => {
  const admit = createSearchAdmission(2);
  const one = deferred(), two = deferred();
  const handler = admit(req => req.promise);
  const r1 = response(), r2 = response(), r3 = response();
  const first = handler({ promise: one.promise }, r1, () => {});
  const second = handler({ promise: two.promise }, r2, () => {});
  r1.emit("close"); // underlying work is still running
  await handler({}, r3, () => {});
  assert.equal(r3.statusCode, 503);
  assert.deepEqual(r3.body, { error: "search_busy" });
  assert.equal(r3.headers["Retry-After"], "1");
  one.resolve("ok");
  assert.equal(await first, "ok");
  const nextWork = admit(async () => "allowed");
  assert.equal(await nextWork({}, response(), () => {}), "allowed");
  two.resolve("ok");
  await second;
});

test("slot is released on error and invalid limits are rejected", async () => {
  for (const limit of [0, -1, 129, 1.5, NaN]) assert.throws(() => createSearchAdmission(limit));
  const admit = createSearchAdmission(1);
  const failure = new Error("private");
  let received;
  await admit(async () => { throw failure; })({}, response(), e => { received = e; });
  assert.equal(received, failure);
  assert.equal(await admit(async () => "released")({}, response(), () => {}), "released");
});
