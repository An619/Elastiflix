"""Offline schema gate tests; no Kubernetes API calls."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('staging_schemas', ROOT / 'scripts/validate-staging-schemas.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class StagingSchemaTests(unittest.TestCase):
    def test_current_synthetic_core_resources_validate(self):
        count, errors = module.check_files()
        self.assertEqual(errors, [])
        self.assertEqual(count, 32)

    def test_wrong_namespace_extra_field_and_invalid_job_are_rejected(self):
        base = {'apiVersion':'batch/v1','kind':'Job',
                'metadata':{'name':'synthetic','namespace':module.NAMESPACE},
                'spec':{'suspend':True,'backoffLimit':0,'template':{'spec':{
                    'restartPolicy':'Never','containers':[{'name':'test','image':'invalid.invalid/test'}]}}}}
        module.validate_document(base, {'Job'})
        wrong_namespace = {**base,'metadata':{'name':'synthetic','namespace':'production'}}
        wrong_field = {**base,'unexpected':'private-example'}
        invalid = {**base,'spec':{**base['spec'],'backoffLimit':'not-an-integer'}}
        for item in (wrong_namespace,wrong_field,invalid):
            with self.assertRaises(Exception):
                module.validate_document(item, {'Job'})
        with self.assertRaises(ValueError):
            module.validate_document(base, {'Deployment'})

    def test_schema_fallback_is_not_accepted(self):
        document={'kind':'Job','metadata':{'name':'synthetic','namespace':module.NAMESPACE}}
        with patch.object(module, 'validate', return_value='1.35'):
            with self.assertRaises(ValueError):
                module.validate_document(document, {'Job'})


if __name__ == '__main__': unittest.main()
