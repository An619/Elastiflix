"""Offline candidate comparison for a recovery drill, not a cutover tool.

Compares a complete expected collection with a complete set of Elasticsearch
hits. This function performs no network requests, index changes or alias changes.
The caller must independently establish source authority, a consistent complete
snapshot of hits, mapping compatibility and successful application searches.
Passing this check alone must never authorize a production cutover.
"""
import json


def _canonical(value):
    # Reject values JSON cannot faithfully represent (including NaN/infinity).
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def complete_search_hits(response):
    """Extract only a complete single-page Elasticsearch search response.

    This is intentionally limited to responses containing every hit; callers
    with larger datasets need a separately reviewed consistent pagination plan.
    """
    if not isinstance(response, dict) or response.get("timed_out") is not False or response.get("terminated_early", False) is not False:
        raise ValueError("search was incomplete or timed out")
    shards = response.get("_shards")
    if (not isinstance(shards, dict) or not isinstance(shards.get("total"), int) or
            isinstance(shards.get("total"), bool) or shards["total"] < 1 or
            type(shards.get("successful")) is not int or shards["successful"] != shards["total"] or
            type(shards.get("failed")) is not int or shards["failed"] != 0):
        raise ValueError("search has incomplete shards")
    result = response.get("hits")
    if not isinstance(result, dict) or not isinstance(result.get("hits"), list):
        raise ValueError("search results missing")
    total = result.get("total")
    if (not isinstance(total, dict) or total.get("relation") != "eq" or
            not isinstance(total.get("value"), int) or isinstance(total.get("value"), bool) or
            total["value"] != len(result["hits"])):
        raise ValueError("search does not contain all hits")
    return result["hits"]


def compare_candidate(expected, hits, candidate_index):
    """Compare complete {id: document} expectations with candidate search hits.

    Document IDs must be nonempty strings and the `_index` of every hit must be
    exactly the designated candidate. Duplicate, missing, unexpected, invalid or
    changed documents cause a failure. Results contain aggregate counts only.
    """
    if not isinstance(candidate_index, str) or not candidate_index.strip():
        raise ValueError("a concrete candidate index name is required")
    if not isinstance(expected, dict) or not expected:
        raise ValueError("a nonempty expected document map is required")
    normalized = {}
    for doc_id, document in expected.items():
        if not isinstance(doc_id, str) or not doc_id or not isinstance(document, dict):
            raise ValueError("invalid expected document")
        normalized[doc_id] = _canonical(document)

    seen = set()
    changed = unexpected = duplicate = invalid = 0
    for hit in hits:
        if not isinstance(hit, dict) or hit.get("_index") != candidate_index:
            invalid += 1
            continue
        doc_id, source = hit.get("_id"), hit.get("_source")
        if not isinstance(doc_id, str) or not doc_id or not isinstance(source, dict):
            invalid += 1
            continue
        if doc_id in seen:
            duplicate += 1
            continue
        seen.add(doc_id)
        if doc_id not in normalized:
            unexpected += 1
        elif _canonical(source) != normalized[doc_id]:
            changed += 1

    missing = len(normalized.keys() - seen)
    verified = not (missing or unexpected or changed or duplicate or invalid)
    return {"verified": verified, "expected": len(normalized), "seen": len(seen),
            "missing": missing, "unexpected": unexpected, "changed": changed,
            "duplicate": duplicate, "invalid": invalid}
