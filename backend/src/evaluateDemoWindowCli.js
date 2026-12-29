// Evaluate an already-recorded demo window; does not collect or transmit data.
import { readFile } from "node:fs/promises";
import { evaluateDemoWindow } from "./demoWindowSlo.js";

try {
  if (process.argv.length !== 3) throw new Error("usage: node backend/src/evaluateDemoWindowCli.js <evidence.json>");
  const evidence = JSON.parse(await readFile(process.argv[2], "utf8"));
  const result = evaluateDemoWindow(evidence);
  console.log(JSON.stringify(result, null, 2));
  console.error("Sampled results only: this does not prove uninterrupted availability between probes.");
  if (!result.sampledCriteriaMet) process.exitCode = 1;
} catch {
  console.error("Unable to evaluate evidence: check the file, JSON and sample schema.");
  process.exitCode = 2;
}
