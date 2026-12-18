#!/usr/bin/env bash
# Makes the README's screenshots: a throw-away Home Assistant with the fake Unity server from the tests, and a
# browser. Nothing here talks to a real Unity server. Usage: docs/screenshots/make.sh [ha-image] [port]
set -euo pipefail
IMAGE="${1:-ghcr.io/home-assistant/home-assistant:stable}"
PORT="${2:-18123}"
PLAYWRIGHT=mcr.microsoft.com/playwright:v1.61.0-noble
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
WORK="$(mktemp -d)"
NAME="pegasus-screenshots-$$"
cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run --rm -v "$WORK:/w" alpine rm -rf /w/config >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

mkdir -p "$WORK/config/custom_components"
cp -r "$REPO/custom_components/pegasus_unity" "$HERE/pegdemo" "$WORK/config/custom_components/"
cp "$REPO/tests/ha_check/pegcheck/fake_unity.py" "$REPO/tests/contract/unity_api.json" "$WORK/config/custom_components/pegdemo/"
printf 'default_config:\npegdemo:\n' > "$WORK/config/configuration.yaml"
docker run --rm -v "$HERE:/h:ro" --entrypoint python3 "$IMAGE" -c \
  'import json, yaml; print(json.dumps(yaml.safe_load(open("/h/card.yaml"))))' > "$WORK/card.json"

docker run -d --name "$NAME" -p "127.0.0.1:$PORT:8123" -v "$WORK/config:/config" "$IMAGE" >/dev/null
docker run --rm --network host -v "$HERE/shoot.js:/work/shoot.js:ro" -v "$WORK/card.json:/work/card.json:ro" \
  -v "$HERE:/out" -e HA_URL="http://127.0.0.1:$PORT" -e OUT_DIR=/out -e HOME=/tmp -w /tmp \
  --user "$(id -u):$(id -g)" "$PLAYWRIGHT" \
  sh -c 'npm install --silent --no-save playwright@1.61.0 >/dev/null && cp /work/shoot.js . && node shoot.js'
ls -la "$HERE"/*.png
