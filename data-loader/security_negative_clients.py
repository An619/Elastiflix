"""Opt-in negative Kibana/Logstash tests within the disposable TLS drill.

The caller supplies only its verified synthetic cluster, disposable identities,
and unique Docker network. No real resource, credential or endpoint is used.
"""
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from security_client_drill import KIBANA_IMAGE, LOGSTASH_IMAGE, build_movie_pipeline

ES_IMAGE = "docker.elastic.co/elasticsearch/elasticsearch:9.1.0"


def failure_observed(client, reason, logs):
    """Classify internally; never print raw Docker logs or possible credentials."""
    text = logs.lower()
    if client == "kibana":
        if "unable to retrieve version information from elasticsearch nodes" not in text:
            return False
        if reason == "ca":
            return any(s in text for s in ("self-signed certificate", "unable to verify the first certificate", "unable to get local issuer certificate"))
        if reason == "credential":
            return (any(message in text for message in ("unable to authenticate service account", "failed to authenticate service account")) or
                    bool(re.search(r"(?:response.?code|status(?:code|_code)?|http)[^0-9]{0,12}401\b", text)))
    if client == "logstash":
        if "elasticsearch" not in text:
            return False
        if reason == "ca":
            return any(s in text for s in ("pkix path building failed", "unable to find valid certification path"))
        if reason == "credential":
            return bool(re.search(r"(?:response.?code|status(?:code|_code)?|http)[^0-9]{0,12}401\b", text))
    return False


def diagnostic_flags(logs):
    """Return only fixed, non-secret booleans to help diagnose unmatched logs."""
    text = logs.lower()
    flags = {
        "version_error": "unable to retrieve version information from elasticsearch nodes" in text,
        "auth_word": any(term in text for term in ("authenticate", "authentication", "unauthorized", "security_exception")),
        "tls_word": any(term in text for term in ("certificate", "pkix", "tls", "ssl")),
        "status_401": bool(re.search(r"\b401\b", text)),
        "status_403": bool(re.search(r"\b403\b", text)),
    }
    return ", ".join(f"{name}={'yes' if found else 'no'}" for name, found in flags.items())


def wait_for_denial(drill, container, client, reason):
    deadline = time.monotonic() + 240
    while True:
        try:
            result = subprocess.run(["docker", "logs", "--tail", "250", container], capture_output=True, text=True, errors="replace", timeout=15, check=True)
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError(f"Could not inspect disposable {client} failure evidence.") from None
        logs = result.stdout + result.stderr
        if failure_observed(client, reason, logs):
            return
        if drill.docker(["inspect", "--format", "{{.State.Running}}", container], 15) != "true":
            raise RuntimeError(f"Disposable {client} exited without the expected {reason} denial evidence ({diagnostic_flags(logs)}).")
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Expected {reason} denial was not observed for disposable {client} within 240 seconds ({diagnostic_flags(logs)}).")
        time.sleep(3)


def run(drill, temp, cert, network, suffix, label, base, context, auth, valid_token, valid_writer):
    """Run only after the positive client drill passes; clean up owned IDs."""
    names = {key: "elastiflix-security-" + key + "-" + suffix for key in ("wrong-ca", "kibana-ca", "kibana-auth", "logstash-ca", "logstash-auth")}
    print("Additional negative-test resources: " + ", ".join(names.values()), flush=True)
    resources = []
    try:
        def create(key, args, timeout=600):
            resource = drill.identifier(drill.docker(["create", "--name", names[key], "--label", label, *args], timeout))
            resources.append((resource, names[key]))
            return resource

        # Generate an independent temporary self-signed test certificate. Clients
        # receive only public certificates; neither synthetic private key is mounted.
        generator = create("wrong-ca", ["--network", "none", "--entrypoint", "/usr/share/elasticsearch/bin/elasticsearch-certutil", ES_IMAGE,
            "cert", "--self-signed", "--pem", "--name", "untrusted", "--days", "2", "--out", "/tmp/wrong-ca.zip"])
        drill.docker(["start", "-a", generator], 180)
        wrong_zip = Path(temp) / "wrong-ca.zip"
        drill.docker(["cp", generator + ":/tmp/wrong-ca.zip", str(wrong_zip)], 60)
        with zipfile.ZipFile(wrong_zip) as archive:
            wrong_cert = archive.read("untrusted/untrusted.crt")
        if wrong_cert == cert:
            raise RuntimeError("Untrusted test certificate unexpectedly matches the server certificate.")
        trusted_ca = Path(temp) / "trusted" / "negative-ca"
        wrong_ca = Path(temp) / "untrusted" / "negative-ca"
        for directory, contents in ((trusted_ca, cert), (wrong_ca, wrong_cert)):
            directory.mkdir(parents=True)
            (directory / "ca.crt").write_bytes(contents)

        # Create a real, syntactically valid service token and invalidate it;
        # a malformed token rejected locally would not test server auth.
        token_url = base + "/_security/service/elastic/kibana/credential/token/synthetic-revoked"
        status, issued = drill.request(token_url, context, "POST", None, auth)
        drill.expect_status(status, 200, "Create synthetic token for revocation")
        revoked_token = issued["token"]["value"]
        token_auth = "Bearer " + revoked_token
        drill.expect_status(drill.request(base + "/_security/_authenticate", context, authorization=token_auth)[0], 200, "Synthetic Kibana token before revocation")
        status, deleted = drill.request(token_url, context, "DELETE", None, auth)
        drill.expect_status(status, 200, "Revoke synthetic Kibana token")
        if not deleted.get("found"):
            raise RuntimeError("Synthetic Kibana token was not reported revoked.")
        drill.expect_status(drill.request(base + "/_security/_authenticate", context, authorization=token_auth)[0], 401, "Synthetic Kibana token after revocation")

        # Same valid configuration as the positive run except the single tested
        # failure input. There is no host port published for negative clients.
        for key, reason, ca_dir, token in (("kibana-ca", "ca", wrong_ca, valid_token),
                                            ("kibana-auth", "credential", trusted_ca, revoked_token)):
            print(f"Testing disposable Kibana {reason} rejection...", flush=True)
            container = create(key, ["--network", network, "--memory", "2g",
                "--env", "SERVER_HOST=0.0.0.0", "--env", "ELASTICSEARCH_HOSTS=https://elasticsearch:9200",
                "--env", "ELASTICSEARCH_SERVICEACCOUNTTOKEN=" + token,
                "--env", 'ELASTICSEARCH_SSL_CERTIFICATEAUTHORITIES=["/usr/share/kibana/config/negative-ca/ca.crt"]',
                "--env", "ELASTICSEARCH_SSL_VERIFICATIONMODE=full", KIBANA_IMAGE])
            # The source directory name must match the configured in-container path.
            drill.docker(["cp", str(ca_dir), container + ":/usr/share/kibana/config/"], 60)
            drill.docker(["start", container], 60)
            wait_for_denial(drill, container, "kibana", reason)
            drill.docker(["rm", "-f", container], 60)
            resources.remove((container, names[key]))
            print(f"PASS: Kibana rejected the synthetic {reason} failure.", flush=True)

        role = {"name": "synthetic-revoked-writer", "role_descriptors": {"synthetic_writer": {
            "cluster": ["monitor"], "indices": [{"names": ["synthetic-ingestion"], "privileges": ["write", "view_index_metadata"]}]}}}
        status, invalid_writer = drill.request(base + "/_security/api_key", context, "POST", role, auth)
        drill.expect_status(status, 200, "Create synthetic writer for revocation")
        writer_auth = "ApiKey " + invalid_writer["encoded"]
        drill.expect_status(drill.request(base + "/_security/_authenticate", context, authorization=writer_auth)[0], 200, "Synthetic writer key before revocation")
        status, result = drill.request(base + "/_security/api_key", context, "DELETE", {"ids": [invalid_writer["id"]]}, auth)
        drill.expect_status(status, 200, "Revoke synthetic writer")
        if invalid_writer["id"] not in result.get("invalidated_api_keys", []):
            raise RuntimeError("Synthetic writer key was not reported invalidated.")
        drill.expect_status(drill.request(base + "/_security/_authenticate", context, authorization=writer_auth)[0], 401, "Synthetic writer key after revocation")
        original = (Path(__file__).resolve().parent.parent / "elk/logstash/pipeline/movies.conf").read_text(encoding="utf-8")
        for key, reason, ca, writer in (("logstash-ca", "ca", wrong_cert, valid_writer),
                                         ("logstash-auth", "credential", cert, invalid_writer)):
            document_id = "synthetic-negative-" + reason
            url = base + "/synthetic-ingestion/_doc/" + document_id
            drill.expect_status(drill.request(url, context, authorization=auth)[0], 404, "Negative synthetic document before test")
            work = Path(temp) / ("pipeline-" + key) / "security-pipeline"
            work.mkdir(parents=True)
            (work / "ca.crt").write_bytes(ca)
            (work / "movies.conf").write_text(build_movie_pipeline(original), encoding="utf-8")
            (work / "movies.ndjson").write_text(json.dumps({"id": document_id, "title": "Synthetic Negative", "vote_average": 7.5,
                "release_date": "2020-01-02"}) + "\n", encoding="utf-8")
            print(f"Testing disposable Logstash {reason} rejection...", flush=True)
            container = create(key, ["--network", network, "--memory", "2g", "--env", "ES_HOST=https://elasticsearch:9200",
                "--env", "ES_TEST_API_KEY=" + writer["id"] + ":" + writer["api_key"],
                "--env", "LS_JAVA_OPTS=-Xms512m -Xmx512m", "--env", "MONITORING_ENABLED=false",
                LOGSTASH_IMAGE, "-f", "/tmp/security-pipeline/movies.conf"])
            drill.docker(["cp", str(work), container + ":/tmp/"], 60)
            drill.docker(["start", container], 60)
            wait_for_denial(drill, container, "logstash", reason)
            drill.docker(["rm", "-f", container], 60)
            resources.remove((container, names[key]))
            drill.expect_status(drill.request(url, context, authorization=auth)[0], 404, "Negative synthetic document after test")
            print(f"PASS: Logstash rejected the synthetic {reason} failure and did not index the test document.", flush=True)
        print("LIMITS: negative results apply only to temporary test configurations, not deployed manifests, transport-node TLS, CA rotation or Kubernetes.", flush=True)
    finally:
        failures = []
        for resource, name in reversed(resources):
            try:
                result = subprocess.run(["docker", "rm", "-f", resource], capture_output=True, text=True, timeout=60)
                if result.returncode:
                    failures.append(name)
            except (OSError, subprocess.SubprocessError):
                failures.append(name)
        if failures:
            print("Cleanup failed; inspect only these disposable containers: " + ", ".join(failures), file=sys.stderr)
            if sys.exc_info()[0] is None:
                raise RuntimeError("Disposable negative-test cleanup incomplete.")
