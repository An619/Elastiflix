import { test } from "node:test";
import assert from "node:assert/strict";
import { createOptionalDependencyGate } from "../src/optionalDependencyGate.js";

test("optional work is time-bounded, single-flight and releases only on settlement", async () => {
  const gate = createOptionalDependencyGate(20);
  let release, invoked = 0;
  const pending = new Promise(resolve => { release = resolve; });
  const first = gate(() => { invoked++; return pending; });
  assert.deepEqual(await gate(() => { invoked++; }), { ok: false });
  assert.deepEqual(await first, { ok: false });
  assert.deepEqual(await gate(() => { invoked++; }), { ok: false });
  assert.equal(invoked, 1);
  release("late");
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(await gate(() => "recovered"), { ok: true, value: "recovered" });
  assert.deepEqual(await gate(() => { throw new Error("private"); }), { ok: false });
  assert.deepEqual(await gate(() => Promise.reject(new Error("private"))), { ok: false });
  assert.deepEqual(await gate(() => 3), { ok: true, value: 3 });
});

test("rejects invalid timeout configuration", () => {
  for (const value of [0, -1, 10001, 1.5, NaN, "20"]) {
    assert.throws(() => createOptionalDependencyGate(value), /invalid optional dependency timeout/);
  }
});
