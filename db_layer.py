"""
ARKANOS ENERGY OS — Unified Database Layer (SQLite Dev/Test + PostgreSQL Production)

Provides a single consistent ACID SQL execution interface across:
- SQLite 3 (local development & automated tests: WAL, FK ON, busy_timeout, BEGIN IMMEDIATE)
- PostgreSQL 15+ (production multi-user deployment via ARKANOS_DATABASE_URL=postgresql://...
  using psycopg v3 / psycopg2 connection pooling, SAVEPOINT-safe INSERT RETURNING,
  row-level SELECT ... FOR UPDATE locking, and deadlock/serialization retry).

CRITICAL FIX (FIN-01):
- Previous PGConnectionAdapter called `self._conn.rollback()` if `RETURNING id` failed on a
  table without an `id` column, which would abort the enclosing transaction.
- Fixed via explicit non-`id` table detection + PostgreSQL `SAVEPOINT` fallback so multi-statement
  financial transactions NEVER silently lose prior writes.
"""

import logging
import os
import random
import re
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Callable, Optional, TypeVar

logger = logging.getLogger("arkanos.db")

_INSERT_RE = re.compile(r"^\s*INSERT\s+", re.IGNORECASE)
_INSERT_OR_IGNORE_RE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", re.IGNORECASE)
_NO_ID_TABLES = frozenset({
    "schema_meta",
    "schema_migrations",
    "fx_rates",
    "user_sessions",
    "login_throttle",
    "idempotency_keys",
    "webhook_nonces",
    "data_sources",
    "data_events",
    "gl_accounts",
    "gl_fiscal_periods",
    "currency_registry",
    "account_balance_projections",
})

T = TypeVar("T")


def get_database_url() -> str:
    return (
        os.getenv("ARKANOS_DATABASE_URL", "").strip()
        or os.getenv("DATABASE_URL", "").strip()
        or os.getenv("POSTGRES_URL", "").strip()
    )


def is_postgres_url(url: Optional[str] = None) -> bool:
    u = (url if url is not None else get_database_url()).lower()
    return u.startswith("postgresql://") or u.startswith("postgres://")


def is_pg_conn(conn: Any) -> bool:
    return getattr(conn, "backend", "sqlite") == "postgresql"


def translate_qmark_to_pyformat(sql: str) -> str:
    """Translate SQLite '?' placeholders outside quoted literals to PostgreSQL '%s'."""
    out: list[str] = []
    in_single = False
    in_double = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'" and not in_double:
            in_single = not in_single
            out.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            out.append(ch)
        elif ch == "?" and not in_single and not in_double:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _extract_insert_table(sql: str) -> str:
    m = re.search(r"\bINTO\s+([a-zA-Z0-9_]+)", sql, re.IGNORECASE)
    return m.group(1).lower() if m else ""


def translate_sqlite_sql_to_pg(sql: str) -> str:
    """Safely translate SQLite DML idioms to PostgreSQL equivalents without altering literals."""
    s = sql.strip()
    if _INSERT_OR_IGNORE_RE.match(s):
        s = _INSERT_OR_IGNORE_RE.sub("INSERT INTO ", s, count=1)
        if "ON CONFLICT" not in s.upper():
            s = s.rstrip(";") + " ON CONFLICT DO NOTHING"
    return translate_qmark_to_pyformat(s)


class _PGCursorWrapper:
    """Wraps a PostgreSQL cursor to expose SQLite-compatible lastrowid & dict-like rows."""

    def __init__(self, cur, lastrowid: Optional[int] = None):
        self._cur = cur
        self.lastrowid = lastrowid

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount


class PGConnectionAdapter:
    """Adapts a psycopg/psycopg2 connection to ARKANOS's SQLite-compatible DB interface."""

    backend = "postgresql"

    def __init__(self, raw_conn, driver: str):
        self._conn = raw_conn
        self._driver = driver
        self._in_tx = False

    @property
    def in_transaction(self) -> bool:
        return self._in_tx

    def execute(self, sql: str, params: tuple | list = ()):
        stripped = sql.strip()
        upper = stripped.upper()
        if upper.startswith("PRAGMA "):
            return _PGCursorWrapper(self._conn.cursor())
        if upper == "BEGIN IMMEDIATE":
            # On PostgreSQL, transactional isolation + explicit SELECT ... FOR UPDATE row locks
            # provide true concurrent row-level locking without table-wide stalls.
            self._in_tx = True
            return _PGCursorWrapper(self._conn.cursor())

        pg_sql = translate_sqlite_sql_to_pg(stripped)
        pg_upper = pg_sql.upper()
        cur = self._conn.cursor()
        self._in_tx = True
        lastrowid = None

        target_tbl = _extract_insert_table(pg_sql) if _INSERT_RE.match(pg_sql) else ""
        wants_returning = (
            bool(target_tbl)
            and target_tbl not in _NO_ID_TABLES
            and "RETURNING" not in pg_upper
            and "ON CONFLICT" not in pg_upper
        )
        if wants_returning:
            # SAVEPOINT guarantees a failed RETURNING id never aborts enclosing transaction!
            cur.execute("SAVEPOINT _ark_ins_ret")
            try:
                cur.execute(pg_sql.rstrip(";") + " RETURNING id", params)
                row = cur.fetchone()
                if row:
                    lastrowid = row["id"] if isinstance(row, dict) else row[0]
                cur.execute("RELEASE SAVEPOINT _ark_ins_ret")
                return _PGCursorWrapper(cur, lastrowid=lastrowid)
            except Exception as exc:
                # Only fallback if column "id" does not exist (PG SQLSTATE 42703); re-raise constraint errors!
                sqlstate = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
                cur.execute("ROLLBACK TO SAVEPOINT _ark_ins_ret")
                cur.execute("RELEASE SAVEPOINT _ark_ins_ret")
                if sqlstate != "42703":
                    raise
                cur = self._conn.cursor()
        cur.execute(pg_sql, params)
        return _PGCursorWrapper(cur, lastrowid=lastrowid)

    def cursor(self):
        return self

    def commit(self):
        self._conn.commit()
        self._in_tx = False

    def rollback(self):
        self._conn.rollback()
        self._in_tx = False

    def close(self):
        self._conn.close()


def lock_row_for_update(conn: Any, table: str, where_sql: str, params: tuple | list):
    """
    Acquire a pessimistic row-level lock on PostgreSQL (`SELECT * FROM ... FOR UPDATE`).
    On SQLite, returns the row under the enclosing `BEGIN IMMEDIATE` write lock.
    """
    sql = f"SELECT * FROM {table} WHERE {where_sql}"
    if is_pg_conn(conn):
        sql += " FOR UPDATE"
    return conn.execute(sql, params).fetchone()


def is_retryable_concurrency_error(exc: Exception) -> bool:
    """Detect PostgreSQL deadlock (40P01), serialization failure (40001), or SQLite busy lock."""
    sqlstate = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
    if sqlstate in ("40P01", "40001"):
        return True
    msg = str(exc).lower()
    return ("deadlock detected" in msg) or ("could not serialize access" in msg) or ("database is locked" in msg)


def run_with_deadlock_retry(fn: Callable[[], T], *, max_retries: int = 4, base_delay: float = 0.03) -> T:
    """Execute a transactional callable with bounded exponential jitter retry on deadlock/lock conflict."""
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception as exc:
            if not is_retryable_concurrency_error(exc) or attempt >= max_retries - 1:
                raise
            delay = base_delay * (2 ** attempt) + random.uniform(0, base_delay)
            logger.warning("Retryable DB concurrency error (attempt %d/%d): %s", attempt + 1, max_retries, exc)
            time.sleep(delay)
    raise RuntimeError("Deadlock retry loop exhausted")


_PG_POOL = None


def reset_pg_pool():
    """Close and clear the global PostgreSQL pool (useful between test suites)."""
    global _PG_POOL
    if _PG_POOL is not None:
        kind, pool = _PG_POOL
        try:
            if kind == "psycopg_pool":
                pool.close()
            elif kind == "psycopg2_pool":
                pool.closeall()
        except Exception:
            pass
        _PG_POOL = None


def _get_pg_pool(url: str):
    """Lazily initialize a PostgreSQL connection pool (psycopg_pool or psycopg2.pool)."""
    global _PG_POOL
    if _PG_POOL is not None:
        return _PG_POOL
    min_sz = int(os.getenv("ARKANOS_PG_POOL_MIN", "2"))
    max_sz = int(os.getenv("ARKANOS_PG_POOL_MAX", "20"))
    try:
        from psycopg_pool import ConnectionPool
        from psycopg.rows import dict_row

        _PG_POOL = ("psycopg_pool", ConnectionPool(url, min_size=min_sz, max_size=max_sz, kwargs={"row_factory": dict_row}))
        return _PG_POOL
    except ImportError:
        pass
    try:
        from psycopg2.pool import ThreadedConnectionPool
        import psycopg2.extras

        _PG_POOL = ("psycopg2_pool", ThreadedConnectionPool(min_sz, max_sz, url, cursor_factory=psycopg2.extras.RealDictCursor))
        return _PG_POOL
    except ImportError:
        return None


def _open_postgres(url: str) -> PGConnectionAdapter:
    pooled = _get_pg_pool(url)
    if pooled is not None:
        kind, pool = pooled
        if kind == "psycopg_pool":
            raw = pool.getconn()
            adapter = PGConnectionAdapter(raw, "psycopg_pool")
            adapter.close = lambda: pool.putconn(raw)  # type: ignore[method-assign]
            return adapter
        if kind == "psycopg2_pool":
            raw = pool.getconn()
            adapter = PGConnectionAdapter(raw, "psycopg2_pool")
            adapter.close = lambda: pool.putconn(raw)  # type: ignore[method-assign]
            return adapter
    try:
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(url, row_factory=dict_row, connect_timeout=10)
        return PGConnectionAdapter(conn, "psycopg")
    except ImportError:
        pass
    try:
        import psycopg2
        import psycopg2.extras

        conn = psycopg2.connect(url, cursor_factory=psycopg2.extras.RealDictCursor, connect_timeout=10)
        return PGConnectionAdapter(conn, "psycopg2")
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL URL configured via ARKANOS_DATABASE_URL, but neither 'psycopg' nor 'psycopg2' is installed. "
            "Install with: python -m pip install 'psycopg[binary,pool]>=3.2'"
        ) from exc


def open_connection(db_path: str, database_url: Optional[str] = None) -> Any:
    url = database_url if database_url is not None else get_database_url()
    if is_postgres_url(url):
        return _open_postgres(url)
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def transaction(db_path: str, database_url: Optional[str] = None):
    conn = open_connection(db_path, database_url)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def db_backend_info(db_path: str, database_url: Optional[str] = None) -> dict:
    url = database_url if database_url is not None else get_database_url()
    if is_postgres_url(url):
        return {"engine": "postgresql", "multi_user_production_ready": True}
    return {"engine": "sqlite", "multi_user_production_ready": False, "path_basename": os.path.basename(db_path)}
