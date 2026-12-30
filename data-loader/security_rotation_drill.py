"""Disposable single-node TLS trust-overlap, certificate swap and rollback.

This is NOT a production CA rotation procedure. It runs only within the parent
local Docker drill against its labeled, synthetic Elasticsearch container.
"""
import json
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "docker.elastic.co/elasticsearch/elasticsearch:9.1.0"
CONFIG_DIR = "/usr/share/elasticsearch/config/security-certs"


def verify_owned(drill, container, suffix):
    drill.identifier(container)
    if not re.fullmatch(r"[0-9a-f]{32}", suffix):
        raise RuntimeError("Invalid disposable test suffix.")
    value = drill.docker(["inspect", "--format", '{{ index .Config.Labels "elastiflix.disposable-security-test" }}', container], 15)
    if value != suffix:
        raise RuntimeError("Container is not labeled for this disposable test; refusing rotation.")


def wait_for_node(drill, container, cluster, ca, auth):
    info = json.loads(drill.docker(["inspect", container], 15))[0]
    port = drill.local.loopback_port(info["NetworkSettings"]["Ports"]["9200/tcp"])
    base = f"https://127.0.0.1:{port}"
    deadline = time.monotonic() + 180
    while True:
        try:
            status, identity = drill.request(base + "/", ca, authorization=auth)
            if status == 200:
                if identity.get("cluster_name") != cluster:
                    raise RuntimeError("Unexpected cluster identity after restart; refusing rotation.")
                doc_status, document = drill.request(base + "/synthetic-movies/_doc/1", ca, authorization=auth)
                if doc_status == 200:
                    if document.get("_source", {}).get("title") != "Synthetic One":
                        raise RuntimeError("Synthetic movie changed during certificate rotation.")
                    return base, port
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        if drill.docker(["inspect", "--format", "{{.State.Running}}", container], 15) != "true":
            raise RuntimeError("Disposable Elasticsearch exited during certificate rotation.")
        if time.monotonic() >= deadline:
            raise RuntimeError("Disposable Elasticsearch or its synthetic document was not ready within 180 seconds.")
        time.sleep(2)


def check_search_ui(port, certificate_bundle, api_key):
    payload = json.dumps({"port": port, "ca": certificate_bundle.decode("ascii"), "apiKey": api_key})
    try:
        result = subprocess.run(["node", str(ROOT / "backend/scripts/dockerElasticsearchClient.mjs")], input=payload,
                                capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Synthetic backend search failed during certificate rotation.") from None
    if "PASS: actual Search UI connector" not in result.stdout:
        raise RuntimeError("Synthetic backend search did not report success during certificate rotation.")


def swap_certificates(drill, container, suffix, directory):
    """Stop only this test's labeled container and copy its synthetic files."""
    verify_owned(drill, container, suffix)
    drill.docker(["stop", "--time", "30", container], 60)
    for filename in ("http.crt", "http.key"):
        drill.docker(["cp", str(Path(directory) / filename), container + ":" + CONFIG_DIR + "/" + filename], 60)
    drill.docker(["start", container], 60)


def run(drill, temp, original_cert, container, cluster, suffix, label, auth, api_key):
    """Exercise only self-signed synthetic leaf trust on one disposable node."""
    verify_owned(drill, container, suffix)
    generator_name = "elastiflix-security-rotation-cert-" + suffix
    print("Additional disposable rotation resource: " + generator_name, flush=True)
    generator = None
    try:
        generator = drill.identifier(drill.docker(["create", "--name", generator_name, "--label", label, "--network", "none",
            "--entrypoint", "/usr/share/elasticsearch/bin/elasticsearch-certutil", IMAGE,
            "cert", "--self-signed", "--pem", "--name", "rotation-es", "--ip", "127.0.0.1", "--dns", "elasticsearch",
            "--days", "2", "--out", "/tmp/rotation.zip"], 600))
        drill.docker(["start", "-a", generator], 180)
        archive_path = Path(temp) / "rotation.zip"
        drill.docker(["cp", generator + ":/tmp/rotation.zip", str(archive_path)], 60)
        with zipfile.ZipFile(archive_path) as archive:
            new_cert = archive.read("rotation-es/rotation-es.crt")
            new_key = archive.read("rotation-es/rotation-es.key")
        if new_cert == original_cert:
            raise RuntimeError("Rotation certificate must differ from the original.")
        rotation_dir = Path(temp) / "rotation-certificate"
        rotation_dir.mkdir()
        (rotation_dir / "http.crt").write_bytes(new_cert)
        (rotation_dir / "http.key").write_bytes(new_key)
        (rotation_dir / "http.key").chmod(0o644)
        old_dir = Path(temp) / "security-certs"
        # These are generated by the parent for the verified container.
        if (old_dir / "http.crt").read_bytes() != original_cert or not (old_dir / "http.key").is_file():
            raise RuntimeError("Original synthetic certificate backup is missing or inconsistent.")
        old_ca = ssl.create_default_context(cadata=original_cert.decode("ascii"))
        new_ca = ssl.create_default_context(cadata=new_cert.decode("ascii"))
        overlap_bundle = original_cert + b"\n" + new_cert
        overlap_ca = ssl.create_default_context(cadata=overlap_bundle.decode("ascii"))

        # First establish identity and trust, before touching any container.
        base, _ = wait_for_node(drill, container, cluster, overlap_ca, auth)
        drill.expect_status(drill.request(base + "/", old_ca, authorization=auth)[0], 200, "Original certificate trust")
        drill.expect_tls_failure(base + "/", new_ca)
        print("PASS: original synthetic certificate trusted by old and overlap bundles; new-only trust rejected.", flush=True)

        print("Restarting the disposable Elasticsearch node with a new synthetic certificate...", flush=True)
        swap_certificates(drill, container, suffix, rotation_dir)
        base, port = wait_for_node(drill, container, cluster, overlap_ca, auth)
        drill.expect_status(drill.request(base + "/", new_ca, authorization=auth)[0], 200, "Replacement certificate trust")
        drill.expect_tls_failure(base + "/", old_ca)
        check_search_ui(port, overlap_bundle, api_key)
        print("PASS: replacement certificate works with new/overlap trust; old-only trust fails and synthetic backend search succeeds.", flush=True)

        print("Rolling back the disposable Elasticsearch node to its original synthetic certificate...", flush=True)
        swap_certificates(drill, container, suffix, old_dir)
        base, port = wait_for_node(drill, container, cluster, overlap_ca, auth)
        drill.expect_status(drill.request(base + "/", old_ca, authorization=auth)[0], 200, "Rollback certificate trust")
        drill.expect_tls_failure(base + "/", new_ca)
        check_search_ui(port, original_cert, api_key)
        print("PASS: original certificate restored; old/overlap trust and synthetic backend search succeed; new-only trust fails.", flush=True)
        print("LIMITS: single-node restart and self-signed test leaf trust; not multi-node CA rotation, Kubernetes Secrets, Kibana/Logstash rollout, zero downtime or AWS.", flush=True)
    finally:
        if generator:
            try:
                result = subprocess.run(["docker", "rm", "-f", generator], capture_output=True, text=True, timeout=60)
                failed = result.returncode != 0
            except (OSError, subprocess.SubprocessError):
                failed = True
            if failed:
                print("Cleanup failed; inspect only disposable rotation container: " + generator_name, file=sys.stderr)
                if sys.exc_info()[0] is None:
                    raise RuntimeError("Disposable rotation-test cleanup incomplete.")
