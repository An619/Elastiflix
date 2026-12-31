"""Static isolated lab checks only; not Kubernetes or security validation."""
import importlib.util
import json
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "kubernetes/security-lab"
spec = importlib.util.spec_from_file_location("lab_configmaps", ROOT / "scripts/generate-security-lab-configmaps.py")
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)


def documents(name):
    with (LAB / name).open(encoding="utf-8") as file:
        return list(yaml.safe_load_all(file))


def resource(items, kind, name):
    matches = [r for r in items if r.get("kind") == kind and r.get("metadata", {}).get("name") == name]
    if len(matches) != 1:
        raise AssertionError("expected exactly one " + kind + "/" + name)
    return matches[0]


def pod(resource):
    return resource["spec"]["template"]["spec"]


def container(resource):
    containers = pod(resource)["containers"]
    if len(containers) != 1:
        raise AssertionError("expected one test container")
    return containers[0]


def envs(resource):
    env = container(resource).get("env", [])
    if len({entry["name"] for entry in env}) != len(env):
        raise AssertionError("duplicate environment variables")
    return {entry["name"]: entry for entry in env}


class SecurityLabOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workloads = documents("workloads.yaml")
        cls.configmaps = documents("configmaps.yaml")
        cls.policies = documents("network-policy.yaml")
        cls.all = cls.workloads + cls.configmaps + cls.policies

    def test_lab_is_unwired_scoped_and_has_no_secret_or_external_resources(self):
        kustomization = yaml.safe_load((LAB / "kustomization.yaml").read_text(encoding="utf-8"))
        self.assertEqual(kustomization["resources"], ["workloads.yaml", "configmaps.yaml", "network-policy.yaml"])
        for item in self.all:
            self.assertIsInstance(item, dict)
            self.assertEqual(item["metadata"]["namespace"], "elastiflix-secure-lab")
            self.assertIn(item["kind"], {"Deployment", "Service", "ConfigMap", "NetworkPolicy"})
            if item["kind"] == "Service":
                self.assertEqual(item["spec"]["type"], "ClusterIP")
                self.assertNotIn("externalIPs", item["spec"])
            if item["kind"] == "Deployment":
                self.assertFalse(pod(item)["automountServiceAccountToken"])
                self.assertEqual(item["spec"]["replicas"], 1)
                self.assertFalse(pod(item).get("initContainers"))
                names = {v["name"] for v in pod(item).get("volumes", [])}
                self.assertTrue(all(m["name"] in names for m in container(item).get("volumeMounts", [])))
        self.assertEqual({x["metadata"]["name"] for x in self.workloads if x["kind"] == "Deployment"},
                         {"elasticsearch", "backend", "kibana", "logstash"})
        for argo in (ROOT / "kubernetes").glob("argocd*.yaml"):
            self.assertNotIn("security-lab", argo.read_text(encoding="utf-8"))

    def test_elasticsearch_requires_tls_uses_ephemeral_data_and_separate_probe(self):
        es = resource(self.workloads, "Deployment", "elasticsearch")
        e = envs(es)
        for name in ("xpack.security.enabled", "xpack.security.http.ssl.enabled", "xpack.security.transport.ssl.enabled"):
            self.assertEqual(e[name]["value"], "true")
        self.assertEqual(e["xpack.security.transport.ssl.verification_mode"]["value"], "full")
        self.assertEqual(e["discovery.type"]["value"], "single-node")
        self.assertEqual(e["ELASTIC_PASSWORD_FILE"]["value"], "/usr/share/elasticsearch/config/bootstrap/password")
        volumes = {v["name"]: v for v in pod(es)["volumes"]}
        self.assertIn("emptyDir", volumes["data"])
        self.assertEqual(volumes["tls"]["secret"]["secretName"], "security-lab-es-tls")
        self.assertEqual(volumes["bootstrap"]["secret"]["secretName"], "security-lab-es-bootstrap")
        sources = volumes["probe"]["projected"]["sources"]
        self.assertEqual(sources[0]["secret"]["name"], "security-lab-es-ca")
        self.assertEqual(sources[1]["secret"]["name"], "security-lab-es-readiness")
        self.assertTrue(sources[1]["secret"]["optional"])
        c = container(es)
        self.assertIn("exec", c["readinessProbe"])
        self.assertIn("tcpSocket", c["startupProbe"])
        self.assertIn("tcpSocket", c["livenessProbe"])

    def test_backend_tls_fails_closed_with_intentionally_unusable_image(self):
        backend = resource(self.workloads, "Deployment", "backend")
        self.assertEqual(container(backend)["image"], "invalid.invalid/elastiflix/backend:review-required")
        e = envs(backend)
        self.assertEqual(e["ES_SECURITY_MODE"]["value"], "tls")
        self.assertEqual(e["ES_HOST"]["value"], "https://elasticsearch:9200")
        self.assertEqual(e["ES_API_KEY_FILE"]["value"], "/run/secrets/elastiflix/elasticsearch-api-key")
        self.assertEqual(e["ES_CA_FILE"]["value"], "/run/secrets/elastiflix/elasticsearch-http-ca.crt")
        self.assertNotIn("ES_API_KEY", e)
        self.assertEqual(container(backend)["readinessProbe"]["httpGet"]["path"], "/readyz")
        self.assertEqual(container(backend)["readinessProbe"]["timeoutSeconds"], 4)
        self.assertEqual(container(backend)["livenessProbe"]["httpGet"]["path"], "/healthz")
        projected = next(v["projected"] for v in pod(backend)["volumes"] if v["name"] == "tls-client")
        self.assertEqual([x["secret"]["name"] for x in projected["sources"]], ["security-lab-backend", "security-lab-es-ca"])
        self.assertTrue(all(not x["secret"].get("optional", False) for x in projected["sources"]))

    def test_kibana_and_logstash_have_distinct_scoped_secret_references(self):
        kibana = resource(self.workloads, "Deployment", "kibana")
        logstash = resource(self.workloads, "Deployment", "logstash")
        k, l = envs(kibana), envs(logstash)
        self.assertEqual(k["ELASTICSEARCH_HOSTS"]["value"], "https://elasticsearch:9200")
        self.assertEqual(k["ELASTICSEARCH_SSL_VERIFICATIONMODE"]["value"], "full")
        self.assertEqual(k["ELASTICSEARCH_SERVICEACCOUNTTOKEN"]["valueFrom"]["secretKeyRef"]["name"], "security-lab-kibana")
        self.assertEqual(l["ES_HOST"]["value"], "https://elasticsearch:9200")
        keys = [l[x]["valueFrom"]["secretKeyRef"]["name"] for x in ("LOGSTASH_MOVIES_ES_API_KEY", "LOGSTASH_LOGS_ES_API_KEY")]
        self.assertEqual(keys, ["security-lab-logstash-movies", "security-lab-logstash-logs"])
        self.assertNotEqual(*keys)
        self.assertTrue(all("value" not in l[x] for x in ("LOGSTASH_MOVIES_ES_API_KEY", "LOGSTASH_LOGS_ES_API_KEY")))

    def test_configmaps_match_sources_and_fixture_is_synthetic(self):
        self.assertEqual((LAB / "configmaps.yaml").read_text(encoding="utf-8"), generator.render())
        pipeline = resource(self.configmaps, "ConfigMap", "security-lab-pipelines")["data"]
        for name in ("movies", "logs"):
            self.assertEqual(pipeline[name + ".conf"], (ROOT / "elk/logstash/pipeline-secure" / (name + ".conf")).read_text(encoding="utf-8"))
        probe = resource(self.configmaps, "ConfigMap", "security-lab-probe")["data"]["readiness.sh"]
        self.assertEqual(probe, (ROOT / "scripts/elasticsearch-secure-readiness.sh").read_text(encoding="utf-8"))
        movie = json.loads(resource(self.configmaps, "ConfigMap", "security-lab-synthetic-data")["data"]["movies.ndjson"])
        self.assertEqual(movie["id"], "synthetic-lab-1")
        self.assertEqual(movie["title"], "Synthetic Lab Movie")

    def test_candidate_network_policy_is_default_deny_and_has_no_public_ingress(self):
        default = resource(self.policies, "NetworkPolicy", "security-lab-default-deny")["spec"]
        self.assertEqual(default["podSelector"], {})
        self.assertEqual(set(default["policyTypes"]), {"Ingress", "Egress"})
        self.assertNotIn("ingress", default)
        self.assertNotIn("egress", default)
        es = resource(self.policies, "NetworkPolicy", "security-lab-es-ingress")["spec"]["ingress"]
        self.assertEqual({x["podSelector"]["matchLabels"]["app"] for x in es[0]["from"]}, {"backend", "kibana", "logstash"})
        self.assertEqual(es[0]["ports"], [{"protocol": "TCP", "port": 9200}])
        dns = resource(self.policies, "NetworkPolicy", "security-lab-dns")["spec"]
        self.assertEqual(dns["policyTypes"], ["Egress"])
        target = dns["egress"][0]["to"][0]
        self.assertEqual(target["namespaceSelector"]["matchLabels"], {"kubernetes.io/metadata.name": "kube-system"})
        self.assertEqual(target["podSelector"]["matchLabels"], {"k8s-app": "kube-dns"})
        clients = resource(self.policies, "NetworkPolicy", "security-lab-clients-egress")["spec"]
        self.assertEqual(clients["egress"][0]["to"], [{"podSelector": {"matchLabels": {"app": "elasticsearch"}}}])
        self.assertEqual(clients["egress"][0]["ports"], [{"protocol": "TCP", "port": 9200}])
        self.assertEqual(len(self.policies), 4)
        self.assertNotIn("ipBlock", yaml.safe_dump(self.policies))


if __name__ == "__main__":
    unittest.main()
