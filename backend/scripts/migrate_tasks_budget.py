"""
Migration for project tasks, milestones and budgets:
  * `project_tasks`   - tasks and milestones of a project (owner, dates, status, estimate)
  * `project_budgets` - an hours and/or money budget per project
  * `timesheet_entries.task_id` - lets hours be logged against a task
  * `connectors.target` - a connector can now import 'projects' (default) or 'tasks'

schema_*.sql only run on a brand-new database, so an existing deployment needs this once.
Safe to re-run: every step checks first.

Usage:
    python -m scripts.migrate_tasks_budget
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = """
CREATE TABLE IF NOT EXISTS project_tasks (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    external_id         TEXT,
    name                TEXT NOT NULL,
    description         TEXT,
    is_milestone        INTEGER NOT NULL DEFAULT 0,
    status              TEXT NOT NULL CHECK (status IN ('todo', 'in_progress', 'blocked', 'done', 'cancelled')) DEFAULT 'todo',
    owner_id            TEXT REFERENCES users(id) ON DELETE SET NULL,
    start_date          TEXT,
    due_date            TEXT,
    estimated_hours     REAL,
    completed_at        TEXT,
    created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_project_tasks_project_id ON project_tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_project_tasks_owner_id ON project_tasks(owner_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_tasks_external ON project_tasks(project_id, external_id);

CREATE TABLE IF NOT EXISTS project_budgets (
    project_id          TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    budget_hours        REAL,
    budget_amount       REAL,
    alert_pct           REAL NOT NULL DEFAULT 80,
    updated_at          TEXT NOT NULL
);
"""

MYSQL = [
    """CREATE TABLE IF NOT EXISTS project_tasks (
    id                  CHAR(36)     NOT NULL,
    project_id          CHAR(36)     NOT NULL,
    external_id         VARCHAR(100) NULL,
    name                VARCHAR(255) NOT NULL,
    description         TEXT         NULL,
    is_milestone        TINYINT(1)   NOT NULL DEFAULT 0,
    status              VARCHAR(12)  NOT NULL DEFAULT 'todo',
    owner_id            CHAR(36)     NULL,
    start_date          DATE         NULL,
    due_date            DATE         NULL,
    estimated_hours     DECIMAL(8,2) NULL,
    completed_at        DATETIME(6)  NULL,
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_project_tasks_external (project_id, external_id),
    KEY idx_project_tasks_project_id (project_id),
    KEY idx_project_tasks_owner_id (owner_id),
    CONSTRAINT fk_project_tasks_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_project_tasks_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_project_tasks_creator FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS project_budgets (
    project_id          CHAR(36)      NOT NULL,
    budget_hours        DECIMAL(10,2) NULL,
    budget_amount       DECIMAL(14,2) NULL,
    alert_pct           DECIMAL(5,2)  NOT NULL DEFAULT 80,
    updated_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (project_id),
    CONSTRAINT fk_project_budgets_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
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
    print(f"Setting up tasks and budgets for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(SQLITE)
        else:
            for statement in MYSQL:
                db.execute_write(statement)
            db.commit()

        if not has_column(db, "timesheet_entries", "task_id"):
            print("Adding timesheet_entries.task_id ...")
            if db.engine == "sqlite":
                db.execute_write(
                    "ALTER TABLE timesheet_entries ADD COLUMN task_id TEXT REFERENCES project_tasks(id) ON DELETE SET NULL"
                )
                db.execute_write("CREATE INDEX IF NOT EXISTS idx_entries_task_id ON timesheet_entries(task_id)")
            else:
                db.execute_write("ALTER TABLE timesheet_entries ADD COLUMN task_id CHAR(36) NULL")
                db.execute_write("ALTER TABLE timesheet_entries ADD KEY idx_entries_task_id (task_id)")
                db.execute_write(
                    "ALTER TABLE timesheet_entries ADD CONSTRAINT fk_entries_task FOREIGN KEY (task_id) "
                    "REFERENCES project_tasks (id) ON DELETE SET NULL ON UPDATE CASCADE"
                )

        if not has_column(db, "connectors", "target"):
            print("Adding connectors.target ...")
            if db.engine == "sqlite":
                db.execute_write("ALTER TABLE connectors ADD COLUMN target TEXT NOT NULL DEFAULT 'projects'")
            else:
                db.execute_write("ALTER TABLE connectors ADD COLUMN target VARCHAR(10) NOT NULL DEFAULT 'projects'")
        db.commit()
    print("Tasks and budgets ready. Done.")


if __name__ == "__main__":
    main()
