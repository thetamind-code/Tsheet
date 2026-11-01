# Shared helpers for the deploy scripts. Sourced, not run.
set -euo pipefail
DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DEPLOY_DIR"
[ -f .env ] || { echo "Missing $DEPLOY_DIR/.env - copy .env.prod.example to .env and fill it in."; exit 1; }
set -a; . ./.env; set +a
TAG_FILE="$DEPLOY_DIR/.deployed_tag"
current_tag() { [ -f "$TAG_FILE" ] && cat "$TAG_FILE" || echo latest; }
dc() { TSHEET_TAG="${TSHEET_TAG:-$(current_tag)}" docker compose -f docker-compose.prod.yml --env-file .env "$@"; }
wait_healthy() {  # wait_healthy <service> <seconds>
  local svc="$1" limit="${2:-180}" t=0 cid status
  while [ "$t" -lt "$limit" ]; do
    cid="$(dc ps -q "$svc" 2>/dev/null || true)"
    status="$([ -n "$cid" ] && docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo none)"
    [ "$status" = healthy ] || [ "$status" = running ] && { echo "  $svc: $status"; return 0; }
    sleep 3; t=$((t+3))
  done
  echo "  $svc did not become healthy in ${limit}s"; return 1
}
