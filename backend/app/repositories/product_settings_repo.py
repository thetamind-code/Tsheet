"""Product Settings storage: one JSON document for the landing-page configuration plus up to two logo files
(header, footer) kept in the database. Tables are created lazily; no migration needed."""
import hashlib
import json
from typing import Optional

from app.core.security import utcnow_iso
from app.db.database import Database

_ready: set = set()
SLOTS = ("header", "footer")
KEY = "landing"


def ensure_tables(db: Database) -> None:
    key = (db.engine, id(db._conn)) if db.engine == "sqlite" else db.engine
    if key in _ready:
        return
    if db.engine == "mysql":
        db.execute("CREATE TABLE IF NOT EXISTS product_settings (skey VARCHAR(40) PRIMARY KEY, svalue MEDIUMTEXT NOT NULL, updated_at VARCHAR(40), updated_by VARCHAR(36))")
        db.execute("CREATE TABLE IF NOT EXISTS product_logos (slot VARCHAR(20) PRIMARY KEY, content_type VARCHAR(40) NOT NULL, version VARCHAR(20) NOT NULL, data LONGBLOB NOT NULL, updated_at VARCHAR(40))")
    else:
        db.execute("CREATE TABLE IF NOT EXISTS product_settings (skey TEXT PRIMARY KEY, svalue TEXT NOT NULL, updated_at TEXT, updated_by TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS product_logos (slot TEXT PRIMARY KEY, content_type TEXT NOT NULL, version TEXT NOT NULL, data BLOB NOT NULL, updated_at TEXT)")
    db.commit()
    _ready.add(key)


def get_settings(db: Database) -> Optional[dict]:
    ensure_tables(db)
    r = db.fetch_one("SELECT svalue FROM product_settings WHERE skey = ?", (KEY,))
    if not r:
        return None
    try:
        return json.loads(r["svalue"])
    except ValueError:
        return None


def save_settings(db: Database, value: dict, user_id: Optional[str]) -> None:
    ensure_tables(db)
    text, now = json.dumps(value, ensure_ascii=False), utcnow_iso()
    if db.fetch_one("SELECT 1 AS x FROM product_settings WHERE skey = ?", (KEY,)):
        db.execute_write("UPDATE product_settings SET svalue = ?, updated_at = ?, updated_by = ? WHERE skey = ?", (text, now, user_id, KEY))
    else:
        db.execute_write("INSERT INTO product_settings (skey, svalue, updated_at, updated_by) VALUES (?, ?, ?, ?)", (KEY, text, now, user_id))


def logo_versions(db: Database) -> dict:
    ensure_tables(db)
    return {r["slot"]: r["version"] for r in db.fetch_all("SELECT slot, version FROM product_logos")}


def get_logo(db: Database, slot: str) -> Optional[dict]:
    ensure_tables(db)
    return db.fetch_one("SELECT content_type, version, data FROM product_logos WHERE slot = ?", (slot,))


def set_logo(db: Database, slot: str, content_type: str, data: bytes) -> None:
    ensure_tables(db)
    version, now = hashlib.sha1(data).hexdigest()[:12], utcnow_iso()
    if db.fetch_one("SELECT 1 AS x FROM product_logos WHERE slot = ?", (slot,)):
        db.execute_write("UPDATE product_logos SET content_type = ?, version = ?, data = ?, updated_at = ? WHERE slot = ?", (content_type, version, data, now, slot))
    else:
        db.execute_write("INSERT INTO product_logos (slot, content_type, version, data, updated_at) VALUES (?, ?, ?, ?, ?)", (slot, content_type, version, data, now))


def delete_logo(db: Database, slot: str) -> None:
    ensure_tables(db)
    db.execute_write("DELETE FROM product_logos WHERE slot = ?", (slot,))
