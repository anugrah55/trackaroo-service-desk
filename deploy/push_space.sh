#!/usr/bin/env bash
# Assemble the Space (Dockerfile + agent + mock-tools) and upload it. Usage: deploy/push_space.sh <user/space>
set -euo pipefail
cd "$(dirname "$0")/.."
SPACE=${1:?usage: deploy/push_space.sh user/space}
TMP=$(mktemp -d)
cp deploy/space/{Dockerfile,start.sh,README.md} "$TMP/"
rsync -a --exclude __pycache__ --exclude tests agent mock-tools "$TMP/"
cp results.json "$TMP/agent/web/results.json" 2>/dev/null || true
hf upload "$SPACE" "$TMP" . --repo-type space --commit-message "Deploy $(git rev-parse --short HEAD)"
rm -rf "$TMP"
