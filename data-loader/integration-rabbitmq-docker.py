#!/usr/bin/env python3
"""Disposable localhost RabbitMQ confirm drill; never targets a live cluster.

Requires Docker Desktop, Python 3, Node and backend npm ci. Pulls rabbitmq:4.1.
Creates one uniquely named container with a random test user and loopback-only
port. Cleans up only its own verified container ID; never uses existing queues.
"""
import importlib.util
import json
import secrets
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("loader_harness", ROOT / "data-loader/integration-loader-docker.py")
local = importlib.util.module_from_spec(spec)
spec.loader.exec_module(local)
spec = importlib.util.spec_from_file_location("catalog_harness", ROOT / "data-loader/integration-catalog-docker.py")
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)
IMAGE = "rabbitmq:4.1"
LABEL = "elastiflix.disposable-rabbitmq-test"


def docker(args, timeout=60):
    try:
        result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Docker command failed; inspect the printed disposable resource name if needed.") from None
    return result.stdout.strip()


def validate_id(cid):
    if len(cid) != 64 or any(c not in "0123456789abcdef" for c in cid):
        raise RuntimeError("Unexpected container ID; manual inspection required.")
    return cid


def main():
    local.require_local_docker()
    catalog.check_docker_version(docker(["version", "--format", "{{.Server.Version}}"], 15))
    if not (ROOT / "backend/node_modules/amqplib").is_dir():
        raise RuntimeError("Run npm ci in backend before starting the drill.")
    suffix = uuid.uuid4().hex
    name = "elastiflix-rabbitmq-drill-" + suffix
    user, password = "test_" + suffix, secrets.token_hex(32)
    network_name = name + "-net"
    cid = network = None
    print("Disposable resources: " + name + ", " + network_name, flush=True)
    try:
        network = validate_id(docker(["network", "create", "--driver", "bridge", "--label", LABEL + "=" + suffix, network_name]))
        cid = validate_id(docker(["create", "--name", name, "--label", LABEL + "=" + suffix, "--network", network,
            "--publish", "127.0.0.1::5672", "--env", "RABBITMQ_DEFAULT_USER=" + user,
            "--env", "RABBITMQ_DEFAULT_PASS=" + password, IMAGE], 600))
        docker(["start", cid])
        def verified_port():
            info = json.loads(docker(["inspect", cid], 15))[0]
            if info.get("Id") != cid or info.get("Name") != "/" + name or info.get("Config", {}).get("Labels", {}).get(LABEL) != suffix:
                raise RuntimeError("Disposable container identity mismatch; refusing to run.")
            return local.loopback_port(info["NetworkSettings"]["Ports"]["5672/tcp"])

        def node_phase(phase):
            config = json.dumps({"port": verified_port(), "username": user, "password": password, "phase": phase})
            try:
                result = subprocess.run(["node", str(ROOT / "backend/test-support/rabbitmq-local-drill.js")],
                    input=config, capture_output=True, text=True, timeout=160, cwd=ROOT / "backend")
            except (OSError, subprocess.SubprocessError):
                raise RuntimeError("Node drill failed to execute or timed out.") from None
            if result.returncode != 0:
                raise RuntimeError("Node drill failed; credentials and raw errors are intentionally suppressed.")
            print(result.stdout.strip(), flush=True)

        node_phase("before")
        # Verify identity immediately before restarting only this created container.
        verified_port()
        print("Restarting the disposable broker container...", flush=True)
        docker(["restart", cid], 90)
        node_phase("after")
        print("Synthetic local broker only; no crash, cluster, 30-day retention, teardown/recreation or AWS validation.", flush=True)
    finally:
        failures = []
        if cid:
            try:
                actual = docker(["inspect", "--format", '{{ index .Config.Labels "' + LABEL + '" }}', cid], 15)
                if actual != suffix:
                    raise RuntimeError("Disposable container label mismatch; refusing cleanup.")
                docker(["rm", "--force", cid], 60)
            except RuntimeError:
                failures.append("container")
        if network:
            try:
                actual = docker(["network", "inspect", "--format", '{{ index .Labels "' + LABEL + '" }}', network], 15)
                if actual != suffix:
                    raise RuntimeError("Disposable network label mismatch; refusing cleanup.")
                docker(["network", "rm", network], 60)
            except RuntimeError:
                failures.append("network")
        if failures:
            raise RuntimeError("CLEANUP FAILED: inspect printed disposable resources manually: " + ", ".join(failures))
        print("Removed created disposable resources.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, KeyError, ValueError, IndexError) as error:
        print("FAIL: " + str(error), file=sys.stderr)
        sys.exit(1)
