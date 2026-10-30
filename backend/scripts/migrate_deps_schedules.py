"""
Migration for task dependencies and scheduled connector runs:
  * `task_dependencies` - finish-to-start links between the tasks of a project
  * `connectors.schedule_*`, `connectors.next_run_at`, `connectors.schedule_failures`, `connectors.schedule_note`
  * `connector_runs.trigger_kind` - 'manual' or 'schedule'

Run it after migrate_tasks_budget. schedule/*.sql only run on a brand-new database, so an
existing deployment needs this once. Safe to re-run: every step checks first.

Usage:
    python -m scripts.migrate_deps_schedules
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = """
CREATE TABLE IF NOT EXISTS task_dependencies (
    task_id             TEXT NOT NULL REFERENCES project_tasks(id) ON DELETE CASCADE,
    depends_on_id       TEXT NOT NULL REFERENCES project_tasks(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, depends_on_id),
    CHECK (task_id <> depends_on_id)
);
CREATE INDEX IF NOT EXISTS idx_task_dependencies_dep ON task_dependencies(depends_on_id);
"""

MYSQL = """CREATE TABLE IF NOT EXISTS task_dependencies (
    task_id             CHAR(36)     NOT NULL,
    depends_on_id       CHAR(36)     NOT NULL,
    PRIMARY KEY (task_id, depends_on_id),
    KEY idx_task_dependencies_dep (depends_on_id),
    CONSTRAINT fk_task_dependencies_task FOREIGN KEY (task_id) REFERENCES project_tasks (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_task_dependencies_dep FOREIGN KEY (depends_on_id) REFERENCES project_tasks (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci"""

# (table, column, sqlite definition, mysql definition)
COLUMNS = [
    ("connectors", "schedule_frequency", "TEXT NOT NULL DEFAULT 'none'", "VARCHAR(10) NOT NULL DEFAULT 'none'"),
    ("connectors", "schedule_time", "TEXT NOT NULL DEFAULT '09:00'", "VARCHAR(5) NOT NULL DEFAULT '09:00'"),
    ("connectors", "schedule_weekday", "INTEGER NOT NULL DEFAULT 0", "INT NOT NULL DEFAULT 0"),
    ("connectors", "schedule_day", "INTEGER NOT NULL DEFAULT 1", "INT NOT NULL DEFAULT 1"),
    ("connectors", "schedule_tz_offset", "INTEGER NOT NULL DEFAULT 0", "INT NOT NULL DEFAULT 0"),
    ("connectors", "next_run_at", "TEXT", "DATETIME NULL"),
    ("connectors", "schedule_failures", "INTEGER NOT NULL DEFAULT 0", "INT NOT NULL DEFAULT 0"),
    ("connectors", "schedule_note", "TEXT", "VARCHAR(255) NULL"),
    ("connector_runs", "trigger_kind", "TEXT NOT NULL DEFAULT 'manual'", "VARCHAR(10) NOT NULL DEFAULT 'manual'"),
]


def has_column(db, table: str, column: str) -> bool:
    if db.engine == "mysql":
        row = db.fetch_one(
            "SELECT COUNT(*) AS n FROM information_schema.columns WHERE table_schema = ? AND table_name = ? AND column_name = ?",
            (settings.MYSQL_DATABASE, table, column),
        )
        return bool(row and row["n"])
    return any(r["name"] == column for r in db.fetch_all(f"PRAGMA table_info({table})"))


def main():
    print(f"Setting up task dependencies and connector schedules for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(SQLITE)
        else:
            db.execute_write(MYSQL)
            db.commit()
        for table, column, sqlite_def, mysql_def in COLUMNS:
            if not has_column(db, table, column):
                print(f"Adding {table}.{column} ...")
                db.execute_write(f"ALTER TABLE {table} ADD COLUMN {column} {sqlite_def if db.engine == 'sqlite' else mysql_def}")
        db.commit()
    print("Task dependencies and schedules ready. Done.")


if __name__ == "__main__":
    main()
