#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
docker build -t yubi-market-maker:local .
docker run --rm -i yubi-market-maker:local < examples/sample_events.jsonl
