#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

fail() {
  echo "FAIL: $*"
  exit 1
}

pass() {
  echo "PASS: $*"
}

echo "== NotebookLM Docker smoke test =="

if ! docker compose ps --status running | grep -q notebooklm-podcast-automator; then
  fail "Container is not running. Run ./scripts/docker-up.sh first."
fi
pass "Container is running"

HEALTH_JSON=""
for _ in $(seq 1 30); do
  if HEALTH_JSON="$(curl -fsS "http://127.0.0.1:8080/health" 2>/dev/null)"; then
    break
  fi
  sleep 2
done
[[ -n "${HEALTH_JSON}" ]] || fail "GET /health timed out"
echo "${HEALTH_JSON}" | grep -q '"status":"ok"' || fail "Health endpoint unexpected: ${HEALTH_JSON}"
pass "GET /health"

OPENAPI_JSON="$(curl -fsS "http://127.0.0.1:8080/openapi.json")"
echo "${OPENAPI_JSON}" | grep -q "NotebookLM Automator API" || fail "OpenAPI missing title"
pass "GET /openapi.json"

NOVNC_CODE="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:6080/vnc.html")"
[[ "${NOVNC_CODE}" == "200" ]] || fail "noVNC returned HTTP ${NOVNC_CODE}"
pass "GET /vnc.html (noVNC)"

CDP_JSON="$(docker compose exec -T notebooklm curl -fsS "http://127.0.0.1:9222/json/version")"
echo "${CDP_JSON}" | grep -q "Browser" || fail "Chrome CDP not reachable inside container"
pass "Chrome CDP /json/version"

echo ""
echo "All smoke checks passed."
echo "Manual step: open http://127.0.0.1:6080/vnc.html and confirm Google login if needed."
