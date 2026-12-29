"""Offline consistency checks for search privacy dashboard/pipeline artifacts."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

class PrivacyArtifactsTests(unittest.TestCase):
    def test_logstash_generated_config_matches_worktree_sources(self):
        pairs = [("kubernetes/elastic-stack/logstash-cm-pipeline.yaml", "logs.conf", "elk/logstash/pipeline/logs.conf"),
                 ("kubernetes/elastic-stack/logstash-cm-templates.yaml", "logs-template.json", "elk/logstash/templates/logs-template.json")]
        for config, key, source in pairs:
            line = next(x for x in (ROOT / config).read_text().splitlines() if x.startswith(f"  {key}: "))
            self.assertEqual(json.loads(line.split(": ", 1)[1]), (ROOT / source).read_text())
        pipeline = (ROOT / pairs[0][2]).read_text()
        self.assertNotIn('"[app][query]"       => "search_query"', pipeline)
        self.assertIn('"app", "message"', pipeline)
        self.assertIn('if [result_count] == 0 and [search_type]', pipeline)

    def test_dashboard_uses_no_raw_term_and_matches_configmap(self):
        source = (ROOT / "elk/kibana/dashboards.ndjson").read_text()
        items = {o["id"]: o for o in map(json.loads, source.splitlines())}
        panel = items["elastiflix-top-search-terms"]["attributes"]
        self.assertEqual(panel["title"], "Searches by type")
        self.assertEqual(panel["state"]["datasourceStates"]["formBased"]["layers"]["L1"]["columns"]["cT"]["sourceField"], "search_type")
        for key in ("elastiflix-searches-over-time", "elastiflix-search-latency", "elastiflix-results-per-search"):
            self.assertNotIn("search_query", items[key]["attributes"]["state"]["query"]["query"])
        spec = importlib.util.spec_from_file_location("generator", ROOT / "scripts/generate-dashboards-configmap.py")
        generator = importlib.util.module_from_spec(spec); spec.loader.exec_module(generator)
        config = (ROOT / "kubernetes/elastic-stack/kibana-dashboards-cm.yaml").read_bytes()
        self.assertEqual(generator.extract_block_scalar(config), source)

if __name__ == "__main__": unittest.main()
