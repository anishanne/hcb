#!/usr/bin/env bash
# Run the deployed Caddy version and the tests together with no ports or network access.
set -euo pipefail
cd "$(dirname "$0")"
gate=$(docker create caddy:2.11.9-alpine)
trap 'docker rm -v "$gate" >/dev/null' EXIT
docker cp "$gate:/usr/bin/caddy" - |
  docker run --rm -i --network none -v "$PWD:/test:ro" -w /test python:3.13-alpine \
    sh -ec 'tar -x -C /usr/local/bin && python3 -I test_gate.py'
