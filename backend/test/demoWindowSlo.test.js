import { test } from "node:test";
import assert from "node:assert/strict";
import { evaluateDemoWindow } from "../src/demoWindowSlo.js";

const start = Date.parse("2026-01-01T00:00:00.000Z");
const iso = (ms) => new Date(ms).toISOString();
const windowWith = (minutes, failed = [], missing = []) => ({
  start: iso(start), end: iso(start + minutes * 60_000),
  samples: Array.from({ length: minutes }, (_, i) => ({
    timestamp: iso(start + i * 60_000), validResult: !failed.includes(i), durationMs: 100,
  })).filter((_, i) => !missing.includes(i)),
});

test("all valid samples meet sampled criteria without returning payloads", () => {
  const input = windowWith(3);
  input.samples[0].query = "sensitive query";
  const result = evaluateDemoWindow(input);
  assert.deepEqual(result, { expected: 3, successful: 3, failed: 0, missing: 0,
    availabilityPercent: 100, longestFailedSlotsMs: 0, availabilityMet: true,
    sampledOutageMet: true, sampledCriteriaMet: true });
  assert.equal(JSON.stringify(result).includes("sensitive query"), false);
});

test("missing samples fail and break the 99 percent criterion on short windows", () => {
  const result = evaluateDemoWindow(windowWith(3, [], [1]));
  assert.equal(result.missing, 1);
  assert.equal(result.failed, 1);
  assert.equal(result.longestFailedSlotsMs, 60_000);
  assert.equal(result.sampledCriteriaMet, false);
});

test("99 percent boundary and failed-slot run are separately evaluated", () => {
  let result = evaluateDemoWindow(windowWith(100, [1]));
  assert.equal(result.availabilityMet, true);
  result = evaluateDemoWindow(windowWith(100, [1, 2]));
  assert.equal(result.availabilityMet, false);
  result = evaluateDemoWindow(windowWith(1000, [1, 2, 3, 4, 5]));
  assert.equal(result.sampledOutageMet, true);
  result = evaluateDemoWindow(windowWith(1000, [1, 2, 3, 4, 5, 6]));
  assert.equal(result.availabilityMet, true);
  assert.equal(result.sampledOutageMet, false);
});

test("slow or incorrect result fails; 5000ms is accepted", () => {
  const input = windowWith(3);
  input.samples[0].durationMs = 5000;
  input.samples[1].durationMs = 5001;
  input.samples[2].validResult = false;
  const result = evaluateDemoWindow(input);
  assert.equal(result.successful, 1);
  assert.equal(result.longestFailedSlotsMs, 120_000);
});

test("partial final slot counts its actual duration", () => {
  const input = windowWith(2, [1]);
  input.end = iso(start + 90_000);
  const result = evaluateDemoWindow(input);
  assert.equal(result.expected, 2);
  assert.equal(result.longestFailedSlotsMs, 30_000);
});

test("invalid, duplicate, off-slot, missing, or out-of-window evidence is rejected", () => {
  assert.throws(() => evaluateDemoWindow({ ...windowWith(1), end: iso(start) }));
  assert.throws(() => evaluateDemoWindow({ ...windowWith(1), end: iso(start + 86_400_001) }));
  assert.throws(() => evaluateDemoWindow({ ...windowWith(1), start: "2026-01-01" }));
  const duplicate = windowWith(2);
  duplicate.samples[1].timestamp = duplicate.samples[0].timestamp;
  assert.throws(() => evaluateDemoWindow(duplicate), /duplicate/);
  const offSlot = windowWith(1);
  offSlot.samples[0].timestamp = iso(start + 1);
  assert.throws(() => evaluateDemoWindow(offSlot), /scheduled/);
  const outside = windowWith(1);
  outside.samples[0].timestamp = outside.end;
  assert.throws(() => evaluateDemoWindow(outside), /scheduled/);
  const invalid = windowWith(1);
  delete invalid.samples[0].durationMs;
  assert.throws(() => evaluateDemoWindow(invalid), /durationMs/);
  invalid.samples[0].durationMs = -1;
  assert.throws(() => evaluateDemoWindow(invalid), /durationMs/);
  invalid.samples[0].validResult = "true";
  assert.throws(() => evaluateDemoWindow(invalid), /boolean/);
});
