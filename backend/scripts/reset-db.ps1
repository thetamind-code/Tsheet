# Wipes every row from every app table (TRUNCATE, not DROP) so you can test
# against a completely fresh org - schema, migrations, and the running
# containers are untouched, only the data disappears.
#
# Usage (from PowerShell, in the directory that holds docker-compose.local.yml):
#   .\scripts\reset-db.ps1                # asks for confirmation first
#   .\scripts\reset-db.ps1 -Yes           # skips the confirmation prompt
#   .\scripts\reset-db.ps1 -WithLogo      # also deletes any uploaded custom logo
#
# The stack must already be running (docker compose up) - this shells into
# the running "db" container via `docker compose exec`.

param(
    [switch]$Yes,
    [switch]$WithLogo,
    [string]$ComposeFile = "docker-compose.local.yml",
    [string]$DbService = "db",
    [string]$BackendService = "backend",
    [string]$DbName = "tsheet",
    [string]$DbUser = "root",
    [string]$DbPassword = "Notunpwd@mysql123"
)

$ErrorActionPreference = "Stop"

if (-not $Yes) {
    $reply = Read-Host "This will permanently delete ALL data in '$DbName' on the '$DbService' service. Continue? [y/N]"
    if ($reply -notmatch '^[yY]([eE][sS])?$') {
        Write-Host "Aborted."
        exit 1
    }
}

# Tables in child-before-parent order isn't actually required here - we
# disable FK checks for the whole batch and restore them right after, so
# TRUNCATE can run against every table regardless of foreign keys pointing
# into it. Keep this list in sync with schema_mysql.sql if you add tables.
$Tables = @(
    "license_code_assignments",
    "license_activation_codes",
    "license_orders",
    "license_features",
    "license_prices",
    "license_plans",
    "notifications",
    "timesheet_entries",
    "timesheets",
    "project_members",
    "projects",
    "password_reset_tokens",
    "refresh_tokens",
    "oauth_accounts",
    "users"
)

$sql = "SET FOREIGN_KEY_CHECKS = 0;"
foreach ($t in $Tables) {
    $sql += " TRUNCATE TABLE $t;"
}
$sql += " SET FOREIGN_KEY_CHECKS = 1;"

Write-Host "Truncating $($Tables.Count) tables in '$DbName'..."
docker compose -f $ComposeFile exec -T $DbService `
    mysql "-u$DbUser" "-p$DbPassword" $DbName -e "$sql"

if ($LASTEXITCODE -ne 0) {
    Write-Host "mysql command failed - check DB service name / credentials above." -ForegroundColor Red
    exit $LASTEXITCODE
}

if ($WithLogo) {
    Write-Host "Removing any uploaded custom logo (falls back to the bundled default)..."
    docker compose -f $ComposeFile exec -T $BackendService `
        sh -c 'rm -f "${UPLOAD_DIR:-./data/uploads}"/branding/logo.* 2>/dev/null || true'
}

Write-Host "Done. The database is empty - register a new account (or re-run your seed script, if you have one) to test fresh." -ForegroundColor Green
