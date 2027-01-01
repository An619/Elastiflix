"""Offline tests; fingerprints are not recovery or release evidence."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location("catalog_inputs",ROOT/"scripts/catalog-rebuild-inputs.py")
inputs=importlib.util.module_from_spec(spec)
spec.loader.exec_module(inputs)

class CatalogRebuildInputsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.git("init","-q")
        self.git("config","user.name","Synthetic test")
        self.git("config","user.email","test@example.invalid")
        (self.root/"source").write_bytes(b"synthetic\n")
        self.git("add","source");self.git("commit","-q","-m","synthetic")
    def git(self,*args):
        subprocess.run(["git",*args],cwd=self.root,check=True,capture_output=True,env={**os.environ,"GIT_CONFIG_NOSYSTEM":"1"})
    def test_fingerprints_only_selected_committed_inputs(self):
        result=inputs.fingerprint(self.root,["source"])
        self.assertEqual(result["status"],"partial_input_fingerprint_only")
        self.assertEqual(result["inputs"][0]["bytes"],10)
        self.assertNotIn("synthetic",str(result))
    def test_refuses_uncommitted_content_or_untracked_input(self):
        (self.root/"source").write_text("changed",encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError,"differs"):
            inputs.fingerprint(self.root,["source"])
        self.git("add","source")
        with self.assertRaisesRegex(RuntimeError,"differs"):
            inputs.fingerprint(self.root,["source"])
        (self.root/"untracked").write_text("new",encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError,"not committed"):
            inputs.fingerprint(self.root,["untracked"])
    def test_refuses_invalid_paths_and_symlinks(self):
        for path in ("../source", "/tmp/outside", "C:/outside", "C:outside", r"\\server\share\file", r"folder\..\source", ""):
            with self.assertRaises(ValueError): inputs.fingerprint(self.root,[path])
        try: (self.root/"alias").symlink_to("source")
        except (OSError,NotImplementedError): self.skipTest("symlinks unavailable")
        with self.assertRaisesRegex(RuntimeError,"regular file"): inputs.fingerprint(self.root,["alias"])
        (self.root/"dir").mkdir()
        (self.root/"dir"/"file").write_bytes(b"data")
        (self.root/"dir-alias").symlink_to("dir", target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError,"regular file"): inputs.fingerprint(self.root,["dir-alias/file"])

if __name__=="__main__":unittest.main()
