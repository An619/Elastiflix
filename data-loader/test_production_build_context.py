"""Static checks for production build inputs; does not simulate Docker matching."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent


class ProductionBuildContextTests(unittest.TestCase):
    def test_context_allowlists_keep_build_inputs_and_exclude_sensitive_patterns(self):
        required = {
            'backend': {'!package.json','!package-lock.json','!src','!src/**'},
            'frontend': {'!package.json','!package-lock.json','!index.html','!nginx.conf',
                         '!vite.config.mjs','!src','!src/**','!public','!public/**'},
        }
        blocked = {'**/.env*','**/.secrets','**/.secrets/**','**/.aws','**/.aws/**',
                   '**/*.key','**/*.pem','**/*.p12','**/*.pfx','**/*.tfstate','**/*.tfstate.*','**/*.tfvars',
                   '**/*.tfvars.json','**/*.jks','**/*.keystore','**/.git','**/.git/**','**/.npmrc',
                   '**/node_modules','**/node_modules/**','**/credentials','**/credentials.*'}
        for app, includes in required.items():
            with self.subTest(app=app):
                lines = (ROOT/app/'Dockerfile.prod.dockerignore').read_text(encoding='utf-8').splitlines()
                entries = [line for line in lines if line and not line.startswith('#')]
                self.assertEqual(entries[0], '*')
                self.assertTrue(includes.issubset(entries))
                self.assertTrue(blocked.issubset(entries))
                self.assertGreater(min(entries.index(item) for item in blocked),
                                   max(entries.index(item) for item in includes))
                for entry in includes:
                    target = entry[1:].removesuffix('/**')
                    self.assertTrue((ROOT/app/target).exists(), target)

    def test_production_installs_disable_lifecycle_scripts(self):
        for app in ('backend', 'frontend'):
            content=(ROOT/app/'Dockerfile.prod').read_text(encoding='utf-8')
            install=[line for line in content.splitlines() if line.startswith('RUN npm ci')]
            self.assertEqual(len(install),1)
            self.assertIn('--ignore-scripts',install[0])


if __name__ == '__main__': unittest.main()
