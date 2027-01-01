// Shared transport configuration for the Ohio archive/replay processes.
// These limits do not bound credential resolution, all retries combined, a
// stalled response stream, or operations after a request times out. A timeout
// can be ambiguous: the server may still have committed the conditional write.
export function archiveS3ClientOptions() {
  return {
    region: "us-east-2",
    maxAttempts: 2,
    ignoreConfiguredEndpointUrls: true,
    requestHandler: {
      connectionTimeout: 5000,
      requestTimeout: 15000,
      socketTimeout: 15000,
      throwOnRequestTimeout: true,
    },
  };
}
