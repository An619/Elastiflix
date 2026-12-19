"""The unaudited legacy deck must fail before producing or overwriting a PPTX."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/decks/elastiflix-deck.pptx"


class DeckSafetyTests(unittest.TestCase):
    def test_generation_fails_closed_without_touching_output(self):
        before = OUTPUT.read_bytes() if OUTPUT.exists() else None
        result = subprocess.run(
            [sys.executable, str(ROOT / "build_deck.py")],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Deck generation is disabled", result.stderr)
        self.assertIn("docs/decks/README.md", result.stderr)
        after = OUTPUT.read_bytes() if OUTPUT.exists() else None
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
