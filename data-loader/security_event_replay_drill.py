"""Combined disposable ES/RabbitMQ replay drill with in-memory archive/markers.

The parent owns the disposable ES network and credentials. This helper creates
and removes only its own labeled broker container; it never connects to AWS.
"""
import json
import re
import secrets
import subprocess
from pathlib import Path
import security_event_index_drill as event_index

ROOT = Path(__file__).resolve().parent.parent
LABEL = "elastiflix.disposable-security-test"


def run(drill, cert, es_port, network, suffix, base, context, admin_auth):
    if not re.fullmatch(r"[0-9a-f]{32}", suffix):
        raise RuntimeError("Invalid disposable replay suffix.")
    index, api_key = event_index.prepare(drill, es_port, suffix, base, context, admin_auth)
    name = "elastiflix-security-replay-broker-" + suffix
    user, password = "test_" + suffix, secrets.token_hex(32)
    cid = None
    print("Disposable replay broker: " + name, flush=True)
    try:
        cid = drill.identifier(drill.docker(["create", "--name", name, "--label", LABEL + "=" + suffix,
            "--network", network, "--publish", "127.0.0.1::5672", "--env", "RABBITMQ_DEFAULT_USER=" + user,
            "--env", "RABBITMQ_DEFAULT_PASS=" + password, "rabbitmq:4.1"], 600))
        drill.docker(["start", cid])
        info = json.loads(drill.docker(["inspect", cid], 15))[0]
        if info.get("Id") != cid or info.get("Name") != "/" + name or info.get("Config", {}).get("Labels", {}).get(LABEL) != suffix:
            raise RuntimeError("Disposable replay broker identity mismatch.")
        port = drill.local.loopback_port(info["NetworkSettings"]["Ports"]["5672/tcp"])
        config = json.dumps({"esPort": es_port, "apiKey": api_key, "ca": cert.decode("ascii"), "index": index,
                             "rabbitPort": port, "username": user, "password": password})
        try:
            result = subprocess.run(["node", str(ROOT / "backend/test-support/event-replay-stack-local-drill.js")],
                input=config, capture_output=True, text=True, timeout=180, cwd=ROOT / "backend")
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError("Disposable replay client failed or timed out.") from None
        if result.returncode:
            raise RuntimeError("Disposable replay client failed; credentials and raw errors suppressed.")
        event_index.verify_count(drill, index, base, context, admin_auth, 1)
        print(result.stdout.strip(), flush=True)
        print("LIMITS: archive and replay markers are in-memory; no AWS, crash, cluster teardown or 30-day retention validation.", flush=True)
    finally:
        if cid:
            try:
                actual = drill.docker(["inspect", "--format", '{{ index .Config.Labels "' + LABEL + '" }}', cid], 15)
                if actual != suffix:
                    raise RuntimeError("Disposable replay broker label mismatch.")
                drill.docker(["rm", "--force", cid], 60)
                print("Removed disposable replay broker.", flush=True)
            except RuntimeError:
                raise RuntimeError("Replay broker cleanup failed; manually inspect printed disposable name.") from None
