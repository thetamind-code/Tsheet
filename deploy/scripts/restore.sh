#!/usr/bin/env bash
# Restore the database (and optionally uploads) from backup files.
#   ./scripts/restore.sh backups/tsheet-20261030-2000.sql.gz [backups/uploads-20261030-2000.tar.gz]
# This REPLACES the current data. After a restore, re-index documents from AI powered Search (vectors are not in the dump).
. "$(dirname "$0")/_lib.sh"
DB="${1:-}"; UP="${2:-}"
[ -f "$DB" ] || { echo "Usage: $0 <db-dump.sql.gz> [uploads.tar.gz]"; exit 1; }
read -r -p "This overwrites the live database. Type RESTORE to continue: " ok; [ "$ok" = RESTORE ] || exit 1
dc stop backend
dc exec -T mysql sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -e "DROP DATABASE IF EXISTS tsheet; CREATE DATABASE tsheet CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"'
gunzip -c "$DB" | dc exec -T mysql sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" tsheet'
if [ -n "$UP" ] && [ -f "$UP" ]; then
  dc run --rm --no-deps -T --entrypoint sh backend -c 'rm -rf /app/data/* && tar -xzf - -C /app/data' < "$UP"
fi
dc up -d
wait_healthy backend 180
echo "Restored."
