"""
Migration: adds `projects.project_code` (PRJ-0001 style, unique) and gives every existing project one, oldest first.
schema_*.sql only run against a brand-new database, so an existing deployment needs this once. Safe to re-run.

Usage:
    python -m scripts.migrate_project_codes
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection
from app.repositories import project_repo


def _has_column(db) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == "project_code" for c in db.fetch_all("PRAGMA table_info(projects)"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = 'projects' AND column_name = 'project_code'"))


def main():
    print(f"projects.project_code for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if _has_column(db):
            print("  column already there")
        elif db.engine == "sqlite":
            db.execute_write("ALTER TABLE projects ADD COLUMN project_code TEXT")
            print("  added project_code")
        else:
            db.execute_write("ALTER TABLE projects ADD COLUMN project_code VARCHAR(40) NULL AFTER id")
            print("  added project_code")
        todo = db.fetch_all("SELECT id FROM projects WHERE project_code IS NULL OR project_code = '' ORDER BY created_at, id")
        for r in todo:
            db.execute_write("UPDATE projects SET project_code = ? WHERE id = ?", (project_repo.next_project_code(db), r["id"]))
        if db.engine == "sqlite":
            db.execute_write("CREATE UNIQUE INDEX IF NOT EXISTS uq_projects_project_code ON projects(project_code)")
        else:
            has_idx = db.fetch_one(
                "SELECT 1 AS x FROM information_schema.statistics WHERE table_schema = DATABASE() "
                "AND table_name = 'projects' AND index_name = 'uq_projects_project_code'")
            if not has_idx:
                db.execute_write("ALTER TABLE projects ADD UNIQUE KEY uq_projects_project_code (project_code)")
        db.commit()
        print(f"  gave {len(todo)} existing project(s) a code")
    print("Done.")


if __name__ == "__main__":
    main()
