#!/usr/bin/env python3
"""Regenerate the dashboards ConfigMap from the committed .ndjson blob.

Read this before "fixing" a drift failure by copying the working-tree file:

The working tree is not the source of truth on Windows. With
`core.autocrlf=input` Git stores LF but checks out CRLF, so a generator that
reads `elk/kibana/dashboards.ndjson` from disk embeds 15 carriage returns into
the ConfigMap. `kubectl apply` accepts it, Kibana parses it, and the results are
byte-different from the reviewed file. Nothing fails. That is why this script
reads the blob through `git show HEAD:` and asserts no CR before writing.

Usage: generate-dashboards-configmap.py [repo-root]
Exit code 0 only when the written file is byte-identical to a round-trip of the
confirmed-clean source.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SOURCE = "elk/kibana/dashboards.ndjson"
CONFIGMAP = Path("kubernetes/elastic-stack/kibana-dashboards-cm.yaml")
KEY = "dashboards.ndjson"

HEADER = """\
# GENERATED FILE - do not edit by hand.
# Regenerate with: python scripts/generate-dashboards-configmap.py
# Source: {source} (read from the committed blob, not the working tree).
# Drift is a CI failure: scripts/check-dashboards-configmap.py
apiVersion: v1
kind: ConfigMap
metadata:
  name: elastiflix-kibana-dashboards
  namespace: elastic-stack
  labels:
    app: kibana-loader
data:
  {key}: |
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


def render(source_text: str, source: str) -> str:
    body = "".join(f"    {line}\n" for line in source_text.splitlines())
    return HEADER.format(source=source, key=KEY) + body


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path.cwd()
    target = root / CONFIGMAP

    source_text = committed_blob(root, SOURCE)
    rendered = render(source_text, SOURCE)

    target.write_text(rendered, encoding="utf-8", newline="\n")

    # Round-trip before declaring success: a generator that writes a file the
    # drift check rejects is worse than no generator.
    written = target.read_bytes()
    if b"\r" in written:
        raise SystemExit(f"FAIL wrote carriage returns into {CONFIGMAP}")
    import yaml

    embedded = yaml.safe_load(written.decode("utf-8"))["data"][KEY]
    if embedded != source_text:
        raise SystemExit(
            f"FAIL round-trip mismatch in {CONFIGMAP}: wrote {len(embedded)} "
            f"characters, source is {len(source_text)}"
        )

    print(f"wrote {CONFIGMAP}")
    print(f"  {len(written)} bytes, {len(source_text.splitlines())} objects, no CR")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))