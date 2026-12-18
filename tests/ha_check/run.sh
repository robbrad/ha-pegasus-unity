#!/usr/bin/env bash
# Runs the check in a throw-away Home Assistant container against the fake Unity server.
# Usage: tests/ha_check/run.sh [image]   (default: the stable Home Assistant image)
# Prints the results; exits 0 only if every check passed.
set -euo pipefail

IMAGE="${1:-ghcr.io/home-assistant/home-assistant:stable}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$(mktemp -d)"
trap 'docker run --rm -v "$WORK:/w" alpine rm -rf /w/config /w/out >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT

mkdir -p "$WORK/config/custom_components" "$WORK/out"
cp -r "$REPO/custom_components/pegasus_unity" "$WORK/config/custom_components/"
cp -r "$REPO/tests/ha_check/pegcheck" "$WORK/config/custom_components/"
cp "$REPO/tests/contract/unity_api.json" "$WORK/config/custom_components/pegcheck/"
cat > "$WORK/config/configuration.yaml" <<'YAML'
homeassistant:
  name: check
input_boolean:
  imaging:
pegcheck:
logger:
  default: warning
  logs:
    custom_components.pegasus_unity: debug
YAML

# The container is on a private Docker network: the fake server runs inside it on 127.0.0.1.
timeout 900 docker run --rm --network bridge \
  -v "$WORK/config:/config" -v "$WORK/out:/out" \
  --entrypoint python3 "$IMAGE" -m homeassistant --config /config >"$WORK/out/ha.log" 2>&1 || true

cat "$WORK/out/result.txt" 2>/dev/null || { echo "no results; log tail:"; tail -40 "$WORK/out/ha.log"; exit 1; }
[ -f "$WORK/out/entities.txt" ] && cp "$WORK/out/entities.txt" "$REPO/tests/ha_check/entities.last.txt"
cp "$WORK/out/ha.log" "$REPO/tests/ha_check/ha.last.log"
grep -q '^FAIL' "$WORK/out/result.txt" && { echo "Home Assistant's log: tests/ha_check/ha.last.log"; exit 1; }
[ -f "$WORK/out/done" ] || { echo "did not finish"; tail -40 "$WORK/out/ha.log"; exit 1; }
