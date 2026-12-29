#!/usr/bin/env python3
"""Opt-in local Docker test. Never targets an existing Elasticsearch service.

Downloads Docker/Python dependencies. Creates one uniquely named disposable
container, binds it to an automatically selected loopback port, creates synthetic
data in a temporary directory, and removes only the container it created.
Requires a local Docker Desktop/daemon and Python 3.9+. No AWS is used.
"""
import gzip
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import venv
from pathlib import Path

from recovery_candidate import compare_candidate, complete_search_hits

ROOT = Path(__file__).resolve().parent
IMAGE = "docker.elastic.co/elasticsearch/elasticsearch:9.1.0"


def run(args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def require_local_docker():
    if os.environ.get("DOCKER_HOST"):
        raise RuntimeError("Unset DOCKER_HOST and use a local Docker Desktop context.")
    context = run(["docker", "context", "inspect"], capture_output=True, timeout=15)
    endpoint = json.loads(context.stdout)[0]["Endpoints"]["docker"]["Host"]
    if not (endpoint.startswith("unix://") or endpoint.startswith("npipe://")):
        raise RuntimeError("Only local Unix socket or Windows named-pipe Docker contexts are supported.")


def test_network_command(suffix, network_name):
    return ["docker", "network", "create", "--driver", "bridge", "--label",
            "elastiflix.disposable-loader-test=" + suffix, network_name]


def http_json(url, method="GET", data=None):
    body = None if data is None else json.dumps(data).encode("utf-8")
    request = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json"})
    # Do not use system proxy settings for a loopback-only test.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=5) as response:
        return json.load(response)


def loopback_port(bindings):
    # Do not broaden this to wildcard or non-loopback addresses. Include Docker's
    # reported bindings in the error so platform differences can be diagnosed.
    if (not isinstance(bindings, list) or len(bindings) != 1 or
            not isinstance(bindings[0], dict) or bindings[0].get("HostIp") != "127.0.0.1"):
        raise RuntimeError(f"Unexpected published port bindings: {bindings!r}; refusing to run test.")
    try:
        port = int(bindings[0]["HostPort"])
    except (KeyError, TypeError, ValueError):
        raise RuntimeError(f"Invalid published port bindings: {bindings!r}; refusing to run test.") from None
    if not 1 <= port <= 65535:
        raise RuntimeError(f"Invalid published port bindings: {bindings!r}; refusing to run test.")
    return port


def wait_ready(base, expected_cluster):
    deadline = time.monotonic() + 180
    last_error = None
    while time.monotonic() < deadline:
        try:
            info = http_json(base + "/")
            if info.get("cluster_name") != expected_cluster:
                raise RuntimeError("Cluster identity mismatch; refusing to run test.")
            return
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_error = error
            time.sleep(2)
    raise RuntimeError(f"Disposable Elasticsearch did not become ready: {last_error}")


def validate_synthetic_recovery(base, loader):
    # The active alias and both indexes exist only in this disposable
    # instance. Validation must not change the alias or perform cutover.
    http_json(base + "/safe-loader-test/_alias/synthetic-live", method="PUT")
    before_alias = http_json(base + "/_alias/synthetic-live")
    if set(before_alias) != {"safe-loader-test"}:
        raise RuntimeError("Unexpected initial synthetic alias target.")
    candidate = loader("recovery-candidate-test")
    if candidate.returncode != 0:
        raise RuntimeError("Recovery candidate load failed:\n" + candidate.stderr[-3000:])
    http_json(base + "/recovery-candidate-test/_refresh", method="POST")
    response = http_json(base + "/recovery-candidate-test/_search?allow_partial_search_results=false",
                         method="POST", data={"size": 10, "track_total_hits": True,
                                              "query": {"match_all": {}}})
    hits = complete_search_hits(response)
    expected = {
        "1": {"id": "1", "title": "Synthetic One", "vote_average": 7.5, "user_score": 7.5},
        "2": {"id": "2", "title": "Synthetic Two", "vote_average": 8.0, "user_score": 8.0},
    }
    result = compare_candidate(expected, hits, "recovery-candidate-test")
    if not result["verified"]:
        raise RuntimeError(f"Recovery candidate validation failed: {result}")
    corrupted_expected = {**expected, "2": {**expected["2"], "title": "mismatch"}}
    if compare_candidate(corrupted_expected, hits, "recovery-candidate-test")["verified"]:
        raise RuntimeError("Recovery validation accepted a content mismatch.")
    search_response = http_json(base + "/recovery-candidate-test/_search?allow_partial_search_results=false",
                                method="POST", data={"size": 10, "track_total_hits": True,
                                                     "query": {"match_phrase": {"title": "Synthetic One"}}})
    search_hits = complete_search_hits(search_response)
    if not compare_candidate({"1": expected["1"]}, search_hits, "recovery-candidate-test")["verified"]:
        raise RuntimeError("Representative synthetic search returned an unexpected result.")
    if set(http_json(base + "/_alias/synthetic-live")) != {"safe-loader-test"}:
        raise RuntimeError("Synthetic alias changed during candidate validation.")
    print("PASS: candidate documents and synthetic search validated; alias unchanged.")



def main():
    require_local_docker()
    suffix = uuid.uuid4().hex
    container_name = "elastiflix-loader-test-" + suffix
    cluster_name = "elastiflix-test-" + suffix
    container_id = None
    network_id = None
    network_name = "elastiflix-loader-test-" + suffix
    try:
        with tempfile.TemporaryDirectory(prefix="elastiflix-loader-test-") as temp:
            tempdir = Path(temp)
            envdir = tempdir / "venv"
            print("Creating temporary Python environment and installing pinned loader dependencies...", flush=True)
            venv.EnvBuilder(with_pip=True).create(envdir)
            python = envdir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            run([str(python), "-m", "pip", "install", "-r", str(ROOT / "pip-requirements.txt")], timeout=600)
            # Docker cannot publish ports for a container attached only to an
            # internal network on some engines. This dedicated normal bridge
            # permits outbound traffic; no real data or credentials are used.
            print("Creating a dedicated Docker bridge network...", flush=True)
            network = run(test_network_command(suffix, network_name), capture_output=True, timeout=30)
            network_id = network.stdout.strip()
            if len(network_id) != 64 or any(c not in "0123456789abcdef" for c in network_id):
                network_id = None
                raise RuntimeError("Unexpected network ID; inspect the named test network manually.")
            print("Starting a separate local Elasticsearch container (image download may take time)...", flush=True)
            started = run([
                "docker", "run", "--detach", "--name", container_name,
                "--label", "elastiflix.disposable-loader-test=" + suffix,
                "--network", network_id, "--publish", "127.0.0.1::9200", "--memory", "2g",
                "--env", "discovery.type=single-node", "--env", "xpack.security.enabled=false",
                "--env", "ES_JAVA_OPTS=-Xms512m -Xmx512m", "--env", "cluster.name=" + cluster_name,
                IMAGE,
            ], capture_output=True, timeout=600)
            container_id = started.stdout.strip()
            if len(container_id) != 64 or any(c not in "0123456789abcdef" for c in container_id):
                container_id = None
                raise RuntimeError("Unexpected Docker container ID; inspect the named test container manually.")
            inspect = json.loads(run(["docker", "inspect", container_id], capture_output=True, timeout=15).stdout)[0]
            bindings = inspect["NetworkSettings"]["Ports"]["9200/tcp"]
            port = loopback_port(bindings)
            base = f"http://127.0.0.1:{port}"
            wait_ready(base, cluster_name)
            print("Disposable Elasticsearch is ready; running synthetic-data checks...", flush=True)

            data = tempdir / "movies"
            data.mkdir()
            template = tempdir / "template.json"
            template.write_text(json.dumps({"template": {"mappings": {"properties": {
                "id": {"type": "keyword"}, "title": {"type": "text"}, "vote_average": {"type": "float"}
            }}}}), encoding="utf-8")
            movies = [{"id": 1, "title": "Synthetic One", "vote_average": 7.5},
                      {"id": 2, "title": "Synthetic Two", "vote_average": 8.0}]

            def dataset(records):
                with gzip.open(data / "movies.json.gz", "wt", encoding="utf-8") as stream:
                    json.dump(records, stream)

            def loader(index):
                # Do not route synthetic test requests through a configured proxy.
                env = {key: value for key, value in os.environ.items() if key.lower() not in {
                    "http_proxy", "https_proxy", "all_proxy", "no_proxy"
                }}
                env["NO_PROXY"] = "127.0.0.1,localhost"
                return subprocess.run([str(python), str(ROOT / "index-data.py"), "--es_host", base,
                    "--index_name", index, "--template_path", str(template), "--data_folder", str(data)],
                    text=True, capture_output=True, timeout=180, env=env)

            dataset(movies)
            first = loader("safe-loader-test")
            if first.returncode != 0:
                raise RuntimeError("Fresh-index loader test failed:\n" + first.stderr[-3000:])
            http_json(base + "/safe-loader-test/_refresh", method="POST")
            before = http_json(base + "/safe-loader-test/_count")["count"]
            if before != 2:
                raise RuntimeError("Fresh index did not contain both synthetic records.")
            second = loader("safe-loader-test")
            if second.returncode == 0 or "already exists" not in second.stderr:
                raise RuntimeError("Existing-index protection did not reject the second load.")
            if http_json(base + "/safe-loader-test/_count")["count"] != before:
                raise RuntimeError("Existing index count changed during the second load.")
            validate_synthetic_recovery(base, loader)

            dataset([{"id": 1}, {"id": "1"}])
            duplicate = loader("duplicate-loader-test")
            if duplicate.returncode == 0 or "duplicate IDs" not in duplicate.stderr:
                raise RuntimeError("Duplicate-ID input was not rejected.")
            try:
                http_json(base + "/duplicate-loader-test")
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
            else:
                raise RuntimeError("Duplicate-ID input unexpectedly created an index.")
            dataset([{"id": 1, "title": "Synthetic", "vote_average": "not-a-float"}])
            failed = loader("failed-bulk-test")
            if failed.returncode == 0 or "bulk indexing incomplete" not in failed.stderr:
                raise RuntimeError("Bulk mapping failure was not reported as an unsuccessful load.")
            print("PASS: new index, existing-index refusal, duplicate IDs and real bulk mapping failure.")
            print("Synthetic data only. This does not test AWS, production data, recovery or zero downtime.")
    finally:
        cleanup_errors = []
        if container_id:
            print("Removing only the disposable test container...", flush=True)
            cleanup = subprocess.run(["docker", "rm", "-f", container_id], text=True, capture_output=True)
            if cleanup.returncode:
                print(f"Cleanup failed. Inspect the specific disposable container {container_name} manually.", file=sys.stderr)
                print(cleanup.stderr, file=sys.stderr)
                cleanup_errors.append("container")
        else:
            print(f"If Docker started a container but returned no ID, inspect {container_name} manually.", file=sys.stderr)
        if network_id:
            result = subprocess.run(["docker", "network", "rm", network_id], text=True, capture_output=True)
            if result.returncode:
                print(f"Cleanup failed. Inspect the specific test network {network_name} manually.", file=sys.stderr)
                cleanup_errors.append("network")
        if cleanup_errors and sys.exc_info()[0] is None:
            raise RuntimeError("Cleanup failed for " + ", ".join(cleanup_errors))


if __name__ == "__main__":
    try:
        main()
    except (subprocess.SubprocessError, RuntimeError, OSError, ValueError, KeyError) as error:
        print(f"Integration test did not complete: {error}", file=sys.stderr)
        sys.exit(1)
