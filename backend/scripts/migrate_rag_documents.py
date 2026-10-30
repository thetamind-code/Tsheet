"""
Migration: adds `rag_documents` (the Documents menu / document Q&A) and, if the table already exists without it,
its `access_level` column (who may search a document: managers | admins | superuser; existing rows stay "managers").
Safe to run more than once.

Usage:
    python -m scripts.migrate_rag_documents
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = [
    """CREATE TABLE IF NOT EXISTS rag_documents (
        id TEXT PRIMARY KEY,
        organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        filename TEXT NOT NULL, file_type TEXT NOT NULL, size_bytes INTEGER NOT NULL, sha256 TEXT NOT NULL,
        storage_path TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','processing','ready','failed')),
        access_level TEXT NOT NULL DEFAULT 'managers' CHECK (access_level IN ('managers','admins','superuser')),
        error TEXT, chunk_count INTEGER NOT NULL DEFAULT 0, page_count INTEGER NOT NULL DEFAULT 0, embed_key TEXT,
        uploaded_by TEXT REFERENCES users(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        UNIQUE (organization_id, sha256))""",
    "CREATE INDEX IF NOT EXISTS idx_rag_documents_org ON rag_documents(organization_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_rag_documents_status ON rag_documents(status, updated_at)",
]
MYSQL = [
    """CREATE TABLE IF NOT EXISTS rag_documents (
        id CHAR(36) NOT NULL, organization_id CHAR(36) NOT NULL, filename VARCHAR(255) NOT NULL,
        file_type VARCHAR(8) NOT NULL, size_bytes BIGINT NOT NULL, sha256 CHAR(64) NOT NULL,
        storage_path VARCHAR(500) NOT NULL,
        status ENUM('queued','processing','ready','failed') NOT NULL DEFAULT 'queued',
        access_level ENUM('managers','admins','superuser') NOT NULL DEFAULT 'managers',
        error VARCHAR(600) NULL, chunk_count INT NOT NULL DEFAULT 0, page_count INT NOT NULL DEFAULT 0,
        embed_key VARCHAR(200) NULL, uploaded_by CHAR(36) NULL,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        UNIQUE KEY uq_rag_documents_org_sha (organization_id, sha256),
        KEY idx_rag_documents_org (organization_id, created_at),
        KEY idx_rag_documents_status (status, updated_at),
        CONSTRAINT fk_rag_documents_org FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE ON UPDATE CASCADE,
        CONSTRAINT fk_rag_documents_user FOREIGN KEY (uploaded_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
]


def main():
    print(f"rag_documents for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        for stmt in (SQLITE if db.engine == "sqlite" else MYSQL):
            try:
                db.execute_write(stmt)
            except Exception as exc:  # MySQL has no CREATE INDEX IF NOT EXISTS; the table DDL already carries its keys
                print(f"  skipped: {exc}")
        # tables created by an earlier version of this migration lack access_level
        if db.engine == "sqlite":
            have = any(r["name"] == "access_level" for r in db.fetch_all("PRAGMA table_info(rag_documents)"))
            ddl = ("ALTER TABLE rag_documents ADD COLUMN access_level TEXT NOT NULL DEFAULT 'managers' "
                   "CHECK (access_level IN ('managers','admins','superuser'))")
        else:
            have = bool(db.fetch_one(
                "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() "
                "AND table_name = 'rag_documents' AND column_name = 'access_level'"))
            ddl = "ALTER TABLE rag_documents ADD COLUMN access_level ENUM('managers','admins','superuser') NOT NULL DEFAULT 'managers' AFTER status"
        if not have:
            db.execute_write(ddl)
            print("  added access_level")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()
