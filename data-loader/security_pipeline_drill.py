"""Test candidate Logstash TLS outputs on the parent's disposable ES only."""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "docker.elastic.co/logstash/logstash:9.1.0"
CA_PATH = "/run/secrets/elastiflix/elasticsearch-http-ca.crt"


def adapt_candidate(source, kind):
    """Adapt only the synthetic input, paths and target; preserve TLS/output."""
    if kind not in ("movies", "logs"):
        raise ValueError("invalid synthetic pipeline")
    if kind == "movies":
        old_input = '"/data/movies.ndjson"'
        old_index = 'index       => "elastiflix-movies"'
        new_index = 'index       => "synthetic-secure-movies"'
        template = '"/usr/share/logstash/templates/movies-template.json"'
    else:
        old_input = '  beats {\n    port => 5044\n  }'
        new_input = ('  file {\n    path => "/tmp/security-pipeline/logs.ndjson"\n'
                     '    start_position => "beginning"\n    sincedb_path => "/dev/null"\n'
                     '    mode => "read"\n    file_completed_action => "log"\n'
                     '    file_completed_log_path => "/tmp/security-logs-done.log"\n  }')
        old_index = 'index       => "elastiflix-logs-%{+YYYY.MM.dd}"'
        new_index = 'index       => "synthetic-secure-logs"'
        template = '"/usr/share/logstash/templates/logs-template.json"'
    for value in (old_input, old_index, template, '    ssl_enabled => true\n',
                  '    ssl_verification_mode => "full"\n', '    manage_template    => true\n'):
        if source.count(value) != 1:
            raise RuntimeError("Candidate pipeline shape changed; review the synthetic adaptation.")
    if kind == "movies":
        source = source.replace(old_input, '"/tmp/security-pipeline/movies.ndjson"')
    else:
        source = source.replace(old_input, new_input)
    source = source.replace(old_index, new_index).replace(template, '"/tmp/security-pipeline/' + kind + '-template.json"')
    # Disable ILM/data streams for this isolated synthetic index, not in the
    # real candidate. Both real template files and template installation remain.
    return source.replace('    manage_template    => true\n',
                          '    ilm_enabled        => false\n    data_stream        => false\n    manage_template    => true\n')


def run(drill, temp, cert, network, suffix, label, base, context, auth):
    if not re.fullmatch(r"[0-9a-f]{32}", suffix) or label != "elastiflix.disposable-security-test=" + suffix:
        raise RuntimeError("Invalid disposable pipeline test identity.")
    paths = ["elk/logstash/pipeline-secure/movies.conf", "elk/logstash/pipeline-secure/logs.conf",
             "elk/logstash/templates/movies-template.json", "elk/logstash/templates/logs-template.json"]
    try:
        clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", *paths], cwd=ROOT, capture_output=True, timeout=30)
        tracked = subprocess.run(["git", "ls-files", "--error-unmatch", "--", *paths], cwd=ROOT, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Cannot inspect pipeline test inputs.") from None
    if clean.returncode or tracked.returncode or any((ROOT / p).is_symlink() or not (ROOT / p).is_file() for p in paths):
        raise RuntimeError("Pipeline test inputs are untracked, differ from HEAD, are missing or are symbolic links.")
    resources = []
    names = {name: "elastiflix-security-pipeline-" + name + "-" + suffix for name in ("movies", "logs")}
    print("Disposable pipeline containers: " + ", ".join(names.values()), flush=True)
    try:
        for kind in ("movies", "logs"):
            target = "synthetic-secure-" + kind
            role = {"name": "synthetic-" + kind + "-writer", "role_descriptors": {"writer": {
                "cluster": ["monitor", "manage_index_templates"], "indices": [
                    {"names": [target], "privileges": ["create_index", "write", "view_index_metadata"]}]}}}
            status, key = drill.request(base + "/_security/api_key", context, "POST", role, auth)
            drill.expect_status(status, 200, "Create synthetic pipeline writer")
            key_auth = "ApiKey " + key["encoded"]
            drill.expect_status(drill.request(base + "/synthetic-movies/_doc/forbidden", context, "PUT",
                                              {"title": "forbidden"}, key_auth)[0], 403, "Unrelated index write")
            drill.expect_status(drill.request(base + "/_security/user", context, authorization=key_auth)[0], 403,
                                "Security administration")
            work = Path(temp) / ("pipeline-secure-" + kind) / "security-pipeline"
            work.mkdir(parents=True)
            candidate = (ROOT / paths[0 if kind == "movies" else 1]).read_text(encoding="utf-8")
            pipeline = adapt_candidate(candidate, kind)
            (work / "pipeline.conf").write_bytes(pipeline.encode("utf-8"))
            (work / (kind + "-template.json")).write_bytes((ROOT / paths[2 if kind == "movies" else 3]).read_bytes())
            (work / "ca.crt").write_bytes(cert)
            if kind == "movies":
                payload = {"id": "synthetic-pipeline-1", "title": "Synthetic Pipeline Movie", "vote_average": 7.5,
                           "release_date": "2020-01-02"}
            else:
                payload = {"@timestamp": "2026-01-01T00:00:00Z", "method": "POST", "path": "/api/search",
                           "status": 200, "search_type": "lexical", "results": 1, "searchTerm": "SYNTHETIC_PRIVATE_TERM"}
            (work / (kind + ".ndjson")).write_bytes((json.dumps(payload) + "\n").encode("utf-8"))
            work.chmod(0o755)
            for path in work.iterdir():
                path.chmod(0o644)
            key_var = "LOGSTASH_" + kind.upper() + "_ES_API_KEY=" + key["id"] + ":" + key["api_key"]
            print("Starting disposable candidate " + kind + " pipeline...", flush=True)
            resource = drill.identifier(drill.docker(["create", "--name", names[kind], "--label", label,
                "--network", network, "--memory", "2g", "--env", "ES_HOST=https://elasticsearch:9200",
                "--env", key_var, "--env", "LS_JAVA_OPTS=-Xms512m -Xmx512m", "--env", "MONITORING_ENABLED=false",
                IMAGE, "-f", "/tmp/security-pipeline/pipeline.conf"], 600))
            resources.append((resource, names[kind]))
            drill.docker(["cp", str(work), resource + ":/tmp/"], 60)
            # Copy the public synthetic CA into the candidate's required fixed path.
            secrets_dir = Path(temp) / ("pipeline-secrets-" + kind) / "secrets/elastiflix"
            secrets_dir.mkdir(parents=True)
            secrets_dir.parent.chmod(0o755)
            secrets_dir.chmod(0o755)
            (secrets_dir / "elasticsearch-http-ca.crt").write_bytes(cert)
            (secrets_dir / "elasticsearch-http-ca.crt").chmod(0o644)
            drill.docker(["cp", str(secrets_dir.parent), resource + ":/run/"], 60)
            drill.docker(["start", resource], 60)
            deadline = time.monotonic() + 360
            found = None
            while time.monotonic() < deadline:
                status, response = drill.request(base + "/" + target + "/_search", context, "POST",
                                                 {"query": {"match_all": {}}, "size": 5}, auth)
                if status == 200:
                    hits = response.get("hits", {}).get("hits", [])
                    if hits:
                        found = hits[0].get("_source", {})
                        break
                elif status != 404:
                    raise RuntimeError("Unexpected synthetic pipeline search status.")
                if drill.docker(["inspect", "--format", "{{.State.Running}}", resource], 15) != "true":
                    raise RuntimeError("Disposable candidate pipeline exited before indexing.")
                time.sleep(2)
            if found is None:
                raise RuntimeError("Disposable candidate " + kind + " pipeline did not index within 360 seconds.")
            drill.expect_status(drill.request(base + "/_index_template/elastiflix-" + kind, context, authorization=auth)[0],
                                200, "Synthetic template installation")
            if kind == "movies" and (found.get("title") != "Synthetic Pipeline Movie" or found.get("user_score") != 7.5):
                raise RuntimeError("Synthetic movie result did not match.")
            if kind == "logs" and (found.get("http_status") != 200 or found.get("search_type") != "lexical" or
                                   "SYNTHETIC_PRIVATE_TERM" in json.dumps(found)):
                raise RuntimeError("Synthetic log privacy or normalized fields did not match.")
            print("PASS: candidate " + kind + " output installed its template and indexed synthetic data over verified TLS with index-scoped identity" +
                  (" and removed the synthetic private term." if kind == "logs" else "."), flush=True)
            drill.docker(["rm", "-f", resource], 60)
            resources.remove((resource, names[kind]))
        print("LIMITS: synthetic file inputs and index names, ILM disabled; not deployed Beats, full production permissions, Kubernetes, real data or AWS.", flush=True)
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
                raise RuntimeError("Disposable pipeline cleanup incomplete.")
