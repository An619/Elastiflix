"""Optional real-backend test against the parent disposable Elasticsearch node.

No host directories, actual credentials or existing services are mounted. A
curated temporary build context is copied from tracked, unmodified backend files.
"""
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ES_IMAGE = "docker.elastic.co/elasticsearch/elasticsearch:9.1.0"
SECRET_PATH = "/run/secrets/elastiflix"
SEARCH_BODY = {"state": {"searchTerm": "Synthetic", "current": 1, "resultsPerPage": 10},
               "queryConfig": {"search_fields": {"title": {}}, "result_fields": {"title": {"raw": {}}}}}


def prepare_context(work):
    """Copy tracked backend sources only; reject local tracked modifications."""
    fixed = ["backend/Dockerfile.prod", "backend/Dockerfile.prod.dockerignore", "backend/package.json", "backend/package-lock.json"]
    paths = [*fixed, "backend/src"]
    try:
        diff = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", *paths], cwd=ROOT, capture_output=True, timeout=30)
        files = subprocess.run(["git", "ls-files", "-z", "--", *paths], cwd=ROOT,
                               capture_output=True, timeout=30, check=True).stdout.decode("utf-8").split("\0")
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        raise RuntimeError("Unable to inspect tracked backend build inputs.") from None
    if diff.returncode != 0:
        raise RuntimeError("Tracked backend build inputs differ from HEAD; review them before this drill.")
    tracked = {name for name in files if name}
    source_files = sorted(name for name in tracked if name.startswith("backend/src/"))
    if not set(fixed).issubset(tracked) or "backend/src/Backend.js" not in source_files:
        raise RuntimeError("Tracked backend build input is missing.")
    root = Path(work)
    src_root = (ROOT / "backend/src").resolve()
    for name in fixed + source_files:
        source = ROOT / name
        if source.is_symlink() or not source.is_file():
            raise RuntimeError("Backend build input is missing or is a symbolic link.")
        if name.startswith("backend/src/") and not source.resolve().is_relative_to(src_root):
            raise RuntimeError("Backend build input escapes the source directory.")
        target = root / Path(name).relative_to("backend")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def backend_request(port, path, payload=None):
    if not isinstance(port, int) or not 1 <= port <= 65535 or path not in (
        "/healthz", "/readyz", "/api/search", "/api/autocomplete", "/api/semantic/search", "/api/hybrid/search", "/api/rerank/search"):
        raise RuntimeError("Invalid disposable backend endpoint.")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                 headers={"Content-Type": "application/json"}, method="GET" if payload is None else "POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=45) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise RuntimeError("Disposable backend response exceeded test limit.")
            if path in ("/healthz", "/readyz"):
                return response.status, None
            return response.status, json.loads(raw)
    except urllib.error.HTTPError as error:
        status = error.code
        raw = error.read(4097)
        error.close()
        if len(raw) > 4096:
            raise RuntimeError("Disposable backend error response exceeded test limit.")
        if path in ("/healthz", "/readyz"):
            return status, None
        try:
            return status, json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise RuntimeError("Disposable backend returned a non-JSON error.") from None


def wait_backend(drill, container):
    info = json.loads(drill.docker(["inspect", container], 15))[0]
    port = drill.local.loopback_port(info["NetworkSettings"]["Ports"]["17700/tcp"])
    deadline = time.monotonic() + 120
    while True:
        try:
            if backend_request(port, "/healthz")[0] == 200:
                return port
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        if drill.docker(["inspect", "--format", "{{.State.Running}}", container], 15) != "true":
            raise RuntimeError("Disposable backend exited before becoming ready.")
        if time.monotonic() >= deadline:
            raise RuntimeError("Disposable backend did not become ready within 120 seconds.")
        time.sleep(2)


def verify_graceful_stop(drill, container):
    """Test SIGTERM on this already-created disposable backend only."""
    if drill.docker(["inspect", "--format", "{{.State.Running}}", container], 15) != "true":
        raise RuntimeError("Disposable backend was not running before stop.")
    # Docker sends SIGTERM then SIGKILL after 18 seconds. The process has a
    # 15-second best-effort deadline; exit 0 proves neither drains under load
    # nor protection from crashes, hung event loops, or data loss.
    drill.docker(["stop", "--time", "18", container], 30)
    status = drill.docker(["inspect", "--format", "{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}", container], 15)
    if status != "exited 0 false":
        raise RuntimeError("Disposable backend did not exit cleanly after SIGTERM.")


def observed_broker_failure(container, encoded_key):
    """Inspect only bounded local test logs; never print raw output or secrets."""
    try:
        result = subprocess.run(["docker", "logs", "--tail", "200", container], capture_output=True,
                                text=True, errors="replace", timeout=15, check=True)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Could not inspect disposable backend failure evidence.") from None
    logs = result.stdout + result.stderr
    if encoded_key in logs or "synthetic-rabbit-password" in logs:
        raise RuntimeError("Disposable backend logs exposed a synthetic credential.")
    if "Synthetic" in logs:
        raise RuntimeError("Disposable backend logs exposed the synthetic search term.")
    for line in logs.splitlines():
        try:
            if json.loads(line).get("event") == "rabbitmq_fail":
                return True
        except (ValueError, AttributeError):
            continue
    return False


def run(drill, temp, cert, network, suffix, label, valid_key, revoked_key):
    if not re.fullmatch(r"[0-9a-f]{32}", suffix) or label != "elastiflix.disposable-security-test=" + suffix:
        raise RuntimeError("Invalid disposable backend test identity.")
    image = "elastiflix-security-backend:" + suffix
    names = {key: "elastiflix-security-" + key + "-" + suffix for key in ("backend-good", "backend-bad-key", "backend-bad-ca", "backend-ca-generator")}
    print("Disposable backend test image and containers: " + image + ", " + ", ".join(names.values()), flush=True)
    resources = []
    image_built = False
    try:
        work = Path(temp) / "backend-build-context"
        work.mkdir()
        prepare_context(work)
        existing = drill.docker(["image", "ls", "--filter", "reference=" + image, "--format", "{{.Repository}}:{{.Tag}}"], 15)
        if image in existing.splitlines():
            raise RuntimeError("Disposable backend image tag already exists; refusing to overwrite it.")
        print("Building a local test image from the tracked backend production Dockerfile (may download dependencies)...", flush=True)
        drill.docker(["build", "--tag", image, "--label", label, "--file", str(work / "Dockerfile.prod"), str(work)], 900)
        image_built = True
        actual_label = drill.docker(["image", "inspect", "--format", '{{ index .Config.Labels "elastiflix.disposable-security-test" }}', image], 15)
        if actual_label != suffix:
            raise RuntimeError("Disposable backend image label mismatch; refusing to run it.")

        def create(key, args, timeout=600):
            resource = drill.identifier(drill.docker(["create", "--name", names[key], "--label", label, *args], timeout))
            resources.append((resource, names[key]))
            return resource

        def remove(resource, key):
            drill.docker(["rm", "-f", resource], 60)
            resources.remove((resource, names[key]))

        generator = create("backend-ca-generator", ["--network", "none", "--entrypoint", "/usr/share/elasticsearch/bin/elasticsearch-certutil", ES_IMAGE,
            "cert", "--self-signed", "--pem", "--name", "untrusted", "--days", "2", "--out", "/tmp/untrusted.zip"])
        drill.docker(["start", "-a", generator], 180)
        archive_path = Path(temp) / "backend-untrusted.zip"
        drill.docker(["cp", generator + ":/tmp/untrusted.zip", str(archive_path)], 60)
        with zipfile.ZipFile(archive_path) as archive:
            wrong_ca = archive.read("untrusted/untrusted.crt")
        if wrong_ca == cert:
            raise RuntimeError("Untrusted backend test certificate unexpectedly matches the server certificate.")
        remove(generator, "backend-ca-generator")

        for key, ca, api_key in (("backend-good", cert, valid_key), ("backend-bad-key", cert, revoked_key), ("backend-bad-ca", wrong_ca, valid_key)):
            # Only synthetic credentials and public test CA are copied, after
            # image build; never include them in the build context or image.
            secrets_root = Path(temp) / ("mount-" + key) / "secrets"
            mount = secrets_root / "elastiflix"
            mount.mkdir(parents=True)
            secrets_root.chmod(0o755)
            mount.chmod(0o755)
            (mount / "elasticsearch-api-key").write_text(api_key, encoding="utf-8")
            (mount / "elasticsearch-http-ca.crt").write_bytes(ca)
            (mount / "rabbitmq-password").write_text("synthetic-rabbit-password", encoding="utf-8")
            for path in mount.iterdir():
                path.chmod(0o644)  # synthetic secrets; image runs as UID 1000
            print("Starting disposable " + key + "...", flush=True)
            container = create(key, ["--network", network, "--publish", "127.0.0.1::17700", "--memory", "512m",
                "--env", "ES_SECURITY_MODE=tls", "--env", "ES_HOST=https://elasticsearch:9200",
                "--env", "ES_INDEX=synthetic-movies", "--env", "ES_API_KEY_FILE=" + SECRET_PATH + "/elasticsearch-api-key",
                "--env", "ES_CA_FILE=" + SECRET_PATH + "/elasticsearch-http-ca.crt",
                # Loopback is inside this isolated container, not the host. Port
                # 1 has no broker: this deliberately tests startup fail-open.
                "--env", "RABBITMQ_HOST=127.0.0.1", "--env", "RABBITMQ_PORT=1", "--env", "RABBITMQ_USER=synthetic",
                "--env", "RABBITMQ_PASSWORD_FILE=" + SECRET_PATH + "/rabbitmq-password", image])
            drill.docker(["cp", str(secrets_root), container + ":/run/"], 60)
            drill.docker(["start", container], 60)
            port = wait_backend(drill, container)
            # Startup no longer waits for optional brokers, so health can be
            # available before the refused connection is logged.
            deadline = time.monotonic() + 20
            while not observed_broker_failure(container, api_key):
                if time.monotonic() >= deadline:
                    raise RuntimeError("Disposable backend did not report the expected synthetic broker connection failure.")
                time.sleep(0.5)
            readiness_status, _ = backend_request(port, "/readyz")
            drill.expect_status(readiness_status, 200 if key == "backend-good" else 503, "Authenticated backend readiness")
            status, response = backend_request(port, "/api/search", SEARCH_BODY)
            if key == "backend-good":
                drill.expect_status(status, 200, "Anonymous synthetic backend search")
                if not any(item.get("title", {}).get("raw") == "Synthetic One" for item in response.get("results", [])):
                    raise RuntimeError("Synthetic backend search result was missing.")
                # No search term makes model-backed request hooks use their
                # normal base query; model/inference itself is not exercised.
                base_query = {"state": {"searchTerm": "", "current": 1, "resultsPerPage": 5}, "queryConfig": SEARCH_BODY["queryConfig"]}
                for mode in ("semantic", "hybrid", "rerank"):
                    mode_status, mode_response = backend_request(port, "/api/" + mode + "/search", base_query)
                    drill.expect_status(mode_status, 200, "Synthetic " + mode + " base-query route")
                    if not any(item.get("title", {}).get("raw") == "Synthetic One" for item in mode_response.get("results", [])):
                        raise RuntimeError("Synthetic base-query result was missing.")
                autocomplete = {"state": {"searchTerm": "Syn"}, "queryConfig": {"results": {"resultsPerPage": 5,
                    "result_fields": {"title": {"snippet": {"size": 100, "fallback": True}}}}}}
                auto_status, auto_response = backend_request(port, "/api/autocomplete", autocomplete)
                drill.expect_status(auto_status, 200, "Synthetic frontend autocomplete route")
                if not any(item.get("title", {}).get("raw") == "Synthetic One" for item in auto_response.get("autocompletedResults", [])):
                    raise RuntimeError("Synthetic autocomplete result was missing.")
                bad_status, bad_response = backend_request(port, "/api/search", {"state": {"searchTerm": "x" * 257}})
                if bad_status != 400 or bad_response != {"error": "invalid_search_request"}:
                    raise RuntimeError("Invalid synthetic backend request was not rejected safely.")
                large_status, large_response = backend_request(port, "/api/search", {"state": {"searchTerm": "x" * 33000}})
                if large_status != 413 or large_response != {"error": "request_too_large"}:
                    raise RuntimeError("Oversized synthetic backend request was not rejected safely.")
                print("PASS: real backend readiness, anonymous search and autocomplete worked despite a refused broker; input bounds and all four base-query routes passed over TLS.", flush=True)
            else:
                if status != 500 or response != {"error": "search_failed"}:
                    raise RuntimeError("Backend did not fail closed with the expected synthetic " + ("credential" if key.endswith("key") else "CA") + " error.")
                print("PASS: real backend rejected the synthetic " + ("revoked key" if key.endswith("key") else "wrong CA") + " and readiness without exposing error details.", flush=True)
            if not observed_broker_failure(container, api_key):
                raise RuntimeError("Disposable backend lost the expected broker-failure evidence.")
            if key == "backend-good":
                verify_graceful_stop(drill, container)
                print("PASS: idle disposable backend exited cleanly after SIGTERM with broker unavailable.", flush=True)
            remove(container, key)
        print("LIMITS: disposable container and test-only files; not real inference models, Kubernetes mounts, broker-after-start failure, ingress or AWS.", flush=True)
    finally:
        failures = []
        for resource, name in reversed(resources):
            try:
                result = subprocess.run(["docker", "rm", "-f", resource], capture_output=True, text=True, timeout=60)
                if result.returncode:
                    failures.append(name)
            except (OSError, subprocess.SubprocessError):
                failures.append(name)
        if image_built:
            try:
                # A tag may have been changed externally during a long test.
                # Never remove an image unless its label still matches this run.
                check = subprocess.run(["docker", "image", "inspect", "--format",
                    '{{ index .Config.Labels "elastiflix.disposable-security-test" }}', image],
                    capture_output=True, text=True, timeout=30)
                if check.returncode or check.stdout.strip() != suffix:
                    failures.append(image)
                else:
                    result = subprocess.run(["docker", "image", "rm", image], capture_output=True, text=True, timeout=60)
                    if result.returncode:
                        failures.append(image)
            except (OSError, subprocess.SubprocessError):
                failures.append(image)
        if failures:
            print("Cleanup failed; inspect only these disposable test resources: " + ", ".join(failures), file=sys.stderr)
            if sys.exc_info()[0] is None:
                raise RuntimeError("Disposable backend-test cleanup incomplete.")
