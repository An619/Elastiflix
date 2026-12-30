"""Synthetic-only catalog loader TLS integration inside the parent Docker drill."""
import gzip
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON_IMAGE = "python:3.12-slim"
ES_IMAGE = "docker.elastic.co/elasticsearch/elasticsearch:9.1.0"


def run(drill, temp, cert, network, suffix, label, base, context, auth, revoked_key):
    if not re.fullmatch(r"[0-9a-f]{32}", suffix) or label != "elastiflix.disposable-security-test=" + suffix:
        raise RuntimeError("Invalid disposable loader test identity.")
    names = {part: "elastiflix-security-loader-" + part + "-" + suffix for part in ("cert", "good", "revoked", "wrong-ca")}
    print("Disposable loader test containers: " + ", ".join(names.values()), flush=True)
    try:
        clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "data-loader/index-data.py", "data-loader/pip-requirements.txt"],
                               cwd=ROOT, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Cannot inspect loader test inputs.") from None
    if clean.returncode != 0 or any((ROOT / name).is_symlink() for name in ("data-loader/index-data.py", "data-loader/pip-requirements.txt")):
        raise RuntimeError("Loader test inputs differ from HEAD or are symbolic links; review before running.")
    resources = []
    def create(part, args):
        resource = drill.identifier(drill.docker(["create", "--name", names[part], "--label", label, *args], 600))
        resources.append((resource, names[part]))
        return resource
    def remove(resource, part):
        drill.docker(["rm", "-f", resource], 60)
        resources.remove((resource, names[part]))
    try:
        role = {"name": "synthetic-loader", "role_descriptors": {"loader": {"cluster": [], "indices": [
            {"names": ["synthetic-loader-*"], "privileges": ["create_index", "write", "view_index_metadata"]}]}}}
        status, key = drill.request(base + "/_security/api_key", context, "POST", role, auth)
        drill.expect_status(status, 200, "Create synthetic loader key")
        loader_auth = "ApiKey " + key["encoded"]
        drill.expect_status(drill.request(base + "/synthetic-movies/_doc/forbidden", context, "PUT",
                                         {"title": "forbidden"}, loader_auth)[0], 403, "Loader key outside index scope")
        drill.expect_status(drill.request(base + "/_security/user", context, authorization=loader_auth)[0], 403,
                            "Loader key security administration")
        gen = create("cert", ["--network", "none", "--entrypoint", "/usr/share/elasticsearch/bin/elasticsearch-certutil", ES_IMAGE,
                               "cert", "--self-signed", "--pem", "--name", "wrong-ca", "--days", "2", "--out", "/tmp/wrong.zip"])
        drill.docker(["start", "-a", gen], 180)
        wrong_zip = Path(temp) / "loader-wrong-ca.zip"
        drill.docker(["cp", gen + ":/tmp/wrong.zip", str(wrong_zip)], 60)
        with zipfile.ZipFile(wrong_zip) as archive:
            wrong_ca = archive.read("wrong-ca/wrong-ca.crt")
        if wrong_ca == cert:
            raise RuntimeError("Synthetic wrong CA matches server certificate.")
        remove(gen, "cert")
        source = ROOT / "data-loader/index-data.py"
        requirements = ROOT / "data-loader/pip-requirements.txt"
        for part, ca, api_key in (("good", cert, key["encoded"]), ("revoked", cert, revoked_key), ("wrong-ca", wrong_ca, key["encoded"])):
            staging = Path(temp) / ("loader-" + part)
            work = staging / "work"
            secrets = staging / "run/secrets/elastiflix"
            work.mkdir(parents=True)
            secrets.mkdir(parents=True)
            (work / "index-data.py").write_bytes(source.read_bytes())
            (work / "requirements.txt").write_bytes(requirements.read_bytes())
            (work / "template.json").write_text(json.dumps({"template": {"mappings": {"properties": {"title": {"type": "text"}}}}}), encoding="utf-8")
            with gzip.open(work / "movies.json.gz", "wt", encoding="utf-8") as stream:
                json.dump([{"id": 1, "title": "Synthetic Loader Movie", "vote_average": 7.5}], stream)
            (secrets / "loader-api-key").write_text(api_key, encoding="utf-8")
            (secrets / "elasticsearch-http-ca.crt").write_bytes(ca)
            index = "synthetic-loader-" + part
            print("Starting disposable loader " + part + " (dependency download may take time)...", flush=True)
            container = create(part, ["--network", network, "--memory", "512m", "--workdir", "/work",
                "--env", "ES_SECURITY_MODE=tls", "--env", "ES_API_KEY_FILE=/run/secrets/elastiflix/loader-api-key",
                "--env", "ES_CA_FILE=/run/secrets/elastiflix/elasticsearch-http-ca.crt", PYTHON_IMAGE,
                "sh", "-c", "python -m pip install --no-cache-dir -q -r /work/requirements.txt && exec python /work/index-data.py --es_host https://elasticsearch:9200 --index_name " + index + " --template_path /work/template.json --data_folder /work"])
            drill.docker(["cp", str(work), container + ":/"], 60)
            drill.docker(["cp", str(staging / "run/secrets"), container + ":/run/"], 60)
            drill.docker(["start", container], 60)
            exit_code = drill.docker(["wait", container], 600)
            try:
                result = subprocess.run(["docker", "logs", "--tail", "200", container], capture_output=True,
                                        text=True, errors="replace", timeout=30, check=True)
            except (OSError, subprocess.SubprocessError):
                raise RuntimeError("Cannot inspect disposable loader outcome.") from None
            logs = result.stdout + result.stderr
            if api_key in logs or revoked_key in logs:
                raise RuntimeError("Disposable loader logs exposed a synthetic credential.")
            if part == "good":
                if exit_code != "0" or "All tasks completed successfully." not in logs:
                    raise RuntimeError("Synthetic TLS loader failed; no command output or credentials printed.")
                status, response = drill.request(base + "/" + index + "/_doc/1", context, authorization=auth)
                drill.expect_status(status, 200, "Read synthetic loaded document")
                if response.get("_source", {}).get("title") != "Synthetic Loader Movie":
                    raise RuntimeError("Loaded synthetic document does not match.")
                print("PASS: real Python catalog loader created and populated its scoped synthetic index over verified TLS; scope denied other writes and security administration.", flush=True)
            else:
                expected = "AuthenticationException" if part == "revoked" else "TlsError"
                if exit_code == "0" or expected not in logs:
                    raise RuntimeError("Synthetic loader " + part + " rejection lacked expected evidence.")
                drill.expect_status(drill.request(base + "/" + index, context, authorization=auth)[0], 404,
                                    "Denied loader did not create an index")
                print("PASS: real Python catalog loader rejected " + ("a revoked key" if part == "revoked" else "an untrusted CA") + " and created no index.", flush=True)
            remove(container, part)
        print("LIMITS: disposable single-node Elasticsearch, synthetic data and files only; not real data, Kubernetes mounts, ingress, AWS or production role approval.", flush=True)
    finally:
        failures = []
        for resource, name in reversed(resources):
            try:
                result = subprocess.run(["docker", "rm", "-f", resource], capture_output=True, text=True, timeout=60)
                if result.returncode:
                    failures.append(name)
            except (OSError, subprocess.SubprocessError):
                failures.append(name)
        if failures:
            print("Cleanup failed; inspect only these disposable test resources: " + ", ".join(failures), file=sys.stderr)
            if sys.exc_info()[0] is None:
                raise RuntimeError("Disposable loader-test cleanup incomplete.")
