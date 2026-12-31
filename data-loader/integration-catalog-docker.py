#!/usr/bin/env python3
"""Opt-in local full-catalog Logstash rebuild test; never connects to AWS.

Runs the repository's actual movie pipeline and template on a new disposable
Docker network and synthetic Elasticsearch instance. No existing Docker
resources, clusters, application indexes, aliases or Terraform state are used.
"""
import gzip
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import uuid
from pathlib import Path

from recovery_candidate import compare_candidate, complete_search_hits

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "data-loader/movies/movies.json.gz"
PIPELINE = ROOT / "elk/logstash/pipeline/movies.conf"
TEMPLATE = ROOT / "elk/logstash/templates/movies-template.json"
EXPECTED_SHA256 = "70f31bc2452f461be3fdbc977d2a7793b3a5a290e769535a2013f5df746ec3ea"
ES_IMAGE = "docker.elastic.co/elasticsearch/elasticsearch:9.1.0"
LOGSTASH_IMAGE = "docker.elastic.co/logstash/logstash:9.1.0"
INDEX = "elastiflix-movies"  # hard-coded in the unmodified project pipeline

spec = importlib.util.spec_from_file_location("local_loader_harness", ROOT / "data-loader/integration-loader-docker.py")
local = importlib.util.module_from_spec(spec)
spec.loader.exec_module(local)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def check_docker_version(version):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\+[0-9A-Za-z.-]+)?", version.strip())
    if not match or tuple(map(int, match.groups())) < (28, 0, 0):
        raise RuntimeError("Docker Engine 28.0.0 or newer is required for this local loopback test.")


def prepare_dataset(data_path, ndjson_path):
    digest = sha256_file(data_path)
    if digest != EXPECTED_SHA256:
        raise RuntimeError("Dataset hash differs from the reviewed catalog; stop and review the source.")
    with gzip.open(data_path, "rt", encoding="utf-8") as stream:
        movies = json.load(stream)
    if not isinstance(movies, list) or not movies or len(movies) > 10_000:
        raise RuntimeError("Catalog must contain between 1 and 10,000 records for this single-page test.")
    expected = {}
    with ndjson_path.open("w", encoding="utf-8", newline="\n") as out:
        for movie in movies:
            if not isinstance(movie, dict):
                raise RuntimeError("Catalog contains an invalid movie.")
            movie_id, title, vote = movie.get("id"), movie.get("title"), movie.get("vote_average")
            if (isinstance(movie_id, bool) or not isinstance(movie_id, (str, int)) or not str(movie_id).strip()
                    or not isinstance(title, str) or not title.strip()
                    or isinstance(vote, bool) or not isinstance(vote, (int, float))):
                raise RuntimeError("Catalog has a missing/invalid ID, title or vote_average.")
            key = str(movie_id)
            if key in expected:
                raise RuntimeError("Catalog has duplicate IDs.")
            expected[key] = {"id": key, "title": title, "vote_average": vote, "user_score": float(vote)}
            out.write(json.dumps(movie, ensure_ascii=False, allow_nan=False) + "\n")
    return movies, expected, digest


def expected_full_catalog(movies):
    """Expected source for this exact Logstash transformation; fail closed.

    No inference/runtime enrichment is assumed. Different source schemas or
    transformations require a review rather than silent projection away.
    """
    expected = {}
    forbidden = {"@version", "event", "log", "host", "path", "@timestamp", "user_score"}
    for movie in movies:
        if not isinstance(movie, dict) or forbidden.intersection(movie):
            raise RuntimeError("Catalog contains a field requiring transformation review.")
        date = movie.get("release_date")
        try:
            if not isinstance(date, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date):
                raise ValueError("invalid date")
            datetime.date.fromisoformat(date)
            doc_id = movie["id"]
            vote = movie["vote_average"]
            if isinstance(doc_id, bool) or not isinstance(doc_id, (int, str)) or not str(doc_id).strip():
                raise ValueError("invalid id")
            if isinstance(vote, bool) or not isinstance(vote, (int, float)):
                raise ValueError("invalid vote")
            document = dict(movie)
            document["id"] = str(doc_id)
            document["user_score"] = float(vote)
            document["@timestamp"] = date + "T00:00:00.000Z"
            # Reject non-finite data before expected comparisons are created.
            json.dumps(document, allow_nan=False)
        except (KeyError, ValueError, TypeError, OverflowError):
            raise RuntimeError("Catalog contains values requiring transformation review.") from None
        if document["id"] in expected:
            raise RuntimeError("Catalog has duplicate IDs.")
        expected[document["id"]] = document
    if not expected:
        raise RuntimeError("Catalog must not be empty.")
    return expected


def verify_full_catalog(fetch, expected, index=INDEX, batch_size=250):
    """Compare all expected _source fields through bounded disposable _mget calls.

    The preceding complete match-all search verifies no extra IDs. This pass
    must run on an isolated, quiescent index, not a concurrently modified one.
    Errors report counts, never document content.
    """
    if not isinstance(expected, dict) or not expected or type(batch_size) is not int or not 1 <= batch_size <= 500:
        raise ValueError("invalid full-catalog comparison")
    ids = list(expected)
    for offset in range(0, len(ids), batch_size):
        chunk = ids[offset:offset + batch_size]
        result = fetch(chunk)
        if not isinstance(result, dict) or not isinstance(result.get("docs"), list) or len(result["docs"]) != len(chunk):
            raise RuntimeError("Incomplete full-catalog response.")
        hits = []
        for item in result["docs"]:
            if not isinstance(item, dict) or item.get("found") is not True or "error" in item:
                raise RuntimeError("Missing or failed full-catalog response.")
            hits.append({"_index": item.get("_index"), "_id": item.get("_id"), "_source": item.get("_source")})
        comparison = compare_candidate({key: expected[key] for key in chunk}, hits, index)
        if not comparison["verified"]:
            raise RuntimeError(f"Full-catalog source comparison failed: {comparison}")


def contains_expected(actual, expected):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(key in actual and contains_expected(actual[key], value)
                                                for key, value in expected.items())
    return actual == expected


def verify_mapping(response, template):
    try:
        actual = response[INDEX]["mappings"]["properties"]
        expected = template["template"]["mappings"]["properties"]
    except (TypeError, KeyError):
        raise RuntimeError("Index or expected mapping is missing.") from None
    if not contains_expected(actual, expected):
        raise RuntimeError("Deployed mappings do not include the expected project template fields.")


def verify_catalog(response, expected):
    hits = complete_search_hits(response)
    result = compare_candidate(expected, hits, INDEX)
    if not result["verified"]:
        raise RuntimeError(f"Catalog IDs or selected fields differ from the source: {result}")
    return result


def verify_search(response, target_id):
    hits = complete_search_hits(response)
    if not any(hit.get("_index") == INDEX and hit.get("_id") == str(target_id) for hit in hits):
        raise RuntimeError("A representative title search did not return its expected movie.")


def valid_id(value):
    value = value.strip()
    if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise RuntimeError("Docker returned an unexpected resource ID; inspect the named resource manually.")
    return value


def status(resource_id):
    info = json.loads(local.run(["docker", "inspect", resource_id], capture_output=True, timeout=15).stdout)[0]
    return info["State"]


def wait_for_catalog(base, logstash_id, count, timeout=900):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = status(logstash_id)
        if not state.get("Running"):
            raise RuntimeError(f"Disposable Logstash stopped (status={state.get('Status')}, exit={state.get('ExitCode')}).")
        try:
            result = local.http_json(base + "/" + INDEX + "/_count")
            actual = result.get("count")
            if not isinstance(actual, int) or isinstance(actual, bool):
                raise RuntimeError("Elasticsearch returned an invalid document count.")
            if actual > count:
                raise RuntimeError("The disposable index contains more records than the source.")
            if actual == count:
                return
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
        time.sleep(5)
    raise RuntimeError("Timed out waiting for Logstash to index the complete catalog.")


def main():
    local.require_local_docker()
    version = local.run(["docker", "version", "--format", "{{.Server.Version}}"],
                        capture_output=True, timeout=15).stdout.strip()
    check_docker_version(version)
    suffix = uuid.uuid4().hex
    network_name = "elastiflix-catalog-test-" + suffix
    es_name = "elastiflix-catalog-es-" + suffix
    logstash_name = "elastiflix-catalog-logstash-" + suffix
    cluster_name = "elastiflix-catalog-" + suffix
    network_id = es_id = logstash_id = None
    try:
        with tempfile.TemporaryDirectory(prefix="elastiflix-catalog-test-") as temp:
            root = Path(temp)
            data_dir = root / "data"
            data_dir.mkdir()
            movies, expected, digest = prepare_dataset(DATASET, data_dir / "movies.ndjson")
            # Copy the pipeline and template verbatim; do not rewrite paths or target index.
            template_dir = root / "templates"
            template_dir.mkdir()
            shutil.copyfile(TEMPLATE, template_dir / "movies-template.json")
            with TEMPLATE.open(encoding="utf-8") as stream:
                template = json.load(stream)
            print(f"Catalog: {len(movies)} records; SHA-256 {digest}", flush=True)
            print(f"Pipeline SHA-256: {sha256_file(PIPELINE)}", flush=True)
            print(f"Template SHA-256: {sha256_file(TEMPLATE)}", flush=True)
            print("Creating dedicated local Docker network and Elasticsearch (images may download)...", flush=True)
            network_id = valid_id(local.run(["docker", "network", "create", "--driver", "bridge",
                "--label", "elastiflix.disposable-catalog-test=" + suffix, network_name],
                capture_output=True, timeout=30).stdout)
            es_id = valid_id(local.run(["docker", "run", "--detach", "--name", es_name,
                "--label", "elastiflix.disposable-catalog-test=" + suffix,
                "--network", network_id, "--publish", "127.0.0.1::9200", "--memory", "2g",
                "--env", "discovery.type=single-node", "--env", "xpack.security.enabled=false",
                "--env", "ES_JAVA_OPTS=-Xms512m -Xmx512m", "--env", "cluster.name=" + cluster_name,
                ES_IMAGE], capture_output=True, timeout=600).stdout)
            info = json.loads(local.run(["docker", "inspect", es_id], capture_output=True, timeout=15).stdout)[0]
            port = local.loopback_port(info["NetworkSettings"]["Ports"]["9200/tcp"])
            base = f"http://127.0.0.1:{port}"
            local.wait_ready(base, cluster_name)
            print("Starting disposable Logstash with the unmodified catalog pipeline...", flush=True)
            logstash_id = valid_id(local.run(["docker", "create", "--name", logstash_name,
                "--label", "elastiflix.disposable-catalog-test=" + suffix, "--network", network_id,
                "--memory", "1536m", "--env", "ES_HOST=http://" + es_name + ":9200",
                "--env", "PIPELINE_WORKERS=2", "--env", "LS_JAVA_OPTS=-Xms256m -Xmx512m", LOGSTASH_IMAGE,
                "logstash", "-f", "/usr/share/logstash/pipeline/movies.conf"],
                capture_output=True, timeout=600).stdout)
            for source, destination in ((data_dir, "/"), (template_dir, "/usr/share/logstash/"),
                                        (PIPELINE, "/usr/share/logstash/pipeline/movies.conf")):
                local.run(["docker", "cp", str(source), logstash_id + ":" + destination], timeout=120)
            local.run(["docker", "start", logstash_id], capture_output=True, timeout=60)
            print("Waiting up to 15 minutes for all catalog records...", flush=True)
            wait_for_catalog(base, logstash_id, len(expected))
            local.http_json(base + "/" + INDEX + "/_refresh", method="POST")
            verify_mapping(local.http_json(base + "/" + INDEX + "/_mapping"), template)
            result = local.http_json(base + "/" + INDEX + "/_search?allow_partial_search_results=false",
                method="POST", data={"size": len(expected), "track_total_hits": True,
                    "_source": ["id", "title", "vote_average", "user_score"], "query": {"match_all": {}}})
            verify_catalog(result, expected)
            full_expected = expected_full_catalog(movies)
            verify_full_catalog(lambda ids: local.http_json(base + "/" + INDEX + "/_mget", method="POST",
                data={"ids": ids}), full_expected)
            for movie in movies[:3]:
                response = local.http_json(base + "/" + INDEX + "/_search?allow_partial_search_results=false",
                    method="POST", data={"size": 100, "track_total_hits": True,
                        "_source": ["id", "title"], "query": {"match_phrase": {"title": movie["title"]}}})
                verify_search(response, movie["id"])
            print(f"PASS: {len(expected)} catalog IDs and full expected source documents, project mappings, and 3 title searches.")
            print("Local rebuild only: no live-index parity, AWS, inference, app-level search, cutover or zero-downtime claim.")
    except Exception:
        if logstash_id:
            logs = subprocess.run(["docker", "logs", "--tail", "40", logstash_id], capture_output=True, text=True)
            print("Last lines from the disposable Logstash container:", file=sys.stderr)
            print((logs.stdout + logs.stderr)[-8000:], file=sys.stderr)
        raise
    finally:
        active_error = sys.exc_info()[0] is not None
        failures = []
        for resource_id, name in ((logstash_id, logstash_name), (es_id, es_name)):
            if resource_id:
                result = subprocess.run(["docker", "rm", "-f", resource_id], capture_output=True, text=True)
                if result.returncode:
                    failures.append(name)
                    print(f"Cleanup failed; inspect the specific test container {name} manually.", file=sys.stderr)
        if network_id:
            result = subprocess.run(["docker", "network", "rm", network_id], capture_output=True, text=True)
            if result.returncode:
                failures.append(network_name)
                print(f"Cleanup failed; inspect the specific test network {network_name} manually.", file=sys.stderr)
        if not (network_id and es_id and logstash_id):
            print("If Docker created a resource but returned no ID, inspect only these names:",
                  network_name, es_name, logstash_name, file=sys.stderr)
        if failures and not active_error:
            raise RuntimeError("Disposable test resource cleanup failed.")
        if not failures and network_id:
            print("Removed only the disposable test resources.")


if __name__ == "__main__":
    try:
        main()
    except (subprocess.SubprocessError, RuntimeError, OSError, ValueError, KeyError) as error:
        print(f"Catalog test did not complete: {error}", file=sys.stderr)
        sys.exit(1)
