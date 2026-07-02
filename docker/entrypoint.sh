#!/usr/bin/env bash
set -euo pipefail

export DISPLAY="${DISPLAY:-:99}"
export NOTEBOOKLM_CHROME_USER_DATA_DIR="${NOTEBOOKLM_CHROME_USER_DATA_DIR:-/app/profile}"

mkdir -p "${NOTEBOOKLM_CHROME_USER_DATA_DIR}"

# Stale locks remain after container restarts and block Chromium from using the profile.
cleanup_chrome_profile_locks() {
  rm -f \
    "${NOTEBOOKLM_CHROME_USER_DATA_DIR}/SingletonLock" \
    "${NOTEBOOKLM_CHROME_USER_DATA_DIR}/SingletonCookie" \
    "${NOTEBOOKLM_CHROME_USER_DATA_DIR}/SingletonSocket"
  find /tmp -maxdepth 1 -name '.org.chromium.Chromium.*' -type d -exec rm -rf {} + 2>/dev/null || true
}

cleanup_chrome_profile_locks

resolve_chrome_path() {
  if [[ -n "${NOTEBOOKLM_CHROME_PATH:-}" && -x "${NOTEBOOKLM_CHROME_PATH}" ]]; then
    echo "${NOTEBOOKLM_CHROME_PATH}"
    return
  fi
  find /ms-playwright /root/.cache/ms-playwright \
    -path '*/chromium-*/chrome-linux/chrome' -type f -print -quit 2>/dev/null
}

NOTEBOOKLM_CHROME_PATH="$(resolve_chrome_path)"
if [[ -z "${NOTEBOOKLM_CHROME_PATH}" ]]; then
  echo "ERROR: Chromium not found under /ms-playwright or Playwright cache."
  exit 1
fi
export NOTEBOOKLM_CHROME_PATH

echo "Using Chrome binary: ${NOTEBOOKLM_CHROME_PATH}"
echo "Using profile dir:   ${NOTEBOOKLM_CHROME_USER_DATA_DIR}"
echo "Notebook URL:        ${NOTEBOOKLM_URL:-<not set>}"

DISPLAY_NUM="${DISPLAY#:}"
X_SOCKET="/tmp/.X11-unix/X${DISPLAY_NUM}"

# Always start a fresh virtual display; stale sockets survive `docker compose restart`.
rm -f "/tmp/.X${DISPLAY_NUM}-lock" "${X_SOCKET}"
mkdir -p /tmp/.X11-unix
Xvfb "${DISPLAY}" -screen 0 1280x800x24 -ac +extension GLX +render -noreset &
XVFB_PID=$!

for _ in $(seq 1 20); do
  if [[ -S "${X_SOCKET}" ]]; then
    break
  fi
  sleep 0.25
done

if [[ ! -S "${X_SOCKET}" ]]; then
  echo "ERROR: Failed to start Xvfb on ${DISPLAY}."
  exit 1
fi
echo "Started Xvfb on ${DISPLAY}."

# noVNC: browser-based access for Google login and debugging.
x11vnc -display "${DISPLAY}" -forever -shared -nopw -listen 0.0.0.0 -rfbport 5900 -noxdamage &
X11VNC_PID=$!

websockify --web /usr/share/novnc 6080 localhost:5900 &
NOVNC_PID=$!

# Pre-launch Chrome so noVNC shows the browser immediately for first-time login.
CHROME_PORT="${NOTEBOOKLM_CHROME_PORT:-9222}"
NOTEBOOKLM_CHROME_EXTRA_ARGS="${NOTEBOOKLM_CHROME_EXTRA_ARGS:---no-sandbox --disable-dev-shm-usage --window-size=1280,800}"

DOWNLOAD_DIR="${DOWNLOAD_DIR:-/app/downloads}"
mkdir -p "${DOWNLOAD_DIR}"
export DOWNLOAD_DIR
echo "Download dir:        ${DOWNLOAD_DIR}"

# Route Chromium through a host proxy (Clash/Surge/etc.).
# Example: NOTEBOOKLM_PROXY=http://host.docker.internal:7890
if [[ -n "${NOTEBOOKLM_PROXY:-}" ]]; then
  NOTEBOOKLM_CHROME_EXTRA_ARGS="${NOTEBOOKLM_CHROME_EXTRA_ARGS} --proxy-server=${NOTEBOOKLM_PROXY}"
  echo "Using proxy:         ${NOTEBOOKLM_PROXY}"
fi

read -r -a CHROME_EXTRA <<< "${NOTEBOOKLM_CHROME_EXTRA_ARGS}"

"${NOTEBOOKLM_CHROME_PATH}" \
  --remote-debugging-port="${CHROME_PORT}" \
  --user-data-dir="${NOTEBOOKLM_CHROME_USER_DATA_DIR}" \
  --download-default-directory="${DOWNLOAD_DIR}" \
  --disable-popup-blocking \
  --no-first-run \
  --no-default-browser-check \
  "${CHROME_EXTRA[@]}" \
  about:blank &

CHROME_PID=$!

echo "Waiting for Chrome CDP on port ${CHROME_PORT}..."
for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:${CHROME_PORT}/json/version" >/dev/null 2>&1; then
    echo "Chrome CDP is ready."
    break
  fi
  sleep 0.5
done

if ! curl -fsS "http://127.0.0.1:${CHROME_PORT}/json/version" >/dev/null 2>&1; then
  echo "ERROR: Chrome failed to start or expose remote debugging."
  exit 1
fi

# API attaches to the Chrome instance started above.
export NOTEBOOKLM_AUTO_LAUNCH_CHROME=0

echo ""
echo "=========================================="
echo " NotebookLM Automator is starting"
echo "=========================================="
echo " API:    http://127.0.0.1:8080/docs"
echo " noVNC:  http://127.0.0.1:6080/vnc.html"
echo ""
echo " Downloads: ${DOWNLOAD_DIR} (host ~/Downloads by default)"
echo ""
echo " First-time setup:"
echo " 1. Open noVNC in your browser"
echo " 2. Sign in to Google and open your NotebookLM notebook"
echo " 3. Call the REST API (profile persists in ~/.notebooklm-profile)"
echo "=========================================="
echo ""

exec uvicorn notebooklm_automator.api.app:app --host 0.0.0.0 --port 8080
