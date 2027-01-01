#!/usr/bin/env python3
"""Fingerprint selected committed catalog inputs. This is NOT a recovery proof.

Read-only: does not access Elasticsearch, containers, cloud accounts, or secrets.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
INPUTS = (
    "data-loader/movies/movies.json.gz",
    "data-loader/index-data.py",
    "data-loader/pip-requirements.txt",
    "data-loader/config/schema.json",
    "data-loader/config/inference_e5.json",
    "data-loader/config/inference_elser.json",
    "data-loader/config/inference_rerank.json",
    "elk/logstash/pipeline/movies.conf",
    "elk/logstash/pipeline-secure/movies.conf",
    "elk/logstash/templates/movies-template.json",
    "data-loader/integration-catalog-docker.py",
    "data-loader/recovery_candidate.py",
)


def fingerprint(root=ROOT, paths=INPUTS):
    root = Path(root).resolve()
    try:
        commit = subprocess.run(["git", "rev-parse", "--verify", "HEAD^{commit}"], cwd=root,
                                check=True, capture_output=True, text=True, timeout=15).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Cannot identify committed catalog inputs.") from None
    if len(commit) not in (40, 64) or any(c not in "0123456789abcdef" for c in commit):
        raise RuntimeError("Unexpected Git commit ID.")
    entries=[]
    for relative in paths:
        # Git tree paths use forward slashes. Reject both POSIX and Windows
        # absolute/drive paths on every host, including Windows rooted paths.
        if not isinstance(relative, str) or not relative or "\\" in relative:
            raise ValueError("invalid input path")
        posix = PurePosixPath(relative)
        windows = PureWindowsPath(relative)
        if posix.is_absolute() or windows.drive or windows.root or ".." in posix.parts or not posix.parts:
            raise ValueError("invalid input path")
        path = root.joinpath(*posix.parts)
        # Reject symlinked parents as well as the leaf: following a symlinked
        # directory could fingerprint data outside the selected checkout.
        if any(root.joinpath(*posix.parts[:i]).is_symlink() for i in range(1, len(posix.parts) + 1)) or not path.is_file():
            raise RuntimeError(f"Input missing or not a regular file: {relative}")
        try:
            content = path.read_bytes()
            committed = subprocess.run(["git", "show", f"{commit}:{relative}"], cwd=root, check=True,
                                       capture_output=True, timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError(f"Input is unreadable or not committed: {relative}") from None
        if content != committed:
            raise RuntimeError(f"Input differs from committed release: {relative}")
        entries.append({"path":relative,"bytes":len(content),"sha256":hashlib.sha256(content).hexdigest()})
    return {"commit":commit,"inputs":entries,"status":"partial_input_fingerprint_only",
            "limitations":["Does not prove live-index parity or data authority.",
                "Does not verify external image digests, packages, models, credentials or services.",
                "Does not measure recovery time or authorize changes to existing backups."]}


def main():
    try:
        result=fingerprint()
    except (ValueError, RuntimeError) as error:
        print(f"Catalog fingerprint failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
