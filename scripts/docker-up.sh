#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

PROFILE_DIR="${NOTEBOOKLM_PROFILE_DIR:-${HOME}/.notebooklm-profile}"
DOWNLOAD_DIR="${NOTEBOOKLM_DOWNLOAD_DIR:-${HOME}/Downloads}"
mkdir -p "${PROFILE_DIR}" "${DOWNLOAD_DIR}"

if [[ ! -f .env ]]; then
  if [[ -f .env.example ]]; then
    cp .env.example .env
    echo "Created .env from .env.example"
  else
    echo "ERROR: .env not found. Copy .env.example to .env and set NOTEBOOKLM_URL."
    exit 1
  fi
fi

# shellcheck disable=SC1091
source .env

if [[ -z "${NOTEBOOKLM_URL:-}" ]]; then
  echo "ERROR: NOTEBOOKLM_URL is not set in .env"
  exit 1
fi

export NOTEBOOKLM_PROFILE_DIR="${PROFILE_DIR}"
export NOTEBOOKLM_DOWNLOAD_DIR="${DOWNLOAD_DIR}"

echo "Building image..."
docker compose build

echo "Starting container..."
docker compose up -d

echo "Waiting for API health check..."
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:8080/health" >/dev/null 2>&1; then
    echo ""
    echo "Ready."
    echo "  API docs:  http://127.0.0.1:8080/docs"
    echo "  noVNC:     http://127.0.0.1:6080/vnc.html"
    echo "  Profile:   ${PROFILE_DIR}"
    echo "  Downloads: ${DOWNLOAD_DIR}"
    echo ""
    echo "First-time: open noVNC, sign in to Google, then open your notebook."
    exit 0
  fi
  sleep 2
done

echo "ERROR: API did not become healthy in time."
docker compose logs --tail=80
exit 1
