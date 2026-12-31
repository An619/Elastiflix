#!/usr/bin/env python3
"""Generate isolated synthetic staging candidates; never contacts Kubernetes or AWS."""
import argparse
from copy import deepcopy
from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "kubernetes/security-lab"
OUTPUT = ROOT / "kubernetes/security-staging"
NAMESPACE = "elastiflix-secure-staging"
HEADER = "# GENERATED SYNTHETIC STAGING CANDIDATE: not approved for deployment.\n"


def read_docs(path):
    return list(yaml.safe_load_all(path.read_text(encoding="utf-8")))


def renamed(value):
    if isinstance(value, dict):
        return {k: renamed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [renamed(v) for v in value]
    if isinstance(value, str):
        return value.replace("elastiflix-secure-lab", NAMESPACE).replace("security-lab-", "secure-staging-")
    return value


def unique(docs, kind, name):
    matches = [x for x in docs if isinstance(x, dict) and x.get("kind") == kind and x.get("metadata", {}).get("name") == name]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {kind}/{name}")
    return matches[0]


def policy(name, selector, policy_type, rule):
    return {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
            "metadata": {"name": name, "namespace": NAMESPACE},
            "spec": {"podSelector": {"matchLabels": {"app": selector}}, "policyTypes": [policy_type],
                     policy_type.lower(): [rule]}}


def render():
    workloads = renamed(read_docs(LAB / "workloads.yaml"))
    configmaps = renamed(read_docs(LAB / "configmaps.yaml"))
    policies = renamed(read_docs(LAB / "network-policy.yaml"))
    es = unique(workloads, "Deployment", "elasticsearch")
    pod = es["spec"]["template"]["spec"]
    volumes = pod.get("volumes", [])
    if len([v for v in volumes if v.get("name") == "data" and "emptyDir" in v]) != 1:
        raise ValueError("Unexpected Elasticsearch synthetic data volume")
    pod["volumes"] = [v for v in volumes if v.get("name") != "data"]
    es["kind"] = "StatefulSet"
    es["spec"]["serviceName"] = "elasticsearch-peers"
    es["spec"]["persistentVolumeClaimRetentionPolicy"] = {"whenDeleted": "Retain", "whenScaled": "Retain"}
    es["spec"]["volumeClaimTemplates"] = [{"metadata": {"name": "data"}, "spec": {
        "accessModes": ["ReadWriteOnce"], "resources": {"requests": {"storage": "2Gi"}}}}]
    # Governing headless service is private; 9300 remains default-denied. This
    # is a single-node synthetic test, not a multi-node transport design.
    workloads.append({"apiVersion": "v1", "kind": "Service", "metadata": {"name": "elasticsearch-peers", "namespace": NAMESPACE},
                      "spec": {"clusterIP": "None", "selector": {"app": "elasticsearch"},
                               "ports": [{"name": "transport", "port": 9300, "targetPort": "transport"}]}})
    frontend = unique(read_docs(ROOT / "kubernetes/application/frontend/deployment.yaml"), "Rollout", "frontend")
    template = deepcopy(frontend["spec"]["template"])
    template["spec"].pop("serviceAccountName", None)
    containers = template["spec"].get("containers", [])
    if len(containers) != 1 or containers[0].get("name") != "frontend":
        raise ValueError("Unexpected frontend container shape")
    # Prevent execution until a tested immutable frontend digest is reviewed.
    containers[0]["image"] = "invalid.invalid/elastiflix/frontend:review-required"
    workloads.extend([
        {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": "frontend", "namespace": NAMESPACE},
         "spec": {"replicas": 1, "selector": {"matchLabels": {"app": "frontend"}}, "template": template}},
        {"apiVersion": "v1", "kind": "Service", "metadata": {"name": "frontend", "namespace": NAMESPACE},
         "spec": {"type": "ClusterIP", "selector": {"app": "frontend"}, "ports": [{"name": "http", "port": 80, "targetPort": "http"}]}},
    ])
    policies.extend([
        policy("secure-staging-backend-from-frontend", "backend", "Ingress", {
            "from": [{"podSelector": {"matchLabels": {"app": "frontend"}}}],
            "ports": [{"protocol": "TCP", "port": 17700}]}),
        policy("secure-staging-frontend-to-backend", "frontend", "Egress", {
            "to": [{"podSelector": {"matchLabels": {"app": "backend"}}}],
            "ports": [{"protocol": "TCP", "port": 17700}]}),
        policy("secure-staging-frontend-from-smoke", "frontend", "Ingress", {
            "from": [{"podSelector": {"matchLabels": {"app": "staging-smoke"}}}],
            "ports": [{"protocol": "TCP", "port": 8080}]}),
        policy("secure-staging-smoke-to-frontend", "staging-smoke", "Egress", {
            "to": [{"podSelector": {"matchLabels": {"app": "frontend"}}}],
            "ports": [{"protocol": "TCP", "port": 8080}]}),
    ])
    kustomization = {"apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization",
                     "resources": ["workloads.yaml", "configmaps.yaml", "network-policy.yaml"]}
    def dump(documents):
        return HEADER + yaml.safe_dump_all(documents, explicit_start=True, sort_keys=False, allow_unicode=True, width=1000)
    return {"workloads.yaml": dump(workloads), "configmaps.yaml": dump(configmaps),
            "network-policy.yaml": dump(policies), "kustomization.yaml": dump([kustomization])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        rendered = render()
        if args.check:
            for name, content in rendered.items():
                if not (OUTPUT / name).is_file() or (OUTPUT / name).read_text(encoding="utf-8") != content:
                    raise ValueError(f"Generated staging file is missing or stale: {name}")
            print("Synthetic staging candidates match local sources; no cluster contacted.")
        else:
            OUTPUT.mkdir(parents=True, exist_ok=True)
            for name, content in rendered.items():
                (OUTPUT / name).write_text(content, encoding="utf-8", newline="\n")
            print("Generated synthetic staging candidates; no cluster contacted.")
        return 0
    except (OSError, ValueError, yaml.YAMLError, KeyError, TypeError) as error:
        print(f"Could not generate synthetic staging candidates: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
