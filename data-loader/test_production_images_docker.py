"""Mocked orchestration: no Docker engine, network or image is used."""
import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('production_image_drill',ROOT/'data-loader/integration-production-images-docker.py')
drill=importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)


class ImageDrillTests(unittest.TestCase):
    def test_frontend_context_copies_tracked_inputs_without_local_env(self):
        with tempfile.TemporaryDirectory() as directory:
            drill.prepare_frontend(directory)
            root=Path(directory)
            self.assertEqual((root/'Dockerfile.prod.dockerignore').read_bytes(),
                             (ROOT/'frontend/Dockerfile.prod.dockerignore').read_bytes())
            self.assertTrue((root/'src/index.jsx').is_file())
            self.assertTrue((root/'public/manifest.json').is_file())
            self.assertFalse((root/'.env').exists())
            self.assertFalse((root/'node_modules').exists())

    def test_probes_never_overwrite_existing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'probe'
            path.write_text('preserve')
            with self.assertRaises(RuntimeError): drill.add_probe(path)
            self.assertEqual(path.read_text(),'preserve')

    def exercise(self, fail_second=False, bad_exit=False):
        calls=[]; suffix='f'*32; ids=['a'*64,'b'*64]; created=0
        def prepare(root):
            root=Path(root)
            (root/'src').mkdir(); (root/'public').mkdir()
            (root/'Dockerfile.prod').write_text('synthetic')
        def docker(args,timeout=60):
            nonlocal created
            calls.append(args)
            if args[0]=='version': return '28.0.0'
            if args[:2]==['image','ls']: return ''
            if args[0]=='build':
                if fail_second and any('frontend' in str(x) for x in args): raise RuntimeError('fake')
                return ''
            if args[:2]==['inspect','--format'] and 'State.Status' in args[2]: return 'exited 1' if bad_exit else 'exited 0'
            if args[:3]==['image','inspect','--format'] or args[:2]==['inspect','--format']: return suffix
            if args[0]=='create':
                self.assertIn('none',args); value=ids[created];created+=1;return value
            if args[0]=='start' or args[:2]==['rm','--force'] or args[:2]==['image','rm']: return ''
            raise AssertionError(args)
        output=io.StringIO()
        with patch.object(drill.local,'require_local_docker'),patch.object(drill.catalog,'check_docker_version'), \
             patch.object(drill,'prepare_backend',side_effect=prepare),patch.object(drill,'prepare_frontend',side_effect=prepare), \
             patch.object(drill.uuid,'uuid4',return_value=type('U',(),{'hex':suffix})()), \
             patch.object(drill,'docker',side_effect=docker),contextlib.redirect_stdout(output):
            if fail_second or bad_exit:
                with self.assertRaises(RuntimeError): drill.run()
            else: drill.run()
        for cid in ids[:created]: self.assertIn(['rm','--force',cid],calls)
        image_deletions=[args for args in calls if args[:2]==['image','rm']]
        self.assertEqual(len(image_deletions),1 if fail_second or bad_exit else 2)
        self.assertTrue(all(suffix in args[-1] for args in image_deletions))
        self.assertNotIn('prune',str(calls))

    def test_only_uniquely_created_resources_are_cleaned(self): self.exercise()
    def test_second_build_failure_cleans_first_image_and_container(self): self.exercise(fail_second=True)
    def test_nonzero_container_exit_is_not_a_pass(self): self.exercise(bad_exit=True)


if __name__=='__main__': unittest.main()
