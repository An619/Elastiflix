#!/usr/bin/env python3
"""Fail CI when the dashboards ConfigMap drifts from its source .ndjson.

`kubernetes/elastic-stack/kibana-dashboards-cm.yaml` embeds a verbatim copy of
`elk/kibana/dashboards.ndjson`, because Kibana saved objects are not Kubernetes
resources and a Job has to POST them. Nothing in the manifest can express that
copy relationship, so nothing stops the two from diverging: edit the exporter
output, commit the .ndjson, and Argo keeps loading yesterday's dashboards with no
error anywhere.

Both sides are read from the committed blobs (`git show HEAD:<path>`), not from
the working tree, for two reasons:

1. The working tree is not portable. With `core.autocrlf=input` a Windows
   checkout is CRLF while the blob is LF, so a working-tree comparison fails on
   every Windows machine and passes on every Linux one. A check that disagrees
   with itself by platform gets ignored within a week.

2. The blob is what Argo deploys and what CI gates. Whether a local checkout has
   CRLF is a checkout artifact with no effect on the cluster.

Contamination is still catchable, and that is the second property checked: a
committed blob containing carriage returns means a file was committed without
normalisation, and Kibana accepts the result, so the loaded dashboards differ
from the reviewed file while every other check passes. That check has to read
bytes: YAML normalises line breaks inside a block scalar and Python's text mode
normalises them again, so a CRLF-contaminated file round-trips to an identical
string.

Usage: check-dashboards-configmap.py [repo-root]
Exit code 0 only when both committed blobs match byte-for-byte and have no CR.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SOURCE = "elk/kibana/dashboards.ndjson"
CONFIGMAP = "kubernetes/elastic-stack/kibana-dashboards-cm.yaml"
KEY = "dashboards.ndjson"


def committed_blob(root: Path, relative: str) -> bytes:
    """Read a path as Git stores it, so the comparison is platform-independent."""
    completed = subprocess.run(
        ["git", "-C", str(root), "show", f"HEAD:{relative}"],
        capture_output=True,
        text=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(
            f"FAIL cannot read HEAD:{relative}. Is it committed?\n{detail}"
        )
    return completed.stdout


def carriage_return_lines(raw: bytes, relative: str) -> str:
    """Name the lines that end with CR, so the fix is a line number, not a hunt."""
    lines = [
        str(number)
        for number, line in enumerate(raw.split(b"\n"), start=1)
        if line.endswith(b"\r")
    ]
    return (
        f"{relative}: {len(lines)} committed line(s) end with a carriage return "
        f"(lines {', '.join(lines)}); the file was committed without "
        "normalisation"
    )


def first_difference(source: str, embedded: str) -> str:
    """Describe the first divergence, because a 22 KB line has no readable diff."""
    limit = min(len(source), len(embedded))
    for index in range(limit):
        if source[index] != embedded[index]:
            line = source.count("\n", 0, index) + 1
            return (
                f"first difference at character {index} (source line {line}): "
                f"source has {source[index]!r}, configmap has {embedded[index]!r}"
            )
    return (
        f"identical for the first {limit} characters, then lengths differ: "
        f"source is {len(source)} characters, configmap is {len(embedded)}"
    )


def load_embedded(raw: bytes) -> str:
    import yaml

    document = yaml.safe_load(raw.decode("utf-8"))
    data = document.get("data") or {}
    if KEY not in data:
        raise SystemExit(
            f"FAIL {CONFIGMAP}: no `data.{KEY}` key. The loader Job mounts this "
            "ConfigMap at /etc/dashboards and reads that exact filename, so a "
            "rename here breaks the Job at runtime, not at apply time."
        )
    return data[KEY]


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path.cwd()

    source_raw = committed_blob(root, SOURCE)
    configmap_raw = committed_blob(root, CONFIGMAP)

    problems = [
        carriage_return_lines(raw, relative)
        for raw, relative in ((source_raw, SOURCE), (configmap_raw, CONFIGMAP))
        if b"\r" in raw
    ]

    # Only safe to decode once CR is ruled out: text mode would hide it.
    source = source_raw.decode("utf-8")
    embedded = load_embedded(configmap_raw)
    if source != embedded:
        problems.append(first_difference(source, embedded))

    if problems:
        print(f"FAIL {CONFIGMAP} does not match {SOURCE}")
        for problem in problems:
            print(f"  - {problem}")
        print(
            "\nRegenerate the ConfigMap from the committed blob, never from the "
            "working tree, then commit both:\n"
            "  python scripts/generate-dashboards-configmap.py\n"
            "If a committed blob has carriage returns, the file was added "
            "without normalisation. .gitattributes sets eol=lf; re-add the file "
            "with `git add --renormalize <path>`."
        )
        return 1

    objects = [json.loads(line) for line in source.splitlines() if line.strip()]
    kinds: dict[str, int] = {}
    for obj in objects:
        kind = obj.get("type", "?")
        kinds[kind] = kinds.get(kind, 0) + 1
    summary = ", ".join(f"{count} {kind}" for kind, count in sorted(kinds.items()))
    print(f"OK  {CONFIGMAP} matches {SOURCE} (committed blobs)")
    print(f"    {len(source_raw)} bytes, {len(objects)} objects ({summary}), no CR")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))