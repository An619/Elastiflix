"""Concurrent synthetic backend/Kibana/Logstash drill on parent disposable ES.

No host bind mounts, existing credentials, real data, Kubernetes or AWS. This
is not a deployment or an exact replica of the unwired Kubernetes lab.
"""
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from security_backend_drill import prepare_context, wait_backend, backend_request, SEARCH_BODY
from security_frontend_context import prepare_frontend
from security_client_drill import kibana_request, protected_status
from security_pipeline_drill import adapt_candidate

ROOT = Path(__file__).resolve().parent.parent
KIBANA_IMAGE = "docker.elastic.co/kibana/kibana:9.1.0"
LOGSTASH_IMAGE = "docker.elastic.co/logstash/logstash:9.1.0"
LABEL_KEY = "elastiflix.disposable-security-test"


def frontend_request(port, path, payload=None):
    """Fixed loopback routes; no system proxy and bounded response bytes."""
    if not isinstance(port, int) or not 1 <= port <= 65535 or path not in ("/", "/api/search"):
        raise RuntimeError("Invalid disposable frontend endpoint.")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                 headers={"Content-Type": "application/json"}, method="GET" if data is None else "POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=15) as response:
            body = response.read(4 * 1024 * 1024 + 1)
            if len(body) > 4 * 1024 * 1024:
                raise RuntimeError("Disposable frontend response exceeded test limit.")
            headers = {name.lower(): value for name, value in response.headers.items()}
            return response.status, headers, body
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()
        return code, {}, b""


def verify_frontend(port, expected_title):
    status, headers, body = frontend_request(port, "/")
    if status != 200 or b'<div id="root">' not in body or headers.get("x-content-type-options") != "nosniff":
        raise RuntimeError("Disposable frontend did not serve the expected synthetic application.")
    status, headers, body = frontend_request(port, "/api/search", SEARCH_BODY)
    try:
        response = json.loads(body)
        matches = any(item.get("title", {}).get("raw") == expected_title for item in response.get("results", []))
    except (ValueError, AttributeError, TypeError):
        raise RuntimeError("Disposable frontend returned an invalid API response.") from None
    if status != 200 or not matches or headers.get("cache-control") != "no-store" or headers.get("x-content-type-options") != "nosniff":
        raise RuntimeError("Disposable frontend proxy search or response protections failed.")


def run(drill, temp, cert, network, suffix, label, base, context, auth):
    if not re.fullmatch(r"[0-9a-f]{32}", suffix) or label != LABEL_KEY + "=" + suffix:
        raise RuntimeError("Invalid disposable stack test identity.")
    paths = ["elk/logstash/pipeline-secure/movies.conf", "elk/logstash/templates/movies-template.json"]
    try:
        changed = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", *paths], cwd=ROOT, capture_output=True, timeout=30)
        tracked = subprocess.run(["git", "ls-files", "--error-unmatch", "--", *paths], cwd=ROOT, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Unable to inspect stack test inputs.") from None
    if changed.returncode or tracked.returncode or any((ROOT / p).is_symlink() or not (ROOT / p).is_file() for p in paths):
        raise RuntimeError("Stack pipeline inputs are untracked, modified, missing or symbolic links.")
    names = {key: "elastiflix-security-stack-" + key + "-" + suffix for key in ("backend", "frontend", "kibana", "logstash")}
    images = {key: "elastiflix-security-stack-" + key + ":" + suffix for key in ("backend", "frontend")}
    print("Disposable stack resources: " + ", ".join(images.values()) + ", " + ", ".join(names.values()), flush=True)
    resources = []
    built_images = []
    try:
        for kind, prepare in (("backend", prepare_context), ("frontend", prepare_frontend)):
            work = Path(temp) / ("stack-build-context-" + kind)
            work.mkdir()
            prepare(work)
            image = images[kind]
            if image in drill.docker(["image", "ls", "--filter", "reference=" + image, "--format", "{{.Repository}}:{{.Tag}}"], 15).splitlines():
                raise RuntimeError("Disposable stack image tag already exists; refusing to overwrite it.")
            print("Building the disposable " + kind + " image (dependency download may take time)...", flush=True)
            drill.docker(["build", "--tag", image, "--label", label, "--file", str(work / "Dockerfile.prod"), str(work)], 900)
            built_images.append(image)
            if drill.docker(["image", "inspect", "--format", '{{ index .Config.Labels "elastiflix.disposable-security-test" }}', image], 15) != suffix:
                raise RuntimeError("Disposable stack image label mismatch; refusing to run it.")
        def create(kind, args):
            cid = drill.identifier(drill.docker(["create", "--name", names[kind], "--label", label, *args], 600))
            resources.append((cid, names[kind]))
            return cid
        def make_key(name, privileges):
            status, result = drill.request(base + "/_security/api_key", context, "POST",
                {"name": name, "role_descriptors": {"stack": privileges}}, auth)
            drill.expect_status(status, 200, "Create synthetic stack identity")
            return result
        index = "synthetic-secure-movies"
        reader = make_key("synthetic-stack-reader", {"cluster": [], "indices": [
            {"names": [index], "privileges": ["read", "view_index_metadata"]}]})
        writer = make_key("synthetic-stack-writer", {"cluster": ["monitor", "manage_index_templates"], "indices": [
            {"names": [index], "privileges": ["create_index", "write", "view_index_metadata"]}]})
        for encoded, description in ((reader["encoded"], "reader"), (writer["encoded"], "writer")):
            drill.expect_status(drill.request(base + "/_security/user", context, authorization="ApiKey " + encoded)[0], 403,
                                "Synthetic " + description + " security administration")
        drill.expect_status(drill.request(base + "/synthetic-movies/_doc/forbidden", context, "PUT", {"title": "forbidden"},
                                          "ApiKey " + writer["encoded"])[0], 403, "Writer outside index scope")
        drill.expect_status(drill.request(base + "/" + index + "/_doc/forbidden", context, "PUT", {"title": "forbidden"},
                                          "ApiKey " + reader["encoded"])[0], 403, "Reader write")
        status, token = drill.request(base + "/_security/service/elastic/kibana/credential/token/synthetic-stack", context, "POST", None, auth)
        drill.expect_status(status, 200, "Create synthetic Kibana token")
        kibana_ca = Path(temp) / "stack-kibana/security-ca"
        kibana_ca.mkdir(parents=True)
        (kibana_ca / "ca.crt").write_bytes(cert)
        (kibana_ca / "ca.crt").chmod(0o644)
        print("Starting the four disposable components...", flush=True)
        kibana = create("kibana", ["--network", network, "--publish", "127.0.0.1::5601", "--memory", "2g",
            "--env", "SERVER_HOST=0.0.0.0", "--env", "ELASTICSEARCH_HOSTS=https://elasticsearch:9200",
            "--env", "ELASTICSEARCH_SERVICEACCOUNTTOKEN=" + token["token"]["value"],
            "--env", 'ELASTICSEARCH_SSL_CERTIFICATEAUTHORITIES=["/usr/share/kibana/config/security-ca/ca.crt"]',
            "--env", "ELASTICSEARCH_SSL_VERIFICATIONMODE=full", KIBANA_IMAGE])
        drill.docker(["cp", str(kibana_ca), kibana + ":/usr/share/kibana/config/"], 60)
        drill.docker(["start", kibana], 60)
        info = json.loads(drill.docker(["inspect", kibana], 15))[0]
        kibana_port = drill.local.loopback_port(info["NetworkSettings"]["Ports"]["5601/tcp"])
        pipeline_dir = Path(temp) / "stack-pipeline/security-pipeline"
        pipeline_dir.mkdir(parents=True)
        candidate = (ROOT / paths[0]).read_text(encoding="utf-8")
        (pipeline_dir / "pipeline.conf").write_bytes(adapt_candidate(candidate, "movies").encode("utf-8"))
        (pipeline_dir / "movies-template.json").write_bytes((ROOT / paths[1]).read_bytes())
        movie = {"id": "synthetic-stack-1", "title": "Synthetic Coordinated Movie", "vote_average": 7.5,
                 "release_date": "2020-01-02"}
        (pipeline_dir / "movies.ndjson").write_bytes((json.dumps(movie) + "\n").encode("utf-8"))
        pipeline_dir.chmod(0o755)
        for item in pipeline_dir.iterdir(): item.chmod(0o644)
        stack_secrets = Path(temp) / "stack-logstash/secrets/elastiflix"
        stack_secrets.mkdir(parents=True)
        stack_secrets.parent.chmod(0o755)
        stack_secrets.chmod(0o755)
        (stack_secrets / "elasticsearch-http-ca.crt").write_bytes(cert)
        (stack_secrets / "elasticsearch-http-ca.crt").chmod(0o644)
        logstash = create("logstash", ["--network", network, "--memory", "2g", "--env", "ES_HOST=https://elasticsearch:9200",
            "--env", "LOGSTASH_MOVIES_ES_API_KEY=" + writer["id"] + ":" + writer["api_key"],
            "--env", "LS_JAVA_OPTS=-Xms512m -Xmx512m", "--env", "MONITORING_ENABLED=false",
            LOGSTASH_IMAGE, "-f", "/tmp/security-pipeline/pipeline.conf"])
        drill.docker(["cp", str(pipeline_dir), logstash + ":/tmp/"], 60)
        drill.docker(["cp", str(stack_secrets.parent), logstash + ":/run/"], 60)
        drill.docker(["start", logstash], 60)
        backend_secrets = Path(temp) / "stack-backend/secrets/elastiflix"
        backend_secrets.mkdir(parents=True)
        backend_secrets.parent.chmod(0o755)
        backend_secrets.chmod(0o755)
        (backend_secrets / "elasticsearch-http-ca.crt").write_bytes(cert)
        (backend_secrets / "elasticsearch-api-key").write_bytes(reader["encoded"].encode("ascii"))
        for item in backend_secrets.iterdir(): item.chmod(0o644)
        backend = create("backend", ["--network", network, "--network-alias", "backend", "--publish", "127.0.0.1::17700", "--memory", "512m",
            "--env", "ES_SECURITY_MODE=tls", "--env", "ES_HOST=https://elasticsearch:9200", "--env", "ES_INDEX=" + index,
            "--env", "ES_API_KEY_FILE=/run/secrets/elastiflix/elasticsearch-api-key",
            "--env", "ES_CA_FILE=/run/secrets/elastiflix/elasticsearch-http-ca.crt", images["backend"]])
        drill.docker(["cp", str(backend_secrets.parent), backend + ":/run/"], 60)
        drill.docker(["start", backend], 60)
        backend_port = wait_backend(drill, backend)
        frontend = create("frontend", ["--network", network, "--publish", "127.0.0.1::8080", "--memory", "256m", images["frontend"]])
        drill.docker(["start", frontend], 60)
        info = json.loads(drill.docker(["inspect", frontend], 15))[0]
        frontend_port = drill.local.loopback_port(info["NetworkSettings"]["Ports"]["8080/tcp"])
        deadline = time.monotonic() + 360
        while True:
            status, response = drill.request(base + "/" + index + "/_doc/synthetic-stack-1", context, authorization=auth)
            if status == 200 and response.get("_source", {}).get("title") == movie["title"]:
                break
            if status not in (200, 404):
                # Only report the numeric status; response details can contain sensitive data.
                if not isinstance(status, int) or isinstance(status, bool) or not 100 <= status <= 599:
                    raise RuntimeError("Unexpected invalid synthetic stack index status.")
                raise RuntimeError(f"Synthetic stack index lookup returned HTTP {status}.")
            if drill.docker(["inspect", "--format", "{{.State.Running}}", logstash], 15) != "true":
                raise RuntimeError("Disposable stack Logstash exited before indexing.")
            if time.monotonic() >= deadline: raise RuntimeError("Disposable stack Logstash did not index within 360 seconds.")
            time.sleep(2)
        # Search waits for ES refresh, not just real-time GET visibility.
        drill.expect_status(drill.request(base + "/" + index + "/_refresh", context, "POST", None, auth)[0], 200, "Refresh synthetic stack index")
        status, response = backend_request(backend_port, "/api/search", SEARCH_BODY)
        drill.expect_status(status, 200, "Anonymous coordinated backend search")
        if not any(result.get("title", {}).get("raw") == movie["title"] for result in response.get("results", [])):
            raise RuntimeError("Backend did not return the Logstash-indexed synthetic movie.")
        verify_frontend(frontend_port, movie["title"])
        print("PASS: disposable frontend served the application and proxied anonymous search to the synthetic TLS-backed backend.", flush=True)
        deadline = time.monotonic() + 360
        while True:
            try:
                code, _, raw = kibana_request(kibana_port, "/api/status", auth)
                if code == 200 and json.loads(raw).get("status", {}).get("overall", {}).get("level") == "available": break
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                pass
            if drill.docker(["inspect", "--format", "{{.State.Running}}", kibana], 15) != "true":
                raise RuntimeError("Disposable stack Kibana exited before becoming available.")
            if time.monotonic() >= deadline: raise RuntimeError("Disposable stack Kibana was not available within 360 seconds.")
            time.sleep(3)
        code, location, _ = kibana_request(kibana_port, "/api/saved_objects/_find?type=index-pattern")
        if not protected_status(code, location): raise RuntimeError("Anonymous synthetic Kibana administration was not denied.")
        code, _, _ = kibana_request(kibana_port, "/api/saved_objects/_find?type=index-pattern", auth)
        drill.expect_status(code, 200, "Synthetic Kibana operator")
        for cid in (backend, frontend, kibana, logstash):
            if drill.docker(["inspect", "--format", "{{.State.Running}}", cid], 15) != "true":
                raise RuntimeError("A disposable stack client stopped before completion.")
        print("PASS: concurrent Logstash indexed a synthetic movie, backend returned it anonymously, and Kibana denied anonymous administration while allowing a synthetic operator.", flush=True)
        print("PASS: synthetic reader/writer identities were denied out-of-scope operations; clients used verified Elasticsearch TLS.", flush=True)
        print("LIMITS: synthetic file input/index, test template/ILM settings, single node, no Redis/RabbitMQ, real inference, Kubernetes, public HTTPS or AWS.", flush=True)
    finally:
        failures = []
        for cid, name in reversed(resources):
            try:
                if subprocess.run(["docker", "rm", "-f", cid], capture_output=True, text=True, timeout=60).returncode:
                    failures.append(name)
            except (OSError, subprocess.SubprocessError):
                failures.append(name)
        for image in reversed(built_images):
            try:
                check = subprocess.run(["docker", "image", "inspect", "--format", '{{ index .Config.Labels "elastiflix.disposable-security-test" }}', image],
                                       capture_output=True, text=True, timeout=30)
                if check.returncode or check.stdout.strip() != suffix:
                    failures.append(image)
                elif subprocess.run(["docker", "image", "rm", image], capture_output=True, text=True, timeout=60).returncode:
                    failures.append(image)
            except (OSError, subprocess.SubprocessError):
                failures.append(image)
        if failures:
            print("Cleanup failed; inspect only these disposable test resources: " + ", ".join(failures), file=sys.stderr)
            if sys.exc_info()[0] is None:
                raise RuntimeError("Disposable stack cleanup incomplete.")
