"""Offline retention model for synthetic examples, not an Elasticsearch cleanup tool.

No network, storage, Elasticsearch API, or deletion support. Input and validation
claims are supplied by the caller and are not independently verified. Never use
its output as authorization to delete a snapshot.
"""
from datetime import datetime, timedelta, timezone


def classify(snapshots, now):
    """Classify a complete synthetic inventory into protected/advisory candidates.

    Every entry must contain a unique name, UTC-aware completion time, state, and
    a boolean ``restore_verified``. Any uncertainty rejects the whole inventory.
    """
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise ValueError("now must be UTC-aware")
    if not isinstance(snapshots, list) or not snapshots:
        raise ValueError("a non-empty complete inventory is required")
    names = set()
    for item in snapshots:
        if not isinstance(item, dict) or set(item) != {"name", "completed", "state", "restore_verified"}:
            raise ValueError("invalid snapshot record")
        name, completed = item["name"], item["completed"]
        if not isinstance(name, str) or not name or name in names:
            raise ValueError("snapshot names must be non-empty and unique")
        names.add(name)
        if (not isinstance(completed, datetime) or completed.tzinfo is None
                or completed.utcoffset() != timedelta(0) or completed > now):
            raise ValueError("completion time must be UTC-aware and not in the future")
        if item["state"] not in {"SUCCESS", "FAILED", "PARTIAL"} or type(item["restore_verified"]) is not bool:
            raise ValueError("invalid state or verification flag")
        if item["restore_verified"] and item["state"] != "SUCCESS":
            raise ValueError("only a successful snapshot can be restore-verified")
    verified = [item for item in snapshots if item["restore_verified"]]
    if not verified:
        raise ValueError("no restore-verified good copy; protect the entire inventory")
    # Protect every newest verified copy if completion timestamps tie.
    newest = max(item["completed"] for item in verified)
    protected, advisory = [], []
    for item in snapshots:
        if (not item["restore_verified"] or item["completed"] == newest
                or now - item["completed"] < timedelta(days=30)):
            protected.append(item["name"])
        else:
            advisory.append(item["name"])
    return {"protected": protected, "advisory_only": advisory}
