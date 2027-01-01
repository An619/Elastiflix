"""Offline renderer contract tests; no Helm, registry, Kubernetes or AWS calls."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('autoscaler_values', ROOT / 'scripts/render-cluster-autoscaler-values.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
ACCOUNT = '123456789012'
ROLE = f'arn:aws:iam::{ACCOUNT}:role/staging-cluster-autoscaler'
DIGEST = 'sha256:' + 'a' * 64

class AutoscalerValuesTests(unittest.TestCase):
    def test_reviewed_inputs_produce_scoped_values_with_safe_default(self):
        values = module.render('elastiflix-staging-eks', ACCOUNT, ROLE, DIGEST)
        self.assertEqual(values['awsRegion'], 'us-east-2')
        self.assertEqual(values['autoDiscovery']['clusterName'], 'elastiflix-staging-eks')
        self.assertEqual(values['image']['tag'], 'v1.36.2@' + DIGEST)
        sa = values['rbac']['serviceAccount']
        self.assertEqual(sa['name'], 'cluster-autoscaler')
        self.assertEqual(sa['annotations']['eks.amazonaws.com/role-arn'], ROLE)
        self.assertEqual(values['extraArgs']['scale-down-enabled'], 'false')
        self.assertEqual(module.render('x', ACCOUNT, ROLE, DIGEST, True)['extraArgs']['scale-down-enabled'], 'true')

    def test_invalid_inputs_fail_closed(self):
        for args in [('x*', ACCOUNT, ROLE, DIGEST), ('x', 'other', ROLE, DIGEST),
                     ('x', ACCOUNT, ROLE.replace(ACCOUNT, '999999999999'), DIGEST),
                     ('x', ACCOUNT, ROLE.replace('cluster-autoscaler', 'admin'), DIGEST),
                     ('x', ACCOUNT, ROLE, 'latest'), ('x', ACCOUNT, ROLE, 'sha256:' + 'A' * 64)]:
            with self.subTest(args=args), self.assertRaises(ValueError): module.render(*args)
        with self.assertRaises(ValueError): module.render('x', ACCOUNT, ROLE, DIGEST, 'false')

if __name__ == '__main__': unittest.main()
