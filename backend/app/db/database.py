"""
Thin, engine-agnostic wrapper around raw, parameterized SQL.

Design:
  * No ORM. Every query is hand-written SQL with `?` placeholders.
  * The engine (SQLite or MySQL) is chosen at runtime via DB_ENGINE in .env.
  * All repository code writes queries with `?` placeholders regardless of
    engine; this wrapper translates them to `%s` for MySQL. Because every
    query in this codebase is a static string we control (never built by
    concatenating user input), this translation is safe — user-supplied
    values always travel as bound parameters, never interpolated into SQL.
  * Every row is returned as a plain dict, so repository/service code never
    needs to know which driver produced it.
"""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

from app.core.config import settings

try:
    import pymysql
    import pymysql.cursors
except ImportError:  # pymysql only required when DB_ENGINE=mysql
    pymysql = None


def _to_mysql_placeholders(query: str) -> str:
    """Translate `?` placeholders to MySQL's `%s` style."""
    return query.replace("?", "%s")


class Database:
    """
    Request-scoped handle around a single connection. Obtain one per request
    via the `get_db` FastAPI dependency below — never share a connection
    across requests/threads.
    """

    def __init__(self, connection: Any, engine: str):
        self._conn = connection
        self.engine = engine

    # ---- core primitives -------------------------------------------------

    def execute(self, query: str, params: Sequence[Any] = ()) -> Any:
        cursor = self._conn.cursor()
        if self.engine == "mysql":
            cursor.execute(_to_mysql_placeholders(query), params)
        else:
            cursor.execute(query, params)
        return cursor

    def fetch_one(self, query: str, params: Sequence[Any] = ()) -> Optional[dict]:
        cursor = self.execute(query, params)
        row = cursor.fetchone()
        if row is None:
            return None
        return dict(row) if self.engine == "sqlite" else row

    def fetch_all(self, query: str, params: Sequence[Any] = ()) -> list[dict]:
        cursor = self.execute(query, params)
        rows = cursor.fetchall()
        if self.engine == "sqlite":
            return [dict(r) for r in rows]
        return list(rows)

    def execute_write(self, query: str, params: Sequence[Any] = ()) -> int:
        """INSERT/UPDATE/DELETE. Returns affected row count."""
        cursor = self.execute(query, params)
        return cursor.rowcount

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def executescript(self, script: str) -> None:
        """Used only for schema bootstrap, not by request handlers."""
        if self.engine == "sqlite":
            self._conn.executescript(script)
        else:
            with self._conn.cursor() as cursor:
                for statement in split_sql(script):
                    cursor.execute(statement)
        self._conn.commit()


def split_sql(script: str) -> list[str]:
    """Splits a SQL script into statements on ';' - but not inside quotes or comments, so a comment such as
    "-- one row per file; the vectors live elsewhere" can't be cut in half. Comments are dropped."""
    out: list[str] = []
    buf: list[str] = []
    i, n, quote = 0, len(script), None
    while i < n:
        c = script[i]
        if quote:
            buf.append(c)
            if c == "\\" and quote != "`" and i + 1 < n:  # backslash escape inside a string
                buf.append(script[i + 1]); i += 1
            elif c == quote:
                quote = None
        elif c in ("'", '"', "`"):
            quote = c; buf.append(c)
        elif c == "-" and script.startswith("--", i) and (i + 2 >= n or script[i + 2] in " \t\r\n"):
            while i < n and script[i] != "\n":  # line comment: skip to end of line
                i += 1
            continue
        elif c == "#":
            while i < n and script[i] != "\n":
                i += 1
            continue
        elif c == "/" and script.startswith("/*", i):
            end = script.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        elif c == ";":
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
        else:
            buf.append(c)
        i += 1
    stmt = "".join(buf).strip()
    if stmt:
        out.append(stmt)
    return out


def _new_connection():
    """Open a brand-new raw connection for the configured engine."""
    if settings.DB_ENGINE == "sqlite":
        db_path = Path(settings.SQLITE_PATH)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path),check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn, "sqlite"

    if settings.DB_ENGINE == "mysql":
        if pymysql is None:
            raise RuntimeError("PyMySQL is not installed. Run: pip install PyMySQL")
        conn = pymysql.connect(
            host=settings.MYSQL_HOST,
            port=settings.MYSQL_PORT,
            user=settings.MYSQL_USER,
            password=settings.MYSQL_PASSWORD,
            database=settings.MYSQL_DATABASE,
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False,
        )
        return conn, "mysql"

    raise RuntimeError(f"Unsupported DB_ENGINE: {settings.DB_ENGINE}")


@contextmanager
def get_connection() -> Iterator[Database]:
    """Context-manager form, for use outside request handlers (scripts, seed)."""
    conn, engine = _new_connection()
    db = Database(conn, engine)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        conn.close()


def get_db() -> Iterator[Database]:
    """FastAPI dependency: `db: Database = Depends(get_db)`."""
    conn, engine = _new_connection()
    db = Database(conn, engine)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        conn.close()
