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


def dormant_worker(name, command, env, secret_sources):
    """Suspended, non-retrying synthetic job; no worker is started here."""
    labels = {"app": name}
    service_account = "secure-staging-" + name
    sources = []
    for secret_name, keys in secret_sources:
        sources.append({"secret": {"name": secret_name, "items": [
            {"key": key, "path": path} for key, path in keys]}})
    pod = {"serviceAccountName": service_account, "automountServiceAccountToken": False, "restartPolicy": "Never",
           "securityContext": {"runAsNonRoot": True, "runAsUser": 1000, "runAsGroup": 1000,
                               "fsGroup": 1000, "seccompProfile": {"type": "RuntimeDefault"}},
           "terminationGracePeriodSeconds": 20,
           "containers": [{"name": name, "image": "invalid.invalid/elastiflix/backend:review-required",
              "command": ["node", command], "env": [{"name": k, "value": v} for k, v in env],
              "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                  "capabilities": {"drop": ["ALL"]}},
              "resources": {"requests": {"cpu": "50m", "memory": "128Mi"},
                            "limits": {"cpu": "500m", "memory": "512Mi"}},
              "volumeMounts": [{"name": "credentials", "mountPath": "/run/secrets/elastiflix", "readOnly": True}]}],
           "volumes": [{"name": "credentials", "projected": {"defaultMode": 288, "sources": sources}}]}
    return [
        {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {"name": service_account, "namespace": NAMESPACE},
         "automountServiceAccountToken": False},
        # Do not retry failed processes automatically. A Job is not a distributed
        # lock: disruptions and control-plane races can still overlap pods.
        {"apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": name, "namespace": NAMESPACE},
         "spec": {"suspend": True, "parallelism": 1, "completions": 1, "backoffLimit": 0,
                  "template": {"metadata": {"labels": labels}, "spec": pod}}},
    ]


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
    # Worker manifests are nonfunctional, suspended scaffolding. No Secrets,
    # broker, IAM role, S3 route, queue or real configuration is created here.
    workloads.extend(dormant_worker("event-consumer", "src/eventConsumerMain.js", [
        ("EVENT_CONSUMER_ENABLED", "false"), ("EVENT_CONSUMER_ES_HOST", "https://elasticsearch:9200"),
        ("EVENT_CONSUMER_ES_INDEX", "elastiflix-search-events-v1-review-required"),
        ("EVENT_CONSUMER_RABBITMQ_HOST", "amqps://invalid.invalid:5671"),
        ("EVENT_CONSUMER_RABBITMQ_USER", "review-required"),
    ], [("secure-staging-event-consumer", [("es-api-key", "event-consumer-es-api-key"),
                                              ("rabbitmq-password", "event-consumer-rabbitmq-password")]),
        ("secure-staging-es-ca", [("ca.crt", "elasticsearch-http-ca.crt")]),
        ("secure-staging-rabbitmq-ca", [("ca.crt", "rabbitmq-ca.crt")])]))
    workloads.extend(dormant_worker("event-replay", "src/eventReplayMain.js", [
        ("EVENT_REPLAY_ENABLED", "false"), ("EVENT_REPLAY_REGION", "us-east-2"),
        ("EVENT_REPLAY_ARCHIVE_BUCKET", "review-required-archive"),
        ("EVENT_REPLAY_MARKER_BUCKET", "review-required-markers"),
        ("EVENT_REPLAY_EXPECTED_BUCKET_OWNER", "review-required"),
        ("EVENT_REPLAY_KMS_KEY_ARN", "review-required"), ("EVENT_REPLAY_GENERATION", "review-required"),
        ("EVENT_REPLAY_RABBITMQ_HOST", "amqps://invalid.invalid:5671"),
        ("EVENT_REPLAY_RABBITMQ_USER", "review-required"),
    ], [("secure-staging-event-replay", [("rabbitmq-password", "event-replay-rabbitmq-password")]),
        ("secure-staging-rabbitmq-ca", [("ca.crt", "rabbitmq-ca.crt")])]))
    # The consumer may access ES only; the missing AMQPS/S3/STS rules stay
    # default-denied until exact endpoints and network controls are reviewed.
    policies.extend([
        policy("secure-staging-consumer-to-es", "event-consumer", "Egress", {
            "to": [{"podSelector": {"matchLabels": {"app": "elasticsearch"}}}],
            "ports": [{"protocol": "TCP", "port": 9200}]}),
        policy("secure-staging-es-from-consumer", "elasticsearch", "Ingress", {
            "from": [{"podSelector": {"matchLabels": {"app": "event-consumer"}}}],
            "ports": [{"protocol": "TCP", "port": 9200}]}),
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
