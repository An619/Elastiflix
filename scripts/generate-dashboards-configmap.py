#!/usr/bin/env python3
"""Regenerate the dashboards ConfigMap from the committed .ndjson blob.

Read this before "fixing" a drift failure by copying the working-tree file:

The working tree is not the source of truth on Windows. With
`core.autocrlf=input` Git stores LF but checks out CRLF, so a generator that
reads `elk/kibana/dashboards.ndjson` from disk embeds 15 carriage returns into
the ConfigMap. `kubectl apply` accepts it, Kibana parses it, and the results are
byte-different from the reviewed file. Nothing fails. That is why this script
reads the blob through `git show HEAD:` and asserts no CR before writing.

This script deliberately has no third-party imports. Installing PyYAML in CI
pins nothing and runs whatever setup scripts a resolution picks, which the Sonar
rules githubactions:S8541 and S8544 both flag. The round-trip check therefore
re-reads the block scalar positionally, using the same rule the drift check uses.

Usage: generate-dashboards-configmap.py [repo-root]
Exit code 0 only when the written file round-trips to the source byte-for-byte.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SOURCE = "elk/kibana/dashboards.ndjson"
CONFIGMAP = Path("kubernetes/elastic-stack/kibana-dashboards-cm.yaml")
KEY = "dashboards.ndjson"

KEY_LINE = f"  {KEY}: |"
INDENT = "    "

HEADER = """\
# GENERATED FILE - do not edit by hand.
# Regenerate with: python scripts/generate-dashboards-configmap.py
# Source: {source} (read from the committed blob, not from the working tree).
# Drift is a CI failure: scripts/check-dashboards-configmap.py
apiVersion: v1
kind: ConfigMap
metadata:
  name: elastiflix-kibana-dashboards
  namespace: elastic-stack
data:
"""


def committed_blob(root: Path, source: str) -> str:
    """Read the source as Git stores it, so line endings are the reviewed ones."""
    completed = subprocess.run(
        ["git", "-C", str(root), "show", f"HEAD:{source}"],
        capture_output=True,
        text=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(
            f"FAIL cannot read HEAD:{source} - is the file committed?\n{detail}"
        )
    raw = completed.stdout
    if b"\r" in raw:
        # Not reachable through Git's own object store under autocrlf, so it
        # would mean the blob itself is dirty and needs a separate fix.
        count = len([line for line in raw.split(b"\n") if line.endswith(b"\r")])
        raise SystemExit(
            f"FAIL HEAD:{source} contains {count} line(s) ending in CR. The "
            "committed blob is contaminated; normalise the file and commit it "
            "before regenerating."
        )
    return raw.decode("utf-8")


def render(source_text: str) -> str:
    body = "".join(f"{INDENT}{line}\n" for line in source_text.splitlines())
    return HEADER.format(source=SOURCE) + f"  {KEY}: |\n" + body


def extract_block_scalar(raw: bytes) -> str:
    """Read the value back the way the drift check does, to prove it round-trips."""
    text = raw.decode("utf-8")
    lines = text.split("\n")

    start = None
    for index, line in enumerate(lines):
        if line == KEY_LINE:
            start = index + 1
            break
    if start is None:
        raise SystemExit(f"FAIL wrote no `{KEY_LINE.strip()}` line into {CONFIGMAP}")

    body: list[str] = []
    for line in lines[start:]:
        if line.startswith(INDENT):
            body.append(line[len(INDENT):])
        elif line == "":
            continue
        else:
            break

    embedded = "\n".join(body)
    if body and text.endswith("\n"):
        embedded += "\n"
    return embedded


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path.cwd()
    target = root / CONFIGMAP

    source_text = committed_blob(root, SOURCE)
    target.write_text(render(source_text), encoding="utf-8", newline="\n")

    # Round-trip before declaring success: a generator that writes a file the
    # drift check rejects is worse than no generator.
    written = target.read_bytes()
    if b"\r" in written:
        raise SystemExit(f"FAIL wrote carriage returns into {CONFIGMAP}")
    recovered = extract_block_scalar(written)
    if recovered != source_text:
        raise SystemExit(
            f"FAIL round-trip mismatch in {CONFIGMAP}: wrote "
            f"{len(recovered)} characters, source is {len(source_text)}"
        )

    print(f"wrote {CONFIGMAP}")
    print(f"  {len(written)} bytes, {len(source_text.splitlines())} objects, no CR")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))