#!/usr/bin/env bash
# Deploy a new version. Called by GitHub Actions (TSHEET_TAG=<commit>), or by hand:   TSHEET_TAG=abc123def456 bash ./scripts/update.sh
# Steps: back up the database -> pull images -> run new migrations -> restart -> health check -> roll back if unhealthy.
. "$(dirname "$0")/_lib.sh"

NEW_TAG="${TSHEET_TAG:-latest}"
OLD_TAG="$(current_tag)"
echo "== Updating $OLD_TAG -> $NEW_TAG"

echo "== Pre-update database backup"
mkdir -p backups
if dc ps -q mysql | grep -q .; then
  dc exec -T mysql sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers --no-tablespaces tsheet' \
    | gzip > "backups/pre-update-$(date -u +%Y%m%d-%H%M%S).sql.gz" && echo "  saved"
  find backups -name 'pre-update-*.sql.gz' -mtime +30 -delete
fi

echo "== Pulling images"
TSHEET_TAG="$NEW_TAG" dc pull backend frontend

echo "== Migrations"
touch .migrations_done
dc up -d mysql milvus
wait_healthy mysql 240
ran=0
while read -r name; do
  [ -z "$name" ] && continue
  case "$name" in \#*) continue ;; esac
  if ! grep -qx "$name" .migrations_done; then
    echo "  running $name"
    TSHEET_TAG="$NEW_TAG" dc run --rm --no-deps backend python -m "scripts.$name"
    echo "$name" >> .migrations_done; ran=$((ran+1))
  fi
done < migrations.order
echo "  $ran migration(s) run"

echo "== Restarting"
export TSHEET_TAG="$NEW_TAG"
dc up -d --remove-orphans
if wait_healthy backend 180 && wait_healthy frontend 60; then
  echo "$NEW_TAG" > "$TAG_FILE"
  docker image prune -f >/dev/null
  echo "== Deployed $NEW_TAG"
else
  echo "== UNHEALTHY - rolling back to $OLD_TAG"
  export TSHEET_TAG="$OLD_TAG"
  dc up -d --remove-orphans
  wait_healthy backend 180 || true
  echo "Rolled back. Database migrations (if any ran) are NOT undone - check the backend logs: bash ./scripts/logs.sh backend"
  exit 1
fi
