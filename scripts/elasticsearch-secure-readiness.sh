#!/usr/bin/env bash
# Candidate authenticated readiness probe for a future coordinated rollout.
# Not wired into the legacy StatefulSet. Never prints credentials or response.
set -u

secure_readiness() {
  local ca_file=$1 header_file=$2 body size
  local -a headers=()
  [[ -r "$ca_file" && -r "$header_file" ]] || return 1
  size=$(LC_ALL=C wc -c < "$header_file" 2>/dev/null) || return 1
  [[ "$size" =~ ^[[:space:]]*[0-9]+[[:space:]]*$ ]] || return 1
  (( size > 0 && size <= 4096 )) || return 1
  mapfile -t headers < "$header_file" 2>/dev/null || return 1
  [[ ${#headers[@]} -eq 1 ]] || return 1
  [[ ${headers[0]} =~ ^Authorization:\ ApiKey\ [A-Za-z0-9+/=_-]+$ ]] || return 1
  # Only the path to the header file reaches argv. Disable curl configuration,
  # proxies and redirects. The CA must verify a certificate with IP SAN
  # 127.0.0.1; never fall back to plaintext or disabled verification.
  body=$(curl -q --silent --fail --noproxy '*' --proto '=https' \
    --connect-timeout 1 --max-time 3 --max-filesize 16384 \
    --cacert "$ca_file" --header "@$header_file" \
    'https://127.0.0.1:9200/_cluster/health?wait_for_status=yellow&timeout=1s&filter_path=status,timed_out' 2>/dev/null) || return 1
  # filter_path limits the response to these exact fields. Accept only the
  # expected compact JSON object, in either field order, with optional space.
  local first='^[[:space:]]*\{[[:space:]]*"status"[[:space:]]*:[[:space:]]*"(green|yellow)"[[:space:]]*,[[:space:]]*"timed_out"[[:space:]]*:[[:space:]]*false[[:space:]]*\}[[:space:]]*$'
  local second='^[[:space:]]*\{[[:space:]]*"timed_out"[[:space:]]*:[[:space:]]*false[[:space:]]*,[[:space:]]*"status"[[:space:]]*:[[:space:]]*"(green|yellow)"[[:space:]]*\}[[:space:]]*$'
  [[ "$body" =~ $first || "$body" =~ $second ]]
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  secure_readiness "/usr/share/elasticsearch/config/probe/ca.crt" \
    "/usr/share/elasticsearch/config/probe/authorization"
fi
