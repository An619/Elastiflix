#!/usr/bin/env python3
"""Offline, read-only security preflight for known Kubernetes manifest fields.

This is a narrow static diagnostic, NOT a security audit, deployment gate,
network-policy verifier, certificate validator, or evidence of runtime state.
"""
from pathlib import Path
import sys
from urllib.parse import urlsplit
import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_documents(path):
    with path.open(encoding="utf-8") as stream:
        return list(yaml.safe_load_all(stream))


def https_endpoint(value):
    if not isinstance(value, str) or any(c.isspace() for c in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(url.hostname) and url.username is None and url.password is None and not url.query and not url.fragment and (url.port is None or 1 <= url.port <= 65535)
    except ValueError:
        return False


def inspect(root):
    findings = []
    try:
        es = load_documents(root / "kubernetes/elastic-stack/elasticsearch.yaml")
        cm = load_documents(root / "kubernetes/application/configmap.yaml")
        kibana = load_documents(root / "kubernetes/elastic-stack/kibana.yaml")
        logstash = load_documents(root / "kubernetes/elastic-stack/logstash.yaml")
    except (OSError, yaml.YAMLError):
        return ["Cannot read/parse required manifests; security state is unknown."]

    def resource(docs, kind, name):
        matches = [d for d in docs if isinstance(d, dict) and d.get("kind") == kind
                   and isinstance(d.get("metadata"), dict) and d["metadata"].get("name") == name]
        return matches[0] if len(matches) == 1 else {}

    def env_values(docs, kind, name, container_name):
        obj = resource(docs, kind, name)
        try:
            containers = obj["spec"]["template"]["spec"]["containers"]
            containers = [c for c in containers if c.get("name") == container_name]
            if len(containers) != 1:
                return {}
            values = {}
            for entry in containers[0].get("env", []):
                name = entry.get("name")
                if not isinstance(name, str) or name in values:
                    return {}
                values[name] = entry.get("value")
            return values
        except (KeyError, TypeError, AttributeError):
            return {}

    es_env = env_values(es, "StatefulSet", "elasticsearch", "elasticsearch")
    for key in ("xpack.security.enabled", "xpack.security.http.ssl.enabled", "xpack.security.transport.ssl.enabled"):
        if str(es_env.get(key, "")).lower() != "true":
            findings.append(f"Elasticsearch {key} is not explicitly enabled.")

    app = resource(cm, "ConfigMap", "app-config")
    # Resource names can change: do not guess a different ConfigMap.
    data = app.get("data", {})
    host = data.get("ES_HOST", "") if isinstance(data, dict) else ""
    if not https_endpoint(host):
        findings.append("Backend Elasticsearch endpoint is not explicitly HTTPS (or config is unknown).")
    if not isinstance(data, dict) or data.get("ES_SECURITY_MODE") != "tls":
        findings.append("Backend ConfigMap does not explicitly select TLS mode (effective workload configuration is unverified).")
    for docs, name, key in ((kibana, "kibana", "ELASTICSEARCH_HOSTS"), (logstash, "logstash", "ES_HOST")):
        env = env_values(docs, "Deployment", name, name)
        host = env.get(key, "")
        if not https_endpoint(host):
            findings.append(f"{name} Elasticsearch endpoint is not explicitly HTTPS (or workload is unknown).")
    return findings


def main():
    findings = inspect(ROOT)
    if findings:
        print("NOT READY: static Elasticsearch security preflight")
        for finding in findings:
            print(f"- {finding}")
        print("Incomplete checks: credentials, CA trust, hostname verification, probes, NetworkPolicy enforcement and client runtime behavior require separate verification.")
        return 1
    print("Static fields passed only; this is not a security approval or live verification.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
