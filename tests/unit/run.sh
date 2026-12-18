#!/usr/bin/env bash
# Fast tests of the helpers, in the Home Assistant image (which has the libraries) with a pinned pytest.
# Usage: tests/unit/run.sh [image]
set -euo pipefail
IMAGE="${1:-ghcr.io/home-assistant/home-assistant:stable}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
docker run --rm -v "$REPO:/src:ro" -w /src -e PYTHONDONTWRITEBYTECODE=1 --entrypoint sh "$IMAGE" -c \
  'uv pip install --system --quiet pytest==8.4.2 && python3 -m pytest -q -p no:cacheprovider tests/unit'
