"""Static checks of an unwired synthetic Prometheus alert candidate."""
from pathlib import Path
import unittest
import yaml
from promql_parser import parse

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / 'kubernetes/security-staging-observability-candidate'


class EventWorkerAlertCandidateTests(unittest.TestCase):
    def test_rules_are_unwired_scoped_and_parse(self):
        rule = yaml.safe_load((CANDIDATE / 'event-worker-alerts.yaml').read_text())
        self.assertEqual(rule['kind'], 'PrometheusRule')
        self.assertEqual(rule['metadata']['namespace'], 'elastiflix-secure-staging')
        alerts = rule['spec']['groups'][0]['rules']
        self.assertEqual({a['alert'] for a in alerts},
                         {'SecureStagingEventWorkerJobFailed', 'SecureStagingEventWorkerJobCompleted'})
        for alert in alerts:
            parse(alert['expr'])
            self.assertIn('namespace="elastiflix-secure-staging"', alert['expr'])
            self.assertIn('job_name=~"event-(consumer|replay)"', alert['expr'])
            self.assertEqual(alert['for'], '1m')
            self.assertTrue((ROOT / alert['annotations']['runbook']).is_file())
        self.assertFalse((CANDIDATE / 'kustomization.yaml').exists())
        for argo in (ROOT / 'kubernetes').glob('argocd*.yaml'):
            self.assertNotIn(CANDIDATE.name, argo.read_text(encoding='utf-8'))


if __name__ == '__main__': unittest.main()
