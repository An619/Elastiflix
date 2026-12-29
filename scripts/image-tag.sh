#!/usr/bin/env bash
# Produce the display tag for a GitHub commit; image digests remain canonical.
set -euo pipefail

sha="${1:-}"
if [[ ! "$sha" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Expected a 40-character lowercase Git commit SHA." >&2
  exit 1
fi
printf '%s\n' "${sha:0:7}"
