"""Home-page gallery images (the "See Tsheet in action" tabs). Files live in the database, so they follow the
data volume and are never exposed as plain static files. Tables are created lazily; no migration needed."""
import hashlib
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_ready: set = set()
MAX_ITEMS = 20
COLS = "id, position, label, alt, frame, enabled, content_type, version"


def ensure_tables(db: Database) -> None:
    key = (db.engine, id(db._conn)) if db.engine == "sqlite" else db.engine
    if key in _ready:
        return
    if db.engine == "mysql":
        db.execute(
            "CREATE TABLE IF NOT EXISTS homepage_gallery (id VARCHAR(36) PRIMARY KEY, position INT NOT NULL, label VARCHAR(40) NOT NULL, "
            "alt VARCHAR(200) NOT NULL DEFAULT '', frame VARCHAR(10) NOT NULL DEFAULT 'browser', enabled TINYINT(1) NOT NULL DEFAULT 1, "
            "content_type VARCHAR(40) NOT NULL, version VARCHAR(20) NOT NULL, data LONGBLOB NOT NULL, created_at VARCHAR(40), updated_at VARCHAR(40), "
            "INDEX ix_homepage_gallery_pos (position))"
        )
    else:
        db.execute(
            "CREATE TABLE IF NOT EXISTS homepage_gallery (id TEXT PRIMARY KEY, position INTEGER NOT NULL, label TEXT NOT NULL, "
            "alt TEXT NOT NULL DEFAULT '', frame TEXT NOT NULL DEFAULT 'browser', enabled INTEGER NOT NULL DEFAULT 1, "
            "content_type TEXT NOT NULL, version TEXT NOT NULL, data BLOB NOT NULL, created_at TEXT, updated_at TEXT)"
        )
    db.commit()
    _ready.add(key)


def _row(r: dict) -> dict:
    r["enabled"] = bool(r["enabled"])
    return r


def list_items(db: Database, only_enabled: bool = False) -> list[dict]:
    ensure_tables(db)
    rows = [_row(r) for r in db.fetch_all(f"SELECT {COLS} FROM homepage_gallery ORDER BY position, id")]
    return [r for r in rows if r["enabled"]] if only_enabled else rows


def get_item(db: Database, item_id: str) -> Optional[dict]:
    ensure_tables(db)
    r = db.fetch_one(f"SELECT {COLS} FROM homepage_gallery WHERE id = ?", (item_id,))
    return _row(r) if r else None


def get_file(db: Database, item_id: str) -> Optional[dict]:
    ensure_tables(db)
    return db.fetch_one("SELECT content_type, version, data FROM homepage_gallery WHERE id = ?", (item_id,))


def count(db: Database) -> int:
    ensure_tables(db)
    return int(db.fetch_one("SELECT COUNT(*) AS n FROM homepage_gallery")["n"])


def create(db: Database, label: str, alt: str, frame: str, enabled: bool, content_type: str, data: bytes) -> str:
    ensure_tables(db)
    nxt = db.fetch_one("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM homepage_gallery")["p"]
    item_id, now = new_uuid(), utcnow_iso()
    db.execute_write(
        "INSERT INTO homepage_gallery (id, position, label, alt, frame, enabled, content_type, version, data, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (item_id, int(nxt), label, alt, frame, 1 if enabled else 0, content_type, hashlib.sha1(data).hexdigest()[:12], data, now, now),
    )
    return item_id


def update_meta(db: Database, item_id: str, label: str, alt: str, frame: str, enabled: bool) -> None:
    db.execute_write(
        "UPDATE homepage_gallery SET label = ?, alt = ?, frame = ?, enabled = ?, updated_at = ? WHERE id = ?",
        (label, alt, frame, 1 if enabled else 0, utcnow_iso(), item_id),
    )


def replace_file(db: Database, item_id: str, content_type: str, data: bytes) -> None:
    db.execute_write(
        "UPDATE homepage_gallery SET content_type = ?, version = ?, data = ?, updated_at = ? WHERE id = ?",
        (content_type, hashlib.sha1(data).hexdigest()[:12], data, utcnow_iso(), item_id),
    )


def set_order(db: Database, ids: list[str]) -> None:
    for i, item_id in enumerate(ids):
        db.execute_write("UPDATE homepage_gallery SET position = ? WHERE id = ?", (i, item_id))


def delete(db: Database, item_id: str) -> None:
    db.execute_write("DELETE FROM homepage_gallery WHERE id = ?", (item_id,))
