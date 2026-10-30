#!/usr/bin/env bash
# Wipes every row from every app table (TRUNCATE, not DROP) so you can test
# against a completely fresh org — schema, migrations, and the running
# containers are untouched, only the data disappears.
#
# Usage:
#   ./scripts/reset-db.sh              # asks for confirmation first
#   ./scripts/reset-db.sh -y           # skips the confirmation prompt
#   ./scripts/reset-db.sh --with-logo  # also deletes any uploaded custom logo
#
# Run this from the directory that holds your docker-compose.local.yml
# (or point COMPOSE_FILE at it below) — it shells into the running "db"
# container via `docker compose exec`, so the stack must already be up.
set -euo pipefail

# --- Adjust these if your compose file uses different values ---
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.local.yml}"
DB_SERVICE="${DB_SERVICE:-db}"
BACKEND_SERVICE="${BACKEND_SERVICE:-backend}"
DB_NAME="${MYSQL_DATABASE:-timeflow}"
DB_USER="${MYSQL_USER:-timeflow}"
DB_PASSWORD="${MYSQL_PASSWORD:-timeflow}"
# -----------------------------------------------------------------

SKIP_CONFIRM=false
WITH_LOGO=false
for arg in "$@"; do
  case "$arg" in
    -y|--yes) SKIP_CONFIRM=true ;;
    --with-logo) WITH_LOGO=true ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

if [ "$SKIP_CONFIRM" != true ]; then
  read -r -p "This will permanently delete ALL data in '${DB_NAME}' on the '${DB_SERVICE}' service. Continue? [y/N] " reply
  case "$reply" in
    [yY][eE][sS]|[yY]) ;;
    *) echo "Aborted."; exit 1 ;;
  esac
fi

# Tables in child-before-parent order isn't actually required here — we
# disable FK checks for the whole batch and restore them right after, so
# TRUNCATE can run against every table regardless of foreign keys pointing
# into it. Keep this list in sync with schema_mysql.sql if you add tables.
TABLES=(
  license_code_assignments
  license_activation_codes
  license_orders
  license_features
  license_prices
  license_plans
  notifications
  timesheet_entries
  timesheets
  project_members
  projects
  password_reset_tokens
  refresh_tokens
  oauth_accounts
  users
)

SQL="SET FOREIGN_KEY_CHECKS = 0;"
for t in "${TABLES[@]}"; do
  SQL="${SQL} TRUNCATE TABLE ${t};"
done
SQL="${SQL} SET FOREIGN_KEY_CHECKS = 1;"

echo "Truncating ${#TABLES[@]} tables in '${DB_NAME}'..."
docker compose -f "$COMPOSE_FILE" exec -T "$DB_SERVICE" \
  mysql -u"$DB_USER" -p"$DB_PASSWORD" "$DB_NAME" -e "$SQL"

if [ "$WITH_LOGO" = true ]; then
  echo "Removing any uploaded custom logo (falls back to the bundled default)..."
  docker compose -f "$COMPOSE_FILE" exec -T "$BACKEND_SERVICE" \
    sh -c 'rm -f "${UPLOAD_DIR:-./data/uploads}"/branding/logo.* 2>/dev/null || true'
fi

echo "Done. The database is empty — register a new account (or re-run your seed script, if you have one) to test fresh."
