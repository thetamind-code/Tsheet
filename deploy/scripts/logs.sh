#!/usr/bin/env bash
# ./scripts/logs.sh [service]   (default: backend)  - follows the last 200 lines
. "$(dirname "$0")/_lib.sh"
dc logs -f --tail=200 "${1:-backend}"
