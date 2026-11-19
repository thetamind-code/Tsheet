<#
  post_build_migrations.ps1 - runs the database setup commands one by one, in order.
  Each command must finish (exit code 0) before the next one starts.
  If any command fails, the script stops and tells you which one.

  Usage (from the folder that contains docker-compose.yml):
      powershell -ExecutionPolicy Bypass -File .\post_build_migrations.ps1
#>

$ErrorActionPreference = "Stop"

# Each entry is the argument list passed to "docker".
$steps = @(
    "compose -f docker-compose.yml exec backend python -m scripts.init_db --reset",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_organizations",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_user_organization",
    "compose run --rm backend python -m scripts.migrate_employee_comment",
    "compose run --rm backend python -m scripts.migrate_licensing",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_licensing",
    "compose run --rm backend python -m scripts.set_pricing",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_feature_management",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_password_reset",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_roles",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_role_admin_access",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_bill_codes",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_project_bill_codes",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_bill_code_type",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_project_bill_hours",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_project_assignments",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_approval_delegations",
    "compose -f docker-compose.yml exec backend python -m scripts.backfill_assignment_timesheets",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_delegation_ai_rules",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_billing",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_billing_budget",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_invoices",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_connectors",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_tasks_budget",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_deps_schedules",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_feature_overrides",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_notification_settings",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_bill_role_org",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_leaves",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_leave_approvals",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_holidays",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_org_settings",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_user_active",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_rag_documents",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_license_orgs",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_license_order_orgs",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_project_codes",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_connector_orgs",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_bill_code_owner",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_user_removal",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_position_assignment_codes",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_apple_signin",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_overtime",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_overtime_rate",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_org_code",
    "compose -f docker-compose.yml exec backend python -m scripts.migrate_session_idle  
    
)

$total = $steps.Count
$n = 0

foreach ($step in $steps) {
    $n++
    Write-Host ""
    Write-Host "[$n/$total] docker $step" -ForegroundColor Cyan

    # Start-Process -Wait guarantees the command has fully finished before the loop continues.
    # (-NoNewWindow keeps the output in this console.)
    $p = Start-Process -FilePath "docker" -ArgumentList $step -NoNewWindow -Wait -PassThru

    if ($p.ExitCode -ne 0) {
        Write-Host ""
        Write-Host "FAILED (exit code $($p.ExitCode)) at step $n of ${total}:" -ForegroundColor Red
        Write-Host "  docker $step" -ForegroundColor Red
        Write-Host "Stopping - later steps were NOT run." -ForegroundColor Red
        exit $p.ExitCode
    }

    Write-Host "[$n/$total] done" -ForegroundColor Green
}

Write-Host ""
Write-Host "All $total steps completed successfully." -ForegroundColor Green
