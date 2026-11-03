#!/usr/bin/env bash
# First start on an EMPTY server: pulls the images, creates the database schema and the first superuser, starts everything.
# Run once, as the deploy user:   bash ./scripts/bootstrap.sh
. "$(dirname "$0")/_lib.sh"

for v in DOMAIN ACME_EMAIL GHCR_OWNER MYSQL_ROOT_PASSWORD MYSQL_PASSWORD JWT_SECRET_KEY CONNECTOR_SECRET_KEY ACTIVATION_CODE_SECRET INIT_SUPERUSER_EMAIL INIT_SUPERUSER_PASSWORD; do
  val="${!v:-}"
  if [ -z "$val" ] || [[ "$val" == change-me* ]] || [[ "$val" == *example.com* && "$v" != "SMTP_FROM_EMAIL" ]]; then
    echo "Set $v in .env first (it is empty or still a placeholder)."; exit 1
  fi
done
getent hosts "$DOMAIN" >/dev/null || echo "WARNING: $DOMAIN does not resolve yet. HTTPS certificates need its DNS A record to point at this server."

TSHEET_TAG="${TSHEET_TAG:-latest}"
echo "== Pulling images (tag: $TSHEET_TAG)"
dc pull

echo "== Starting database and vector store"
dc up -d mysql milvus
wait_healthy mysql 240
wait_healthy milvus 240

echo "== Creating tables and the first superuser (only works on an empty database)"
dc run --rm --no-deps backend python -m scripts.init_db

echo "== Loading license plans, prices and feature catalogue"
bash "$DEPLOY_DIR/scripts/seed.sh"

# A fresh schema already includes everything; mark the listed migrations as applied.
grep -vE '^\s*(#|$)' migrations.order > .migrations_done 2>/dev/null || : > .migrations_done
echo "$TSHEET_TAG" > "$TAG_FILE"

echo "== Starting the application"
dc up -d
wait_healthy backend 180
wait_healthy frontend 60
echo
echo "Up. Open https://$DOMAIN and sign in as $INIT_SUPERUSER_EMAIL."
echo "Then: set the activation-code secret in use, check AI Search (see runpod/README.md), and take a first backup:"
echo "  bash ./scripts/backup-now.sh"
