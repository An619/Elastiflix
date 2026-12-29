"""Synthetic offline schedule/teardown decision model; not an operational gate.

All observations are supplied by the caller and are untrusted. This module has
no persistence, network, scheduling, Elasticsearch, or teardown integration.
"""
from datetime import datetime, timedelta


def _utc_time(value, field, now=None):
    if (not isinstance(value, datetime) or value.tzinfo is None
            or value.utcoffset() != timedelta(0)):
        raise ValueError(f"{field} must be a UTC-aware datetime")
    if now is not None and value > now:
        raise ValueError(f"{field} must not be in the future")
    return value


def evaluate(*, now, environment, cluster_state, elasticsearch_available,
             catalog_verification, last_snapshot, teardown_requested_at):
    """Evaluate caller-supplied observations; never performs any action.

    A daily run is due at 24 elapsed hours since the latest successful complete
    snapshot, or when no such snapshot is known. Teardown is eligible only with
    a successful snapshot started after both the teardown request and verification of the same catalog. These
    synthetic conditions are necessary, not sufficient, for a real teardown.
    """
    _utc_time(now, "now")
    if environment not in ("staging", "production"):
        raise ValueError("invalid environment")
    if cluster_state not in ("running", "absent"):
        raise ValueError("unknown cluster state")
    if type(elasticsearch_available) is not bool:
        raise ValueError("availability must be boolean")
    if cluster_state == "absent" and elasticsearch_available:
        raise ValueError("absent cluster cannot have an available local Elasticsearch")

    if teardown_requested_at is not None:
        _utc_time(teardown_requested_at, "teardown_requested_at", now)

    if catalog_verification is not None:
        if (not isinstance(catalog_verification, dict)
                or set(catalog_verification) != {"environment", "catalog_id", "verified_at"}
                or catalog_verification["environment"] != environment
                or not isinstance(catalog_verification["catalog_id"], str)
                or not catalog_verification["catalog_id"].strip()):
            raise ValueError("invalid catalog verification")
        _utc_time(catalog_verification["verified_at"], "verified_at", now)

    if last_snapshot is not None:
        fields = {"environment", "catalog_id", "started_at", "completed_at", "state", "complete_shards"}
        if (not isinstance(last_snapshot, dict) or set(last_snapshot) != fields
                or last_snapshot["environment"] != environment
                or not isinstance(last_snapshot["catalog_id"], str)
                or not last_snapshot["catalog_id"].strip()
                or last_snapshot["state"] not in ("SUCCESS", "FAILED", "PARTIAL")
                or type(last_snapshot["complete_shards"]) is not bool):
            raise ValueError("invalid snapshot observation")
        started = _utc_time(last_snapshot["started_at"], "started_at", now)
        completed = _utc_time(last_snapshot["completed_at"], "completed_at", now)
        if started > completed:
            raise ValueError("snapshot completion precedes start")
        if last_snapshot["state"] != "SUCCESS" and last_snapshot["complete_shards"]:
            raise ValueError("failed or partial snapshot cannot have complete shards")

    if cluster_state == "absent":
        return {"daily": "cluster_absent", "teardown": "not_applicable"}
    if not elasticsearch_available:
        return {"daily": "unknown", "teardown": "blocked"}

    good = (last_snapshot is not None and last_snapshot["state"] == "SUCCESS"
            and last_snapshot["complete_shards"])
    due = not good or now - last_snapshot["completed_at"] >= timedelta(hours=24)
    eligible = (good and teardown_requested_at is not None and catalog_verification is not None
                and last_snapshot["catalog_id"] == catalog_verification["catalog_id"]
                and last_snapshot["started_at"] >= catalog_verification["verified_at"]
                and last_snapshot["started_at"] >= teardown_requested_at)
    # A stale snapshot cannot satisfy the required before-teardown snapshot.
    eligible = eligible and not due
    return {"daily": "due" if due else "not_due",
            "teardown": "eligible_for_further_checks" if eligible else "blocked"}
