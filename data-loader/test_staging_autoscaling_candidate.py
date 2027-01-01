"""Offline structural checks, not Kubernetes or AWS validation."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / 'kubernetes/security-staging-autoscaling-candidate/autoscaling.yaml'
STAGING = ROOT / 'kubernetes/security-staging'

class AutoscalingCandidateTests(unittest.TestCase):
    def test_targets_and_cpu_requests_match_synthetic_deployments(self):
        resources = list(yaml.safe_load_all(CANDIDATE.read_text()))
        workloads = list(yaml.safe_load_all((STAGING / 'workloads.yaml').read_text()))
        deployments = {x['metadata']['name']: x for x in workloads if x['kind'] == 'Deployment'}
        self.assertEqual(len(resources), 4)
        for name in ('frontend', 'backend'):
            hpa = next(x for x in resources if x['kind'] == 'HorizontalPodAutoscaler' and x['metadata']['name'] == name)
            self.assertEqual(hpa['metadata']['namespace'], 'elastiflix-secure-staging')
            spec = hpa['spec']
            self.assertEqual(spec['scaleTargetRef'], {'apiVersion': 'apps/v1', 'kind': 'Deployment', 'name': name})
            self.assertEqual((spec['minReplicas'], spec['maxReplicas']), (2, 3))
            self.assertEqual(spec['metrics'][0]['resource']['target']['averageUtilization'], 70)
            pod = deployments[name]['spec']['template']
            self.assertEqual(pod['metadata']['labels']['app'], name)
            for container in pod['spec']['containers']:
                self.assertTrue(container['resources']['requests']['cpu'])
            pdb = next(x for x in resources if x['kind'] == 'PodDisruptionBudget' and x['metadata']['name'] == name)
            self.assertEqual(pdb['metadata']['namespace'], 'elastiflix-secure-staging')
            self.assertEqual(pdb['spec']['minAvailable'], 1)
            self.assertEqual(pdb['spec']['selector']['matchLabels'], {'app': name})

    def test_unwired_and_does_not_target_event_workers(self):
        kustomization = (STAGING / 'kustomization.yaml').read_text()
        self.assertNotIn('autoscaling', kustomization)
        for file in (ROOT / 'kubernetes').glob('argocd*.yaml'):
            self.assertNotIn('security-staging-autoscaling-candidate', file.read_text())
        manifest = CANDIDATE.read_text()
        self.assertNotIn('event-consumer', manifest)
        self.assertNotIn('event-replay', manifest)

if __name__ == '__main__': unittest.main()
