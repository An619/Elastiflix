#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
SCRIPT="$ROOT/scripts/elasticsearch-snapshot.sh"
TEMP_DIR=$(mktemp -d)
trap 'rm -rf "$TEMP_DIR"' EXIT
mkdir -p "$TEMP_DIR/bin"
printf 'test-api-key\n' > "$TEMP_DIR/api-key"
printf 'test CA\n' > "$TEMP_DIR/ca.crt"
: > "$TEMP_DIR/curl.log"

cat > "$TEMP_DIR/bin/curl" <<'MOCK_CURL'
#!/usr/bin/env bash
set -euo pipefail
method=GET
url=
body=
write_out=
previous=
for arg in "$@"; do
  case "$previous" in
    --request) method=$arg ;;
    --url) url=$arg ;;
    --data-binary) body=$arg ;;
    --write-out) write_out=$arg ;;
    --header)
      if [[ "$arg" == @* ]] && grep -Fq "Authorization: ApiKey test-api-key" "${arg#@}"; then
        printf 'auth-header=loaded\n' >> "$CURL_CAPTURE"
      fi
      ;;
  esac
  if [[ "$arg" == --request || "$arg" == --url || "$arg" == --data-binary || "$arg" == --write-out || "$arg" == --header ]]; then
    previous=$arg
  else
    previous=
  fi
done
printf 'request=%s %s\n' "$method" "$url" >> "$CURL_CAPTURE"
[[ -z "$body" ]] || printf 'body=%s\n' "$body" >> "$CURL_CAPTURE"
if [[ "$url" == */_status ]]; then
  if [[ -n ${MOCK_SNAPSHOT_STATUS+x} ]]; then printf '%s\n' "$MOCK_SNAPSHOT_STATUS"; else
    printf '%s\n' '{"snapshots":[{"snapshot":"elastiflix-manual-test","state":"SUCCESS"}]}'
  fi
elif [[ "$method" == PUT && "$url" == *'?wait_for_completion=true' ]]; then
  if [[ -n ${MOCK_CREATE_RESPONSE+x} ]]; then printf '%s\n' "$MOCK_CREATE_RESPONSE"; else
    printf '%s\n' '{"snapshot":{"snapshot":"elastiflix-manual-test","state":"SUCCESS","shards":{"total":1,"successful":1,"failed":0}}}'
  fi
elif [[ "$write_out" == '%{http_code}' ]]; then
  printf '%s' "${MOCK_INDEX_STATUS:-404}"
else
  printf '%s\n' '{"acknowledged":true,"accepted":true}'
fi
MOCK_CURL
chmod +x "$TEMP_DIR/bin/curl"

run_script() {
  env \
    PATH="$TEMP_DIR/bin:$PATH" \
    CURL_CAPTURE="$TEMP_DIR/curl.log" \
    ES_URL="https://elasticsearch.example.test:9200" \
    ES_API_KEY_FILE="$TEMP_DIR/api-key" \
    ES_CA_FILE="$TEMP_DIR/ca.crt" \
    "$SCRIPT" "$@"
}

assert_contains() {
  grep -Fq -- "$1" "$2" || { printf 'Expected to find %s in %s\n' "$1" "$2" >&2; exit 1; }
}

# Registration requires explicit environment, mode, and exact confirmation.
: > "$TEMP_DIR/curl.log"
if SNAPSHOT_BUCKET=elastiflix-dr-test AWS_REGION=us-east-2 run_script register >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Registration without environment unexpectedly succeeded' >&2; exit 1
fi
[[ ! -s "$TEMP_DIR/curl.log" ]] || { echo 'Invalid registration made an HTTP request' >&2; exit 1; }
: > "$TEMP_DIR/curl.log"
if SNAPSHOT_BUCKET=elastiflix-dr-test AWS_REGION=us-east-2 SNAPSHOT_ENVIRONMENT=staging SNAPSHOT_REPOSITORY_MODE=writer run_script register >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Registration without confirmation unexpectedly succeeded' >&2; exit 1
fi
[[ ! -s "$TEMP_DIR/curl.log" ]] || { echo 'Unconfirmed registration made an HTTP request' >&2; exit 1; }
: > "$TEMP_DIR/curl.log"
SNAPSHOT_BUCKET=elastiflix-dr-test AWS_REGION=us-east-2 SNAPSHOT_ENVIRONMENT=staging SNAPSHOT_REPOSITORY_MODE=writer \
  CONFIRM_REPOSITORY='REGISTER elastiflix-s3 writer elastiflix-dr-test/elastiflix/staging' run_script register >/dev/null
assert_contains 'auth-header=loaded' "$TEMP_DIR/curl.log"
assert_contains 'PUT https://elasticsearch.example.test:9200/_snapshot/elastiflix-s3' "$TEMP_DIR/curl.log"
assert_contains '"bucket":"elastiflix-dr-test"' "$TEMP_DIR/curl.log"
assert_contains '"base_path":"elastiflix/staging","readonly":false' "$TEMP_DIR/curl.log"
if grep -Fq 'test-api-key' "$TEMP_DIR/curl.log"; then
  echo 'API key leaked into curl arguments or request body' >&2; exit 1
fi
: > "$TEMP_DIR/curl.log"
SNAPSHOT_BUCKET=elastiflix-dr-test AWS_REGION=us-east-2 SNAPSHOT_ENVIRONMENT=production SNAPSHOT_REPOSITORY_MODE=readonly \
  CONFIRM_REPOSITORY='REGISTER elastiflix-s3 readonly elastiflix-dr-test/elastiflix/production' run_script register >/dev/null
assert_contains '"base_path":"elastiflix/production","readonly":true' "$TEMP_DIR/curl.log"
: > "$TEMP_DIR/curl.log"
if SNAPSHOT_BUCKET=elastiflix-dr-test AWS_REGION=us-east-2 SNAPSHOT_ENVIRONMENT=production SNAPSHOT_REPOSITORY_MODE=readwrite run_script register >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Invalid mode unexpectedly succeeded' >&2; exit 1
fi
[[ ! -s "$TEMP_DIR/curl.log" ]] || { echo 'Invalid mode made an HTTP request' >&2; exit 1; }
: > "$TEMP_DIR/curl.log"
if SNAPSHOT_BUCKET=elastiflix-dr-test AWS_REGION=us-east-2 SNAPSHOT_BASE_PATH=elastiflix/test SNAPSHOT_ENVIRONMENT=staging SNAPSHOT_REPOSITORY_MODE=writer run_script register >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Legacy path override unexpectedly succeeded' >&2; exit 1
fi
[[ ! -s "$TEMP_DIR/curl.log" ]] || { echo 'Legacy override made an HTTP request' >&2; exit 1; }
: > "$TEMP_DIR/curl.log"
if run_script apply-policy >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Unsafe policy unexpectedly accepted' >&2; exit 1
fi
assert_contains 'existing policies are not changed' "$TEMP_DIR/err"
[[ ! -s "$TEMP_DIR/curl.log" ]] || { echo 'Disabled policy made an HTTP request' >&2; exit 1; }

# HTTP 200 alone is not a successful backup: require exact snapshot and shards.
: > "$TEMP_DIR/curl.log"
run_script snapshot elastiflix-manual-test >"$TEMP_DIR/out"
assert_contains '"state":"SUCCESS"' "$TEMP_DIR/out"
for response in \
  '{"snapshot":{"snapshot":"elastiflix-manual-test","state":"PARTIAL","shards":{"total":1,"successful":0,"failed":1}}}' \
  '{"snapshot":{"snapshot":"wrong","state":"SUCCESS","shards":{"total":1,"successful":1,"failed":0}}}' \
  '{"snapshot":{"snapshot":"elastiflix-manual-test","state":"SUCCESS","shards":{"total":1,"successful":0,"failed":0}}}' \
  'not-json'; do
  if MOCK_CREATE_RESPONSE="$response" run_script snapshot elastiflix-manual-test >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
    echo 'Incomplete or invalid snapshot response unexpectedly accepted' >&2; exit 1
  fi
  assert_contains 'not a complete success' "$TEMP_DIR/err"
done

# Nested SUCCESS cannot authorize restore from a FAILED snapshot.
: > "$TEMP_DIR/curl.log"
if CONFIRM_RESTORE='RESTORE elastiflix-movies into elastiflix-movies from elastiflix-manual-test' \
  MOCK_SNAPSHOT_STATUS='{"snapshots":[{"snapshot":"elastiflix-manual-test","state":"FAILED","nested":{"state":"SUCCESS"}}]}' \
  run_script restore elastiflix-manual-test >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Nested success unexpectedly authorized restore' >&2; exit 1
fi
assert_contains 'snapshot is not marked SUCCESS' "$TEMP_DIR/err"
if grep -Fq '/_restore?wait_for_completion=true' "$TEMP_DIR/curl.log"; then
  echo 'Invalid snapshot triggered restore request' >&2; exit 1
fi

: > "$TEMP_DIR/curl.log"
if run_script restore elastiflix-manual-test >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Restore without explicit confirmation unexpectedly succeeded' >&2
  exit 1
fi
grep -Fq 'set CONFIRM_RESTORE=' "$TEMP_DIR/err"
[[ ! -s "$TEMP_DIR/curl.log" ]] || { echo 'Unconfirmed restore made an HTTP request' >&2; exit 1; }

: > "$TEMP_DIR/curl.log"
if env CONFIRM_RESTORE='RESTORE elastiflix-movies into elastiflix-movies from elastiflix-manual-test' MOCK_INDEX_STATUS=200 \
  PATH="$TEMP_DIR/bin:$PATH" CURL_CAPTURE="$TEMP_DIR/curl.log" \
  ES_URL="https://elasticsearch.example.test:9200" ES_API_KEY_FILE="$TEMP_DIR/api-key" ES_CA_FILE="$TEMP_DIR/ca.crt" \
  "$SCRIPT" restore elastiflix-manual-test >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Restore over an existing index unexpectedly succeeded' >&2
  exit 1
fi
grep -Fq 'target index already exists' "$TEMP_DIR/err"

: > "$TEMP_DIR/curl.log"
if env CONFIRM_RESTORE='RESTORE elastiflix-movies into elastiflix-movies from elastiflix-manual-test' \
  MOCK_SNAPSHOT_STATUS='{"snapshots":[{"state":"FAILED"}]}' \
  PATH="$TEMP_DIR/bin:$PATH" CURL_CAPTURE="$TEMP_DIR/curl.log" \
  ES_URL="https://elasticsearch.example.test:9200" ES_API_KEY_FILE="$TEMP_DIR/api-key" ES_CA_FILE="$TEMP_DIR/ca.crt" \
  "$SCRIPT" restore elastiflix-manual-test >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Restore from an unsuccessful snapshot unexpectedly succeeded' >&2
  exit 1
fi
grep -Fq 'snapshot is not marked SUCCESS' "$TEMP_DIR/err"
if grep -Fq '/_restore?wait_for_completion=true' "$TEMP_DIR/curl.log"; then
  echo 'Unsuccessful snapshot triggered a restore request' >&2
  exit 1
fi

: > "$TEMP_DIR/curl.log"
env CONFIRM_RESTORE='RESTORE elastiflix-movies into elastiflix-movies-dr-test from elastiflix-manual-test' \
  RESTORE_TARGET_INDEX=elastiflix-movies-dr-test \
  PATH="$TEMP_DIR/bin:$PATH" CURL_CAPTURE="$TEMP_DIR/curl.log" \
  ES_URL="https://elasticsearch.example.test:9200" ES_API_KEY_FILE="$TEMP_DIR/api-key" ES_CA_FILE="$TEMP_DIR/ca.crt" \
  "$SCRIPT" restore elastiflix-manual-test >"$TEMP_DIR/out"
assert_contains 'POST https://elasticsearch.example.test:9200/_snapshot/elastiflix-s3/elastiflix-manual-test/_restore?wait_for_completion=true' "$TEMP_DIR/curl.log"
assert_contains 'include_global_state":false' "$TEMP_DIR/curl.log"
assert_contains '"rename_replacement":"elastiflix-movies-dr-test"' "$TEMP_DIR/curl.log"
assert_contains 'Restore request completed' "$TEMP_DIR/out"


: > "$TEMP_DIR/curl.log"
if env ES_URL="http://elasticsearch.example.test:9200" \
  PATH="$TEMP_DIR/bin:$PATH" CURL_CAPTURE="$TEMP_DIR/curl.log" \
  ES_API_KEY_FILE="$TEMP_DIR/api-key" ES_CA_FILE="$TEMP_DIR/ca.crt" \
  "$SCRIPT" policy-status >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Plaintext HTTP endpoint unexpectedly accepted' >&2
  exit 1
fi
grep -Fq 'ES_URL must be an HTTPS URL' "$TEMP_DIR/err"
[[ ! -s "$TEMP_DIR/curl.log" ]] || { echo 'Rejected endpoint still made an HTTP request' >&2; exit 1; }

: > "$TEMP_DIR/curl.log"
if run_script restore 'Invalid Snapshot Name' >"$TEMP_DIR/out" 2>"$TEMP_DIR/err"; then
  echo 'Snapshot name outside the allowlist unexpectedly accepted' >&2
  exit 1
fi
grep -Fq 'snapshot name must be' "$TEMP_DIR/err"
[[ ! -s "$TEMP_DIR/curl.log" ]] || { echo 'Invalid snapshot name still made an HTTP request' >&2; exit 1; }

echo 'Elasticsearch snapshot script tests passed (mocked HTTP; no cluster or AWS calls).'
