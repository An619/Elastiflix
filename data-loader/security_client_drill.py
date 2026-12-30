"""Optional Kibana and Logstash extension for the disposable Docker drill.

Imported only by integration-security-docker.py after that script creates and
verifies its own ephemeral Elasticsearch cluster. No existing service is used.
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
KIBANA_IMAGE = "docker.elastic.co/kibana/kibana:9.1.0"
LOGSTASH_IMAGE = "docker.elastic.co/logstash/logstash:9.1.0"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def kibana_request(port, path, authorization=None):
    # The port was taken from Docker inspect after strict loopback validation.
    if not isinstance(port, int) or not 1 <= port <= 65535 or not path.startswith("/") or path.startswith("//"):
        raise RuntimeError("Invalid disposable Kibana endpoint.")
    headers = {}
    if authorization:
        headers["Authorization"] = authorization
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers)
    try:
        with opener.open(req, timeout=5) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise RuntimeError("Unexpectedly large Kibana response.")
            return response.status, response.headers.get("Location"), raw
    except urllib.error.HTTPError as error:
        code, location = error.code, error.headers.get("Location")
        error.close()
        return code, location, b""


def protected_status(status, location):
    if status == 401:
        return True
    if status not in (302, 303) or not location:
        return False
    parsed = urlsplit(location)
    return not parsed.scheme and not parsed.netloc and parsed.path == "/login"


def build_movie_pipeline(original):
    marker = "\noutput {"
    source_path = '"/data/movies.ndjson"'
    if original.count(marker) != 1 or original.count(source_path) != 1:
        raise RuntimeError("Movie pipeline shape changed; review before running the drill.")
    # Only the output and file location are replaced. Input/filter stages come
    # from the checked-out movie pipeline. TLS trust and a synthetic API key are
    # explicit; production manifest/pipeline output is NOT modified or tested.
    prefix = original.split(marker, 1)[0].replace(source_path, '"/tmp/security-pipeline/movies.ndjson"')
    return prefix + '''
output {
  elasticsearch {
    hosts => [ "${ES_HOST}" ]
    api_key => "${ES_TEST_API_KEY}"
    ssl_enabled => true
    ssl_certificate_authorities => [ "/tmp/security-pipeline/ca.crt" ]
    ssl_verification_mode => "full"
    index => "synthetic-ingestion"
    document_id => "%{id}"
    action => "index"
    manage_template => false
    ilm_enabled => false
    data_stream => false
  }
}
'''


def run(drill, temp, cert, network, suffix, label, base, context, auth, negative_clients=False):
    """Run inside the validated parent drill; cleanup only recorded client IDs."""
    kibana_name = "elastiflix-security-kibana-" + suffix
    logstash_name = "elastiflix-security-logstash-" + suffix
    print(f"Additional disposable resource names: {kibana_name}, {logstash_name}", flush=True)
    kibana = logstash = None
    cleanup_failures = []
    try:
        # The clients receive only the public certificate, never the ES key.
        ca_dir = Path(temp) / "security-ca"
        ca_dir.mkdir()
        (ca_dir / "ca.crt").write_bytes(cert)
        # Elasticsearch 9.1 service-token creation does not accept a request body.
        status, token = drill.request(base + "/_security/service/elastic/kibana/credential/token/synthetic-kibana", context, "POST", None, auth)
        drill.expect_status(status, 200, "Create synthetic Kibana service token")
        token_value = token["token"]["value"]
        print("Starting disposable Kibana (image download/startup may take several minutes)...", flush=True)
        kibana = drill.identifier(drill.docker(["create", "--name", kibana_name, "--label", label,
            "--network", network, "--publish", "127.0.0.1::5601", "--memory", "2g",
            "--env", "SERVER_HOST=0.0.0.0", "--env", "ELASTICSEARCH_HOSTS=https://elasticsearch:9200",
            "--env", "ELASTICSEARCH_SERVICEACCOUNTTOKEN=" + token_value,
            "--env", 'ELASTICSEARCH_SSL_CERTIFICATEAUTHORITIES=["/usr/share/kibana/config/security-ca/ca.crt"]',
            "--env", "ELASTICSEARCH_SSL_VERIFICATIONMODE=full", KIBANA_IMAGE], 600))
        drill.docker(["cp", str(ca_dir), kibana + ":/usr/share/kibana/config/"], 60)
        drill.docker(["start", kibana], 60)
        info = json.loads(drill.docker(["inspect", kibana], 15))[0]
        port = drill.local.loopback_port(info["NetworkSettings"]["Ports"]["5601/tcp"])
        deadline = time.monotonic() + 360
        while True:
            try:
                code, _, raw = kibana_request(port, "/api/status", auth)
                if code == 200 and json.loads(raw).get("status", {}).get("overall", {}).get("level") == "available":
                    break
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                pass
            if drill.docker(["inspect", "--format", "{{.State.Running}}", kibana], 15) != "true":
                raise RuntimeError("Disposable Kibana exited before becoming available.")
            if time.monotonic() >= deadline:
                raise RuntimeError("Disposable Kibana did not reach available status within 360 seconds.")
            time.sleep(3)
        code, location, _ = kibana_request(port, "/api/saved_objects/_find?type=index-pattern")
        if not protected_status(code, location):
            raise RuntimeError(f"Anonymous Kibana administration was not denied (HTTP {code}).")
        code, _, _ = kibana_request(port, "/api/saved_objects/_find?type=index-pattern", auth)
        drill.expect_status(code, 200, "Authorized synthetic Kibana administration")
        print("PASS: Kibana reached secured Elasticsearch with verified TLS; anonymous admin denied and synthetic operator allowed.", flush=True)
        drill.docker(["rm", "-f", kibana], 60)
        kibana = None

        # Explicit synthetic index and scoped writer; template management is not
        # exercised. This is NOT the final project's least-privilege role.
        index = {"mappings": {"dynamic": False, "properties": {"id": {"type": "keyword"}, "title": {"type": "text"}, "user_score": {"type": "float"}}}}
        drill.expect_status(drill.request(base + "/synthetic-ingestion", context, "PUT", index, auth)[0], 200, "Create synthetic ingestion index")
        role = {"name": "synthetic-ingest", "role_descriptors": {"synthetic_writer": {
            "cluster": ["monitor"], "indices": [{"names": ["synthetic-ingestion"], "privileges": ["write", "view_index_metadata"]}]}}}
        status, writer = drill.request(base + "/_security/api_key", context, "POST", role, auth)
        drill.expect_status(status, 200, "Create synthetic ingestion key")
        writer_auth = "ApiKey " + writer["encoded"]
        drill.expect_status(drill.request(base + "/_security/user", context, authorization=writer_auth)[0], 403, "Ingestion key security administration")
        work = Path(temp) / "security-pipeline"
        work.mkdir()
        (work / "ca.crt").write_bytes(cert)
        original = (ROOT / "elk/logstash/pipeline/movies.conf").read_text(encoding="utf-8")
        (work / "movies.conf").write_text(build_movie_pipeline(original), encoding="utf-8")
        (work / "movies.ndjson").write_text(json.dumps({"id": "synthetic-1", "title": "Synthetic Logstash Movie",
            "vote_average": 7.5, "release_date": "2020-01-02"}) + "\n", encoding="utf-8")
        print("Starting disposable Logstash with the checked-out movie input/filter stages...", flush=True)
        logstash = drill.identifier(drill.docker(["create", "--name", logstash_name, "--label", label,
            "--network", network, "--memory", "2g", "--env", "ES_HOST=https://elasticsearch:9200",
            "--env", "ES_TEST_API_KEY=" + writer["id"] + ":" + writer["api_key"],
            "--env", "LS_JAVA_OPTS=-Xms512m -Xmx512m", "--env", "MONITORING_ENABLED=false",
            LOGSTASH_IMAGE, "-f", "/tmp/security-pipeline/movies.conf"], 600))
        drill.docker(["cp", str(work), logstash + ":/tmp/"], 60)
        drill.docker(["start", logstash], 60)
        deadline = time.monotonic() + 360
        while True:
            status, doc = drill.request(base + "/synthetic-ingestion/_doc/synthetic-1", context, authorization=auth)
            if status == 200:
                source = doc.get("_source", {})
                if source.get("title") != "Synthetic Logstash Movie" or source.get("user_score") != 7.5:
                    raise RuntimeError("Synthetic Logstash output differs from expected movie fields.")
                break
            if status != 404:
                raise RuntimeError(f"Synthetic document lookup returned unexpected HTTP {status}.")
            if drill.docker(["inspect", "--format", "{{.State.Running}}", logstash], 15) != "true":
                raise RuntimeError("Disposable Logstash exited before indexing the synthetic document.")
            if time.monotonic() >= deadline:
                raise RuntimeError("Disposable Logstash did not index the synthetic document within 360 seconds.")
            time.sleep(3)
        print("PASS: synthetic movie input/filter pipeline indexed through Logstash using verified TLS and a scoped writer key.", flush=True)
        if negative_clients:
            # Free memory before running the four negative clients sequentially.
            drill.docker(["rm", "-f", logstash], 60)
            logstash = None
            from security_negative_clients import run as run_negative_clients
            run_negative_clients(drill, temp, cert, network, suffix, label, base, context, auth, token_value, writer)
        else:
            print("LIMITS: client drill uses test-only outputs and identities; not the deployed manifests, logs pipeline, negative client CA/credentials, Kubernetes or AWS.", flush=True)
    finally:
        for resource_id, name in ((logstash, logstash_name), (kibana, kibana_name)):
            if resource_id:
                result = subprocess.run(["docker", "rm", "-f", resource_id], capture_output=True, text=True)
                if result.returncode:
                    cleanup_failures.append(name)
        if cleanup_failures:
            print("Cleanup failed; manually inspect these disposable test containers: " + ", ".join(cleanup_failures), file=sys.stderr)
            if sys.exc_info()[0] is None:
                raise RuntimeError("Disposable client cleanup incomplete.")
