#!/usr/bin/env python3
"""Fail closed on malformed or incomplete ES snapshot responses, offline only."""
import json
import sys


def valid(doc, mode, expected):
    if not isinstance(doc, dict):
        return False
    if mode == "status":
        snapshots = doc.get("snapshots")
        return (isinstance(snapshots, list) and len(snapshots) == 1
                and isinstance(snapshots[0], dict)
                and snapshots[0].get("snapshot") == expected
                and snapshots[0].get("state") == "SUCCESS")
    if mode == "created":
        snapshot = doc.get("snapshot")
        if not isinstance(snapshot, dict) or snapshot.get("snapshot") != expected or snapshot.get("state") != "SUCCESS":
            return False
        shards = snapshot.get("shards")
        if not isinstance(shards, dict):
            return False
        total, successful, failed = (shards.get(k) for k in ("total", "successful", "failed"))
        return (type(total) is int and total > 0 and type(successful) is int
                and type(failed) is int and successful == total and failed == 0)
    return False


def main():
    if len(sys.argv) != 3:
        return 2
    try:
        doc = json.load(sys.stdin)
    except (ValueError, UnicodeError):
        return 1
    return 0 if valid(doc, sys.argv[1], sys.argv[2]) else 1


if __name__ == "__main__":
    sys.exit(main())
