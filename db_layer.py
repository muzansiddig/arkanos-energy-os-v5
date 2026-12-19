"""
ARKANOS ENERGY OS — Unified Database Layer (SQLite Dev/Test + PostgreSQL / Neon Production)

Provides a single consistent ACID SQL execution interface across:
- SQLite 3 (local development & automated tests: WAL, FK ON, busy_timeout, BEGIN IMMEDIATE)
- PostgreSQL 15+ / Neon (production multi-user & Vercel serverless deployment via
  ARKANOS_DATABASE_URL / DATABASE_URL / POSTGRES_URL using psycopg v3 / psycopg2
  with serverless-safe bounded connection pooling, SSL enforcement for remote hosts,
  connect/statement timeouts, credential redaction, HybridRow sqlite3.Row parity,
  SAVEPOINT-safe INSERT RETURNING, row-level SELECT ... FOR UPDATE locking, and
  deadlock/serialization retry).
"""

import logging
import json
import os
import random
import re
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Callable, Optional, TypeVar
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

logger = logging.getLogger("arkanos.db")

_INSERT_RE = re.compile(r"^\s*INSERT\s+", re.IGNORECASE)
_INSERT_OR_IGNORE_RE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", re.IGNORECASE)
_INSERT_OR_REPLACE_RE = re.compile(r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+", re.IGNORECASE)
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


def redact_database_url(url: str) -> str:
    """Safely redact credentials from a PostgreSQL connection string before logging."""
    if not url:
        return ""
    try:
        p = urlparse(url)
        if not p.scheme:
            return "<redacted>"
        host = p.hostname or ""
        port = f":{p.port}" if p.port else ""
        user = f"{p.username}:***@" if p.username else ""
        return f"{p.scheme}://{user}{host}{port}{p.path}"
    except Exception:
        return "<redacted-db-url>"


def get_database_url() -> str:
    """
    Resolve PostgreSQL connection URL with explicit deterministic precedence:
      1. ARKANOS_DATABASE_URL (application-specific override)
      2. DATABASE_URL (standard PaaS / Neon / Vercel Postgres primary URL)
      3. POSTGRES_URL (Vercel Storage / Neon integration alias)
    """
    return (
        os.getenv("ARKANOS_DATABASE_URL", "").strip()
        or os.getenv("DATABASE_URL", "").strip()
        or os.getenv("POSTGRES_URL", "").strip()
    )


def get_database_url_source() -> str:
    if os.getenv("ARKANOS_DATABASE_URL", "").strip():
        return "ARKANOS_DATABASE_URL"
    if os.getenv("DATABASE_URL", "").strip():
        return "DATABASE_URL"
    if os.getenv("POSTGRES_URL", "").strip():
        return "POSTGRES_URL"
    return "NONE"


def is_postgres_url(url: Optional[str] = None) -> bool:
    u = (url if url is not None else get_database_url()).lower()
    return u.startswith("postgresql://") or u.startswith("postgres://")


def is_pg_conn(conn: Any) -> bool:
    return getattr(conn, "backend", "sqlite") == "postgresql"


def db_bool(conn: Any, val: bool) -> Any:
    """Return native BOOLEAN for PostgreSQL and INTEGER (1/0) for SQLite."""
    return bool(val) if is_pg_conn(conn) else (1 if val else 0)


def is_integrity_error(exc: Exception) -> bool:
    """Detect SQLite IntegrityError or PostgreSQL Class 23 constraint violation (23505/23503/23514/23502)."""
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    sqlstate = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
    if sqlstate and str(sqlstate).startswith("23"):
        return True
    return exc.__class__.__name__ in (
        "IntegrityError",
        "UniqueViolation",
        "ForeignKeyViolation",
        "CheckViolation",
        "NotNullViolation",
    )


def is_db_unavailable_error(exc: Exception) -> bool:
    """Detect PostgreSQL/SQLite connectivity, pool exhaustion, or server-down operational errors."""
    cls_name = exc.__class__.__name__
    if cls_name in (
        "OperationalError",
        "InterfaceError",
        "PoolTimeout",
        "ConnectionTimeout",
        "AdminShutdown",
        "CrashShutdown",
        "CannotConnectNow",
    ):
        # Ignore SQLite syntax/schema errors (e.g. "no such table") so real bugs surface as 500
        if isinstance(exc, sqlite3.OperationalError):
            msg = str(exc).lower()
            return any(k in msg for k in ("locked", "busy", "unable to open", "disk i/o", "readonly"))
        return True
    sqlstate = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
    if sqlstate and (str(sqlstate).startswith("08") or str(sqlstate) in ("57P01", "57P02", "57P03", "53300")):
        return True
    return False


def normalize_postgres_url(url: str) -> str:
    """
    Normalize a PostgreSQL URL for production & Neon serverless safety:
    - Convert legacy `postgres://` scheme to `postgresql://`
    - Automatically enforce `sslmode=require` for non-local hosts (e.g. Neon) if sslmode is not explicitly set
    - Apply bounded `connect_timeout` if not explicitly set
    """
    parsed = urlparse(url.strip())
    scheme = "postgresql" if parsed.scheme.lower() == "postgres" else parsed.scheme
    qs = dict(parse_qsl(parsed.query, keep_blank_values=True))
    host = (parsed.hostname or "").lower()
    is_local = host in ("localhost", "127.0.0.1", "::1", "postgres", "db")
    if not is_local and "sslmode" not in qs:
        qs["sslmode"] = os.getenv("ARKANOS_PG_SSLMODE", "require")
    if "connect_timeout" not in qs:
        qs["connect_timeout"] = os.getenv("ARKANOS_PG_CONNECT_TIMEOUT", "10")
    return urlunparse(parsed._replace(scheme=scheme, query=urlencode(qs)))


class HybridRow(dict):
    """
    Dict-compatible row wrapper that ALSO supports positional indexing (`row[0]`, `row[1]`)
    just like `sqlite3.Row`, guaranteeing 100% SQLite/PostgreSQL query compatibility.
    """

    __slots__ = ("_values",)

    def __init__(self, pairs):
        super().__init__(pairs)
        self._values = tuple(v for _, v in pairs)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _wrap_row(row: Any) -> Any:
    if row is None or isinstance(row, HybridRow):
        return row
    if isinstance(row, dict):
        return HybridRow(list(row.items()))
    return row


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
    elif _INSERT_OR_REPLACE_RE.match(s):
        # Translate legacy SQLite INSERT OR REPLACE for known single-PK upsert tables
        tbl = _extract_insert_table(s)
        s = _INSERT_OR_REPLACE_RE.sub("INSERT INTO ", s, count=1)
        if "ON CONFLICT" not in s.upper():
            if tbl == "fx_rates":
                s = s.rstrip(";") + (
                    " ON CONFLICT (currency) DO UPDATE SET per_usd = EXCLUDED.per_usd,"
                    " updated_at = EXCLUDED.updated_at, updated_by = EXCLUDED.updated_by"
                )
            elif tbl == "user_sessions":
                s = s.rstrip(";") + (
                    " ON CONFLICT (token_hash) DO UPDATE SET user_id = EXCLUDED.user_id,"
                    " username = EXCLUDED.username, role = EXCLUDED.role, source_ip = EXCLUDED.source_ip,"
                    " expires_at = EXCLUDED.expires_at, created_at = EXCLUDED.created_at"
                )
            elif tbl == "schema_meta":
                s = s.rstrip(";") + " ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v"
    return translate_qmark_to_pyformat(s)


class _PGCursorWrapper:
    """Wraps a PostgreSQL cursor to expose SQLite-compatible lastrowid & HybridRow rows."""

    def __init__(self, cur, lastrowid: Optional[int] = None):
        self._cur = cur
        self.lastrowid = lastrowid

    def fetchone(self):
        return _wrap_row(self._cur.fetchone())

    def fetchall(self):
        return [_wrap_row(r) for r in self._cur.fetchall()]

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
        # Normalize Python dict/list params (e.g. round-tripped JSONB columns) to JSON strings for psycopg
        if params and any(isinstance(v, (dict, list)) for v in params):
            params = tuple(
                json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else v
                for v in params
            )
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
            logger.warning("Retryable DB concurrency error (attempt %d/%d): %s", attempt + 1, max_retries, type(exc).__name__)
            time.sleep(delay)
    raise RuntimeError("Deadlock retry loop exhausted")


_PG_POOL = None
_PG_POOL_URL: Optional[str] = None


def reset_pg_pool():
    """Close and clear the global PostgreSQL pool (useful on URL change or between test suites)."""
    global _PG_POOL, _PG_POOL_URL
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
        _PG_POOL_URL = None


def _get_pg_pool(url: str):
    """
    Lazily initialize a bounded PostgreSQL connection pool.
    Automatically uses serverless-safe pool bounds (min=0, max=2, max_idle=30s) on Vercel
    so concurrent serverless instances cannot exhaust Neon/PostgreSQL connection limits.
    """
    global _PG_POOL, _PG_POOL_URL
    if _PG_POOL is not None and _PG_POOL_URL == url:
        return _PG_POOL
    if _PG_POOL is not None and _PG_POOL_URL != url:
        reset_pg_pool()

    is_vercel = os.getenv("VERCEL", "") == "1"
    default_min = "0" if is_vercel else "1"
    default_max = "2" if is_vercel else "12"
    min_sz = int(os.getenv("ARKANOS_PG_POOL_MIN", default_min))
    max_sz = int(os.getenv("ARKANOS_PG_POOL_MAX", default_max))
    pool_timeout = float(os.getenv("ARKANOS_PG_POOL_TIMEOUT", "10"))
    max_idle = float(os.getenv("ARKANOS_PG_POOL_MAX_IDLE", "30" if is_vercel else "300"))

    try:
        from psycopg_pool import ConnectionPool
        from psycopg.rows import dict_row

        pool = ConnectionPool(
            url,
            min_size=min_sz,
            max_size=max_sz,
            timeout=pool_timeout,
            max_idle=max_idle,
            check=ConnectionPool.check_connection,
            kwargs={"row_factory": dict_row},
        )
        _PG_POOL = ("psycopg_pool", pool)
        _PG_POOL_URL = url
        return _PG_POOL
    except ImportError:
        pass
    try:
        from psycopg2.pool import ThreadedConnectionPool
        import psycopg2.extras

        pool = ThreadedConnectionPool(
            max(1, min_sz), max_sz, url, cursor_factory=psycopg2.extras.RealDictCursor
        )
        _PG_POOL = ("psycopg2_pool", pool)
        _PG_POOL_URL = url
        return _PG_POOL
    except ImportError:
        return None


def close_postgres_pools() -> None:
    """Safely close and reset any active PostgreSQL connection pool."""
    global _PG_POOL, _PG_POOL_URL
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
    _PG_POOL_URL = ""


def _apply_pg_session_timeouts(raw_conn) -> None:
    """Apply bounded statement_timeout on a PostgreSQL connection (best-effort, PgBouncer-safe)."""
    stmt_ms = int(os.getenv("ARKANOS_PG_STATEMENT_TIMEOUT_MS", "30000"))
    if stmt_ms <= 0:
        return
    try:
        cur = raw_conn.cursor()
        cur.execute(f"SET statement_timeout = {stmt_ms}")
        raw_conn.commit()
    except Exception:
        try:
            raw_conn.rollback()
        except Exception:
            pass


def _open_postgres(url: str) -> PGConnectionAdapter:
    norm_url = normalize_postgres_url(url)
    pooled = _get_pg_pool(norm_url)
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
    connect_timeout = int(os.getenv("ARKANOS_PG_CONNECT_TIMEOUT", "10"))
    try:
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(norm_url, row_factory=dict_row, connect_timeout=connect_timeout)
        _apply_pg_session_timeouts(conn)
        return PGConnectionAdapter(conn, "psycopg")
    except ImportError:
        pass
    except Exception as exc:
        logger.error("PostgreSQL connection failed (%s): %s", redact_database_url(norm_url), type(exc).__name__)
        raise
    try:
        import psycopg2
        import psycopg2.extras

        conn = psycopg2.connect(norm_url, cursor_factory=psycopg2.extras.RealDictCursor, connect_timeout=connect_timeout)
        _apply_pg_session_timeouts(conn)
        return PGConnectionAdapter(conn, "psycopg2")
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL URL configured, but neither 'psycopg' nor 'psycopg2' is installed. "
            "Install with: python -m pip install 'psycopg[binary,pool]>=3.2'"
        ) from exc
    except Exception as exc:
        logger.error("PostgreSQL connection failed (%s): %s", redact_database_url(norm_url), type(exc).__name__)
        raise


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
        return {
            "engine": "postgresql",
            "storage_mode": "postgresql_durable",
            "durable_multi_instance": True,
            "multi_user_production_ready": True,
            "url_env_source": get_database_url_source(),
            "endpoint_redacted": redact_database_url(normalize_postgres_url(url)),
        }
    is_ephemeral = os.getenv("VERCEL", "") == "1" or str(db_path).replace("\\", "/").startswith("/tmp/")
    return {
        "engine": "sqlite",
        "storage_mode": "ephemeral_sqlite" if is_ephemeral else "local_sqlite",
        "durable_multi_instance": False,
        "multi_user_production_ready": False,
        "path_basename": os.path.basename(db_path),
    }
