# Offline demo-window SLO evaluator

This local tool evaluates **previously recorded** synthetic-search evidence against the approved starting criteria. It does not run searches, configure monitoring or alerts, test event storage/recovery, or establish a live SLO. An external, independently operated monitor and reviewed evidence collection process are still needed.

## Input and use

Create a local JSON file (do not commit sensitive searches, credentials or real user data):

```json
{
  "start": "2026-01-01T10:00:00.000Z",
  "end": "2026-01-01T10:02:00.000Z",
  "samples": [
    { "timestamp": "2026-01-01T10:00:00.000Z", "validResult": true, "durationMs": 800 },
    { "timestamp": "2026-01-01T10:01:00.000Z", "validResult": false }
  ]
}
```

```sh
node backend/src/evaluateDemoWindowCli.js evidence.json
node --test backend/test/demoWindowSlo.test.js backend/test/demoWindowSloCli.test.js
```

Timestamps must be UTC ISO with milliseconds. Window is `[start, end)`, at most 24 hours. Samples correspond to the scheduled slot time (start, then each minute), not the actual completion time. `validResult` must be true only when the external request succeeded and returned the expected result; `durationMs` is required for successful samples and must be finite and nonnegative. Missing scheduled slots, invalid results and successful results over 5,000 ms count as failures. Duplicate, off-slot or out-of-window samples and malformed input are rejected. The final partial slot is counted once and contributes only its duration to failed-slot estimates.

Output contains only aggregate counts, percentages and consecutive failed-slot duration; it does not output event/search payloads. Exit status is 0 when **sampled** criteria pass, 1 when sampled criteria fail, and 2 for unreadable/invalid evidence. Input files may still contain sensitive data: keep and dispose of them according to an approved policy. Do not infer an alert was delivered from these exit codes.

**Important:** `longestFailedSlotsMs` treats each failed/missing slot as failed for that slot's duration. It is an approximation, not the actual continuous outage duration. A minute-by-minute monitor can miss outages between probes, and missing samples can also reflect monitoring failure; investigate these separately. A `sampledCriteriaMet` result is not proof of the five-minute continuous-outage objective or of service reliability between samples. External probe origin, expected movie results, tamper resistance, collection, delivery, alerting, clock synchronization and review still require design and validation.
