#!/usr/bin/env bash
# Smoke test against a running instance of the service.
#
#   ./scripts/smoke_test.sh                     # health, Swagger and OpenAPI (no LLM call, no cost)
#   RUN_ESTIMATE=1 ./scripts/smoke_test.sh      # also POSTs a sample transcription (real LLM call)
#
# Env vars: BASE_URL (default http://127.0.0.1:8000), TRANSCRIPT (sample file to estimate),
#           WAIT_SECONDS (how long to wait for the service to come up, default 30).
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TRANSCRIPT="${TRANSCRIPT:-$SCRIPT_DIR/../../examples/transcripts/reunion-taller-mecanico.txt}"
WAIT_SECONDS="${WAIT_SECONDS:-30}"

fail() { echo "✗ $*" >&2; exit 1; }

echo "→ Waiting for $BASE_URL/health (up to ${WAIT_SECONDS}s)"
for ((i = 0; i < WAIT_SECONDS; i++)); do
  curl -fsS "$BASE_URL/health" >/dev/null 2>&1 && break
  sleep 1
done
health="$(curl -fsS "$BASE_URL/health")" || fail "service is not healthy"
echo "$health" | grep -q '"status":"ok"' || fail "unexpected health payload: $health"
echo "✓ GET /health → $health"

curl -fsS -o /dev/null "$BASE_URL/docs" || fail "Swagger UI (/docs) is not reachable"
echo "✓ GET /docs"

curl -fsS "$BASE_URL/openapi.json" | grep -q '"/api/v1/estimate"' \
  || fail "/api/v1/estimate is missing from the OpenAPI schema"
echo "✓ GET /openapi.json documents POST /api/v1/estimate"

if [[ "${RUN_ESTIMATE:-0}" == "1" ]]; then
  command -v jq >/dev/null || fail "jq is required for RUN_ESTIMATE=1"
  echo "→ POST /api/v1/estimate with $(basename "$TRANSCRIPT") (real LLM call)"
  response="$(jq -Rs '{transcription: .}' "$TRANSCRIPT" \
    | curl -fsS -X POST "$BASE_URL/api/v1/estimate" -H "Content-Type: application/json" -d @-)" \
    || fail "estimation request failed"
  echo "$response" | jq -e '.estimation | length > 0' >/dev/null || fail "empty estimation"
  echo "$response" | jq -r '"✓ \(.provider)/\(.model) · \(.usage.total_tokens) tokens · \(.latency_ms) ms · finish=\(.finish_reason)"'
  echo "$response" | jq -r '.estimation'
fi

echo "Smoke test passed."
