import express from "express";
import cors from "cors";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";
import SearchConnector from "./SearchConnector.js";
import RerankConnector from "./RerankConnector.js";
import SemanticConnector from "./SemanticConnector.js";
import HybridConnector from "./HybridConnector.js";
import { log, logged } from "./logger.js";
import { secretValue } from "./secretValue.js";
import { validateSearchRequest } from "./searchRequestValidation.js";
import { createSearchAdmission } from "./searchAdmission.js";
import { createSearchRateLimit, searchRateLimitConfig } from "./searchRateLimit.js";
import { createOptionalDependencyGate } from "./optionalDependencyGate.js";
import { createEventArchiveRuntime, drainEventArchiveRuntime } from "./eventArchiveRuntime.js";
import { createS3EventArchiveStore } from "./s3EventArchiveStore.js";
import { archiveS3ClientOptions } from "./archiveS3ClientOptions.js";
import { createEventBrokerSupervisor } from "./eventBrokerSupervisor.js";
import { eventArchiveBrokerTLS } from "./eventArchiveBrokerTLS.js";
import { localCorsEnabled } from "./localCors.js";
import { elasticsearchConnectorOptions } from "./elasticsearchConnectorOptions.js";
import { createSearchReadiness } from "./searchReadiness.js";
import { createBoundedShutdown } from "./boundedShutdown.js";

import { createClient } from "redis";
import amqp from "amqplib";

// Validate the optional limit before starting any dependency connection.
const rateLimitOptions = searchRateLimitConfig();
const takeSearchToken = rateLimitOptions ? createSearchRateLimit(rateLimitOptions) : null;
const app = express();
// API defenses apply to success, errors and preflights; browser-facing ingress
// must separately configure HTTPS, HSTS and an application-appropriate CSP.
app.disable("x-powered-by");
app.use((req, res, next) => {
  res.set("X-Content-Type-Options", "nosniff");
  res.set("X-Frame-Options", "DENY");
  res.set("Referrer-Policy", "no-referrer");
  // Express routing is case-insensitive by default, so match it here too.
  const path = req.path.toLowerCase();
  if (path === "/api" || path.startsWith("/api/")) res.set("Cache-Control", "no-store");
  next();
});
if (localCorsEnabled(process.env.LOCAL)) {
  const publicHost = process.env.PUBLIC_HOST || "localhost";
  app.use(
    cors({
      origin: [
        `http://${publicHost}:3000`,
        `http://${publicHost}`,
        "http://localhost:3000",
      ],
      credentials: true,
    })
  );
}
// --- URL helpers: passwords come from mounted Secret files, not env vars ---
function redisUrl(readSecretFile) {
  if (process.env.REDIS_URL) return process.env.REDIS_URL;
  const host = process.env.REDIS_HOST;
  if (!host) return undefined;
  const port = process.env.REDIS_PORT || "6379";
  const pass = secretValue("REDIS_PASSWORD", readSecretFile);
  // No password means no URL. Redis here is configured with `requirepass`
  // (redis-secret exists and is mounted for exactly that reason), so a host-only
  // URL is not "unauthenticated Redis" - it is a URL that authenticates with
  // nothing. The server answers NOAUTH on connect, the connect() rejection is
  // caught and logged, and startup continues past it; but the client then
  // retries forever, the liveness probe never gets a listening socket, and
  // kubelet restart-loops the pod.
  //
  // That is what happened on 2026-12-14: backend-secret did not exist, the
  // mount was `optional: true`, secretValue returned undefined, this branch
  // produced redis://redis.infra.svc.cluster.local:6379, and both replicas sat
  // in CrashLoopBackOff with `NOAUTH HELLO must be called with the client
  // already authenticated`. Returning undefined instead reaches the documented
  // path below - "redis_disabled; caching disabled" - so the pod serves search
  // and the missing Secret is a visible log line, not a crash loop.
  return pass ? `redis://:${encodeURIComponent(pass)}@${host}:${port}` : undefined;
}

function rabbitmqUrl(readSecretFile) {
  if (process.env.RABBITMQ_URL) return process.env.RABBITMQ_URL;
  const host = process.env.RABBITMQ_HOST;
  if (!host) return undefined;
  const port = process.env.RABBITMQ_PORT || "5672";
  const user = process.env.RABBITMQ_USER || "user";
  const pass = secretValue("RABBITMQ_PASSWORD", readSecretFile);
  // Same reasoning as redisUrl: `amqp://user@host` is not an unauthenticated
  // broker, it is a connection that will fail auth. Broker here requires the
  // credentials from rabbitmq-secret. Without them, disable events rather than
  // retry a connection that cannot succeed.
  return pass
    ? `amqp://${encodeURIComponent(user)}:${encodeURIComponent(pass)}@${host}:${port}`
    : undefined;
}

// --- REDIS SETUP (optional: skipped when no URL configured) ---
let redisClient = null;
const redisURL = redisUrl();
if (redisURL) {
  redisClient = createClient({ url: redisURL, disableOfflineQueue: true });
  redisClient.on("error", () => log.error({ event: "redis_error", error: "operation_failed" }));
  // Cache availability must never block the listening socket at startup.
  void redisClient.connect().catch(() => log.error({ event: "redis_connect_fail", error: "operation_failed" }));
} else {
  log.info({ event: "redis_disabled", message: "REDIS_URL/REDIS_HOST not set; caching disabled" });
}

// --- RABBITMQ SETUP (optional, with reconnect-safe handlers) ---
let rabbitChannel = null;
let rabbitConnection = null;
// Legacy mode is unchanged unless explicitly selected at deployment. An
// invalid/incomplete archive configuration never falls back to legacy events.
const eventMode = process.env.SEARCH_EVENT_MODE || "legacy";
let archiveRuntime = null;
let archiveSupervisor = null;
let shutdownStarted = false;
async function connectRabbitMQ() {
  const url = rabbitmqUrl();
  if (!url) {
    log.info({ event: "rabbitmq_disabled", message: "RABBITMQ_URL/RABBITMQ_HOST not set; events disabled" });
    return;
  }
  let connection = null, channel = null;
  try {
    connection = await amqp.connect(url);
    if (shutdownStarted) {
      connection?.on?.("error", () => {});
      try { void connection?.close?.()?.catch(() => {}); } catch { /* best effort */ }
      return;
    }
    rabbitConnection = connection;
    let healthy = true;
    connection.on("error", () => {
      healthy = false;
      log.error({ event: "rabbitmq_connection_error", error: "operation_failed" });
      rabbitChannel = null;
    });
    connection.on("close", () => {
      healthy = false;
      log.error({ event: "rabbitmq_connection_closed" });
      rabbitChannel = null;
      if (rabbitConnection === connection) rabbitConnection = null;
    });
    channel = await connection.createChannel();
    channel.on("error", () => {
      healthy = false;
      log.error({ event: "rabbitmq_channel_error", error: "operation_failed" });
      if (rabbitChannel === channel) rabbitChannel = null;
    });
    channel.on("close", () => {
      healthy = false;
      log.error({ event: "rabbitmq_channel_closed" });
      if (rabbitChannel === channel) rabbitChannel = null;
    });
    if (shutdownStarted) throw new Error("shutdown in progress");
    await channel.assertQueue("search_events", {
      durable: true,
      arguments: {
        "x-message-ttl": 1000 * 60 * 60 * 24,
        "x-max-length": 10000,
        "x-overflow": "drop-head",
      },
    });
    if (shutdownStarted) throw new Error("shutdown in progress");
    if (healthy) rabbitChannel = channel;
    if (healthy) log.info({ event: "rabbitmq_connected" });
  } catch {
    log.error({ event: "rabbitmq_fail", error: "operation_failed" });
    if (rabbitConnection === connection) rabbitConnection = null;
    try { void connection?.close?.()?.catch(() => {}); } catch { /* cleanup best effort */ }
  }
}
// Startup is nonblocking, even when AWS credentials or broker I/O hang. The
// mode requires explicit configuration and must not be enabled until its
// separate resources, IAM, replay, deduplication and costs have been approved.
async function initializeEventDelivery() {
  if (shutdownStarted) return;
  if (eventMode === "legacy") return connectRabbitMQ();
  if (eventMode !== "archive") {
    log.error({event: "event_mode_invalid", error: "configuration_invalid"});
    return;
  }
  const bucket = process.env.EVENT_ARCHIVE_BUCKET;
  const kmsKeyId = process.env.EVENT_ARCHIVE_KMS_KEY_ID;
  const expectedBucketOwner = process.env.EVENT_ARCHIVE_EXPECTED_BUCKET_OWNER;
  if (!bucket?.trim() || !kmsKeyId?.trim() || !/^\d{12}$/.test(expectedBucketOwner ?? "") ||
      process.env.EVENT_ARCHIVE_REGION !== "us-east-2") {
    log.error({event: "event_archive_config_invalid", error: "configuration_invalid"});
    return;
  }
  try {
    const {S3Client, PutObjectCommand, HeadObjectCommand} = await import("@aws-sdk/client-s3");
    if (shutdownStarted) return;
    // Region, endpoint override handling, and request timeout settings are
    // shared with replay. Bucket-owner and effective IAM checks remain needed.
    const client = new S3Client(archiveS3ClientOptions());
    const store = createS3EventArchiveStore({client, PutObjectCommand, HeadObjectCommand, bucket, kmsKeyId, expectedBucketOwner});
    archiveRuntime = createEventArchiveRuntime({store});
    archiveRuntime.start();
    let broker;
    try {
      if (process.env.EVENT_ARCHIVE_BROKER_TLS === "true") {
        broker = eventArchiveBrokerTLS();
      } else if (process.env.EVENT_ARCHIVE_BROKER_TLS === undefined) {
        // Compatibility only; the legacy URL path is not approved for staging.
        const url = rabbitmqUrl();
        if (url) broker = {url};
      } else {
        throw new Error("invalid broker TLS setting");
      }
    } catch {
      log.error({event: "event_archive_broker_config_invalid", error: "configuration_invalid"});
      return;
    }
    if (!broker) {
      log.error({event: "event_archive_broker_unconfigured", error: "configuration_invalid"});
      return;
    }
    archiveSupervisor = createEventBrokerSupervisor({
      connect: () => broker.options ? amqp.connect(broker.url, broker.options) : amqp.connect(broker.url),
      attach: channel => archiveRuntime.attach(channel),
      detach: channel => archiveRuntime.detach(channel),
    });
    archiveSupervisor.start();
  } catch {
    log.error({event: "event_archive_start_failed", error: "operation_failed"});
  }
}
void initializeEventDelivery();

// Share one bounded cache operation across reads, writes and metrics. If one
// operation hangs, skip later cache work until it settles rather than queueing.
const cacheOperation = createOptionalDependencyGate(100);
const cacheReady = () => redisClient?.isReady === true;

// --- METRICS (Prometheus text format, no dependency) ---
// Label cardinality is bounded on purpose: route labels come from a fixed
// allowlist and everything else collapses to /api/other or /other. Raw paths,
// query strings, and user input never become label values.
const metrics = {
  requestsTotal: 0, searchRequests: 0, cacheHits: 0, errors: 0, redisUp: 0, searchRateLimited: 0,
  // Legacy cache-miss-only, best-effort publication. These are not delivery
  // confirmations or counts of all searches; the queue can still drop events.
  legacyEventAttempts: 0, legacyEventUnavailable: 0, legacyEventErrors: 0, legacyEventBackpressure: 0,
  archiveEventAccepted: 0, archiveEventRejected: 0,
};
const KNOWN_ROUTES = new Set([
  "/",
  "/healthz",
  "/readyz",
  "/api/search",
  "/api/rerank/search",
  "/api/semantic/search",
  "/api/hybrid/search",
  "/api/autocomplete",
]);
const DURATION_BUCKETS = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10];
const responseCounts = new Map(); // "route|statusClass" -> count
const requestDurations = new Map(); // route -> { count, sum, buckets[] }

function metricsRoute(path) {
  if (KNOWN_ROUTES.has(path)) return path;
  return path.startsWith("/api/") ? "/api/other" : "/other";
}

// Match Express's default case-insensitive, optional trailing-slash routing.
// Keep raw paths and query strings out of labels.
function canonicalMetricPath(path) {
  const lower = path.toLowerCase();
  return lower.length > 1 && lower.endsWith("/") ? lower.slice(0, -1) : lower;
}

function escapeLabel(value) {
  return String(value).replaceAll("\\", "\\\\").replaceAll("\n", "\\n").replaceAll('"', '\\"');
}

app.use((req, res, next) => {
  // Scrapes must not inflate application counters or feed back into the rate
  // calculations used by the SLO rules.
  const path = canonicalMetricPath(req.path);
  if (path === "/metrics") return next();
  metrics.requestsTotal += 1;
  if (path.startsWith("/api/")) metrics.searchRequests += 1;

  const route = metricsRoute(path);
  const startedAt = process.hrtime.bigint();
  res.once("finish", () => {
    const statusClass = `${Math.floor(res.statusCode / 100)}xx`;
    const key = `${route}|${statusClass}`;
    responseCounts.set(key, (responseCounts.get(key) ?? 0) + 1);
    if (res.statusCode >= 500) metrics.errors += 1;

    const seconds = Number(process.hrtime.bigint() - startedAt) / 1e9;
    const duration = requestDurations.get(route) ?? {
      count: 0,
      sum: 0,
      buckets: new Array(DURATION_BUCKETS.length).fill(0),
    };
    duration.count += 1;
    duration.sum += seconds;
    DURATION_BUCKETS.forEach((bucket, index) => {
      if (seconds <= bucket) duration.buckets[index] += 1;
    });
    requestDurations.set(route, duration);
  });
  next();
});

// A single process-wide budget protects the search handlers before JSON parse.
// It is opt-in, does not trust proxy headers and cannot distinguish visitors.
// Health/metrics and non-search routes are deliberately outside this budget.
const RATE_LIMITED_ROUTES = new Set(["/api/search", "/api/rerank/search", "/api/semantic/search", "/api/hybrid/search", "/api/autocomplete"]);
app.use((req, res, next) => {
  if (!takeSearchToken || req.method !== "POST" || !RATE_LIMITED_ROUTES.has(canonicalMetricPath(req.path))) return next();
  const token = takeSearchToken();
  if (token.allowed) return next();
  metrics.searchRateLimited += 1;
  res.set("Retry-After", String(token.retryAfter));
  return res.status(429).json({error:"search_rate_limited"});
});

// Reject oversized or malformed JSON with a fixed response; never echo input.
app.use(express.json({ limit: "32kb" }));
app.use((error, req, res, next) => {
  if (error?.type === "entity.too.large") return res.status(413).json({ error: "request_too_large" });
  if (error?.type === "entity.parse.failed") return res.status(400).json({ error: "invalid_json" });
  if (["charset.unsupported", "encoding.unsupported"].includes(error?.type)) return res.status(415).json({ error: "unsupported_encoding" });
  if (["request.aborted", "request.size.invalid"].includes(error?.type)) return res.status(400).json({ error: "invalid_request" });
  next(error);
});

function renderMetrics() {
  const lines = [
    "# HELP elastiflix_redis_up Whether Redis was ready and answered this scrape's INFO request (0 when unavailable, busy or timed out)",
    "# TYPE elastiflix_redis_up gauge",
    `elastiflix_redis_up ${metrics.redisUp}`,
    "# HELP elastiflix_legacy_event_channel_ready Whether the legacy broker channel is locally available; not an end-to-end delivery check",
    "# TYPE elastiflix_legacy_event_channel_ready gauge",
    `elastiflix_legacy_event_channel_ready ${rabbitChannel ? 1 : 0}`,
    "# HELP elastiflix_legacy_event_attempts_total Eligible legacy cache-miss event publish attempts; not broker-confirmed",
    "# TYPE elastiflix_legacy_event_attempts_total counter",
    `elastiflix_legacy_event_attempts_total ${metrics.legacyEventAttempts}`,
    "# HELP elastiflix_legacy_event_unavailable_total Eligible legacy cache-miss events not sent because the channel was unavailable",
    "# TYPE elastiflix_legacy_event_unavailable_total counter",
    `elastiflix_legacy_event_unavailable_total ${metrics.legacyEventUnavailable}`,
    "# HELP elastiflix_legacy_event_errors_total Synchronous errors attempting legacy event publishing; outcome can be ambiguous",
    "# TYPE elastiflix_legacy_event_errors_total counter",
    `elastiflix_legacy_event_errors_total ${metrics.legacyEventErrors}`,
    "# HELP elastiflix_legacy_event_backpressure_total Legacy publish calls reporting stream backpressure; not a delivery failure count",
    "# TYPE elastiflix_legacy_event_backpressure_total counter",
    `elastiflix_legacy_event_backpressure_total ${metrics.legacyEventBackpressure}`,
    "# HELP elastiflix_archive_event_accepted_total Eligible events accepted into volatile memory, not necessarily archived",
    "# TYPE elastiflix_archive_event_accepted_total counter",
    `elastiflix_archive_event_accepted_total ${metrics.archiveEventAccepted}`,
    "# HELP elastiflix_archive_event_rejected_total Eligible archive-mode events not accepted into volatile memory",
    "# TYPE elastiflix_archive_event_rejected_total counter",
    `elastiflix_archive_event_rejected_total ${metrics.archiveEventRejected}`,
    "# HELP elastiflix_archive_event_pending Events in the local volatile dispatch buffer, or -1 if archive mode is not initialized",
    "# TYPE elastiflix_archive_event_pending gauge",
    `elastiflix_archive_event_pending ${archiveRuntime?.status().worker.buffer?.pending ?? -1}`,
    "# HELP elastiflix_archive_dispatch_failures_total Failed archive or publish attempts in the current process",
    "# TYPE elastiflix_archive_dispatch_failures_total counter",
    `elastiflix_archive_dispatch_failures_total ${archiveRuntime?.status().worker.buffer?.failures ?? 0}`,
    "# HELP elastiflix_archive_event_dispatched_total Events archived then broker-confirmed by the local worker; not consumer completion",
    "# TYPE elastiflix_archive_event_dispatched_total counter",
    `elastiflix_archive_event_dispatched_total ${archiveRuntime?.status().worker.buffer?.delivered ?? 0}`,
    "# HELP elastiflix_archive_broker_connected Whether the archive broker supervisor has an active checked channel",
    "# TYPE elastiflix_archive_broker_connected gauge",
    `elastiflix_archive_broker_connected ${archiveSupervisor?.status().active ? 1 : 0}`,
    "# HELP elastiflix_archive_broker_stalled Whether an archive broker connection or cleanup is stalled",
    "# TYPE elastiflix_archive_broker_stalled gauge",
    `elastiflix_archive_broker_stalled ${archiveSupervisor?.status().stalled ? 1 : 0}`,
    "# HELP elastiflix_archive_broker_failures_total Archive broker connection or channel failures in this process",
    "# TYPE elastiflix_archive_broker_failures_total counter",
    `elastiflix_archive_broker_failures_total ${archiveSupervisor?.status().failures ?? 0}`,
    "# HELP elastiflix_archive_event_stalled Whether the archive worker reports a stalled operation",
    "# TYPE elastiflix_archive_event_stalled gauge",
    `elastiflix_archive_event_stalled ${archiveRuntime?.status().worker.stalled ? 1 : 0}`,
    "# HELP elastiflix_http_requests_total Total HTTP requests, excluding /metrics scrapes",
    "# TYPE elastiflix_http_requests_total counter",
    `elastiflix_http_requests_total ${metrics.requestsTotal}`,
    "# HELP elastiflix_search_requests_total Total search API requests",
    "# TYPE elastiflix_search_requests_total counter",
    `elastiflix_search_requests_total ${metrics.searchRequests}`,
    "# HELP elastiflix_search_rate_limited_total Search requests rejected by the optional per-process aggregate rate limit",
    "# TYPE elastiflix_search_rate_limited_total counter",
    `elastiflix_search_rate_limited_total ${metrics.searchRateLimited}`,
    "# HELP elastiflix_cache_hits_total Cache hits",
    "# TYPE elastiflix_cache_hits_total counter",
    `elastiflix_cache_hits_total ${metrics.cacheHits}`,
    "# HELP elastiflix_errors_total Total HTTP responses with a 5xx status",
    "# TYPE elastiflix_errors_total counter",
    `elastiflix_errors_total ${metrics.errors}`,
    "# HELP elastiflix_http_responses_total HTTP responses by bounded route and status class",
    "# TYPE elastiflix_http_responses_total counter",
    ...[...responseCounts.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([key, count]) => {
        const [route, statusClass] = key.split("|");
        return `elastiflix_http_responses_total{route="${escapeLabel(route)}",status_class="${statusClass}"} ${count}`;
      }),
    "# HELP elastiflix_http_request_duration_seconds HTTP response duration in seconds",
    "# TYPE elastiflix_http_request_duration_seconds histogram",
    ...[...requestDurations.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .flatMap(([route, duration]) => [
        ...DURATION_BUCKETS.map(
          (bucket, index) =>
            `elastiflix_http_request_duration_seconds_bucket{route="${escapeLabel(route)}",le="${bucket}"} ${duration.buckets[index]}`
        ),
        `elastiflix_http_request_duration_seconds_bucket{route="${escapeLabel(route)}",le="+Inf"} ${duration.count}`,
        `elastiflix_http_request_duration_seconds_sum{route="${escapeLabel(route)}"} ${duration.sum}`,
        `elastiflix_http_request_duration_seconds_count{route="${escapeLabel(route)}"} ${duration.count}`,
      ]),
    "",
  ];
  return lines.join("\n");
}

app.get("/metrics", async (req, res) => {
  // Redis reachability is probed at scrape time so a dead cache is visible as
  // a gauge rather than as an absence of series. Any failure is reported as 0
  // and must never break the scrape.
  if (cacheReady() && typeof redisClient.info === "function") {
    const result = await cacheOperation(() => redisClient.info());
    metrics.redisUp = result.ok ? 1 : 0;
  } else {
    metrics.redisUp = 0;
  }
  res.set("Content-Type", "text/plain; version=0.0.4");
  res.send(renderMetrics());
});

// --- CACHING WRAPPER ---
// Cache key MUST cover the full request (pagination, facets, sort,
// resultsPerPage, queryConfig) — keying on searchTerm alone returns
// page-1/unfiltered results for every later request.
const cachedSearch = async (req, res, next) => {
  const served = Date.now();
  const { state = {}, queryConfig = {} } = req.body ?? {};
  const { searchTerm } = state;
  if (!searchTerm) return next();

  const cacheKey = `search:${crypto.createHash("sha256").update(JSON.stringify({ state, queryConfig })).digest("hex")}`;
  if (cacheReady()) {
    try {
      const cached = await cacheOperation(() => redisClient.get(cacheKey));
      const cachedData = cached.ok ? cached.value : null;
      if (cachedData) {
        metrics.cacheHits += 1;
        const body = JSON.parse(cachedData);
        // Cache hits still emit the same structured log line as misses
        // so Kibana search panels stay accurate.
        log.info({
          method: req.method,
          path: req.path,
          status: 200,
          // Time actually spent serving this request, including the Redis
          // round trip. This used to be hard-coded 0, which made the latency
          // panel report the cache hit rate rather than search speed.
          duration_ms: Date.now() - served,
          search_type: "lexical",
          results: Number.isSafeInteger(body?.totalResults) && body.totalResults >= 0 ? body.totalResults : (Array.isArray(body?.results) ? body.results.length : 0),
          page: Number.isSafeInteger(state.current) && state.current > 0 ? state.current : 1,
          cache_hit: true,
        });
        return res.json(body);
      }
    } catch {
      log.error({ event: "cache_error", error: "operation_failed" });
    }
  }

  const originalJson = res.json.bind(res);
  res.json = (body) => {
    if (body && body.results) {
      if (cacheReady()) {
        void cacheOperation(() => redisClient.setEx(cacheKey, 300, JSON.stringify(body)));
      }

      // Legacy publishing intentionally retains its original cache-miss-only
      // behavior. The opt-in archive path is handled once for all search routes
      // by archiveSearchEvent, including cache hits.
      if (Array.isArray(body.results) && eventMode === "legacy") {
        if (!rabbitChannel) {
          metrics.legacyEventUnavailable += 1;
        } else {
          metrics.legacyEventAttempts += 1;
          try {
            const message = JSON.stringify({ eventId: crypto.randomUUID(), schemaVersion: 1, count: body.results.length, timestamp: new Date().toISOString() });
            if (rabbitChannel.sendToQueue("search_events", Buffer.from(message), { persistent: true }) === false) {
              metrics.legacyEventBackpressure += 1;
            }
          } catch {
            metrics.legacyEventErrors += 1;
            log.error({ event: "rabbitmq_publish_fail", error: "operation_failed" });
          }
        }
      }
    }
    return originalJson(body);
  };
  next();
};

// Record one term-free event for each successful, nonempty search response in
// archive mode, regardless of cache hit or selected search connector. Do not
// record autocomplete, invalid requests, failures or empty initial page loads.
// The in-memory enqueue is bounded and never awaited on the response path;
// accepted is not a durability guarantee and does not imply client receipt.
function archiveSearchEvent(req, res, next) {
  if (eventMode === "legacy" || !req.body?.state?.searchTerm) return next();
  const originalJson = res.json.bind(res);
  res.json = body => {
    if (res.statusCode >= 200 && res.statusCode < 300 && Array.isArray(body?.results)) {
      try {
        const message = Buffer.from(JSON.stringify({eventId: crypto.randomUUID(), schemaVersion: 1,
          count: body.results.length, timestamp: new Date().toISOString()}));
        if (eventMode === "archive" && archiveRuntime?.enqueue(message)?.accepted === true) metrics.archiveEventAccepted += 1;
        else metrics.archiveEventRejected += 1;
      } catch { metrics.archiveEventRejected += 1; }
    }
    return originalJson(body);
  };
  next();
}

// Shared per-process cap covers actual connector work across all five modes.
// Cache hits bypass the cap; client disconnect does not release active work.
const admitSearch = createSearchAdmission(16);
app.post("/api/search", validateSearchRequest(), archiveSearchEvent, cachedSearch, admitSearch(logged("lexical", (s, q) => SearchConnector.onSearch(s, q))));
app.post("/api/rerank/search", validateSearchRequest(), archiveSearchEvent, admitSearch(logged("rerank", (s, q) => RerankConnector.onSearch(s, q))));
app.post("/api/semantic/search", validateSearchRequest(), archiveSearchEvent, admitSearch(logged("semantic", (s, q) => SemanticConnector.onSearch(s, q))));
app.post("/api/hybrid/search", validateSearchRequest(), archiveSearchEvent, admitSearch(logged("hybrid", (s, q) => HybridConnector.onSearch(s, q))));

app.post("/api/autocomplete", validateSearchRequest(true), admitSearch(async (req, res) => {
  const { state = {}, queryConfig = {} } = req.body ?? {};
  try {
    res.json(await SearchConnector.onAutocomplete(state, queryConfig));
  } catch {
    // The response middleware counts the resulting 5xx once.
    log.error({ event: "autocomplete_failed", error: "operation_failed" });
    res.status(500).json({ error: "autocomplete_failed" });
  }
}));

// Liveness remains independent of Elasticsearch, Redis, RabbitMQ and S3.
app.get("/healthz", (req, res) => {
  res.status(200).send("OK");
});

// Opt-in TLS mode only. Legacy HTTP never gets a positive dependency-aware
// readiness result. A failed event/cache dependency must not block search.
const readiness = process.env.ES_SECURITY_MODE === "tls"
  ? createSearchReadiness({client: elasticsearchConnectorOptions({timeoutMs: 2000}).apiClient}) : null;
app.get("/readyz", async (req, res) => {
  let ready = false;
  try {ready = readiness ? await readiness.check() : false;} catch { /* sanitized unavailable */ }
  res.status(ready ? 200 : 503).send(ready ? "READY" : "NOT READY");
});

app.get("/", (req, res) => {
  res.send("Hello from the backend!");
});

export { app, metrics };

const isMain = process.argv[1] === fileURLToPath(import.meta.url);
let server = null;
if (isMain) {
  server = app.listen(17700, () => {
    log.info({ event: "startup", port: 17700, index: process.env.ES_INDEX });
  });
}

// --- GRACEFUL SHUTDOWN ---
async function drainForShutdown(signal) {
  log.info({ event: "shutdown", signal, message: "Shutting down gracefully" });
  if (server) {
    await new Promise((resolve) => server.close(resolve));
  }
  // A bounded local drain is not a safe-infrastructure-teardown guarantee.
  // On timeout, pending unarchived events remain at risk when the process exits.
  if (archiveRuntime) {
    const drain = await drainEventArchiveRuntime({runtime: archiveRuntime});
    archiveSupervisor?.stop();
    const result = archiveRuntime.stop();
    log.info({event: "event_archive_stopped", drain_state: drain.state,
      pending: result.buffer?.pending ?? -1, in_flight: result.inFlight});
  }
  try {
    if (redisClient) await redisClient.quit();
  } catch { /* already closed */ }
  try {
    if (rabbitChannel) await rabbitChannel.close();
  } catch { /* already closed */ }
  try {
    if (rabbitConnection) await rabbitConnection.close();
  } catch { /* already closed */ }
}
// Bound the complete shutdown, including HTTP, archive drain and dependency
// closes. A forced exit may lose unarchived events or interrupt a search.
const shutdownCoordinator = createBoundedShutdown({
  drain: drainForShutdown,
  force: () => {
    log.error({event: "shutdown_deadline_exceeded", error: "shutdown_timeout"});
    try {server?.closeAllConnections?.();} catch { /* best effort */ }
  },
  finish: code => process.exit(code),
  timeoutMs: 15000,
});
function shutdown(signal) {
  shutdownStarted = true;
  shutdownCoordinator.begin(signal);
}
process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));

// Exported for unit tests (pure helpers, no side effects).
export { redisUrl, rabbitmqUrl };
