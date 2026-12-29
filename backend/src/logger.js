// Structured JSON logging for Elastiflix.
//
// Upstream logs `console.info("Search request:", state, queryConfig)`, which
// prints a pretty-printed JS object across multiple lines. That is fine for a
// human watching a terminal and useless for a log pipeline: no HTTP method, no
// status, no latency, and nothing a Filebeat -> Logstash -> Elasticsearch path
// can turn into a field you aggregate on.
//
// Everything here writes ONE JSON object per line, which is exactly what a log
// shipper wants. No dependencies -- keeps `npm install` unchanged.

function emit(level, fields) {
  process.stdout.write(
    JSON.stringify({
      "@timestamp": new Date().toISOString(),
      level,
      service: "elastiflix-backend",
      ...fields
    }) + "\n"
  );
}

export const log = {
  info: (fields) => emit("info", fields),
  error: (fields) => emit("error", fields)
};

// Wraps a search handler so every request produces exactly one log line,
// whether it succeeds or blows up.
export function logged(searchType, handler) {
  return async (req, res) => {
    const started = Date.now();
    const { state = {}, queryConfig = {} } = req.body ?? {};

    try {
      const response = await handler(state, queryConfig);

      log.info({
        method: req.method,
        path: req.path,
        status: 200,
        duration_ms: Date.now() - started,
        search_type: searchType,
        results: Number.isSafeInteger(response?.totalResults) && response.totalResults >= 0 ? response.totalResults : (Array.isArray(response?.results) ? response.results.length : 0),
        page: Number.isSafeInteger(state.current) && state.current > 0 ? state.current : 1
      });

      res.json(response);
    } catch {
      log.error({
        method: req.method,
        path: req.path,
        status: 500,
        duration_ms: Date.now() - started,
        search_type: searchType,
        error: "search_failed"
      });

      // Upstream has no try/catch at all, so an ES failure becomes an
      // unhandled rejection and the client just hangs.
      // Do NOT leak err.message to the client (internal ES details);
      // Only a fixed error category is logged; exception messages may contain input.
      res.status(500).json({ error: "search_failed" });
    }
  };
}
