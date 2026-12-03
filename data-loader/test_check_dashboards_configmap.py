"""Tests for scripts/check-dashboards-configmap.py and its generator.

The drift check exists because a stale ConfigMap produces no error anywhere: the
loader Job succeeds, Kibana renders the old dashboards, and the only symptom is
that the dashboards are not the ones in Git.

Two properties make or break this kind of check, and both are tested here:

- It must compare committed blobs, not working trees, or it fails on every
  Windows checkout while passing on Linux and gets ignored.
- It must still catch a committed CR, which parsing cannot see: YAML normalises
  line breaks inside a block scalar, so a contaminated file round-trips to an
  identical string.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts" / "check-dashboards-configmap.py"
GENERATOR = ROOT / "scripts" / "generate-dashboards-configmap.py"
SOURCE = Path("elk/kibana/dashboards.ndjson")
CONFIGMAP = Path("kubernetes/elastic-stack/kibana-dashboards-cm.yaml")
KEY = "dashboards.ndjson"

GIT_IDENTITY = [
    "-c", "user.email=test@example.com",
    "-c", "user.name=test",
    "-c", "commit.gpgsign=false",
]


def run(script: Path, root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), str(root)],
        capture_output=True,
        text=True,
    )


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True
    )


class Tree:
    """A throwaway repository holding only the files these scripts touch.

    A real repository is required: the scripts read `git show HEAD:<path>`, so a
    plain directory cannot exercise them at all.
    """

    def __init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        for relative in (SOURCE, CONFIGMAP):
            target = self.dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, target)
        # No .gitattributes here, and core.autocrlf off for this repository:
        # this fixture needs line endings left exactly as written, otherwise no
        # CRLF blob can ever reach `git show` and the case under test vanishes.
        # The config must follow `git init` - there is nothing to configure
        # before a repository exists.
        git(self.dir, "init", "-q")
        git(self.dir, "config", "core.autocrlf", "false")
        self.commit("fixture")

    def path(self, relative: Path) -> Path:
        return self.dir / relative

    def read(self, relative: Path) -> str:
        return self.path(relative).read_text(encoding="utf-8")

    def write_bytes(self, relative: Path, raw: bytes) -> None:
        self.path(relative).write_bytes(raw)

    def commit(self, message: str) -> None:
        git(self.dir, "add", "-A")
        git(self.dir, *GIT_IDENTITY, "commit", "-qm", message)

    def commit_force(self, message: str) -> None:
        """Commit without letting .gitattributes normalise the line endings."""
        git(self.dir, "add", "-A", "-f")
        git(self.dir, *GIT_IDENTITY, "commit", "-qm", message)

    def cleanup(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


class CheckDashboardsConfigMapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = Tree()
        self.addCleanup(self.tree.cleanup)

    def test_committed_tree_matches(self) -> None:
        result = run(CHECKER, self.tree.dir)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("matches", result.stdout)

    def test_crlf_working_tree_still_passes(self) -> None:
        # The Windows case. The blob is LF, the checkout is CRLF, and the
        # comparison must ignore the difference or the check is useless locally.
        for relative in (SOURCE, CONFIGMAP):
            raw = self.tree.path(relative).read_bytes()
            self.tree.write_bytes(relative, raw.replace(b"\n", b"\r\n"))

        result = run(CHECKER, self.tree.dir)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_edited_source_committed_without_regenerating_fails(self) -> None:
        source = self.tree.read(SOURCE)
        self.tree.write_bytes(
            SOURCE,
            source.replace("Searches over time", "Searches over time EDITED", 1).encode(),
        )
        self.tree.commit("edit source only")

        result = run(CHECKER, self.tree.dir)
        self.assertEqual(1, result.returncode)
        self.assertIn("first difference at character", result.stdout)

    def test_committed_crlf_fails_even_though_yaml_parses_it(self) -> None:
        # The load-bearing case: yaml.safe_load normalises CR away, so a
        # parse-and-compare check passes here. Only the byte check catches it.
        raw = self.tree.path(SOURCE).read_bytes()
        self.tree.write_bytes(SOURCE, raw.replace(b"\n", b"\r\n"))
        self.tree.commit_force("commit CRLF source")

        result = run(CHECKER, self.tree.dir)
        self.assertEqual(1, result.returncode)
        self.assertIn("committed line(s) end with a carriage return", result.stdout)

    def test_renamed_configmap_key_fails(self) -> None:
        text = self.tree.read(CONFIGMAP).replace(f"{KEY}: |", "dashboards.json: |", 1)
        self.tree.write_bytes(CONFIGMAP, text.encode())
        self.tree.commit("rename key")

        result = run(CHECKER, self.tree.dir)
        self.assertEqual(1, result.returncode)
        self.assertIn("no `dashboards.ndjson: |` line", result.stderr + result.stdout)

    def test_not_a_git_repository_fails_with_a_readable_message(self) -> None:
        # The check reads HEAD, so a plain directory cannot satisfy it. The
        # failure has to say why rather than raising a traceback.
        plain = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, plain, True)
        for relative in (SOURCE, CONFIGMAP):
            target = plain / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, target)

        result = run(CHECKER, plain)
        self.assertEqual(1, result.returncode)
        self.assertIn("cannot read HEAD", result.stdout + result.stderr)


class GenerateDashboardsConfigMapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = Tree()
        self.addCleanup(self.tree.cleanup)

    def test_regenerated_configmap_satisfies_the_checker(self) -> None:
        result = run(GENERATOR, self.tree.dir)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertNotIn(b"\r", self.tree.path(CONFIGMAP).read_bytes())

        self.tree.commit("regenerate")
        checked = run(CHECKER, self.tree.dir)
        self.assertEqual(0, checked.returncode, checked.stdout + checked.stderr)

    def test_generator_reads_the_blob_not_the_working_tree(self) -> None:
        # Contaminate the working copy only. The blob is clean, so the generated
        # file must be clean too - this is the Windows trap.
        raw = self.tree.path(SOURCE).read_bytes()
        self.tree.write_bytes(SOURCE, raw.replace(b"\n", b"\r\n"))

        result = run(GENERATOR, self.tree.dir)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertNotIn(b"\r", self.tree.path(CONFIGMAP).read_bytes())


if __name__ == "__main__":
    unittest.main()