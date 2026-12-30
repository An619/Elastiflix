"""Candidate readiness probe test on the parent's disposable Elasticsearch only."""
import json
import re
import ssl
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "docker.elastic.co/elasticsearch/elasticsearch:9.1.0"
PROBE = "/usr/share/elasticsearch/config/probe"



def diagnostic(es):
    # Inspect only fixed flags and never emit raw Docker output, headers,
    # response content, URLs or error messages. The server and keys are
    # synthetic and the container was label-verified above.
    args = ["docker", "exec", es, "curl", "-q", "--silent", "--noproxy", "*", "--proto", "=https",
            "--connect-timeout", "1", "--max-time", "3", "--max-filesize", "16384",
            "--cacert", PROBE + "/ca.crt", "--header", "@" + PROBE + "/authorization",
            "--write-out", "\n%{http_code}",
            "https://127.0.0.1:9200/_cluster/health?wait_for_status=yellow&timeout=1s&filter_path=status,timed_out"]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=15, check=False)
        body, sep, code = result.stdout.rpartition("\n")
        code = code if sep and code.isascii() and code.isdigit() and len(code) == 3 else "unknown"
        try:
            parsed = json.loads(body)
            healthy = isinstance(parsed, dict) and parsed.get("status") in ("green", "yellow") and parsed.get("timed_out") is False
            fields = isinstance(parsed, dict) and set(parsed) == {"status", "timed_out"}
        except (ValueError, TypeError):
            healthy = fields = False
        print("Probe diagnostic: curl_exit=" + str(result.returncode) + ", http=" + code +
              ", expected_fields=" + ("yes" if fields else "no") +
              ", healthy=" + ("yes" if healthy else "no"), flush=True)
    except (OSError, subprocess.SubprocessError):
        print("Probe diagnostic: unavailable", flush=True)

def run(drill, temp, cert, es, suffix, label, base, context, auth):
    if not re.fullmatch(r"[0-9a-f]{32}", suffix) or label != "elastiflix.disposable-security-test=" + suffix:
        raise RuntimeError("Invalid disposable probe test identity.")
    actual = drill.docker(["inspect", "--format", '{{ index .Config.Labels "elastiflix.disposable-security-test" }}', es], 15)
    if actual != suffix:
        raise RuntimeError("Refusing probe test against an unlabeled Elasticsearch container.")
    script = ROOT / "scripts/elasticsearch-secure-readiness.sh"
    try:
        check = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "scripts/elasticsearch-secure-readiness.sh"],
                               cwd=ROOT, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Unable to inspect probe test input.") from None
    if check.returncode or script.is_symlink() or not script.is_file():
        raise RuntimeError("Probe test input differs from HEAD or is a symbolic link.")
    generator_name = "elastiflix-security-probe-cert-" + suffix
    print("Disposable probe certificate generator: " + generator_name, flush=True)
    generator = None
    try:
        role = {"name": "synthetic-probe", "role_descriptors": {"probe": {"cluster": ["monitor"], "indices": []}}}
        status, good_key = drill.request(base + "/_security/api_key", context, "POST", role, auth)
        drill.expect_status(status, 200, "Create synthetic probe key")
        status, old_key = drill.request(base + "/_security/api_key", context, "POST", role, auth)
        drill.expect_status(status, 200, "Create revoked synthetic probe key")
        status, invalidation = drill.request(base + "/_security/api_key", context, "DELETE", {"ids": [old_key["id"]]}, auth)
        drill.expect_status(status, 200, "Revoke synthetic probe key")
        if old_key["id"] not in invalidation.get("invalidated_api_keys", []):
            raise RuntimeError("Synthetic probe key was not invalidated.")
        probe_auth = "ApiKey " + good_key["encoded"]
        drill.expect_status(drill.request(base + "/synthetic-movies/_search", context, "POST", {"query": {"match_all": {}}}, probe_auth)[0], 403,
                            "Probe identity index read")
        drill.expect_status(drill.request(base + "/_security/user", context, authorization=probe_auth)[0], 403,
                            "Probe identity security administration")
        generator = drill.identifier(drill.docker(["create", "--name", generator_name, "--label", label, "--network", "none",
            "--entrypoint", "/usr/share/elasticsearch/bin/elasticsearch-certutil", IMAGE,
            "cert", "--self-signed", "--pem", "--name", "wrong-ca", "--days", "2", "--out", "/tmp/wrong.zip"], 600))
        drill.docker(["start", "-a", generator], 180)
        archive = Path(temp) / "probe-wrong-ca.zip"
        drill.docker(["cp", generator + ":/tmp/wrong.zip", str(archive)], 60)
        with zipfile.ZipFile(archive) as zip_file:
            wrong_ca = zip_file.read("wrong-ca/wrong-ca.crt")
        if wrong_ca == cert:
            raise RuntimeError("Synthetic wrong CA matches the server certificate.")
        drill.docker(["rm", "-f", generator], 60)
        generator = None
        folder = Path(temp) / "probe"
        folder.mkdir()
        # Windows Python translates newlines in write_text() to CRLF. The
        # Linux probe intentionally rejects CR in headers; emit LF explicitly.
        source = script.read_bytes().replace(b"\r\n", b"\n")
        if b"\r" in source:
            raise RuntimeError("Probe source has unexpected line endings.")
        (folder / "check.sh").write_bytes(source)
        (folder / "ca.crt").write_bytes(cert)
        def write_auth(key):
            (folder / "authorization").write_bytes(("Authorization: ApiKey " + key + "\n").encode("ascii"))
        write_auth(good_key["encoded"])
        for file in folder.iterdir():
            file.chmod(0o644)  # disposable synthetic material only
        drill.docker(["cp", str(folder), es + ":/usr/share/elasticsearch/config/"], 60)

        def probe(expect_ok, stage):
            try:
                result = subprocess.run(["docker", "exec", es, "bash", PROBE + "/check.sh"],
                                        capture_output=True, text=True, timeout=15, check=False)
            except (OSError, subprocess.SubprocessError):
                raise RuntimeError("Could not execute disposable readiness probe.") from None
            if result.stdout or result.stderr or (result.returncode == 0) != expect_ok:
                diagnostic(es)
                raise RuntimeError("Disposable readiness probe had an unexpected or non-silent outcome at " + stage + ".")
        probe(True, "initial readiness")
        print("PASS: authenticated readiness probe verified TLS and healthy cluster; its key could not read the index or administer security.", flush=True)
        write_auth(old_key["encoded"])
        drill.docker(["cp", str(folder / "authorization"), es + ":" + PROBE + "/authorization"], 60)
        probe(False, "revoked key")
        drill.expect_status(drill.request(base + "/_cluster/health", context, authorization="ApiKey " + old_key["encoded"])[0], 401,
                            "Revoked probe identity")
        write_auth(good_key["encoded"])
        drill.docker(["cp", str(folder / "authorization"), es + ":" + PROBE + "/authorization"], 60)
        probe(True, "restored key")
        drill.expect_tls_failure(base + "/", ssl.create_default_context(cadata=wrong_ca.decode("ascii")))
        (folder / "ca.crt").write_bytes(wrong_ca)
        drill.docker(["cp", str(folder / "ca.crt"), es + ":" + PROBE + "/ca.crt"], 60)
        probe(False, "wrong CA")
        print("PASS: readiness probe failed silently for a revoked key and a wrong CA.", flush=True)
        print("LIMITS: disposable single-node only; not Kubernetes probe execution, expiry/rotation, production identity scope, AWS or liveness behavior.", flush=True)
    finally:
        if generator:
            try:
                result = subprocess.run(["docker", "rm", "-f", generator], capture_output=True, text=True, timeout=60)
                failed = result.returncode != 0
            except (OSError, subprocess.SubprocessError):
                failed = True
            if failed:
                print("Cleanup failed; inspect only disposable test resource: " + generator_name, file=sys.stderr)
                if sys.exc_info()[0] is None:
                    raise RuntimeError("Disposable probe generator cleanup incomplete.")
