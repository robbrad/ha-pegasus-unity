#!/usr/bin/env bash
# Before a release: read every value from a real Unity server. Read only, it sends no commands.
# Usage: tests/live/run.sh <host> [port] [image]
set -euo pipefail
HOST="$1"; PORT="${2:-32000}"; IMAGE="${3:-ghcr.io/home-assistant/home-assistant:stable}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
docker run --rm -v "$REPO:/src:ro" -w /src -e PYTHONDONTWRITEBYTECODE=1 \
  --entrypoint python3 "$IMAGE" -m tests.live.check_live "$HOST" "$PORT"
