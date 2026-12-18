#!/usr/bin/env bash
# Checks every device spec against Unity's API document, in the Home Assistant image (which has the libraries).
# Usage: tests/contract/run.sh [image]
set -euo pipefail
IMAGE="${1:-ghcr.io/home-assistant/home-assistant:stable}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
docker run --rm --network none -v "$REPO:/src:ro" -w /src -e PYTHONDONTWRITEBYTECODE=1 \
  --entrypoint python3 "$IMAGE" -m tests.contract.check_specs
