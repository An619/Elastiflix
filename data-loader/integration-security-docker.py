#!/usr/bin/env python3
"""Disposable, local-only Elasticsearch TLS/auth drill; no AWS or existing data.

Downloads the Elastic 9.1 image, generates a synthetic self-signed certificate
and random bootstrap credential, creates uniquely named Docker resources, and
removes only those resources. Requires Docker Desktop, Python 3 and Node with
backend npm dependencies installed. This is NOT a Kubernetes/production test.
"""
import base64
import importlib.util
import ipaddress
import json
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "docker.elastic.co/elasticsearch/elasticsearch:9.1.0"
spec = importlib.util.spec_from_file_location("loader_harness", ROOT / "data-loader/integration-loader-docker.py")
local = importlib.util.module_from_spec(spec)
spec.loader.exec_module(local)
spec = importlib.util.spec_from_file_location("catalog_harness", ROOT / "data-loader/integration-catalog-docker.py")
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)


def docker(args, timeout=60):
    try:
        result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=True)
    except (subprocess.SubprocessError, OSError):
        # Avoid printing command lines, which can contain synthetic credentials.
        raise RuntimeError("Docker command failed; inspect the uniquely named test resources if needed.") from None
    return result.stdout.strip()


def identifier(value):
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise RuntimeError("Unexpected Docker resource ID; inspect named test resources manually.")
    return value


def request(url, context, method="GET", payload=None, authorization=None):
    headers = {"Content-Type": "application/json"}
    if authorization:
        headers["Authorization"] = authorization
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=5) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        return status, None


def expect_status(actual, expected, description):
    if actual != expected:
        raise RuntimeError(f"{description}: expected HTTP {expected}, got {actual}.")


def expect_tls_failure(url, context):
    try:
        request(url, context)
    except urllib.error.URLError as error:
        if isinstance(error.reason, ssl.SSLCertVerificationError):
            return
    raise RuntimeError("Expected TLS certificate verification to fail.")


def main(with_clients=False, negative_clients=False, with_rotation=False, with_backend=False, with_loader=False, with_probe=False, with_pipelines=False, with_stack=False, with_event_index=False, with_event_replay=False):
    if sum(bool(value) for value in (with_clients, with_rotation, with_backend, with_loader, with_probe, with_pipelines, with_stack, with_event_index, with_event_replay)) > 1:
        raise RuntimeError("Run client, rotation, backend, loader, probe, pipeline, stack, event-index and event-replay drills separately.")
    if negative_clients and not with_clients:
        raise RuntimeError("Negative client checks require the positive client drill.")
    local.require_local_docker()
    catalog.check_docker_version(docker(["version", "--format", "{{.Server.Version}}"], 15))
    if not (ROOT / "backend/node_modules/@elastic/search-ui-elasticsearch-connector").is_dir():
        raise RuntimeError("Install backend dependencies with npm ci before running this test.")
    addresses = socket.getaddrinfo("localhost", None, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_loopback for item in addresses):
        raise RuntimeError("localhost must resolve only to loopback addresses for this test.")
    suffix = uuid.uuid4().hex
    generator_name, es_name, net_name = ("elastiflix-security-" + part + "-" + suffix for part in ("cert", "es", "net"))
    label = "elastiflix.disposable-security-test=" + suffix
    generator = es = network = None
    print(f"Disposable test resource names: {generator_name}, {es_name}, {net_name}", flush=True)
    cleanup_failures = []
    try:
        with tempfile.TemporaryDirectory(prefix="elastiflix-security-test-") as directory:
            temp = Path(directory)
            print("Creating temporary synthetic certificate (image download may take time)...", flush=True)
            generator = identifier(docker(["create", "--name", generator_name, "--label", label, "--network", "none",
                "--entrypoint", "/usr/share/elasticsearch/bin/elasticsearch-certutil", IMAGE,
                "cert", "--self-signed", "--pem", "--name", "synthetic-es", "--ip", "127.0.0.1", "--dns", "elasticsearch",
                "--days", "2", "--out", "/tmp/security-test.zip"], 600))
            docker(["start", "-a", generator], 180)
            docker(["cp", generator + ":/tmp/security-test.zip", str(temp / "certs.zip")])
            with zipfile.ZipFile(temp / "certs.zip") as archive:
                cert = archive.read("synthetic-es/synthetic-es.crt")
                key = archive.read("synthetic-es/synthetic-es.key")
            certdir = temp / "security-certs"
            certdir.mkdir()
            (certdir / "http.crt").write_bytes(cert)
            (certdir / "http.key").write_bytes(key)
            # Synthetic key only. Docker cp may otherwise retain a host-only mode
            # that prevents the container's non-root Elasticsearch user reading it.
            (certdir / "http.key").chmod(0o644)
            password = secrets.token_urlsafe(24)
            cluster = "elastiflix-security-" + suffix
            network = identifier(docker(["network", "create", "--driver", "bridge", "--label", label, net_name]))
            print("Starting disposable authenticated HTTPS Elasticsearch on loopback...", flush=True)
            es = identifier(docker(["create", "--name", es_name, "--label", label, "--network", network, "--network-alias", "elasticsearch",
                "--publish", "127.0.0.1::9200", "--memory", "2g", "--env", "discovery.type=single-node",
                "--env", "cluster.name=" + cluster, "--env", "ES_JAVA_OPTS=-Xms512m -Xmx512m",
                "--env", "ELASTIC_PASSWORD=" + password, "--env", "xpack.security.enabled=true",
                "--env", "xpack.security.http.ssl.enabled=true", "--env", "xpack.security.http.ssl.key=security-certs/http.key",
                "--env", "xpack.security.http.ssl.certificate=security-certs/http.crt",
                "--env", "xpack.security.transport.ssl.enabled=true", "--env", "xpack.security.transport.ssl.verification_mode=full",
                "--env", "xpack.security.transport.ssl.key=security-certs/http.key",
                "--env", "xpack.security.transport.ssl.certificate=security-certs/http.crt",
                "--env", "xpack.security.transport.ssl.certificate_authorities=security-certs/http.crt", IMAGE], 600))
            docker(["cp", str(certdir), es + ":/usr/share/elasticsearch/config/"], 60)
            docker(["start", es], 60)
            info = json.loads(docker(["inspect", es], 15))[0]
            port = local.loopback_port(info["NetworkSettings"]["Ports"]["9200/tcp"])
            base = f"https://127.0.0.1:{port}"
            context = ssl.create_default_context(cadata=cert.decode("ascii"))
            auth = "Basic " + base64.b64encode(("elastic:" + password).encode()).decode()
            deadline = time.monotonic() + 180
            while True:
                try:
                    status, identity = request(base + "/", context, authorization=auth)
                    if status == 200:
                        if identity.get("cluster_name") != cluster:
                            raise RuntimeError("Unexpected cluster identity; refusing to continue.")
                        break
                except (urllib.error.URLError, TimeoutError, OSError):
                    pass
                if time.monotonic() >= deadline:
                    raise RuntimeError("Disposable Elasticsearch did not become ready within 180 seconds.")
                time.sleep(2)
            expect_status(request(base + "/", context)[0], 401, "Anonymous access")
            expect_status(request(base + "/", context, authorization="Basic invalid")[0], 401, "Invalid credentials")
            expect_tls_failure(base + "/", ssl.create_default_context())
            expect_tls_failure(f"https://localhost:{port}/", context)
            print("PASS: anonymous and invalid credentials denied; wrong CA and hostname rejected.", flush=True)
            expect_status(request(base + "/synthetic-movies/_doc/1?refresh=true", context, "PUT",
                                  {"title": "Synthetic One"}, auth)[0], 201, "Create synthetic document")
            role = {"name": "synthetic-read-only", "role_descriptors": {"read_movies": {
                "cluster": [], "indices": [{"names": ["synthetic-movies"], "privileges": ["read", "view_index_metadata"]}]}}}
            status, first = request(base + "/_security/api_key", context, "POST", role, auth)
            expect_status(status, 200, "Create synthetic reader key")
            first_auth = "ApiKey " + first["encoded"]
            expect_status(request(base + "/synthetic-movies/_search", context, "POST", {"query": {"match_all": {}}}, first_auth)[0], 200, "Authorized read")
            expect_status(request(base + "/synthetic-movies/_doc/2", context, "PUT", {"title": "forbidden"}, first_auth)[0], 403, "Reader write")
            expect_status(request(base + "/_security/user", context, authorization=first_auth)[0], 403, "Reader security administration")
            test_input = json.dumps({"port": port, "ca": cert.decode("ascii"), "apiKey": first["encoded"]})
            result = subprocess.run(["node", str(ROOT / "backend/scripts/dockerElasticsearchClient.mjs")],
                                    input=test_input, capture_output=True, text=True, timeout=30)
            if result.returncode:
                raise RuntimeError("Backend Search UI integration failed; no credential or request details printed.")
            print(result.stdout.strip(), flush=True)
            status, second = request(base + "/_security/api_key", context, "POST", role, auth)
            expect_status(status, 200, "Create replacement reader key")
            second_auth = "ApiKey " + second["encoded"]
            expect_status(request(base + "/synthetic-movies/_search", context, "POST", {"query": {"match_all": {}}}, second_auth)[0], 200, "Replacement key")
            status, invalidation = request(base + "/_security/api_key", context, "DELETE", {"ids": [first["id"]]}, auth)
            expect_status(status, 200, "Invalidate old reader key")
            if first["id"] not in invalidation.get("invalidated_api_keys", []):
                raise RuntimeError("Old test key was not reported invalidated.")
            expect_status(request(base + "/synthetic-movies/_search", context, "POST", {"query": {"match_all": {}}}, first_auth)[0], 401, "Old invalidated key")
            expect_status(request(base + "/synthetic-movies/_search", context, "POST", {"query": {"match_all": {}}}, second_auth)[0], 200, "Replacement key after invalidation")
            print("PASS: scoped reader, denied write/admin, and synthetic API-key overlap/rotation.")
            if with_event_replay:
                from types import SimpleNamespace
                from security_event_replay_drill import run as run_event_replay
                adapter = SimpleNamespace(docker=docker, identifier=identifier, local=local, request=request, expect_status=expect_status)
                run_event_replay(adapter, cert, port, network, suffix, base, context, auth)
            elif with_event_index:
                from types import SimpleNamespace
                from security_event_index_drill import run as run_event_index
                adapter = SimpleNamespace(request=request, expect_status=expect_status)
                run_event_index(adapter, cert, port, suffix, base, context, auth)
            elif with_stack:
                from types import SimpleNamespace
                from security_stack_drill import run as run_stack
                adapter = SimpleNamespace(docker=docker, identifier=identifier, local=local,
                                          request=request, expect_status=expect_status)
                run_stack(adapter, temp, cert, network, suffix, label, base, context, auth)
            elif with_pipelines:
                from types import SimpleNamespace
                from security_pipeline_drill import run as run_pipelines
                adapter = SimpleNamespace(docker=docker, identifier=identifier, request=request, expect_status=expect_status)
                run_pipelines(adapter, temp, cert, network, suffix, label, base, context, auth)
            elif with_probe:
                from types import SimpleNamespace
                from security_probe_drill import run as run_probe
                adapter = SimpleNamespace(docker=docker, identifier=identifier, request=request,
                                          expect_status=expect_status, expect_tls_failure=expect_tls_failure)
                run_probe(adapter, temp, cert, es, suffix, label, base, context, auth)
            elif with_loader:
                from types import SimpleNamespace
                from security_loader_drill import run as run_loader
                adapter = SimpleNamespace(docker=docker, identifier=identifier, request=request, expect_status=expect_status)
                run_loader(adapter, temp, cert, network, suffix, label, base, context, auth, first["encoded"])
            elif with_backend:
                from types import SimpleNamespace
                from security_backend_drill import run as run_backend
                adapter = SimpleNamespace(docker=docker, identifier=identifier, local=local, expect_status=expect_status)
                run_backend(adapter, temp, cert, network, suffix, label, second["encoded"], first["encoded"])
            elif with_rotation:
                from types import SimpleNamespace
                from security_rotation_drill import run as run_rotation
                adapter = SimpleNamespace(docker=docker, identifier=identifier, local=local, request=request,
                                          expect_status=expect_status, expect_tls_failure=expect_tls_failure)
                run_rotation(adapter, temp, cert, es, cluster, suffix, label, auth, second["encoded"])
            elif with_clients:
                from types import SimpleNamespace
                from security_client_drill import run as run_clients
                adapter = SimpleNamespace(docker=docker, identifier=identifier, local=local, request=request, expect_status=expect_status)
                run_clients(adapter, temp, cert, network, suffix, label, base, context, auth, negative_clients=negative_clients)
            else:
                print("LIMITS: single node only; not Kibana, Logstash, Kubernetes, AWS, CA rotation, ingress or production.")
    finally:
        for resource_id, name in ((es, es_name), (generator, generator_name)):
            if resource_id:
                result = subprocess.run(["docker", "rm", "-f", resource_id], capture_output=True, text=True)
                if result.returncode:
                    cleanup_failures.append(name)
        if network:
            result = subprocess.run(["docker", "network", "rm", network], capture_output=True, text=True)
            if result.returncode:
                cleanup_failures.append(net_name)
        if cleanup_failures:
            print("Cleanup failed; manually inspect these disposable test resources: " + ", ".join(cleanup_failures), file=sys.stderr)
            if sys.exc_info()[0] is None:
                raise RuntimeError("Disposable test cleanup incomplete.")


if __name__ == "__main__":
    try:
        if sys.argv[1:] not in ([], ["--clients"], ["--negative-clients"], ["--rotation"], ["--backend"], ["--loader"], ["--probe"], ["--pipelines"], ["--stack"], ["--event-index"], ["--event-replay"]):
            raise RuntimeError("Usage: python data-loader/integration-security-docker.py [--clients | --negative-clients | --rotation | --backend | --loader | --probe | --pipelines | --stack | --event-index | --event-replay]")
        main(with_clients=sys.argv[1:] in (["--clients"], ["--negative-clients"]),
             negative_clients=sys.argv[1:] == ["--negative-clients"], with_rotation=sys.argv[1:] == ["--rotation"],
             with_backend=sys.argv[1:] == ["--backend"], with_loader=sys.argv[1:] == ["--loader"], with_probe=sys.argv[1:] == ["--probe"],
             with_pipelines=sys.argv[1:] == ["--pipelines"], with_stack=sys.argv[1:] == ["--stack"],
             with_event_index=sys.argv[1:] == ["--event-index"], with_event_replay=sys.argv[1:] == ["--event-replay"])
    except Exception as error:
        print(f"SECURITY DRILL FAILED: {error}", file=sys.stderr)
        sys.exit(1)
