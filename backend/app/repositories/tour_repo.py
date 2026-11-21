"""Raw, parameterized SQL for the product tour. Tables are created lazily
(`CREATE TABLE IF NOT EXISTS`) so no migration is needed."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_ready_engines: set = set()


def ensure_tables(db: Database) -> None:
    key = (db.engine, id(db._conn)) if db.engine == "sqlite" else db.engine
    if key in _ready_engines:
        return
    if db.engine == "mysql":
        stmts = [
            "CREATE TABLE IF NOT EXISTS tour_settings (role VARCHAR(20) PRIMARY KEY, enabled TINYINT(1) NOT NULL DEFAULT 1, updated_at VARCHAR(40))",
            "CREATE TABLE IF NOT EXISTS tour_steps (id VARCHAR(36) PRIMARY KEY, role VARCHAR(20) NOT NULL, position INT NOT NULL, target VARCHAR(60) NOT NULL DEFAULT '', title VARCHAR(120) NOT NULL, message VARCHAR(600) NOT NULL DEFAULT '', enabled TINYINT(1) NOT NULL DEFAULT 1, page VARCHAR(60) NOT NULL DEFAULT '', selector VARCHAR(300) NOT NULL DEFAULT '', created_at VARCHAR(40), updated_at VARCHAR(40), INDEX ix_tour_steps_role_pos (role, position))",
            "CREATE TABLE IF NOT EXISTS user_preferences (user_id VARCHAR(36) PRIMARY KEY, tour_enabled TINYINT(1) NOT NULL DEFAULT 1, updated_at VARCHAR(40))",
        ]
    else:
        stmts = [
            "CREATE TABLE IF NOT EXISTS tour_settings (role TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT)",
            "CREATE TABLE IF NOT EXISTS tour_steps (id TEXT PRIMARY KEY, role TEXT NOT NULL, position INTEGER NOT NULL, target TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, message TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1, page TEXT NOT NULL DEFAULT '', selector TEXT NOT NULL DEFAULT '', created_at TEXT, updated_at TEXT)",
            "CREATE INDEX IF NOT EXISTS ix_tour_steps_role_pos ON tour_steps (role, position)",
            "CREATE TABLE IF NOT EXISTS user_preferences (user_id TEXT PRIMARY KEY, tour_enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT)",
        ]
    for s in stmts:
        db.execute(s)
    # Tables created by the first release have no per-step switch: add it once.
    my = db.engine == "mysql"
    if my:
        # MySQL 8 returns information_schema keys in upper case, so alias the column and read it case-insensitively.
        have = {str(next(iter(r.values()))).lower() for r in db.fetch_all("SELECT column_name AS col FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'tour_steps'")}
    else:
        have = {c["name"] for c in db.fetch_all("PRAGMA table_info(tour_steps)")}
    wanted = {
        "enabled": "TINYINT(1) NOT NULL DEFAULT 1" if my else "INTEGER NOT NULL DEFAULT 1",
        "page": "VARCHAR(60) NOT NULL DEFAULT ''" if my else "TEXT NOT NULL DEFAULT ''",
        "selector": "VARCHAR(300) NOT NULL DEFAULT ''" if my else "TEXT NOT NULL DEFAULT ''",
    }
    for col, ddl in wanted.items():
        if col not in have:
            db.execute(f"ALTER TABLE tour_steps ADD COLUMN {col} {ddl}")
    db.commit()
    _ready_engines.add(key)


def role_enabled(db: Database, role: str) -> bool:
    ensure_tables(db)
    row = db.fetch_one("SELECT enabled FROM tour_settings WHERE role = ?", (role,))
    return True if row is None else bool(row["enabled"])


def list_steps(db: Database, role: str, only_enabled: bool = False) -> list[dict]:
    ensure_tables(db)
    rows = db.fetch_all(
        "SELECT id, position, target, title, message, enabled, page, selector FROM tour_steps WHERE role = ? ORDER BY position, id", (role,)
    )
    for r in rows:
        r["enabled"] = bool(r["enabled"])
    return [r for r in rows if r["enabled"]] if only_enabled else rows


def config_updated_at(db: Database, role: str) -> Optional[str]:
    row = db.fetch_one("SELECT updated_at FROM tour_settings WHERE role = ?", (role,))
    return row["updated_at"] if row else None


def save_config(db: Database, role: str, enabled: bool, steps: list[dict]) -> None:
    """Replace the role's steps (their order is the list order) and its on/off flag."""
    ensure_tables(db)
    now = utcnow_iso()
    db.execute_write("DELETE FROM tour_steps WHERE role = ?", (role,))
    for i, s in enumerate(steps):
        db.execute_write(
            "INSERT INTO tour_steps (id, role, position, target, title, message, enabled, page, selector, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_uuid(), role, i, s["target"], s["title"], s["message"], 1 if s.get("enabled", True) else 0, s.get("page", ""), s.get("selector", ""), now, now),
        )
    if db.fetch_one("SELECT role FROM tour_settings WHERE role = ?", (role,)):
        db.execute_write("UPDATE tour_settings SET enabled = ?, updated_at = ? WHERE role = ?", (1 if enabled else 0, now, role))
    else:
        db.execute_write("INSERT INTO tour_settings (role, enabled, updated_at) VALUES (?, ?, ?)", (role, 1 if enabled else 0, now))


def user_enabled(db: Database, user_id: str) -> bool:
    ensure_tables(db)
    row = db.fetch_one("SELECT tour_enabled FROM user_preferences WHERE user_id = ?", (user_id,))
    return True if row is None else bool(row["tour_enabled"])


def set_user_enabled(db: Database, user_id: str, enabled: bool) -> None:
    ensure_tables(db)
    now = utcnow_iso()
    if db.fetch_one("SELECT user_id FROM user_preferences WHERE user_id = ?", (user_id,)):
        db.execute_write("UPDATE user_preferences SET tour_enabled = ?, updated_at = ? WHERE user_id = ?", (1 if enabled else 0, now, user_id))
    else:
        db.execute_write("INSERT INTO user_preferences (user_id, tour_enabled, updated_at) VALUES (?, ?, ?)", (user_id, 1 if enabled else 0, now))
