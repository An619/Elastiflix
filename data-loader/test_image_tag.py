"""Tests for the short Docker image tag used by the publishing workflow."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "image-tag.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "docker-push.yml"


class ImageTagTests(unittest.TestCase):
    def run_tag(self, *args):
        return subprocess.run(
            ["bash", str(SCRIPT), *args], text=True, capture_output=True, check=False
        )

    def test_seven_characters_from_full_sha(self):
        result = self.run_tag("0123456789abcdef" * 2 + "01234567")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "0123456\n")

    def test_invalid_values_fail_without_a_tag(self):
        for value in ("", "1234567", "g" * 40, "A" * 40, "0" * 41, "0" * 39):
            with self.subTest(value=value):
                result = self.run_tag(value)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    def test_both_images_share_the_generated_tag_and_promote_by_digest(self):
        workflow = WORKFLOW.read_text()
        for image in ("frontend", "backend"):
            self.assertIn(
                f"tags: an619/elastiflix-{image}:${{{{ steps.image-tag.outputs.tag }}}}",
                workflow,
            )
            digest_var = image.upper() + "_DIGEST"
            self.assertIn(f"an619/elastiflix-{image}@${{{digest_var}}}", workflow)
        self.assertIn('echo "Source commit:', workflow)


if __name__ == "__main__":
    unittest.main()
