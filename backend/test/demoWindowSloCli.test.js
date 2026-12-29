import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const cli = fileURLToPath(new URL("../src/evaluateDemoWindowCli.js", import.meta.url));

test("CLI reports aggregate results and meaningful exit status without exposing sample payloads", async () => {
  const dir = await mkdtemp(join(tmpdir(), "demo-slo-"));
  try {
    const file = join(dir, "evidence.json");
    const evidence = { start: "2026-01-01T00:00:00.000Z", end: "2026-01-01T00:01:00.000Z",
      samples: [{ timestamp: "2026-01-01T00:00:00.000Z", validResult: true, durationMs: 300, query: "private term" }] };
    const run = () => spawnSync(process.execPath, [cli, file], { encoding: "utf8" });
    await writeFile(file, JSON.stringify(evidence));
    let result = run();
    assert.equal(result.status, 0);
    assert.equal(JSON.parse(result.stdout).sampledCriteriaMet, true);
    assert.doesNotMatch(result.stdout + result.stderr, /private term/);
    evidence.samples = [];
    await writeFile(file, JSON.stringify(evidence));
    result = run();
    assert.equal(result.status, 1);
    assert.equal(JSON.parse(result.stdout).missing, 1);
    await writeFile(file, '{"private term":');
    result = run();
    assert.equal(result.status, 2);
    assert.doesNotMatch(result.stdout + result.stderr, /private term/);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});
