#!/bin/bash
# launchd wrapper for the plan-to-ears coordinator (FastAPI/uvicorn).
# Loads runtime secrets from ~/.config/claude-ux/env — never stored in the repo.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

ENV_FILE="$HOME/.config/claude-ux/env"
if [ ! -f "$ENV_FILE" ]; then
  echo "FATAL: $ENV_FILE not found." >&2
  echo "Create it on this machine with the runtime secrets, e.g.:" >&2
  echo "  COORDINATOR_TOKEN=<shared secret>" >&2
  echo "It is loaded here at runtime and must never be committed." >&2
  exit 1
fi
set -a
. "$ENV_FILE"
set +a

cd "$REPO"
# --host 0.0.0.0 is intentional: tailnet-reachable. The JSON API is guarded by
# the app's bearer token (COORDINATOR_TOKEN); /audio stays open by design.
exec "$REPO/.venv/bin/uvicorn" coordinator.main:app --host 0.0.0.0 --port 8000
