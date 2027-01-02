"""Synthetic create-only event projection test in the parent disposable ES.

Uses only the parent's temporary HTTPS endpoint, administrator and certificate.
No AWS resources, existing indexes or persistent host secrets are touched.
"""
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def prepare(drill, port, suffix, base, context, admin_auth):
    if not re.fullmatch(r"[0-9a-f]{32}", suffix) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise RuntimeError("Invalid disposable event-index configuration.")
    index = "elastiflix-search-events-v1-" + suffix
    mapping = {"mappings": {"dynamic": "strict", "properties": {
        "eventId": {"type": "keyword"}, "schemaVersion": {"type": "integer"},
        "count": {"type": "long"}, "timestamp": {"type": "date"}, "sha256": {"type": "keyword"}}}}
    status, _ = drill.request(base + "/" + index, context, "PUT", mapping, admin_auth)
    drill.expect_status(status, 200, "Create synthetic event index")
    role = {"name": "synthetic-event-indexer", "role_descriptors": {"event_writer": {
        "cluster": [], "indices": [{"names": [index], "privileges": ["create_doc", "read", "view_index_metadata"]}]}}}
    status, key = drill.request(base + "/_security/api_key", context, "POST", role, admin_auth)
    drill.expect_status(status, 200, "Create synthetic event-index identity")
    encoded = key.get("encoded") if isinstance(key, dict) else None
    if not isinstance(encoded, str) or not re.fullmatch(r"[A-Za-z0-9+/=_-]+", encoded):
        raise RuntimeError("Synthetic event-index credential unavailable.")
    auth = "ApiKey " + encoded
    drill.expect_status(drill.request(base + "/synthetic-movies/_doc/forbidden", context, "PUT", {"title": "forbidden"}, auth)[0],
                        403, "Event identity write outside scoped index")
    drill.expect_status(drill.request(base + "/_security/user", context, authorization=auth)[0], 403, "Event identity security administration")
    return index, encoded


def verify_count(drill, index, base, context, admin_auth, expected):
    status, _ = drill.request(base + "/" + index + "/_refresh", context, "POST", None, admin_auth)
    drill.expect_status(status, 200, "Refresh synthetic event index")
    status, count = drill.request(base + "/" + index + "/_count", context, "POST", {"query": {"match_all": {}}}, admin_auth)
    drill.expect_status(status, 200, "Count synthetic event index")
    if not isinstance(count, dict) or count.get("count") != expected:
        raise RuntimeError("Synthetic event index has an unexpected unique-document count.")


def run(drill, cert, port, suffix, base, context, admin_auth):
    index, encoded = prepare(drill, port, suffix, base, context, admin_auth)
    config = json.dumps({"port": port, "apiKey": encoded, "ca": cert.decode("ascii"), "index": index})
    try:
        result = subprocess.run(["node", str(ROOT / "backend/test-support/elasticsearch-event-local-drill.js")],
            input=config, capture_output=True, text=True, timeout=60, cwd=ROOT / "backend")
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Synthetic event-index client failed or timed out.") from None
    if result.returncode:
        raise RuntimeError("Synthetic event-index client failed; raw errors and credentials suppressed.")
    verify_count(drill, index, base, context, admin_auth, 2)
    print(result.stdout.strip(), flush=True)
    print("PASS: event identity denied tested out-of-scope write and security administration.", flush=True)
    print("LIMITS: single disposable ES node and synthetic data only; no RabbitMQ, replay, Kubernetes, AWS or retention validation.", flush=True)
