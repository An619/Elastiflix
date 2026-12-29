#!/usr/bin/env python3
"""Opt-in local synthetic Elasticsearch snapshot/restore drill.

Uses two disposable clusters on separate dedicated Docker networks. A local
filesystem snapshot is copied between them through a temporary directory. No
AWS resources, real application data, existing Docker resources, or production
aliases are accessed. This test is NOT a protected S3 backup or an AWS RTO test.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from recovery_candidate import compare_candidate, complete_search_hits

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("catalog_test", ROOT / "data-loader/integration-catalog-docker.py")
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)
local = catalog.local

IMAGE = catalog.ES_IMAGE
REPO_PATH = "/tmp/elastiflix-snapshot-repository"
REPO = "local-drill-repository"
SNAPSHOT = "synthetic-snapshot"
SOURCE_INDEX = "synthetic-source"
TARGET_INDEX = "synthetic-restored"
CONTROL_INDEX = "synthetic-control"
CONTROL_ALIAS = "synthetic-live"
EXPECTED = {
    "1": {"id": "1", "title": "Synthetic One", "user_score": 7.5},
    "2": {"id": "2", "title": "Synthetic Two", "user_score": 8.0},
}
MAPPINGS = {"properties": {"id": {"type": "keyword"}, "title": {"type": "text"},
                           "user_score": {"type": "float"}}}


def long_request(url, method, data):
    """Snapshot/restore completion can take longer than a normal probe."""
    request = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"), method=method,
                                     headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=180) as response:
        return json.load(response)


def verify_shards(value, expected_index, snapshot=False):
    """Reject partial snapshots/restores and unexpected index targets."""
    if not isinstance(value, dict) or not isinstance(value.get("snapshot"), dict):
        raise RuntimeError("Snapshot/restore response is missing.")
    info = value["snapshot"]
    shards = info.get("shards")
    if snapshot and (info.get("state") != "SUCCESS" or info.get("failures") != []):
        raise RuntimeError("Snapshot did not report complete success.")
    if info.get("indices") != [expected_index]:
        raise RuntimeError("Snapshot/restore returned unexpected indices.")
    if (not isinstance(shards, dict) or type(shards.get("total")) is not int or shards["total"] < 1
            or type(shards.get("failed")) is not int or shards["failed"] != 0
            or type(shards.get("successful")) is not int or shards["successful"] != shards["total"]):
        raise RuntimeError("Snapshot/restore shard result is incomplete.")


def assert_absent(url):
    try:
        local.http_json(url)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return
        raise
    raise RuntimeError("Recovery candidate unexpectedly already exists.")


def verify_restored_search(response):
    hits = complete_search_hits(response)
    result = compare_candidate(EXPECTED, hits, TARGET_INDEX)
    if not result["verified"]:
        raise RuntimeError(f"Restored synthetic documents differ from the source: {result}")
    return result


def make_network(name, suffix):
    return catalog.valid_id(local.run(["docker", "network", "create", "--driver", "bridge",
        "--label", "elastiflix.disposable-snapshot-test=" + suffix, name],
        capture_output=True, timeout=30).stdout)


def make_container(name, cluster, network_id, suffix):
    return catalog.valid_id(local.run(["docker", "run", "--detach", "--name", name,
        "--label", "elastiflix.disposable-snapshot-test=" + suffix,
        "--network", network_id, "--publish", "127.0.0.1::9200", "--memory", "2g",
        "--env", "discovery.type=single-node", "--env", "xpack.security.enabled=false",
        "--env", "ES_JAVA_OPTS=-Xms512m -Xmx512m", "--env", "cluster.name=" + cluster,
        "--env", "path.repo=" + REPO_PATH, IMAGE], capture_output=True, timeout=600).stdout)


def container_url(container_id, cluster):
    info = json.loads(local.run(["docker", "inspect", container_id], capture_output=True, timeout=15).stdout)[0]
    port = local.loopback_port(info["NetworkSettings"]["Ports"]["9200/tcp"])
    base = f"http://127.0.0.1:{port}"
    local.wait_ready(base, cluster)
    return base


def main():
    local.require_local_docker()
    version = local.run(["docker", "version", "--format", "{{.Server.Version}}"],
                        capture_output=True, timeout=15).stdout.strip()
    catalog.check_docker_version(version)
    suffix = uuid.uuid4().hex
    source_name, target_name = "elastiflix-snapshot-source-" + suffix, "elastiflix-snapshot-target-" + suffix
    source_net_name, target_net_name = "elastiflix-snapshot-src-net-" + suffix, "elastiflix-snapshot-dst-net-" + suffix
    source_cluster, target_cluster = "snapshot-src-" + suffix, "snapshot-dst-" + suffix
    source_id = target_id = source_net = target_net = None
    try:
        with tempfile.TemporaryDirectory(prefix="elastiflix-snapshot-test-") as temp:
            print("Creating a disposable source cluster and synthetic records...", flush=True)
            source_net = make_network(source_net_name, suffix)
            source_id = make_container(source_name, source_cluster, source_net, suffix)
            source = container_url(source_id, source_cluster)
            local.http_json(source + "/" + SOURCE_INDEX, method="PUT", data={"mappings": MAPPINGS})
            for doc_id, document in EXPECTED.items():
                local.http_json(source + "/" + SOURCE_INDEX + "/_doc/" + doc_id, method="PUT", data=document)
            local.http_json(source + "/" + SOURCE_INDEX + "/_refresh", method="POST")
            # /tmp belongs only to the new disposable container, never to a host mount.
            local.run(["docker", "exec", source_id, "mkdir", "-p", REPO_PATH], timeout=30)
            local.http_json(source + "/_snapshot/" + REPO, method="PUT",
                            data={"type": "fs", "settings": {"location": REPO_PATH, "compress": True}})
            result = long_request(source + "/_snapshot/" + REPO + "/" + SNAPSHOT + "?wait_for_completion=true",
                method="PUT", data={"indices": SOURCE_INDEX, "ignore_unavailable": False, "include_global_state": False})
            verify_shards(result, SOURCE_INDEX, snapshot=True)
            print("PASS: local synthetic snapshot reports complete success.", flush=True)
            print("Stopping only the disposable source cluster and copying its snapshot...", flush=True)
            local.run(["docker", "stop", "--time", "30", source_id], capture_output=True, timeout=60)
            recovery_started = time.monotonic()
            local.run(["docker", "cp", source_id + ":" + REPO_PATH, temp], timeout=120)
            snapshot_dir = Path(temp) / Path(REPO_PATH).name
            if not snapshot_dir.is_dir():
                raise RuntimeError("Snapshot repository copy is missing.")
            print("Creating an isolated recovery cluster on a separate network...", flush=True)
            target_net = make_network(target_net_name, suffix)
            target_id = make_container(target_name, target_cluster, target_net, suffix)
            target = container_url(target_id, target_cluster)
            assert_absent(target + "/" + TARGET_INDEX)
            # This control alias exists only in the new disposable recovery cluster.
            local.http_json(target + "/" + CONTROL_INDEX, method="PUT", data={"mappings": MAPPINGS})
            local.http_json(target + "/" + CONTROL_INDEX + "/_alias/" + CONTROL_ALIAS, method="PUT")
            if set(local.http_json(target + "/_alias/" + CONTROL_ALIAS)) != {CONTROL_INDEX}:
                raise RuntimeError("Unexpected initial synthetic alias target.")
            local.run(["docker", "cp", str(snapshot_dir), target_id + ":/tmp/"], timeout=120)
            # Docker cp may assign root ownership. This command touches only the
            # copied repository path inside the disposable target container.
            local.run(["docker", "exec", "--user", "0", target_id, "chown", "-R", "1000:0", REPO_PATH], timeout=120)
            local.http_json(target + "/_snapshot/" + REPO, method="PUT", data={"type": "fs",
                            "settings": {"location": REPO_PATH, "readonly": True}})
            result = long_request(target + "/_snapshot/" + REPO + "/" + SNAPSHOT + "/_restore?wait_for_completion=true",
                method="POST", data={"indices": SOURCE_INDEX, "ignore_unavailable": False,
                    "include_global_state": False, "include_aliases": False,
                    "rename_pattern": "^" + SOURCE_INDEX + "$", "rename_replacement": TARGET_INDEX})
            verify_shards(result, TARGET_INDEX)
            local.http_json(target + "/" + TARGET_INDEX + "/_refresh", method="POST")
            mapping = local.http_json(target + "/" + TARGET_INDEX + "/_mapping")
            if not catalog.contains_expected(mapping[TARGET_INDEX]["mappings"]["properties"], MAPPINGS["properties"]):
                raise RuntimeError("Restored synthetic mappings differ from the source.")
            response = local.http_json(target + "/" + TARGET_INDEX + "/_search?allow_partial_search_results=false",
                method="POST", data={"size": 10, "track_total_hits": True, "query": {"match_all": {}}})
            verify_restored_search(response)
            query = local.http_json(target + "/" + TARGET_INDEX + "/_search?allow_partial_search_results=false",
                method="POST", data={"size": 10, "track_total_hits": True,
                                     "query": {"match_phrase": {"title": "Synthetic One"}}})
            hits = complete_search_hits(query)
            if not compare_candidate({"1": EXPECTED["1"]}, hits, TARGET_INDEX)["verified"]:
                raise RuntimeError("Restored synthetic title search failed.")
            if set(local.http_json(target + "/_alias/" + CONTROL_ALIAS)) != {CONTROL_INDEX}:
                raise RuntimeError("Synthetic control alias changed during restore.")
            print("PASS: snapshot restored to a fresh isolated index; documents, mapping, search and control alias verified.")
            print(f"Local copy, startup, restore and checks: {time.monotonic() - recovery_started:.1f}s; not a production RTO.")
            print("Synthetic filesystem drill only: no AWS, S3 protection, app-level recovery or cutover was tested.")
    except Exception:
        for resource_id, name in ((source_id, source_name), (target_id, target_name)):
            if resource_id:
                result = subprocess.run(["docker", "logs", "--tail", "30", resource_id], capture_output=True, text=True)
                print(f"Recent logs from disposable test container {name}:\n{(result.stdout + result.stderr)[-6000:]}", file=sys.stderr)
        raise
    finally:
        active_error = sys.exc_info()[0] is not None
        failures = []
        for resource_id, name in ((target_id, target_name), (source_id, source_name)):
            if resource_id:
                result = subprocess.run(["docker", "rm", "-f", resource_id], capture_output=True, text=True)
                if result.returncode:
                    failures.append(name)
                    print(f"Cleanup failed; inspect test container {name} manually.", file=sys.stderr)
        for resource_id, name in ((target_net, target_net_name), (source_net, source_net_name)):
            if resource_id:
                result = subprocess.run(["docker", "network", "rm", resource_id], capture_output=True, text=True)
                if result.returncode:
                    failures.append(name)
                    print(f"Cleanup failed; inspect test network {name} manually.", file=sys.stderr)
        if not all((source_id, target_id, source_net, target_net)):
            print("If Docker created a resource but returned no ID, inspect only these test names:",
                  source_name, target_name, source_net_name, target_net_name, file=sys.stderr)
        if failures and not active_error:
            raise RuntimeError("Disposable test resource cleanup failed.")
        if source_id and target_id and not failures:
            print("Removed only the disposable test resources.")


if __name__ == "__main__":
    try:
        main()
    except (subprocess.SubprocessError, RuntimeError, OSError, ValueError, KeyError) as error:
        print(f"Snapshot drill did not complete: {error}", file=sys.stderr)
        sys.exit(1)
