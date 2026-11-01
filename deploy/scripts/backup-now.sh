#!/usr/bin/env bash
# Immediate backup of the database and uploaded files into ./backups
. "$(dirname "$0")/_lib.sh"
mkdir -p backups; stamp="$(date -u +%Y%m%d-%H%M%S)"
dc exec -T mysql sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers --no-tablespaces tsheet' | gzip > "backups/manual-$stamp.sql.gz"
dc exec -T backend tar -czf - -C /app/data . > "backups/manual-uploads-$stamp.tar.gz"
ls -lh "backups/manual-$stamp.sql.gz" "backups/manual-uploads-$stamp.tar.gz"
