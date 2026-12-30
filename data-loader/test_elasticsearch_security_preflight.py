"""Synthetic manifests only; no Elasticsearch, AWS or Kubernetes access."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("es_security_check", ROOT / "scripts/check-elasticsearch-security.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def workload(kind, name, env):
    return {"kind": kind, "metadata": {"name": name}, "spec": {"template": {"spec": {"containers": [
        {"name": name, "env": [{"name": key, "value": val} for key, val in env.items()]}
    ]}}}}


class SecurityPreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.files = {
            "kubernetes/elastic-stack/elasticsearch.yaml": workload("StatefulSet", "elasticsearch", {
                "xpack.security.enabled": "true", "xpack.security.http.ssl.enabled": "true",
                "xpack.security.transport.ssl.enabled": "true"}),
            "kubernetes/application/configmap.yaml": {"kind": "ConfigMap", "metadata": {"name": "app-config"}, "data": {"ES_HOST": "https://es.example:9200", "ES_SECURITY_MODE": "tls"}},
            "kubernetes/elastic-stack/kibana.yaml": workload("Deployment", "kibana", {"ELASTICSEARCH_HOSTS": "https://es.example:9200"}),
            "kubernetes/elastic-stack/logstash.yaml": workload("Deployment", "logstash", {"ES_HOST": "https://es.example:9200"}),
        }
        self.write_files()

    def write_files(self):
        for name, value in self.files.items():
            path = self.root / name; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(value), encoding="utf-8")

    def test_synthetic_enabled_fields_only_are_not_a_runtime_approval(self):
        self.assertEqual(check.inspect(self.root), [])

    def test_disabled_security_and_plaintext_are_reported(self):
        es = self.files["kubernetes/elastic-stack/elasticsearch.yaml"]
        es["spec"]["template"]["spec"]["containers"][0]["env"][0]["value"] = "false"
        self.files["kubernetes/application/configmap.yaml"]["data"]["ES_HOST"] = "http://es:9200"
        self.write_files(); findings = check.inspect(self.root)
        self.assertTrue(any("security.enabled" in f for f in findings))
        self.assertTrue(any("Backend" in f for f in findings))

    def test_legacy_backend_mode_is_not_ready_even_with_https(self):
        self.files["kubernetes/application/configmap.yaml"]["data"].pop("ES_SECURITY_MODE")
        self.write_files()
        self.assertTrue(any("TLS mode" in f for f in check.inspect(self.root)))

    def test_missing_or_malformed_is_unknown(self):
        (self.root / "kubernetes/elastic-stack/kibana.yaml").unlink()
        self.assertTrue(any("unknown" in f for f in check.inspect(self.root)))

    def test_invalid_configmap_data_fails_closed(self):
        self.files["kubernetes/application/configmap.yaml"]["data"] = None
        self.write_files()
        self.assertTrue(any("Backend" in f for f in check.inspect(self.root)))

    def test_bad_urls_are_not_accepted(self):
        for url in ("http://es", "https://", "https://user:pass@es", "https://es?secret=x", "https://es:99999", "https://es bad"):
            with self.subTest(url=url): self.assertFalse(check.https_endpoint(url))
        self.assertTrue(check.https_endpoint("https://es.example:9200"))



if __name__ == "__main__": unittest.main()
