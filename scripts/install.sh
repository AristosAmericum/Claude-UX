#!/bin/bash
# Idempotent deploy install for Claude-UX (plan-to-ears) — native venv, no Docker.
# Runs on the M1 Mac mini after every git push (post-receive hook), and is safe
# to run on the laptop too. Re-running is always safe.
#
# Secrets are NEVER handled here. The runtime env file ~/.config/claude-ux/env
# (COORDINATOR_TOKEN, NLM_* etc.) is created by hand, once, on the target
# machine; scripts/run_coordinator.sh loads it and fails loudly if missing.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# --- uv (no Homebrew, no sudo) ---
UV="$HOME/.local/bin/uv"
if [ ! -x "$UV" ]; then
  echo "==> Installing uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
[ -x "$UV" ] || { echo "uv not found at $UV after install"; exit 1; }

# --- venv, pinned Python 3.12 (pyproject floor is >=3.11) ---
if [ ! -x "$REPO/.venv/bin/python" ]; then
  echo "==> Creating venv (Python 3.12)"
  (cd "$REPO" && "$UV" venv .venv --python 3.12)
fi

echo "==> Installing package into venv"
(cd "$REPO" && "$UV" pip install --python "$REPO/.venv/bin/python" -e .)

# --- Playwright chromium (no-op if the pinned browser build is already cached) ---
echo "==> Ensuring Playwright chromium"
"$REPO/.venv/bin/playwright" install chromium

# --- Runtime directories ---
mkdir -p "$HOME/audio-cache" "$REPO/logs"

# --- launchd: template @REPO@ and (re)bootstrap the coordinator agent ---
echo "==> Installing launchd job"
UID_N="$(id -u)"
mkdir -p "$HOME/Library/LaunchAgents"
label="com.graham.claudeux.coordinator"
plist="$HOME/Library/LaunchAgents/$label.plist"
sed "s|@REPO@|$REPO|g" "$REPO/launchd/$label.plist" > "$plist"
launchctl bootout "gui/$UID_N/$label" 2>/dev/null || true
# bootout is async; retry bootstrap until the old instance drains
for attempt in 1 2 3; do
  launchctl bootstrap "gui/$UID_N" "$plist" 2>/dev/null && break
  [ "$attempt" = 3 ] && { echo "bootstrap failed for $label"; exit 1; }
  sleep 2
done

echo "==> Done. Coordinator on :8000. Logs: tail -f $REPO/logs/coordinator.out.log"
echo "    (If ~/.config/claude-ux/env is missing, the job fail-loops — see coordinator.err.log)"
