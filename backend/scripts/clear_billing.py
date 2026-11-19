"""
Clears billing and invoice TEST data: invoices (and their items), billing runs (and their lines).
Timesheets, projects, bill codes, rates, budgets and each project's billing settings are NOT touched, so you can
generate a fresh run straight afterwards. Invoice numbers restart (INV-<year>-0001) once all invoices are gone.

It is a dry run unless you pass --yes. Deletions cannot be undone: take a backup first (deploy/scripts/backup-now.sh).

Usage:
    python -m scripts.clear_billing                          # dry run: shows what would be deleted
    python -m scripts.clear_billing --yes                    # delete ALL billing runs + invoices
    python -m scripts.clear_billing --yes --org <org id>     # only that organization's projects
    python -m scripts.clear_billing --yes --project <id>     # only one project
    python -m scripts.clear_billing --yes --invoices-only    # delete invoices only; their runs go back to "ready"
    python -m scripts.clear_billing --yes --include-settings # also reset every project's billing model / fixed price

On the server (container name may differ; see `docker ps`):
    docker exec tsheet-local-backend-1 python -m scripts.clear_billing
    docker exec tsheet-local-backend-1 python -m scripts.clear_billing --yes
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def main() -> int:
    ap = argparse.ArgumentParser(description="Clear billing runs and invoices (test data).")
    ap.add_argument("--yes", action="store_true", help="actually delete (without it nothing is changed)")
    ap.add_argument("--org", help="only projects of this organization id")
    ap.add_argument("--project", help="only this project id")
    ap.add_argument("--invoices-only", action="store_true", help="delete invoices but keep billing runs (set back to ready)")
    ap.add_argument("--include-settings", action="store_true", help="also delete project billing settings (model, fixed price)")
    a = ap.parse_args()

    # Which projects: everything, one organization, or one project.
    if a.project:
        proj_sql, proj_args = "SELECT id FROM projects WHERE id = ?", (a.project,)
    elif a.org:
        proj_sql, proj_args = "SELECT id FROM projects WHERE organization_id = ?", (a.org,)
    else:
        proj_sql, proj_args = "SELECT id FROM projects", ()
    runs_sql = f"SELECT id FROM billing_runs WHERE project_id IN ({proj_sql})"
    inv_sql = f"SELECT id FROM invoices WHERE project_id IN ({proj_sql})"

    with get_connection() as db:
        def count(sql, args=()):
            return db.fetch_one(f"SELECT COUNT(*) AS n FROM ({sql}) x", args)["n"]

        n_inv = count(inv_sql, proj_args)
        n_items = count(f"SELECT id FROM invoice_items WHERE invoice_id IN ({inv_sql})", proj_args)
        n_runs = 0 if a.invoices_only else count(runs_sql, proj_args)
        n_lines = 0 if a.invoices_only else count(f"SELECT id FROM billing_lines WHERE run_id IN ({runs_sql})", proj_args)
        n_set = count(f"SELECT project_id AS id FROM project_billing_settings WHERE project_id IN ({proj_sql})", proj_args) if a.include_settings else 0

        scope = "project " + a.project if a.project else ("organization " + a.org if a.org else "ALL organizations")
        print(f"Database: {settings.DB_ENGINE}   Scope: {scope}")
        print(f"  invoices:         {n_inv}  (+ {n_items} items)")
        if not a.invoices_only:
            print(f"  billing runs:     {n_runs}  (+ {n_lines} lines)")
        if a.include_settings:
            print(f"  billing settings: {n_set}")
        if not a.yes:
            print("\nDry run - nothing deleted. Re-run with --yes to delete.")
            return 0

        # Children first, so this works on MySQL and SQLite whether or not foreign keys cascade.
        db.execute_write(f"DELETE FROM invoice_items WHERE invoice_id IN ({inv_sql})", proj_args)
        db.execute_write(f"DELETE FROM invoices WHERE project_id IN ({proj_sql})", proj_args)
        if a.invoices_only:
            db.execute_write(
                f"UPDATE billing_runs SET status = 'ready', invoice_ref = NULL, invoiced_at = NULL "
                f"WHERE status = 'invoiced' AND project_id IN ({proj_sql})", proj_args)
        else:
            db.execute_write(f"DELETE FROM billing_lines WHERE run_id IN ({runs_sql})", proj_args)
            db.execute_write(f"DELETE FROM billing_runs WHERE project_id IN ({proj_sql})", proj_args)
        if a.include_settings:
            db.execute_write(f"DELETE FROM project_billing_settings WHERE project_id IN ({proj_sql})", proj_args)
        db.commit()
    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
