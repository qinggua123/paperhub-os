#!/usr/bin/env bash
# Smoke test a running PaperHub deployment.
# Usage: bash scripts/smoke_test.sh [base_url]   (default internal API http://127.0.0.1:18476)
set -u
base="${1:-http://127.0.0.1:18476}"
fail=0

check() {
  name="$1"; url="$2"; expect="$3"
  body="$(curl -s -m 15 "$url")" || { echo "FAIL $name (curl error)"; fail=1; return; }
  case "$body" in
    *"$expect"*) echo "PASS $name" ;;
    *) echo "FAIL $name: expected to contain '$expect', got: $(echo "$body" | head -c 200)"; fail=1 ;;
  esac
}

check "health"        "$base/health"                          '"status":"ok"'
check "frontend page" "$base/"                                'PaperHub'
check "sources"       "$base/api/v1/sources"                  'arxiv'
check "search"        "$base/api/v1/search?q=transformer&limit=3" '"results"'
check "papers list"   "$base/api/v1/papers?limit=1"           '"total"'

if [ "$fail" -eq 0 ]; then echo "smoke test OK: $base"; else echo "smoke test FAILED: $base"; fi
exit "$fail"
