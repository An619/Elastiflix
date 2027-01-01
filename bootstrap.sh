#!/usr/bin/env bash
# This former local-cluster bootstrap is intentionally disabled.
# It performs no resource discovery, provisioning, or cleanup.
printf '%s\n' \
  'This bootstrap path is retired. Elastiflix deployment targets AWS only.' \
  'Do not run legacy cluster bootstrap instructions.' \
  'See docs/production-readiness-tracker.md for current review gates.' >&2
exit 2
