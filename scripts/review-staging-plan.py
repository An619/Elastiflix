#!/usr/bin/env python3
"""Offline, conservative first-pass review of Terraform plan JSON; never runs Terraform."""
import argparse
import json
import sys
from pathlib import Path


def review(plan, approved_addresses):
    """Return findings without printing provider values or other sensitive plan data."""
    errors = []
    if not isinstance(plan, dict):
        return ["Plan must be a JSON object."]
    version = plan.get("format_version")
    if not isinstance(version, str) or version.split(".")[0] != "1":
        errors.append("Unsupported or missing Terraform plan JSON format version.")
    if plan.get("errored") is not False:
        errors.append("Plan is errored or does not explicitly report a successful plan.")
    if plan.get("complete") is not True:
        errors.append("Plan is incomplete or does not explicitly report completeness.")
    if plan.get("applyable") is not True:
        errors.append("Plan is not applyable or does not explicitly report applyability.")
    if plan.get("deferred_changes"):
        errors.append("Plan contains deferred changes.")
    if plan.get("resource_drift"):
        errors.append("Plan contains resource drift; inspect it separately.")
    changes = plan.get("resource_changes")
    if not isinstance(changes, list):
        return errors + ["Missing resource_changes list."]
    seen, created = set(), set()
    for item in changes:
        if not isinstance(item, dict):
            errors.append("Malformed resource change.")
            continue
        address = item.get("address")
        if not isinstance(address, str) or not address or address in seen:
            errors.append("Missing or duplicate resource address.")
            continue
        seen.add(address)
        change = item.get("change")
        if not isinstance(change, dict):
            errors.append(f"{address}: malformed change.")
            continue
        if item.get("previous_address") or change.get("importing"):
            errors.append(f"{address}: moved or imported resource requires separate review.")
        actions = change.get("actions")
        mode = item.get("mode")
        if mode == "data" and actions in (["read"], ["no-op"]):
            continue
        if mode != "managed":
            errors.append(f"{address}: unexpected resource mode or data action.")
        elif actions == ["no-op"]:
            # A create-only staging root should not already manage resources.
            errors.append(f"{address}: existing managed resource; verify state isolation.")
        elif actions == ["create"]:
            created.add(address)
            if address not in approved_addresses:
                errors.append(f"{address}: create not on reviewed address list.")
        else:
            errors.append(f"{address}: non-create or unknown action requires separate review.")
    for address in sorted(approved_addresses - created):
        errors.append(f"{address}: approved create missing from plan.")
    if not created:
        errors.append("Plan has no managed creates to review.")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan_json", type=Path, help="Sensitive local output of terraform show -json on a saved plan")
    parser.add_argument("addresses", type=Path, help="Local JSON array of individually reviewed managed create addresses")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan_json.read_text(encoding="utf-8"))
        addresses = json.loads(args.addresses.read_text(encoding="utf-8"))
        if (not isinstance(addresses, list) or not addresses or
                any(not isinstance(x, str) or not x.strip() or x != x.strip() for x in addresses) or
                len(set(addresses)) != len(addresses)):
            raise ValueError("Address list must be a nonempty JSON array of unique nonblank strings")
        errors = review(plan, set(addresses))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"Cannot review plan: {type(exc).__name__}", file=sys.stderr)
        return 2
    if errors:
        for error in errors:
            print(f"BLOCK: {error}", file=sys.stderr)
        return 1
    print("First-pass structural check passed; this is NOT approval, an identity check, a cost estimate, or permission to apply.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
