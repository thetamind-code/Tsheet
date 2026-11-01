#!/bin/bash
# Runs inside the backup container: once a day, dumps MySQL and copies the uploaded files into /backups,
# then deletes backups older than BACKUP_KEEP_DAYS. Copy ./backups off the server too (see DEPLOY.md).
set -u
HOUR="${BACKUP_HOUR_UTC:-20}"
KEEP="${BACKUP_KEEP_DAYS:-14}"
while true; do
  now_h=$(date -u +%H)
  if [ "$now_h" = "$(printf '%02d' "$HOUR")" ]; then
    stamp=$(date -u +%Y%m%d-%H%M)
    echo "[backup] $stamp starting"
    if mysqldump -h mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers --no-tablespaces tsheet | gzip > "/backups/tsheet-$stamp.sql.gz"; then
      echo "[backup] database dumped"
    else
      echo "[backup] DATABASE DUMP FAILED"; rm -f "/backups/tsheet-$stamp.sql.gz"
    fi
    tar -czf "/backups/uploads-$stamp.tar.gz" -C /app/data . 2>/dev/null && echo "[backup] uploads archived"
    find /backups -type f \( -name 'tsheet-*.sql.gz' -o -name 'uploads-*.tar.gz' \) -mtime +"$KEEP" -delete
    sleep 3700   # past the end of this hour so it runs once
  fi
  sleep 600
done
