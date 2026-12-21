"""
ARKANOS ENERGY OS — v5.0-ENTERPRISE
A Subsidiary of ARKANOS HOLDING

Upgraded from v4.3 with enterprise financial controls:
- Decimal / integer minor-unit financial precision (ROUND_HALF_UP)
- Payment Accounts & Payment Management (RV/PV/REV vouchers)
- Approval Workflow (configurable USD threshold + Segregation of Duties)
- Immutable Reversal Counter-Entries (with exact balance & cash-flow reconciliation)
- Historical FX Snapshots & Rate Metadata
- Pending Outgoing Balance Reservations & Concurrency Protection (BEGIN IMMEDIATE + WAL)
- Idempotency-Key Protection for Financial Mutations
- Receivables & Aging (contractual due_date with configurable fallback)
- Monthly Cash Flow, Vouchers, Customer Statements, Filtered Payment History & CSV Export
- SHA-256 Audit Log Hash Chain & Integrity Verification
- 9-Rule Real-Time Alerts Engine
- Full v4.3 Operational Compatibility (Deals, Suppliers, Fleet, Trips, Maintenance, Holding, WhatsApp, FX)
"""

import asyncio
import csv
import hashlib
import hmac
import html
import io
import json
import logging
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal, Optional, Union

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from accounting_gl import (
    CURRENCY_REGISTRY,
    FUNCTIONAL_CURRENCY,
    Money,
    complete_idempotency_key,
    compute_account_balances,
    compute_financial_statements,
    compute_trial_balance,
    convert_currency,
    create_account_reservation,
    create_gl_account,
    enforce_account_debit_policy,
    enqueue_financial_outbox,
    ensure_gl_schema,
    execute_obligation_settlement,
    fail_idempotency_key,
    post_journal_entry,
    post_opening_balances,
    post_payment_to_gl,
    process_outbox_batch,
    reconcile_payments_to_gl,
    reconstruct_account_balances_from_gl,
    replay_dead_letter_outbox,
    reserve_idempotency_key,
    resolve_account_reservation,
    run_bank_reconciliation,
    run_fx_period_revaluation,
    run_persisted_reconciliation,
    sync_account_projection,
    transfer_between_accounts,
    validate_monetary_amount,
)
from backup_manager import create_verified_backup
from data_platform import (
    DEFAULT_FRESHNESS_TTL,
    EVENT_BUS,
    compute_freshness,
    ensure_data_platform_schema,
    ingest_external_record,
    latest_fx_snapshot_id,
    log_external_action,
    record_fx_snapshot,
    run_ai_intelligence_query,
)
from db_layer import (
    db_backend_info,
    db_bool,
    is_db_unavailable_error,
    is_integrity_error,
    is_pg_conn,
    is_postgres_url,
    lock_row_for_update,
    open_connection,
    run_with_deadlock_retry,
)
from migrate_v4_3_to_v5_0 import SCHEMA_VERSION, migrate_connection
from security_engine import (
    _utc_ts_str,
    check_db_rate_limit,
    check_webhook_replay,
    clear_failed_attempts,
    create_audit_checkpoint,
    create_signed_session_token,
    enforce_permission,
    ensure_security_schema,
    evaluate_fx_swing_anomaly,
    evaluate_payment_anomalies,
    generate_totp_secret,
    load_session,
    permission_matrix_payload,
    record_failed_attempt,
    revoke_session,
    revoke_user_sessions,
    save_session,
    totp_provisioning_uri,
    validate_outbound_url,
    validate_production_config,
    verify_external_checkpoints,
    verify_signed_session_token,
    verify_totp,
)

APP_TITLE = "ARKANOS ENERGY OS"
APP_SUBTITLE = "A Subsidiary of ARKANOS HOLDING"
APP_VERSION = "5.0-ENTERPRISE"
APP_RELEASE = (
    os.getenv("ARKANOS_RELEASE", "").strip()
    or os.getenv("VERCEL_GIT_COMMIT_SHA", "").strip()[:8]
    or "local"
)

_IS_VERCEL = os.getenv("VERCEL", "") == "1"
READ_ONLY_FREEZE = os.getenv("ARKANOS_READ_ONLY_FREEZE", "0").strip() == "1"
LOG_FORMAT = os.getenv(
    "ARKANOS_LOG_FORMAT",
    "json" if os.getenv("ARKANOS_ENV", "").strip().lower() == "production" else "text",
).strip().lower()
DB_PATH = os.getenv("ARKANOS_DB", "/tmp/arkanos_energy_v5.db" if _IS_VERCEL else "arkanos_energy_v4.db")
BACKUP_DIR = os.getenv("ARKANOS_BACKUP_DIR", "/tmp/arkanos_backups" if _IS_VERCEL else "backups")
NTFY_SERVER = os.getenv("NTFY_SERVER", "https://ntfy.sh")
NTFY_TOPIC = os.getenv("NTFY_TOPIC", "")
LOG_LEVEL = os.getenv("ARKANOS_LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("arkanos.energy")

# ==========================================
# 0. الدقة المالية (Decimal + Minor Units)
# ==========================================
TWO_DP = Decimal("0.01")
SIX_DP = Decimal("0.000001")
ZERO = Decimal("0.00")


def D(val) -> Decimal:
    """Convert any numeric/string input to exact Decimal, rejecting NaN/Infinity."""
    if isinstance(val, Decimal):
        d = val
    elif val is None:
        d = ZERO
    else:
        try:
            d = Decimal(str(val))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail="قيمة رقمية غير صالحة") from exc
    if not d.is_finite():
        raise HTTPException(status_code=400, detail="قيمة رقمية غير منتهية غير مسموحة")
    return d


def q2(val) -> Decimal:
    return D(val).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def q6(val) -> Decimal:
    return D(val).quantize(SIX_DP, rounding=ROUND_HALF_UP)


def to_minor(val) -> int:
    return int(q2(val) * 100)


def from_minor(minor: Optional[int]) -> Decimal:
    return (Decimal(int(minor or 0)) / Decimal(100)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def dec_f(val) -> float:
    return float(q2(val))


MIN_MARGIN_FLOOR = D(os.getenv("ARKANOS_MIN_MARGIN", "0.05"))
LOSS_TOLERANCE_PCT = D(os.getenv("ARKANOS_LOSS_TOLERANCE_PCT", "0.50"))
MARGIN_FLOORS = {
    "B2B_VESSEL": D(os.getenv("ARKANOS_MIN_MARGIN_VESSEL", str(MIN_MARGIN_FLOOR))),
    "B2C_TRUCK": D(os.getenv("ARKANOS_MIN_MARGIN_TRUCK", str(MIN_MARGIN_FLOOR))),
    "B2C_DRUM": D(os.getenv("ARKANOS_MIN_MARGIN_DRUM", str(MIN_MARGIN_FLOOR))),
}
TRUST_PROXY = os.getenv("ARKANOS_TRUST_PROXY", "0") == "1"
PAGE_LIMIT = int(os.getenv("ARKANOS_PAGE_LIMIT", "200"))
APPROVAL_THRESHOLD_USD = D(os.getenv("ARKANOS_APPROVAL_THRESHOLD_USD", "5000"))
RECEIVABLE_DUE_DAYS = int(os.getenv("ARKANOS_RECEIVABLE_DUE_DAYS", "30"))
TRANSIT_ALERT_HOURS = int(os.getenv("ARKANOS_TRANSIT_ALERT_HOURS", "72"))
BUSINESS_TZ = os.getenv("ARKANOS_BUSINESS_TZ", "Africa/Khartoum")


def now_utc_iso() -> str:
    """Internal canonical UTC ISO-8601 timestamp (Section 2.1)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# --- أمان ---
PBKDF2_ITERS = 600_000
LEGACY_ITERS = 120_000
SESSION_TTL = int(os.getenv("ARKANOS_SESSION_TTL", str(8 * 3600)))
SESSION_MAX_LIFETIME = int(os.getenv("ARKANOS_SESSION_MAX_LIFETIME", str(24 * 3600)))
_DEFAULT_COOKIE_SECURE = "1" if (_IS_VERCEL or os.getenv("ARKANOS_ENV", "").strip().lower() == "production") else "0"
COOKIE_SECURE = os.getenv("ARKANOS_COOKIE_SECURE", _DEFAULT_COOKIE_SECURE) == "1"
WEBHOOK_SECRET = os.getenv("ARKANOS_WEBHOOK_SECRET", "")
RESET_SEED_PASSWORDS = os.getenv("ARKANOS_RESET_PASSWORDS", "0") == "1"
MAX_LOGIN_ATTEMPTS = 5
LOGIN_WINDOW_SEC = 300

SESSIONS: dict[str, dict] = {}
REVOKED_SESSION_JTIS: set[str] = set()
LOGIN_ATTEMPTS: dict[str, list[float]] = {}
METRICS_LATENCIES: dict[str, list[float]] = {}
METRICS_ERRORS: dict[str, int] = {}
METRICS_TOTAL_REQUESTS = 0
METRICS_COUNTERS: dict[str, int] = {
    "auth_failures": 0,
    "forbidden_requests": 0,
    "idempotency_conflicts": 0,
    "server_5xx_errors": 0,
}
app = FastAPI(title=APP_TITLE, version=APP_VERSION)
app.add_middleware(GZipMiddleware, minimum_size=1024)

# Strict allowlist CORS (disabled/same-origin by default; wildcard '*' rejected when credentials enabled)
_ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv("ARKANOS_ALLOWED_ORIGINS", "").split(",")
    if o.strip() and o.strip() != "*"
]
if _ALLOWED_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Requested-With", "Idempotency-Key", "X-Correlation-ID"],
        expose_headers=["X-Correlation-ID", "X-Idempotent-Replay", "X-Arkanos-Read-Only"],
    )


@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, exc: Exception):
    corr_id = getattr(request.state, "correlation_id", f"err-{uuid.uuid4().hex[:10]}")
    METRICS_COUNTERS["server_5xx_errors"] += 1
    logger.exception("Unhandled error [%s] %s %s", corr_id, request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "خطأ داخلي غير متوقع في النظام", "error_code": "INTERNAL_ERROR", "correlation_id": corr_id},
        headers={"X-Correlation-ID": corr_id},
    )

# Fail-safe startup validation when ARKANOS_ENV=production
_prod_errors = validate_production_config()
if _prod_errors:
    raise RuntimeError("Production configuration validation failed: " + "; ".join(_prod_errors))

DealType = Literal["B2B_VESSEL", "B2C_TRUCK", "B2C_DRUM"]
PayMethod = Literal["LC", "SBLC", "UAE_BANK", "KSA_BANK", "CASH_ON_DELIVERY", "UNVERIFIED"]
DocsStage = Literal["LOI_PENDING", "FCO_SENT", "NCNDA_IMFPA", "POP_REVIEW", "CONTRACTED", "CANCELLED"]
SettleStatus = Literal["PENDING", "PARTIAL", "PAID"]
Currency = Literal["USD", "SAR", "AED", "SDG"]
SupplyMode = Literal["VESSEL", "DEPOT_TANK", "DRUM_OIL"]
ServiceType = Literal["OIL_CHANGE", "TIRES", "BRAKES", "ENGINE", "OTHER"]
AllocTarget = Literal["GOLD_RESERVE", "WORKING_CAPITAL", "EXPANSION"]
PayDirection = Literal["IN", "OUT"]
PayCategory = Literal[
    "DEAL_RECEIPT", "FREIGHT_RECEIPT", "SUPPLIER_PAYMENT",
    "FUEL", "DRIVER_ALLOWANCE", "MAINTENANCE", "SALARY", "OTHER_EXPENSE",
]
PayChannel = Literal["CASH", "BANK_TRANSFER", "MOBILE_WALLET", "CHEQUE", "LC", "SBLC"]
AccountType = Literal["CASH", "BANK", "MOBILE_WALLET", "LC_FACILITY"]
PayStatus = Literal["PENDING", "CONFIRMED", "REJECTED", "REVERSED"]

esc = lambda v: html.escape("" if v is None else str(v))  # noqa: E731


# ==========================================
# 1. الأمان والنسخ الاحتياطي والتدقيق
# ==========================================
def _pbkdf2(password: str, salt: str, iters: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iters).hex()


def hash_pw(password: str) -> str:
    salt = secrets.token_hex(16)
    return f"{PBKDF2_ITERS}${salt}${_pbkdf2(password, salt, PBKDF2_ITERS)}"


def verify_pw(password: str, stored: str) -> bool:
    parts = stored.split("$")
    try:
        if len(parts) == 3:
            iters, salt, digest = int(parts[0]), parts[1], parts[2]
        elif len(parts) == 2:
            iters, salt, digest = LEGACY_ITERS, parts[0], parts[1]
        else:
            return False
    except ValueError:
        return False
    return hmac.compare_digest(_pbkdf2(password, salt, iters), digest)


def get_conn():
    return open_connection(DB_PATH)


@contextmanager
def db():
    """اتصال يُغلق دائمًا؛ commit عند النجاح وrollback عند الخطأ."""
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def now_s() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def now_m() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _parse_ts(val) -> datetime:
    """Parse SQLite string timestamps or PostgreSQL TIMESTAMPTZ datetime objects into naive local/UTC datetime."""
    if isinstance(val, datetime):
        return val.replace(tzinfo=None)
    s = str(val or "").strip()
    if not s:
        raise ValueError("empty timestamp")
    s_clean = s.replace("T", " ").rstrip("Z")
    # Strip timezone offset suffix if present (e.g. +00:00)
    for sep in ("+",):
        if sep in s_clean[10:]:
            s_clean = s_clean[: s_clean.index(sep, 10)]
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s_clean[:26], fmt)
        except ValueError:
            continue
    raise ValueError(f"unsupported timestamp format: {s!r}")


def _json_dict(val) -> dict:
    """Normalize PostgreSQL JSONB dicts and SQLite JSON text into a Python dict safely."""
    if isinstance(val, dict):
        return val
    if isinstance(val, str) and val.strip():
        parsed = json.loads(val)
        return parsed if isinstance(parsed, dict) else {}
    return {}


def mask_account_ref(ref: Optional[str]) -> str:
    cleaned = (ref or "").strip()
    if not cleaned:
        return ""
    last4 = cleaned[-4:]
    return f"••••{last4}"


def _audit_hash(
    prev: str, actor: str, action: str, entity: str, entity_id: str, details_json, created_at
) -> str:
    if isinstance(details_json, (dict, list)):
        det_str = json.dumps(details_json, ensure_ascii=False, sort_keys=True, default=str)
    else:
        det_str = str(details_json)
    created_str = _utc_ts_str(created_at) if isinstance(created_at, datetime) else str(created_at)
    payload = "|".join([prev or "", actor, action, entity, str(entity_id), det_str, created_str])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def log_audit(conn: sqlite3.Connection, actor: str, action: str, entity: str, entity_id, details: dict):
    """سجل تدقيق متسلسل: كل سطر يحمل بصمة SHA-256 للسطر السابق."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    if is_pg_conn(conn):
        details_json = json.dumps(details, ensure_ascii=False, sort_keys=True, default=str)
        created = _utc_ts_str()
    else:
        details_json = json.dumps(details, ensure_ascii=False, default=str)
        created = now_s()
    last = conn.execute("SELECT row_hash FROM audit_logs WHERE row_hash IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["row_hash"] if last else ""
    h = _audit_hash(prev, actor, action, entity, str(entity_id), details_json, created)
    conn.execute(
        "INSERT INTO audit_logs (actor, action, entity, entity_id, details_json, created_at, prev_hash, row_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (actor, action, entity, str(entity_id), details_json, created, prev, h),
    )


def create_db_backup() -> str:
    manifest = create_verified_backup(DB_PATH, BACKUP_DIR)
    return manifest["file"]


async def notify_ntfy(title_ar: str, body: str, actor: str = "system"):
    if not NTFY_TOPIC:
        return
    dest = f"{NTFY_SERVER.rstrip('/')}/{NTFY_TOPIC}"
    try:
        import httpx
        validate_outbound_url(dest)
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                dest,
                content=f"{title_ar}\n{body}".encode("utf-8"),
                headers={"Title": "ARKANOS Alert", "Priority": "high"},
            )
        with db() as conn:
            log_external_action(conn, actor=actor, destination=dest, action="NOTIFY_NTFY",
                                payload={"title": title_ar}, status="SUCCESS" if resp.is_success else "FAILED",
                                response_ref=str(resp.status_code), auth_context="system_alert")
    except Exception as exc:
        logger.warning("notify_ntfy failed: %s", type(exc).__name__)
        try:
            with db() as conn:
                log_external_action(conn, actor=actor, destination=dest, action="NOTIFY_NTFY",
                                    payload={"title": title_ar}, status="ERROR",
                                    response_ref=type(exc).__name__, auth_context="system_alert")
        except Exception:
            pass


def _seed_password(env_name: str, uname: str) -> str:
    pw = os.getenv(env_name)
    if not pw:
        pw = secrets.token_urlsafe(14)
        print(f"[ARKANOS] لا يوجد {env_name}. كلمة مرور مؤقتة للمستخدم '{uname}': {pw}  (غيّرها عبر متغير البيئة)")
    return pw


def _request_hash(payload_obj) -> str:
    canonical = json.dumps(payload_obj, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _check_idempotency(
    conn: sqlite3.Connection,
    user_id: int,
    endpoint: str,
    payload_obj,
    idem_key: Optional[str],
) -> Optional[JSONResponse]:
    if not idem_key:
        return None
    key = idem_key.strip()
    if not key or len(key) > 128:
        raise HTTPException(status_code=400, detail="مفتاح التكرار (Idempotency-Key) غير صالح")
    row = conn.execute(
        "SELECT user_id, endpoint, request_hash, status_code, response_json FROM idempotency_keys WHERE idempotency_key = ?",
        (key,),
    ).fetchone()
    if not row:
        return None
    req_hash = _request_hash(payload_obj)
    if row["user_id"] != user_id or row["endpoint"] != endpoint or row["request_hash"] != req_hash:
        raise HTTPException(status_code=409, detail="مفتاح التكرار مستخدم سابقاً لعملية أو بيانات مختلفة")
    raw_resp = row["response_json"]
    content_obj = raw_resp if isinstance(raw_resp, (dict, list)) else json.loads(raw_resp)
    return JSONResponse(
        status_code=row["status_code"],
        content=content_obj,
        headers={"X-Idempotent-Replay": "true"},
    )


def _save_idempotency(
    conn: sqlite3.Connection,
    user_id: int,
    endpoint: str,
    payload_obj,
    idem_key: Optional[str],
    status_code: int,
    response_body: dict,
):
    if not idem_key:
        return
    key = idem_key.strip()
    if not key:
        return
    conn.execute(
        """INSERT INTO idempotency_keys
           (idempotency_key, user_id, endpoint, request_hash, status_code, response_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (key, user_id, endpoint, _request_hash(payload_obj), status_code, json.dumps(response_body, ensure_ascii=False, default=str), now_s()),
    )


def _seed_pg_defaults(conn):
    """Verify PostgreSQL schema migrations are applied and seed idempotent reference/account/user defaults."""
    required = ("users", "user_sessions", "payment_accounts", "payments", "gl_accounts", "gl_journal_entries", "fx_rates")
    rows = conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    ).fetchall()
    existing = {r["table_name"] for r in rows}
    missing = [t for t in required if t not in existing]
    if missing:
        raise RuntimeError(
            f"PostgreSQL database is missing required migrated tables ({', '.join(missing)}). "
            "Apply migrations/001..004_v5_*_postgres.sql before starting the application."
        )
    ts = _utc_ts_str()
    for cur, rate in (("USD", "1.000000"), ("SAR", "3.750000"), ("AED", "3.672500")):
        conn.execute(
            "INSERT INTO fx_rates (currency, per_usd, updated_at, updated_by) VALUES (?, ?, ?, 'system') ON CONFLICT (currency) DO NOTHING",
            (cur, rate, ts),
        )
    if not conn.execute("SELECT 1 FROM payment_accounts LIMIT 1").fetchone():
        for name, cur, code in (
            ("خزينة نقدية USD", "USD", "DEFAULT_CASH_USD"),
            ("خزينة نقدية SAR", "SAR", "DEFAULT_CASH_SAR"),
            ("خزينة نقدية AED", "AED", "DEFAULT_CASH_AED"),
            ("خزينة نقدية SDG", "SDG", "DEFAULT_CASH_SDG"),
        ):
            conn.execute(
                """INSERT INTO payment_accounts (name, type, currency, bank_name, account_ref, is_active, system_code, created_at)
                   VALUES (?, 'CASH', ?, '', '', 1, ?, ?) ON CONFLICT (system_code) DO NOTHING""",
                (name, cur, code, ts),
            )
    ensure_security_schema(conn)
    ensure_data_platform_schema(conn)
    ensure_gl_schema(conn)


def init_db():
    with db() as conn:
        c = conn.cursor()
        if is_pg_conn(conn):
            # Fast-path on already-bootstrapped PostgreSQL (eliminates ~35 cold-start round-trips on serverless)
            if not RESET_SEED_PASSWORDS:
                try:
                    c.execute("SAVEPOINT sp_pg_fast_boot")
                    boot = c.execute(
                        """SELECT
                               (SELECT COUNT(*) FROM users) AS u_cnt,
                               (SELECT COUNT(*) FROM payment_accounts) AS a_cnt,
                               (SELECT COUNT(*) FROM gl_accounts) AS g_cnt,
                               (SELECT COUNT(*) FROM fx_rates) AS f_cnt,
                               (SELECT COUNT(*) FROM data_sources) AS d_cnt"""
                    ).fetchone()
                    c.execute("RELEASE SAVEPOINT sp_pg_fast_boot")
                    if (
                        boot
                        and int(boot["u_cnt"]) >= 4
                        and int(boot["a_cnt"]) >= 4
                        and int(boot["g_cnt"]) >= 10
                        and int(boot["f_cnt"]) >= 3
                        and int(boot["d_cnt"]) >= 1
                    ):
                        return
                except Exception:
                    try:
                        c.execute("ROLLBACK TO SAVEPOINT sp_pg_fast_boot")
                    except Exception:
                        pass
            _seed_pg_defaults(conn)
        else:
            try:
                conn.execute("PRAGMA journal_mode = WAL;")
            except sqlite3.OperationalError:
                pass
            c.execute("""CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL, role TEXT NOT NULL, created_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS suppliers (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, country TEXT NOT NULL,
                supply_mode TEXT NOT NULL, chain_hops INTEGER NOT NULL DEFAULT 1,
                pop_verified INTEGER NOT NULL DEFAULT 0, contact_info TEXT, created_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS deals (
                id INTEGER PRIMARY KEY AUTOINCREMENT, supplier_id INTEGER, deal_type TEXT NOT NULL,
                client_name TEXT NOT NULL, client_phone TEXT, product TEXT NOT NULL, volume REAL NOT NULL,
                unit_price REAL NOT NULL, commission_or_margin REAL NOT NULL, currency TEXT NOT NULL DEFAULT 'USD',
                delivery_location TEXT NOT NULL, payment_method TEXT NOT NULL,
                docs_stage TEXT NOT NULL DEFAULT 'LOI_PENDING', settlement_status TEXT NOT NULL DEFAULT 'PENDING',
                paid_amount REAL NOT NULL DEFAULT 0.0, is_qualified INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'NEW', created_at TEXT NOT NULL, due_date TEXT,
                FOREIGN KEY (supplier_id) REFERENCES suppliers(id) ON DELETE SET NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS trucks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, plate_number TEXT UNIQUE NOT NULL,
                truck_type TEXT NOT NULL DEFAULT 'TANKER', operating_hours REAL NOT NULL DEFAULT 0,
                last_service_hours REAL NOT NULL DEFAULT 0, service_interval_hours REAL NOT NULL DEFAULT 200,
                created_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS trips (
                id INTEGER PRIMARY KEY AUTOINCREMENT, truck_plate TEXT NOT NULL, driver_name TEXT NOT NULL,
                route TEXT NOT NULL, loaded_liters REAL NOT NULL, delivered_liters REAL,
                loss_liters REAL NOT NULL DEFAULT 0, loss_pct REAL NOT NULL DEFAULT 0,
                hours_used REAL NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT 'USD',
                freight_revenue REAL NOT NULL, fuel_cost REAL NOT NULL DEFAULT 0,
                driver_allowance REAL NOT NULL DEFAULT 0, maintenance_reserve REAL NOT NULL DEFAULT 0,
                net_profit REAL NOT NULL, payment_collected REAL NOT NULL DEFAULT 0,
                trip_status TEXT NOT NULL DEFAULT 'IN_TRANSIT', created_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS maintenance_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, truck_plate TEXT NOT NULL, service_type TEXT NOT NULL,
                cost REAL NOT NULL, currency TEXT NOT NULL DEFAULT 'USD',
                hours_at_service REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS holding_transfers (
                id INTEGER PRIMARY KEY AUTOINCREMENT, division_name TEXT NOT NULL DEFAULT 'ARKANOS ENERGY',
                amount REAL NOT NULL, currency TEXT NOT NULL DEFAULT 'USD', allocation_target TEXT NOT NULL,
                notes TEXT, created_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS whatsapp_leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT NOT NULL, intent TEXT NOT NULL,
                message_body TEXT NOT NULL, auto_reply TEXT NOT NULL, created_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL,
                entity TEXT NOT NULL, entity_id TEXT NOT NULL, details_json TEXT NOT NULL,
                created_at TEXT NOT NULL, prev_hash TEXT, row_hash TEXT)""")
            c.execute("""CREATE TABLE IF NOT EXISTS fx_rates (
                currency TEXT PRIMARY KEY, per_usd REAL NOT NULL,
                updated_at TEXT NOT NULL, updated_by TEXT NOT NULL)""")

            # Run idempotent v5.0 core, enterprise security, data platform & double-entry GL schema upgrades
            migrate_connection(conn)
            ensure_security_schema(conn)
            ensure_data_platform_schema(conn)
            ensure_gl_schema(conn)
            c.execute("""CREATE TABLE IF NOT EXISTS payment_state_transitions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                payment_id INTEGER NOT NULL,
                previous_state TEXT,
                new_state TEXT NOT NULL CHECK(new_state IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVERSED')),
                actor TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                transitioned_at_utc TEXT NOT NULL,
                business_tz TEXT NOT NULL DEFAULT 'Africa/Khartoum',
                correlation_id TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (payment_id) REFERENCES payments(id) ON DELETE RESTRICT
            )""")
            c.execute("CREATE INDEX IF NOT EXISTS ix_payment_transitions_pid ON payment_state_transitions(payment_id, id)")

        seeds = [
            (os.getenv("ARKANOS_CEO_USER", "ceo"), "ARKANOS_CEO_PASS", "holding_ceo"),
            (os.getenv("ARKANOS_BROKER_USER", "broker"), "ARKANOS_BROKER_PASS", "broker"),
            (os.getenv("ARKANOS_OPS_USER", "dispatcher"), "ARKANOS_OPS_PASS", "dispatcher"),
            (os.getenv("ARKANOS_ACC_USER", "accountant"), "ARKANOS_ACC_PASS", "accountant"),
        ]
        seed_ts = _utc_ts_str() if is_pg_conn(conn) else now_m()
        for uname, env_name, role in seeds:
            exists = c.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone()
            if not exists:
                c.execute(
                    "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                    (uname, hash_pw(_seed_password(env_name, uname)), role, seed_ts),
                )
            elif RESET_SEED_PASSWORDS and os.getenv(env_name):
                c.execute("UPDATE users SET password_hash = ? WHERE username = ?", (hash_pw(os.environ[env_name]), uname))
        for arow in c.execute("SELECT id FROM payment_accounts").fetchall():
            sync_account_projection(conn, int(arow["id"]))


init_db()


def _extract_request_token(request: Request, authorization: Optional[str] = None) -> Optional[str]:
    token = request.cookies.get("arkanos_energy_session")
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    return token or None


def _allow_ephemeral_vercel_stateless_preview() -> bool:
    """
    Stateless HMAC fallback is STRICTLY forbidden in production (`ARKANOS_ENV=production` or `VERCEL_ENV=production`)
    and whenever PostgreSQL is active. Allowed ONLY in non-production Vercel preview with explicit ARKANOS_SESSION_SECRET.
    """
    env_mode = os.getenv("ARKANOS_ENV", "development").strip().lower()
    vercel_env = os.getenv("VERCEL_ENV", "").strip().lower()
    return (
        _IS_VERCEL
        and not is_postgres_url()
        and env_mode != "production"
        and vercel_env != "production"
        and bool(os.getenv("ARKANOS_SESSION_SECRET", "").strip())
    )


def _set_session_cookie(response: Response, token: str, max_age: int):
    response.set_cookie(
        "arkanos_energy_session",
        token,
        path="/",
        httponly=True,
        samesite="strict",
        secure=COOKIE_SECURE,
        max_age=max_age,
    )
    # Non-sensitive UI hint so logged-out visitors skip redundant /api/auth/me cold-start probes
    response.set_cookie(
        "arkanos_has_session",
        "1",
        path="/",
        httponly=False,
        samesite="strict",
        secure=COOKIE_SECURE,
        max_age=max_age,
    )


def get_current_user(request: Request, authorization: Optional[str] = Header(default=None)) -> dict:
    token = _extract_request_token(request, authorization)
    if not token:
        raise HTTPException(status_code=401, detail="يرجى تسجيل الدخول أولاً")

    # 1. If cryptographically signed v2 token, verify full 256-bit HMAC-SHA256, exp, max_exp & revocation FIRST
    signed_claims: Optional[dict] = None
    if token.startswith("v5s."):
        signed_claims = verify_signed_session_token(token)
        if signed_claims is None:
            SESSIONS.pop(token, None)
            raise HTTPException(status_code=401, detail="جلسة غير صالحة أو منتهية الصلاحية")
        if signed_claims["jti"] in REVOKED_SESSION_JTIS:
            SESSIONS.pop(token, None)
            raise HTTPException(status_code=401, detail="تم إنهاء الجلسة")

    # 2. Authoritative server-side persistent session lookup (`user_sessions` in PostgreSQL or SQLite).
    #    Guarantees immediate logout, password-change, role-change & user-deactivation revocation across ALL instances!
    with db() as conn:
        db_sess = load_session(conn, token)
    if db_sess:
        if signed_claims is not None and db_sess["id"] != signed_claims["id"]:
            raise HTTPException(status_code=401, detail="تعارض هوية الجلسة")
        SESSIONS[token] = db_sess
        return {"id": db_sess["id"], "username": db_sess["username"], "role": db_sess["role"]}

    # 3. Non-production Vercel preview ONLY (strictly disabled in production & whenever PostgreSQL is active)
    if signed_claims is not None and _allow_ephemeral_vercel_stateless_preview():
        with db() as conn:
            urow = conn.execute(
                "SELECT id, username, role, is_active FROM users WHERE username = ?",
                (signed_claims["username"],),
            ).fetchone()
        if urow and bool(urow["is_active"]):
            resolved = {"id": int(urow["id"]), "username": urow["username"], "role": urow["role"], "exp": signed_claims["exp"]}
            SESSIONS[token] = resolved
            return {"id": resolved["id"], "username": resolved["username"], "role": resolved["role"]}

    SESSIONS.pop(token, None)
    raise HTTPException(status_code=401, detail="يرجى تسجيل الدخول أولاً")


def require_role(*allowed_roles: str):
    def _dep(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in allowed_roles:
            raise HTTPException(status_code=403, detail="غير مصرح لك بتنفيذ هذا الإجراء")
        return user
    return _dep


def require_permission(permission: str):
    def _dep(user: dict = Depends(get_current_user)) -> dict:
        enforce_permission(user, permission)
        return user
    return _dep


def _check_rate_limit(key: str):
    now = time.time()
    attempts = [t for t in LOGIN_ATTEMPTS.get(key, []) if now - t < LOGIN_WINDOW_SEC]
    LOGIN_ATTEMPTS[key] = attempts
    if len(attempts) >= MAX_LOGIN_ATTEMPTS:
        raise HTTPException(status_code=429, detail="محاولات كثيرة، حاول بعد بضع دقائق")
    # ALWAYS check persistent shared DB throttle so multi-instance attackers cannot bypass brute-force protection
    with db() as conn:
        check_db_rate_limit(conn, key, MAX_LOGIN_ATTEMPTS, LOGIN_WINDOW_SEC)


# ==========================================
# 2. نماذج البيانات (Pydantic)
# ==========================================
class LoginIn(BaseModel):
    username: str = Field(..., max_length=64)
    password: str = Field(..., max_length=128)
    totp_code: Optional[str] = Field(default=None, max_length=12)


class ChangePwIn(BaseModel):
    old_password: str = Field(..., max_length=128)
    new_password: str = Field(..., min_length=10, max_length=128)


class SupplierIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    country: str = Field(..., min_length=2, max_length=60)
    supply_mode: SupplyMode = "VESSEL"
    chain_hops: int = Field(default=1, ge=1, le=10)
    pop_verified: bool = False
    contact_info: Optional[str] = Field(default="", max_length=300)


class DealIn(BaseModel):
    supplier_id: Optional[int] = None
    deal_type: DealType
    client_name: str = Field(..., min_length=2, max_length=120)
    client_phone: Optional[str] = Field(default="", max_length=40)
    product: str = Field(..., min_length=2, max_length=80)
    volume: float = Field(..., gt=0, allow_inf_nan=False)
    unit_price: float = Field(..., gt=0, allow_inf_nan=False)
    commission_or_margin: float = Field(..., ge=0, allow_inf_nan=False)
    currency: Currency = "USD"
    delivery_location: str = Field(..., min_length=2, max_length=120)
    payment_method: PayMethod
    docs_stage: DocsStage = "LOI_PENDING"
    due_date: Optional[date] = None
    settlement_status: SettleStatus = "PENDING"
    paid_amount: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    override_margin: bool = False


class DealPatchIn(BaseModel):
    docs_stage: Optional[DocsStage] = None
    settlement_status: Optional[SettleStatus] = None
    paid_amount: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    due_date: Optional[date] = None


class TruckIn(BaseModel):
    plate_number: str = Field(..., min_length=2, max_length=30)
    truck_type: str = Field(default="TANKER", max_length=30)
    operating_hours: float = Field(default=0, ge=0, allow_inf_nan=False)
    service_interval_hours: float = Field(default=200, gt=10, allow_inf_nan=False)


class TripIn(BaseModel):
    truck_plate: str = Field(..., min_length=2, max_length=30)
    driver_name: str = Field(..., min_length=2, max_length=80)
    route: str = Field(..., min_length=3, max_length=160)
    loaded_liters: float = Field(..., gt=0, allow_inf_nan=False)
    hours_used: float = Field(default=0, ge=0, allow_inf_nan=False)
    currency: Currency = "USD"
    freight_revenue: float = Field(..., gt=0, allow_inf_nan=False)
    fuel_cost: float = Field(default=0, ge=0, allow_inf_nan=False)
    driver_allowance: float = Field(default=0, ge=0, allow_inf_nan=False)
    maintenance_reserve: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    payment_collected: float = Field(default=0, ge=0, allow_inf_nan=False)


class DeliverTripIn(BaseModel):
    delivered_liters: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    payment_collected: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)


class MaintIn(BaseModel):
    truck_plate: str = Field(..., min_length=2, max_length=30)
    service_type: ServiceType = "OIL_CHANGE"
    cost: float = Field(..., gt=0, allow_inf_nan=False)
    currency: Currency = "USD"
    hours_at_service: float = Field(default=0, ge=0, allow_inf_nan=False)


class HoldingTransferIn(BaseModel):
    amount: Decimal = Field(..., gt=0, allow_inf_nan=False)
    currency: Currency = "USD"
    allocation_target: AllocTarget = "GOLD_RESERVE"
    notes: Optional[str] = Field(default="", max_length=300)


class WhatsAppIn(BaseModel):
    from_number: str = Field(default="Unknown", alias="from", max_length=40)
    body: str = Field(..., max_length=2000)


class FxIn(BaseModel):
    currency: Currency
    per_usd: Decimal = Field(..., gt=0, allow_inf_nan=False)


class AccountIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    type: AccountType
    currency: Currency
    bank_name: Optional[str] = Field(default="", max_length=80)
    account_ref: Optional[str] = Field(default="", max_length=40)
    owner_scope: str = Field(default="ARKANOS_ENERGY", min_length=2, max_length=64)
    allow_negative_balance: Optional[bool] = None
    overdraft_limit: Decimal = Field(default=Decimal("0"), ge=0, allow_inf_nan=False)


class PaymentIn(BaseModel):
    direction: PayDirection
    category: PayCategory
    amount: Decimal = Field(..., gt=0, allow_inf_nan=False)
    currency: Currency
    method: PayChannel
    account_id: int
    deal_id: Optional[int] = None
    trip_id: Optional[int] = None
    supplier_id: Optional[int] = None
    counterparty: str = Field(default="", max_length=120)
    reference: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=300)


class DecisionIn(BaseModel):
    reason: str = Field(default="", max_length=300)
    amount: Optional[Union[Decimal, float, int, str]] = None
    posting_date: Optional[date] = None


# ==========================================
# 3. قواعد التأهيل، الصرف، الواتساب
# ==========================================
def qualify_deal(deal: DealIn) -> tuple[int, str]:
    valid_pay = {"LC", "SBLC", "UAE_BANK", "KSA_BANK", "CASH_ON_DELIVERY"}
    if deal.payment_method not in valid_pay:
        return 0, "REJECTED (آلية دفع غير موثقة)"
    if deal.deal_type == "B2B_VESSEL" and D(deal.volume) < Decimal("5000"):
        return 0, "REJECTED (أقل حمولة باخرة 5,000 طن)"
    if deal.deal_type in {"B2C_TRUCK", "B2C_DRUM"} and D(deal.volume) < Decimal("10000"):
        return 0, "REJECTED (أقل كمية 10,000 لتر)"
    return 1, "QUALIFIED (مؤهل للتنفيذ)"


def wa_bot(msg: str) -> tuple[str, str]:
    t = msg.lower()
    if any(k in t for k in ["باخرة", "طن", "cif", "fob", "en590"]):
        return "VESSEL", (
            "أهلاً بك في ARKANOS ENERGY (فرع أركانوس القابضة).\n"
            "لشحنات البواخر (بورتسودان)، يرجى إرسال:\n"
            "1. الكمية المطلوبة (الحد الأدنى 5,000 طن).\n"
            "2. آلية الدفع (LC / SBLC أو حساب بنكي خليجي).\n"
            "3. خطاب طلب الشراء المبدئي (LOI)."
        )
    if any(k in t for k in ["نقل", "صهريج", "شاحنة", "برميل", "جازولين", "بورتسودان"]):
        return "TRANSPORT", (
            "أهلاً بك في أسطول ARKANOS ENERGY.\n"
            "لتسعير النقل أو التوريد المحلي، يرجى إرسال:\n"
            "1. نقطة التحميل والوجهة.\n"
            "2. الكمية باللترات أو عدد الصهاريج/البراميل.\n"
            "3. آلية السداد."
        )
    return "OTHER", "مرحباً بك في ARKANOS ENERGY. أرسل (باخرة) للكميات الكبيرة أو (نقل) للشاحنات والتوزيع."


def csv_safe(v):
    """يمنع حقن الصيغ في Excel."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def load_rates_dec(conn) -> dict[str, Decimal]:
    return {r["currency"]: D(r["per_usd"]) for r in conn.execute("SELECT currency, per_usd FROM fx_rates").fetchall()}


def load_rates_meta(conn) -> dict[str, dict]:
    return {
        r["currency"]: {
            "per_usd": str(q6(r["per_usd"])),
            "updated_at": _utc_ts_str(r["updated_at"]) if isinstance(r["updated_at"], datetime) else r["updated_at"],
            "updated_by": r["updated_by"],
        }
        for r in conn.execute("SELECT currency, per_usd, updated_at, updated_by FROM fx_rates").fetchall()
    }


def load_rates(conn) -> dict[str, float]:
    return {k: float(v) for k, v in load_rates_dec(conn).items()}


def convert_dec(amount, src: str, dst: str, rates: dict) -> Optional[Decimal]:
    if src not in rates or dst not in rates:
        return None
    src_r = D(rates[src])
    dst_r = D(rates[dst])
    if src_r <= 0 or dst_r <= 0:
        return None
    if src == dst:
        return D(amount)
    return (D(amount) / src_r) * dst_r


def convert(amount, src: str, dst: str, rates: dict) -> Optional[float]:
    res = convert_dec(amount, src, dst, rates)
    return float(res) if res is not None else None


def total_in(m: dict, dst: str, rates: dict) -> dict:
    total = ZERO
    missing: list[str] = []
    for cur, v in m.items():
        x = convert_dec(v, cur, dst, rates)
        if x is None:
            missing.append(cur)
        else:
            total += x
    return {"total": dec_f(total), "currency": dst, "missing": missing}


def client_ip(request: Request) -> str:
    if TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


_FREEZE_ALLOWLIST = frozenset({"/api/auth/login", "/api/auth/logout", "/api/auth/refresh"})


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    global METRICS_TOTAL_REQUESTS
    t0 = time.perf_counter()
    corr_id = request.headers.get("x-correlation-id") or f"req-{uuid.uuid4().hex[:12]}"
    request.state.correlation_id = corr_id
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not request.url.path.startswith("/webhook/"):
        if request.headers.get("x-requested-with") != "arkanos":
            return JSONResponse(
                status_code=403,
                content={"detail": "طلب غير مصرح (CSRF)"},
                headers={"X-Correlation-ID": corr_id},
            )
    if (
        (READ_ONLY_FREEZE or os.getenv("ARKANOS_READ_ONLY_FREEZE", "0").strip() == "1")
        and request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and request.url.path not in _FREEZE_ALLOWLIST
    ):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "النظام في وضع القراءة فقط للصيانة وترحيل قاعدة البيانات — تم إيقاف الإدخال مؤقتاً",
                "error_code": "READ_ONLY_MAINTENANCE_FREEZE",
                "read_only": True,
                "correlation_id": corr_id,
            },
            headers={"X-Correlation-ID": corr_id, "X-Arkanos-Read-Only": "true"},
        )
    try:
        resp = await call_next(request)
    except Exception as exc:
        if is_db_unavailable_error(exc):
            logger.exception("Database unavailable during request %s %s", request.method, request.url.path)
            METRICS_COUNTERS["server_5xx_errors"] += 1
            resp = JSONResponse(
                status_code=503,
                content={
                    "detail": "قاعدة البيانات غير متاحة مؤقتاً — يرجى المحاولة لاحقاً",
                    "error_code": "DATABASE_UNAVAILABLE",
                    "correlation_id": corr_id,
                },
                headers={"X-Correlation-ID": corr_id},
            )
        else:
            raise
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    route_key = f"{request.method} {request.url.path}"
    METRICS_TOTAL_REQUESTS += 1
    buf = METRICS_LATENCIES.setdefault(route_key, [])
    buf.append(elapsed_ms)
    if len(buf) > 500:
        del buf[: len(buf) - 500]
    if resp.status_code >= 400:
        METRICS_ERRORS[route_key] = METRICS_ERRORS.get(route_key, 0) + 1
        if resp.status_code == 401:
            METRICS_COUNTERS["auth_failures"] += 1
        elif resp.status_code == 403:
            METRICS_COUNTERS["forbidden_requests"] += 1
        elif resp.status_code == 409:
            METRICS_COUNTERS["idempotency_conflicts"] += 1
        elif resp.status_code >= 500:
            METRICS_COUNTERS["server_5xx_errors"] += 1
    if LOG_FORMAT == "json":
        logger.info(
            json.dumps(
                {
                    "event": "http_request",
                    "ts_utc": now_utc_iso(),
                    "release": APP_RELEASE,
                    "correlation_id": corr_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": resp.status_code,
                    "latency_ms": round(elapsed_ms, 2),
                },
                separators=(",", ":"),
            )
        )
    resp.headers["X-Correlation-ID"] = corr_id
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    return resp


# ==========================================
# 4. نقاط المصادقة والفحص الصحي والعمليات الأساسية (v4.3 Preserved)
# ==========================================
@app.get("/api/health/live")
def health_live():
    """Public liveness probe (process alive, zero DB or internal metadata disclosure)."""
    return {"status": "alive"}


@app.get("/api/health/ready")
def health_ready():
    """Public readiness probe: verifies mandatory DB dependency, returns 503 if unavailable."""
    try:
        with db() as conn:
            conn.execute("SELECT 1").fetchone()
    except Exception:
        logger.exception("Readiness check DB error")
        raise HTTPException(status_code=503, detail="Service dependency unavailable")
    return {"status": "ready", "db": "ok"}


@app.get("/api/health")
def health_check():
    """Public health summary (sanitized: omits internal filesystem paths & connection details)."""
    try:
        with db() as conn:
            conn.execute("SELECT 1").fetchone()
        db_state = "ok"
    except Exception:
        logger.exception("Health check DB error")
        raise HTTPException(status_code=503, detail="Database unavailable")
    info = db_backend_info(DB_PATH)
    session_mode = (
        "postgresql_hmac_backed"
        if info["engine"] == "postgresql"
        else ("ephemeral_preview" if _IS_VERCEL else "sqlite_hmac_backed")
    )
    return {
        "status": "ok",
        "service": APP_TITLE,
        "version": APP_VERSION,
        "release": APP_RELEASE,
        "db": db_state,
        "storage_mode": info["storage_mode"],
        "durable_multi_instance": info["durable_multi_instance"],
        "session_mode": session_mode,
        "read_only_freeze": READ_ONLY_FREEZE or (os.getenv("ARKANOS_READ_ONLY_FREEZE", "0").strip() == "1"),
        "sse_streaming": not _IS_VERCEL,
    }


@app.post("/api/auth/login")
def login(req: LoginIn, request: Request, response: Response):
    uname = req.username.strip()
    ip = client_ip(request)
    key = f"{ip}|{uname.lower()}"
    _check_rate_limit(key)
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
    if not row or (not row["is_active"]) or not verify_pw(req.password, row["password_hash"]):
        LOGIN_ATTEMPTS.setdefault(key, []).append(time.time())
        with db() as conn:
            record_failed_attempt(conn, key)
            log_audit(conn, uname[:64], "LOGIN_FAILED", "user", uname[:64], {"ip": ip})
        raise HTTPException(status_code=401, detail="بيانات الدخول غير صحيحة")
    if row["mfa_enabled"] == 1:
        if not req.totp_code or not verify_totp(row["totp_secret"], req.totp_code):
            with db() as conn:
                log_audit(conn, uname[:64], "LOGIN_MFA_FAILED", "user", row["id"], {"ip": ip})
            raise HTTPException(status_code=401, detail="رمز التحقق الثنائي (MFA/TOTP) مطلوب أو غير صحيح")
    LOGIN_ATTEMPTS.pop(key, None)
    # Mitigate session fixation: if a prior session cookie existed, revoke it before issuing fresh token
    prior_tok = _extract_request_token(request)
    token, claims = create_signed_session_token(
        int(row["id"]),
        row["username"],
        row["role"],
        SESSION_TTL,
        max_lifetime_sec=SESSION_MAX_LIFETIME,
    )
    exp = float(claims["exp"])
    SESSIONS[token] = {"id": int(row["id"]), "username": row["username"], "role": row["role"], "exp": exp}
    with db() as conn:
        if prior_tok:
            SESSIONS.pop(prior_tok, None)
            revoke_session(conn, prior_tok)
        clear_failed_attempts(conn, key)
        save_session(conn, token, int(row["id"]), row["username"], row["role"], ip, exp)
        log_audit(conn, row["username"], "LOGIN_SUCCESS", "user", row["id"], {"ip": ip, "mfa": bool(row["mfa_enabled"])})
    _set_session_cookie(response, token, SESSION_TTL)
    return {"username": row["username"], "role": row["role"]}


@app.post("/api/auth/refresh")
def refresh_session(
    request: Request,
    response: Response,
    authorization: Optional[str] = Header(default=None),
    user: dict = Depends(get_current_user),
):
    """Rotate active session token (new 256-bit jti + HMAC-SHA256 signature) while enforcing absolute max_exp."""
    old_tok = _extract_request_token(request, authorization)
    now_i = int(time.time())
    prior_claims = verify_signed_session_token(old_tok) if (old_tok and old_tok.startswith("v5s.")) else None
    max_exp_i = int(prior_claims["max_exp"]) if prior_claims else (now_i + SESSION_MAX_LIFETIME)
    if max_exp_i <= now_i:
        if old_tok:
            SESSIONS.pop(old_tok, None)
            with db() as conn:
                revoke_session(conn, old_tok)
        raise HTTPException(status_code=401, detail="تجاوزت الجلسة الحد الأقصى للمدة؛ يرجى إعادة تسجيل الدخول")
    remaining = max(1, min(SESSION_TTL, max_exp_i - now_i))
    new_token, new_claims = create_signed_session_token(
        int(user["id"]),
        user["username"],
        user["role"],
        remaining,
        max_exp=max_exp_i,
    )
    ip = client_ip(request)
    with db() as conn:
        if old_tok:
            revoke_session(conn, old_tok)
        save_session(conn, new_token, int(user["id"]), user["username"], user["role"], ip, float(new_claims["exp"]))
        log_audit(conn, user["username"], "SESSION_ROTATED", "user", user["id"], {"ip": ip})
    if old_tok:
        SESSIONS.pop(old_tok, None)
        if prior_claims:
            REVOKED_SESSION_JTIS.add(prior_claims["jti"])
    SESSIONS[new_token] = {"id": int(user["id"]), "username": user["username"], "role": user["role"], "exp": float(new_claims["exp"])}
    _set_session_cookie(response, new_token, remaining)
    return {"rotated": True, "username": user["username"], "role": user["role"], "expires_in": remaining}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, authorization: Optional[str] = Header(default=None)):
    tok = _extract_request_token(request, authorization)
    if tok:
        SESSIONS.pop(tok, None)
        if tok.startswith("v5s."):
            claims = verify_signed_session_token(tok)
            if claims:
                REVOKED_SESSION_JTIS.add(claims["jti"])
        with db() as conn:
            revoke_session(conn, tok)
    response.delete_cookie(
        "arkanos_energy_session",
        path="/",
        httponly=True,
        samesite="strict",
        secure=COOKIE_SECURE,
    )
    response.delete_cookie(
        "arkanos_has_session",
        path="/",
        httponly=False,
        samesite="strict",
        secure=COOKIE_SECURE,
    )
    return {"message": "تم تسجيل الخروج"}


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)):
    return user


@app.post("/api/auth/change-password")
def change_password(req: ChangePwIn, request: Request, user: dict = Depends(get_current_user)):
    cur = request.cookies.get("arkanos_energy_session")
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not verify_pw(req.old_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="كلمة المرور الحالية غير صحيحة")
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_pw(req.new_password), user["id"]))
        revoke_user_sessions(conn, user["id"], except_token=cur)
        log_audit(conn, user["username"], "CHANGE_PASSWORD", "user", user["id"], {})
    for tok in [t for t, sess in SESSIONS.items() if sess["id"] == user["id"] and t != cur]:
        SESSIONS.pop(tok, None)
    return {"message": "تم تغيير كلمة المرور وإنهاء الجلسات الأخرى"}


@app.post("/api/system/backup")
def backup_db(user: dict = Depends(require_role("holding_ceo"))):
    file_path = create_db_backup()
    with db() as conn:
        log_audit(conn, user["username"], "BACKUP_DB", "system", "db", {"file": file_path})
    return {"message": "تم إنشاء نسخة احتياطية", "file": file_path}


@app.post("/api/suppliers")
def add_supplier(sup: SupplierIn, user: dict = Depends(require_role("holding_ceo", "broker"))):
    with db() as conn:
        c = conn.execute(
            "INSERT INTO suppliers (name, country, supply_mode, chain_hops, pop_verified, contact_info, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (sup.name.strip(), sup.country.strip(), sup.supply_mode, sup.chain_hops, db_bool(conn, sup.pop_verified), sup.contact_info or "", now_m()),
        )
        sid = c.lastrowid
        log_audit(conn, user["username"], "CREATE_SUPPLIER", "supplier", sid, {"name": sup.name, "hops": sup.chain_hops})
    return {"id": sid, "message": "تم تسجيل المورد"}


@app.post("/api/deals")
async def add_deal(deal: DealIn, user: dict = Depends(require_role("holding_ceo", "broker"))):
    margin_dec = D(deal.commission_or_margin)
    if margin_dec < MARGIN_FLOORS[deal.deal_type] and not (deal.override_margin and user["role"] == "holding_ceo"):
        raise HTTPException(
            status_code=400,
            detail=f"الهامش ({deal.commission_or_margin}) أقل من الحد الأدنى المعتمد ({MARGIN_FLOORS[deal.deal_type]})؛ يلزم اعتماد المدير التنفيذي",
        )
    if D(deal.paid_amount) > ZERO or deal.settlement_status != "PENDING":
        raise HTTPException(status_code=400, detail="سجّل الدفعات من قسم المدفوعات بعد إنشاء الصفقة")
    is_qual, status_msg = qualify_deal(deal)
    with db() as conn:
        if deal.supplier_id is not None and not conn.execute("SELECT id FROM suppliers WHERE id = ?", (deal.supplier_id,)).fetchone():
            raise HTTPException(status_code=400, detail="المورد المحدد غير موجود")
        c = conn.execute(
            """INSERT INTO deals (
                supplier_id, deal_type, client_name, client_phone, product, volume, unit_price,
                commission_or_margin, currency, delivery_location, payment_method, docs_stage,
                settlement_status, paid_amount, is_qualified, status, created_at, due_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                deal.supplier_id, deal.deal_type, deal.client_name.strip(), deal.client_phone or "",
                deal.product.strip(), float(D(deal.volume)), float(D(deal.unit_price)), float(margin_dec),
                deal.currency, deal.delivery_location.strip(), deal.payment_method, deal.docs_stage,
                "PENDING", 0.0, is_qual, status_msg, now_m(),
                deal.due_date.isoformat() if deal.due_date else None,
            ),
        )
        did = c.lastrowid
        log_audit(
            conn, user["username"], "CREATE_DEAL", "deal", did,
            {"client": deal.client_name, "qualified": bool(is_qual), "override": deal.override_margin},
        )

    if is_qual == 1:
        exp_margin = dec_f(D(deal.volume) * margin_dec)
        await notify_ntfy(
            "صفقة مؤهلة - ARKANOS ENERGY",
            f"العميل: {deal.client_name} | {deal.product} | الكمية: {deal.volume} | الهامش المتوقع: {exp_margin} {deal.currency}",
        )
    return {"id": did, "qualified": bool(is_qual), "status": status_msg, "message": "تم تسجيل الصفقة"}


@app.patch("/api/deals/{deal_id}")
def patch_deal(deal_id: int, upd: DealPatchIn, user: dict = Depends(require_role("holding_ceo", "broker"))):
    with db() as conn:
        row = conn.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="الصفقة غير موجودة")
        if upd.paid_amount is not None or upd.settlement_status is not None:
            raise HTTPException(status_code=400, detail="المدفوعات تُسجَّل من قسم المدفوعات فقط")
        new_docs = upd.docs_stage if upd.docs_stage is not None else row["docs_stage"]
        new_due = upd.due_date.isoformat() if upd.due_date is not None else row["due_date"]
        conn.execute(
            "UPDATE deals SET docs_stage = ?, due_date = ? WHERE id = ?",
            (new_docs, new_due, deal_id),
        )
        log_audit(
            conn, user["username"], "UPDATE_DEAL", "deal", deal_id,
            {"from_docs": row["docs_stage"], "to_docs": new_docs, "from_due": row["due_date"], "to_due": new_due},
        )
    return {"message": "تم تحديث الصفقة وتوثيق التعديل"}


@app.post("/api/trucks")
def add_truck(truck: TruckIn, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    plate = truck.plate_number.strip()
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO trucks (plate_number, truck_type, operating_hours, last_service_hours, service_interval_hours, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (plate, truck.truck_type, float(D(truck.operating_hours)), float(D(truck.operating_hours)),
                 float(D(truck.service_interval_hours)), now_m()),
            )
            log_audit(conn, user["username"], "CREATE_TRUCK", "truck", plate, {"type": truck.truck_type})
    except Exception as exc:
        if is_integrity_error(exc):
            raise HTTPException(status_code=400, detail="رقم اللوحة مسجل مسبقاً")
        raise
    return {"message": "تم إضافة الشاحنة"}


@app.post("/api/trips")
def add_trip(trip: TripIn, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    plate = trip.truck_plate.strip()
    if D(trip.payment_collected) > ZERO:
        raise HTTPException(status_code=400, detail="سجّل التحصيل من قسم المدفوعات بعد إنشاء الرحلة")
    rev = q2(trip.freight_revenue)
    fuel = q2(trip.fuel_cost)
    alw = q2(trip.driver_allowance)
    reserve = q2(rev * Decimal("0.25")) if trip.maintenance_reserve is None else q2(trip.maintenance_reserve)
    net_profit = q2(rev - (fuel + alw + reserve))
    with db() as conn:
        if not conn.execute("SELECT id FROM trucks WHERE plate_number = ?", (plate,)).fetchone():
            raise HTTPException(status_code=400, detail="الشاحنة غير مسجلة؛ أضفها أولاً")
        c = conn.execute(
            """INSERT INTO trips (
                truck_plate, driver_name, route, loaded_liters, hours_used, currency,
                freight_revenue, fuel_cost, driver_allowance, maintenance_reserve,
                net_profit, payment_collected, trip_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'IN_TRANSIT', ?)""",
            (plate, trip.driver_name.strip(), trip.route.strip(), float(D(trip.loaded_liters)),
             float(D(trip.hours_used)), trip.currency, float(rev), float(fuel), float(alw),
             float(reserve), float(net_profit), now_m()),
        )
        tid = c.lastrowid
        log_audit(conn, user["username"], "CREATE_TRIP", "trip", tid,
                  {"plate": plate, "route": trip.route, "net_profit": float(net_profit)})
    return {"id": tid, "net_profit": float(net_profit), "maintenance_reserve": float(reserve), "message": "تم تسجيل الرحلة"}


@app.post("/api/trips/{trip_id}/deliver")
def deliver_trip(trip_id: int, req: DeliverTripIn, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    with db() as conn:
        row = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="الرحلة غير موجودة")
        if row["trip_status"] != "IN_TRANSIT":
            raise HTTPException(status_code=400, detail="الرحلة ليست قيد التنفيذ (مُسلّمة أو ملغاة)")
        loaded = D(row["loaded_liters"])
        delivered = loaded if req.delivered_liters is None else D(req.delivered_liters)
        if delivered > loaded:
            raise HTTPException(status_code=400, detail="اللترات المُسلّمة أكبر من المحمّلة")
        if req.payment_collected is not None:
            raise HTTPException(status_code=400, detail="سجّل التحصيل من قسم المدفوعات")
        loss_liters = q2(loaded - delivered)
        loss_pct = q2((loss_liters / loaded) * Decimal("100"))
        conn.execute(
            "UPDATE trips SET trip_status = 'DELIVERED', delivered_liters = ?, loss_liters = ?, loss_pct = ? WHERE id = ?",
            (float(delivered), float(loss_liters), float(loss_pct), trip_id),
        )
        if D(row["hours_used"]) > ZERO:
            conn.execute(
                "UPDATE trucks SET operating_hours = operating_hours + ? WHERE plate_number = ?",
                (float(D(row["hours_used"])), row["truck_plate"]),
            )
        exceeds = loss_pct > LOSS_TOLERANCE_PCT
        log_audit(
            conn, user["username"], "DELIVER_TRIP", "trip", trip_id,
            {"loaded": float(loaded), "delivered": float(delivered), "loss_pct": float(loss_pct), "exceeds_tolerance": exceeds},
        )
    return {
        "message": "تم تأكيد التسليم واحتساب الفاقد",
        "loss_liters": float(loss_liters),
        "loss_pct": float(loss_pct),
        "exceeds_tolerance": exceeds,
    }


@app.post("/api/trips/{trip_id}/cancel")
def cancel_trip(trip_id: int, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    with db() as conn:
        row = conn.execute("SELECT trip_status FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="الرحلة غير موجودة")
        if row["trip_status"] != "IN_TRANSIT":
            raise HTTPException(status_code=400, detail="يمكن إلغاء الرحلات قيد التنفيذ فقط")
        conn.execute("UPDATE trips SET trip_status = 'CANCELLED' WHERE id = ?", (trip_id,))
        log_audit(conn, user["username"], "CANCEL_TRIP", "trip", trip_id, {})
    return {"message": "تم إلغاء الرحلة"}


@app.post("/api/maintenance")
def add_maintenance(m: MaintIn, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    plate = m.truck_plate.strip()
    cost = q2(m.cost)
    with db() as conn:
        if not conn.execute("SELECT id FROM trucks WHERE plate_number = ?", (plate,)).fetchone():
            raise HTTPException(status_code=400, detail="الشاحنة غير مسجلة")
        c = conn.execute(
            "INSERT INTO maintenance_logs (truck_plate, service_type, cost, currency, hours_at_service, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (plate, m.service_type, float(cost), m.currency, float(D(m.hours_at_service)), now_m()),
        )
        mid = c.lastrowid
        if m.service_type == "OIL_CHANGE" and D(m.hours_at_service) > ZERO:
            hrs_val = float(D(m.hours_at_service))
            conn.execute(
                "UPDATE trucks SET last_service_hours = ?, "
                "operating_hours = CASE WHEN operating_hours > ? THEN operating_hours ELSE ? END "
                "WHERE plate_number = ?",
                (hrs_val, hrs_val, hrs_val, plate),
            )
        log_audit(conn, user["username"], "CREATE_MAINTENANCE", "maintenance", mid, {"plate": plate, "cost": float(cost)})
    return {"message": "تم تسجيل الصيانة"}


@app.post("/api/holding/transfer")
def transfer_holding(
    tr: HoldingTransferIn,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_role("holding_ceo")),
):
    payload_dict = tr.model_dump()
    amount = q2(tr.amount)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        replay = _check_idempotency(conn, user["id"], "POST:/api/holding/transfer", payload_dict, idempotency_key)
        if replay is not None:
            return replay
        c = conn.execute(
            "INSERT INTO holding_transfers (division_name, amount, currency, allocation_target, notes, created_at) "
            "VALUES ('ARKANOS ENERGY', ?, ?, ?, ?, ?)",
            (float(amount), tr.currency, tr.allocation_target, tr.notes or "", now_m()),
        )
        log_audit(
            conn, user["username"], "HOLDING_TRANSFER", "holding_transfer", c.lastrowid,
            {"amount": float(amount), "currency": tr.currency, "target": tr.allocation_target},
        )
        body = {"id": c.lastrowid, "message": "تم تسجيل التحويل إلى خزينة ARKANOS HOLDING"}
        _save_idempotency(conn, user["id"], "POST:/api/holding/transfer", payload_dict, idempotency_key, 200, body)
    return body


@app.post("/webhook/whatsapp")
async def whatsapp_webhook(
    payload: WhatsAppIn,
    x_webhook_secret: Optional[str] = Header(default=None),
    x_webhook_timestamp: Optional[str] = Header(default=None),
    x_webhook_nonce: Optional[str] = Header(default=None),
):
    if not WEBHOOK_SECRET or not x_webhook_secret or not hmac.compare_digest(x_webhook_secret, WEBHOOK_SECRET):
        raise HTTPException(status_code=403, detail="غير مصرح")
    intent, reply = wa_bot(payload.body)
    with db() as conn:
        check_webhook_replay(conn, x_webhook_timestamp, x_webhook_nonce)
        conn.execute(
            "INSERT INTO whatsapp_leads (sender, intent, message_body, auto_reply, created_at) VALUES (?, ?, ?, ?, ?)",
            (payload.from_number, intent, payload.body, reply, now_m()),
        )
    if intent in {"VESSEL", "TRANSPORT"}:
        await notify_ntfy(f"واتساب ({intent}) - ARKANOS ENERGY", f"من: {payload.from_number}\n{payload.body[:200]}")
    return {"to": payload.from_number, "intent": intent, "reply": reply}


# ==========================================
# 5. نظام الحسابات والمدفوعات والاعتمادات والعكس (v5.0)
# ==========================================
RECEIPT_CATS = {"DEAL_RECEIPT", "FREIGHT_RECEIPT"}
METHOD_ACCOUNT_TYPES = {
    "CASH": {"CASH"},
    "BANK_TRANSFER": {"BANK"},
    "CHEQUE": {"BANK"},
    "MOBILE_WALLET": {"MOBILE_WALLET"},
    "LC": {"LC_FACILITY", "BANK"},
    "SBLC": {"LC_FACILITY", "BANK"},
}
CAT_LABELS = {
    "DEAL_RECEIPT": "قبض صفقة",
    "FREIGHT_RECEIPT": "قبض نولون",
    "SUPPLIER_PAYMENT": "سداد مورد",
    "FUEL": "وقود",
    "DRIVER_ALLOWANCE": "نثريات سائق",
    "MAINTENANCE": "صيانة",
    "SALARY": "رواتب",
    "OTHER_EXPENSE": "مصروفات أخرى",
}
METHOD_LABELS = {
    "CASH": "نقدي",
    "BANK_TRANSFER": "تحويل بنكي",
    "MOBILE_WALLET": "محفظة إلكترونية",
    "CHEQUE": "شيك",
    "LC": "اعتماد مستندي LC",
    "SBLC": "SBLC",
}
STATUS_LABELS = {
    "CONFIRMED": "مؤكدة",
    "PENDING": "بانتظار الاعتماد",
    "REJECTED": "مرفوضة",
    "REVERSED": "معكوسة",
}

# Explicit Financial Transaction State Machine (Section 3.3)
VALID_PAYMENT_TRANSITIONS: dict[Optional[str], set[str]] = {
    None: {"PENDING", "CONFIRMED"},
    "PENDING": {"CONFIRMED", "REJECTED"},
    "CONFIRMED": {"REVERSED"},
    "REJECTED": set(),
    "REVERSED": set(),
}


def record_payment_transition(
    conn,
    payment_id: int,
    previous_state: Optional[str],
    new_state: str,
    actor: str,
    reason: str = "",
    correlation_id: str = "",
):
    allowed = VALID_PAYMENT_TRANSITIONS.get(previous_state, set())
    if new_state not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"انتقال غير مسموح في حالة الدفعة ({previous_state} -> {new_state})",
        )
    conn.execute(
        """INSERT INTO payment_state_transitions
           (payment_id, previous_state, new_state, actor, reason, transitioned_at_utc, business_tz, correlation_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (payment_id, previous_state, new_state, actor, reason.strip(), now_utc_iso(), BUSINESS_TZ, correlation_id),
    )

# SQL filter for ledger-effective movements:
# - All CONFIRMED entries (including reversal counter-entries)
# - REVERSED original entries that have a CONFIRMED linked counter-entry (so original + counter-entry net to 0)
EFFECTIVE_LEDGER_FILTER = (
    "(p.status = 'CONFIRMED' OR "
    "(p.status = 'REVERSED' AND EXISTS (SELECT 1 FROM payments r WHERE r.reversal_of = p.id AND r.status = 'CONFIRMED')))"
)


def account_balance_minor(conn: sqlite3.Connection, account_id: int) -> int:
    r = conn.execute(
        f"""SELECT COALESCE(SUM(CASE p.direction WHEN 'IN' THEN p.amount_minor ELSE -p.amount_minor END), 0)
            FROM payments p
            WHERE p.account_id = ? AND {EFFECTIVE_LEDGER_FILTER}""",
        (account_id,),
    ).fetchone()
    return int(r[0] or 0)


def account_balance_dec(conn: sqlite3.Connection, account_id: int) -> Decimal:
    return from_minor(account_balance_minor(conn, account_id))


def account_pending_out_minor(conn: sqlite3.Connection, account_id: int, exclude_pid: Optional[int] = None) -> int:
    if exclude_pid is not None:
        r = conn.execute(
            "SELECT COALESCE(SUM(amount_minor), 0) FROM payments "
            "WHERE account_id = ? AND direction = 'OUT' AND status = 'PENDING' AND id != ?",
            (account_id, exclude_pid),
        ).fetchone()
    else:
        r = conn.execute(
            "SELECT COALESCE(SUM(amount_minor), 0) FROM payments "
            "WHERE account_id = ? AND direction = 'OUT' AND status = 'PENDING'",
            (account_id,),
        ).fetchone()
    return int(r[0] or 0)


def check_funds(
    conn: sqlite3.Connection,
    account,
    direction: str,
    amount_minor: int,
    *,
    include_pending_reservation: bool = True,
    exclude_pid: Optional[int] = None,
):
    if direction != "OUT":
        return
    enforce_account_debit_policy(
        conn,
        account,
        amount_minor,
        include_pending_reservation=include_pending_reservation,
        exclude_pid=exclude_pid,
    )


def _extract_snapshot_rates(snapshot_json: Optional[str], fallback_rates: dict[str, Decimal]) -> dict[str, Decimal]:
    if not snapshot_json:
        return fallback_rates
    try:
        parsed = snapshot_json if isinstance(snapshot_json, dict) else json.loads(snapshot_json)
        if isinstance(parsed, dict):
            raw_rates = parsed.get("rates") if isinstance(parsed.get("rates"), dict) else parsed
            return {k: D(v) for k, v in raw_rates.items()}
    except (TypeError, ValueError, HTTPException):
        pass
    return fallback_rates


def _linked_paid_dec(
    conn: sqlite3.Connection,
    col: str,
    ref_id: int,
    target_cur: str,
    rates: dict[str, Decimal],
    statuses=("CONFIRMED",),
    category: Optional[str] = None,
) -> Decimal:
    assert col in ("deal_id", "trip_id")
    marks = ",".join("?" for _ in statuses)
    sql = (
        f"SELECT p.id, p.amount_minor, p.currency, p.fx_snapshot_json, "
        f"COALESCE((SELECT SUM(r.amount_minor) FROM payments r WHERE r.reversal_of = p.id AND r.status = 'CONFIRMED'), 0) AS rev_minor "
        f"FROM payments p "
        f"WHERE p.{col} = ? AND p.direction = 'IN' AND p.reversal_of IS NULL AND p.status IN ({marks})"
    )
    args = [ref_id, *statuses]
    if category:
        sql += " AND p.category = ?"
        args.append(category)
    total = ZERO
    for r in conn.execute(sql, args).fetchall():
        net_minor = max(0, int(r["amount_minor"]) - int(r["rev_minor"] or 0))
        if net_minor == 0:
            continue
        hist_rates = _extract_snapshot_rates(r["fx_snapshot_json"], rates)
        amt = from_minor(net_minor)
        x = convert_dec(amt, r["currency"], target_cur, hist_rates)
        if x is not None:
            total += x
    return q2(total)


def recompute_links(conn: sqlite3.Connection, p, rates: dict[str, Decimal]):
    """يحدّث المدفوع وحالة التسوية في الصفقة/الرحلة من الدفعات المؤكدة فقط باستخدام Decimal ولقطة الصرف التاريخية."""
    if p["deal_id"]:
        d = conn.execute("SELECT * FROM deals WHERE id = ?", (p["deal_id"],)).fetchone()
        if d:
            paid = _linked_paid_dec(conn, "deal_id", d["id"], d["currency"], rates, ("CONFIRMED",), category="DEAL_RECEIPT")
            total = q2(D(d["volume"]) * D(d["unit_price"]))
            st = "PAID" if paid >= total else ("PARTIAL" if paid > ZERO else "PENDING")
            conn.execute("UPDATE deals SET paid_amount = ?, settlement_status = ? WHERE id = ?", (float(paid), st, d["id"]))
    if p["trip_id"] and p["category"] == "FREIGHT_RECEIPT":
        t = conn.execute("SELECT * FROM trips WHERE id = ?", (p["trip_id"],)).fetchone()
        if t:
            got = _linked_paid_dec(conn, "trip_id", t["id"], t["currency"], rates, ("CONFIRMED",), category="FREIGHT_RECEIPT")
            conn.execute("UPDATE trips SET payment_collected = ? WHERE id = ?", (float(got), t["id"]))


def _get_payment(conn: sqlite3.Connection, pid: int):
    p = conn.execute("SELECT * FROM payments WHERE id = ?", (pid,)).fetchone()
    if not p:
        raise HTTPException(status_code=404, detail="الدفعة غير موجودة")
    return p


def _serialize_account(conn: sqlite3.Connection, row) -> dict:
    a = dict(row)
    bal = compute_account_balances(conn, int(a["id"]))
    a["balance"] = bal["ledger_balance"]
    a["ledger_balance"] = bal["ledger_balance"]
    a["pending_out_reserved"] = bal["pending_out_balance"]
    a["reserved_balance"] = bal["reserved_balance"]
    a["pending_in_balance"] = bal["pending_in_balance"]
    a["available_balance"] = bal["available_balance"]
    a["allow_negative_balance"] = bal["allow_negative_balance"]
    a["overdraft_limit"] = bal["overdraft_limit"]
    a["masked_account_ref"] = mask_account_ref(a.get("account_ref"))
    return a


def _serialize_accounts_batch(conn: sqlite3.Connection, rows) -> list[dict]:
    """
    Eliminates N+1 queries in /api/accounts and /api/finance by computing
    authoritative ledger balances, active holds, pending incoming/outgoing,
    and available balances across all accounts in O(1) grouped queries.
    """
    if not rows:
        return []
    gl_map: dict[int, int] = {}
    for r in conn.execute(
        """SELECT l.payment_account_id AS aid, COALESCE(SUM(l.debit_minor - l.credit_minor), 0) AS net
           FROM gl_journal_lines l
           JOIN gl_journal_entries e ON e.id = l.entry_id AND e.status = 'POSTED'
           WHERE l.payment_account_id IS NOT NULL
           GROUP BY l.payment_account_id"""
    ).fetchall():
        gl_map[int(r["aid"])] = int(r["net"] or 0)

    leg_map: dict[int, int] = {}
    for r in conn.execute(
        f"""SELECT p.account_id,
                   COALESCE(SUM(CASE p.direction WHEN 'IN' THEN p.amount_minor ELSE -p.amount_minor END), 0) AS bal
            FROM payments p
            WHERE {EFFECTIVE_LEDGER_FILTER}
              AND NOT EXISTS (
                  SELECT 1 FROM gl_journal_entries e
                  JOIN gl_journal_lines l ON l.entry_id = e.id
                  WHERE e.source_type IN ('PAYMENT', 'PAYMENT_REVERSAL')
                    AND e.source_id = CAST(p.id AS TEXT)
                    AND l.payment_account_id = p.account_id
              )
            GROUP BY p.account_id"""
    ).fetchall():
        leg_map[int(r["account_id"])] = int(r["bal"] or 0)

    hold_map: dict[int, int] = {}
    for r in conn.execute(
        "SELECT payment_account_id, COALESCE(SUM(amount_minor), 0) AS h FROM account_reservations WHERE status = 'ACTIVE' GROUP BY payment_account_id"
    ).fetchall():
        hold_map[int(r["payment_account_id"])] = int(r["h"] or 0)

    pend_in_map: dict[int, int] = {}
    pend_out_map: dict[int, int] = {}
    for r in conn.execute(
        """SELECT account_id, direction, COALESCE(SUM(amount_minor), 0) AS pend
           FROM payments
           WHERE status = 'PENDING'
           GROUP BY account_id, direction"""
    ).fetchall():
        if r["direction"] == "IN":
            pend_in_map[int(r["account_id"])] = int(r["pend"] or 0)
        else:
            pend_out_map[int(r["account_id"])] = int(r["pend"] or 0)

    out: list[dict] = []
    for row in rows:
        a = dict(row)
        aid = int(a["id"])
        ledger_m = gl_map.get(aid, 0) + leg_map.get(aid, 0)
        hold_m = hold_map.get(aid, 0)
        pin_m = pend_in_map.get(aid, 0)
        pout_m = pend_out_map.get(aid, 0)
        res_m = hold_m + pout_m
        allow_neg = bool(int(a.get("allow_negative_balance") if a.get("allow_negative_balance") is not None else (1 if a["type"] == "LC_FACILITY" else 0)))
        od_m = int(a.get("overdraft_limit_minor") or 0)
        a["balance"] = dec_f(from_minor(ledger_m))
        a["ledger_balance"] = dec_f(from_minor(ledger_m))
        a["pending_out_reserved"] = dec_f(from_minor(pout_m))
        a["reserved_balance"] = dec_f(from_minor(res_m))
        a["pending_in_balance"] = dec_f(from_minor(pin_m))
        a["available_balance"] = dec_f(from_minor(ledger_m - res_m))
        a["allow_negative_balance"] = allow_neg
        a["overdraft_limit"] = dec_f(from_minor(od_m))
        a["masked_account_ref"] = mask_account_ref(a.get("account_ref"))
        out.append(a)
    return out


def _serialize_payment(row, acct_map: dict[int, dict]) -> dict:
    p = dict(row)
    p["amount"] = dec_f(from_minor(p["amount_minor"]))
    acct = acct_map.get(p["account_id"])
    p["account_name"] = acct["name"] if acct else ""
    p["account_masked_ref"] = acct["masked_account_ref"] if acct else ""
    if p.get("usd_equivalent_minor") is not None:
        p["usd_equivalent"] = dec_f(from_minor(p["usd_equivalent_minor"]))
    else:
        p["usd_equivalent"] = None
    return p


@app.get("/api/accounts")
def list_accounts(
    active_only: bool = False,
    currency: Optional[Currency] = None,
    account_type: Optional[AccountType] = None,
    user: dict = Depends(require_role("holding_ceo", "accountant")),
):
    sql = "SELECT * FROM payment_accounts WHERE 1=1"
    args: list = []
    if active_only:
        sql += " AND is_active = 1"
    if currency:
        sql += " AND currency = ?"
        args.append(currency)
    if account_type:
        sql += " AND type = ?"
        args.append(account_type)
    sql += " ORDER BY id"
    with db() as conn:
        rows = conn.execute(sql, args).fetchall()
        accounts = _serialize_accounts_batch(conn, rows)
    return {"accounts": accounts}


@app.post("/api/accounts")
def add_account(
    a: AccountIn,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_role("holding_ceo")),
):
    ref = (a.account_ref or "").strip()
    if sum(ch.isdigit() for ch in ref) > 6:
        raise HTTPException(status_code=400, detail="اكتب آخر 4 أرقام فقط من رقم الحساب؛ لا تُخزَّن الأرقام الكاملة")
    payload_dict = a.model_dump()
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        replay = _check_idempotency(conn, user["id"], "POST:/api/accounts", payload_dict, idempotency_key)
        if replay is not None:
            return replay
        gl_code = "2100" if a.type == "LC_FACILITY" else "1000"
        allow_neg = 1 if (a.allow_negative_balance if a.allow_negative_balance is not None else (a.type == "LC_FACILITY")) else 0
        _, od_minor = validate_monetary_amount(a.overdraft_limit, a.currency, allow_zero=True, reject_excess_precision=True)
        c = conn.execute(
            """INSERT INTO payment_accounts
               (name, type, currency, bank_name, account_ref, is_active, created_at,
                owner_scope, gl_account_code, allow_negative_balance, overdraft_limit_minor, opening_balance_policy)
               VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, 'ZERO_LEDGER_DERIVED')""",
            (a.name.strip(), a.type, a.currency, (a.bank_name or "").strip(), ref, now_m(),
             a.owner_scope.strip(), gl_code, allow_neg, od_minor),
        )
        aid = c.lastrowid
        sync_account_projection(conn, aid)
        log_audit(
            conn, user["username"], "CREATE_ACCOUNT", "account", aid,
            {"name": a.name.strip(), "type": a.type, "currency": a.currency, "masked_ref": mask_account_ref(ref),
             "owner_scope": a.owner_scope.strip(), "gl_account_code": gl_code, "allow_negative_balance": bool(allow_neg)},
        )
        body = {"id": aid, "masked_account_ref": mask_account_ref(ref), "message": "تمت إضافة الحساب"}
        _save_idempotency(conn, user["id"], "POST:/api/accounts", payload_dict, idempotency_key, 200, body)
    return body


@app.post("/api/accounts/{account_id}/toggle")
def toggle_account(account_id: int, user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT is_active FROM payment_accounts WHERE id = ?", (account_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="الحساب غير موجود")
        new_state = 0 if row["is_active"] else 1
        conn.execute("UPDATE payment_accounts SET is_active = ? WHERE id = ?", (new_state, account_id))
        log_audit(conn, user["username"], "TOGGLE_ACCOUNT", "account", account_id, {"is_active": new_state})
    return {"message": "تم تحديث حالة الحساب", "is_active": new_state}


def _build_payment_filter_sql(
    q: Optional[str] = None,
    status: Optional[PayStatus] = None,
    direction: Optional[PayDirection] = None,
    category: Optional[PayCategory] = None,
    currency: Optional[Currency] = None,
    account_id: Optional[int] = None,
    deal_id: Optional[int] = None,
    trip_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> tuple[str, list]:
    clauses = ["1=1"]
    args: list = []
    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(voucher_no LIKE ? OR counterparty LIKE ? OR reference LIKE ? OR note LIKE ?)")
        args.extend([like, like, like, like])
    if status:
        clauses.append("status = ?")
        args.append(status)
    if direction:
        clauses.append("direction = ?")
        args.append(direction)
    if category:
        clauses.append("category = ?")
        args.append(category)
    if currency:
        clauses.append("currency = ?")
        args.append(currency)
    if account_id is not None:
        clauses.append("account_id = ?")
        args.append(account_id)
    if deal_id is not None:
        clauses.append("deal_id = ?")
        args.append(deal_id)
    if trip_id is not None:
        clauses.append("trip_id = ?")
        args.append(trip_id)
    if supplier_id is not None:
        clauses.append("supplier_id = ?")
        args.append(supplier_id)
    if date_from:
        clauses.append("substr(CAST(created_at AS TEXT), 1, 10) >= ?")
        args.append(date_from[:10])
    if date_to:
        clauses.append("substr(CAST(created_at AS TEXT), 1, 10) <= ?")
        args.append(date_to[:10])
    return " AND ".join(clauses), args


@app.get("/api/payments")
def list_payments(
    q: Optional[str] = None,
    status: Optional[PayStatus] = None,
    direction: Optional[PayDirection] = None,
    category: Optional[PayCategory] = None,
    currency: Optional[Currency] = None,
    account_id: Optional[int] = None,
    deal_id: Optional[int] = None,
    trip_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = Query(default=PAGE_LIMIT, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    user: dict = Depends(require_role("holding_ceo", "accountant")),
):
    where_sql, args = _build_payment_filter_sql(
        q=q, status=status, direction=direction, category=category, currency=currency,
        account_id=account_id, deal_id=deal_id, trip_id=trip_id, supplier_id=supplier_id,
        date_from=date_from, date_to=date_to,
    )
    with db() as conn:
        accts = conn.execute("SELECT id, name, account_ref FROM payment_accounts").fetchall()
        acct_map = {a["id"]: {"name": a["name"], "masked_account_ref": mask_account_ref(a["account_ref"])} for a in accts}
        total = conn.execute(f"SELECT COUNT(*) FROM payments WHERE {where_sql}", args).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM payments WHERE {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
            [*args, limit, offset],
        ).fetchall()
        payments = [_serialize_payment(r, acct_map) for r in rows]
    return {"payments": payments, "total": total, "limit": limit, "offset": offset}


@app.get("/api/payments/{pid}")
def get_payment_detail(pid: int, user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        p = _get_payment(conn, pid)
        acct = conn.execute("SELECT id, name, type, currency, bank_name, account_ref FROM payment_accounts WHERE id = ?", (p["account_id"],)).fetchone()
        acct_map = {acct["id"]: {"name": acct["name"], "masked_account_ref": mask_account_ref(acct["account_ref"])}} if acct else {}
        data = _serialize_payment(p, acct_map)
        rev_row = conn.execute("SELECT id, voucher_no, created_at FROM payments WHERE reversal_of = ?", (pid,)).fetchone()
        data["reversed_by_entry"] = dict(rev_row) if rev_row else None
        if acct:
            data["account_bank_name"] = acct["bank_name"]
            data["account_type"] = acct["type"]
    return data


@app.get("/api/payments/{pid}/transitions")
def get_payment_transitions(pid: int, user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        _get_payment(conn, pid)
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM payment_state_transitions WHERE payment_id = ? ORDER BY id ASC",
                (pid,),
            ).fetchall()
        ]
    return {"payment_id": pid, "transitions": rows}


@app.post("/api/payments")
async def add_payment(
    p: PaymentIn,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_role("holding_ceo", "accountant")),
):
    if (p.direction == "IN") != (p.category in RECEIPT_CATS):
        raise HTTPException(status_code=400, detail="اتجاه الحركة لا يطابق التصنيف")
    if p.category == "DEAL_RECEIPT" and (p.deal_id is None or p.trip_id is not None):
        raise HTTPException(status_code=400, detail="قبض الصفقة يجب أن يرتبط بصفقة فقط")
    if p.category == "FREIGHT_RECEIPT" and (p.trip_id is None or p.deal_id is not None):
        raise HTTPException(status_code=400, detail="قبض النولون يجب أن يرتبط برحلة فقط")
    if p.category == "SUPPLIER_PAYMENT" and p.supplier_id is None:
        raise HTTPException(status_code=400, detail="سداد المورد يتطلب تحديد المورد")
    if p.category not in RECEIPT_CATS and (p.deal_id is not None or p.trip_id is not None):
        raise HTTPException(status_code=400, detail="لا يمكن ربط هذا التصنيف بصفقة أو رحلة")

    amt_dec, amt_minor = validate_monetary_amount(p.amount, p.currency, allow_zero=False, reject_excess_precision=True)

    is_ceo = user["role"] == "holding_ceo"
    payload_dict = p.model_dump()

    def _exec_payment():
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            idem_state, idem_replay, _ = reserve_idempotency_key(
                conn,
                user_id=user["id"],
                actor_role=user["role"],
                endpoint="POST:/api/payments",
                operation_type="CREATE_PAYMENT",
                resource_scope=f"account:{p.account_id}",
                idempotency_key=idempotency_key,
                payload=payload_dict,
            )
            if idem_state == "REPLAY" and idem_replay is not None:
                return (
                    JSONResponse(
                        status_code=idem_replay["status_code"],
                        content=idem_replay["body"],
                        headers={"X-Idempotent-Replay": "true"},
                    ),
                    None,
                )

            rates_dec = load_rates_dec(conn)
            rates_meta = load_rates_meta(conn)
            acct = lock_row_for_update(conn, "payment_accounts", "id = ? AND is_active = 1", (p.account_id,))
            if not acct:
                raise HTTPException(status_code=400, detail="الحساب غير موجود أو غير مفعّل")
            if acct["currency"] != p.currency:
                raise HTTPException(status_code=400, detail="عملة الدفعة يجب أن تطابق عملة الحساب")
            if acct["type"] not in METHOD_ACCOUNT_TYPES[p.method]:
                raise HTTPException(status_code=400, detail="طريقة الدفع لا تناسب نوع الحساب المختار")

            if p.category == "DEAL_RECEIPT":
                deal = lock_row_for_update(conn, "deals", "id = ?", (p.deal_id,))
                if not deal or not deal["is_qualified"] or deal["docs_stage"] == "CANCELLED":
                    raise HTTPException(status_code=400, detail="الصفقة غير موجودة أو غير مؤهلة أو ملغاة")
                in_deal_cur = convert_dec(amt_dec, p.currency, deal["currency"], rates_dec)
                if in_deal_cur is None:
                    raise HTTPException(status_code=400, detail="لا يوجد سعر صرف بين عملة الدفعة وعملة الصفقة")
                already = _linked_paid_dec(conn, "deal_id", deal["id"], deal["currency"], rates_dec, ("CONFIRMED", "PENDING"), "DEAL_RECEIPT")
                deal_total = q2(D(deal["volume"]) * D(deal["unit_price"]))
                if q2(already + in_deal_cur) > deal_total:
                    raise HTTPException(status_code=400, detail="المبلغ يتجاوز المتبقي على الصفقة")
            elif p.deal_id is not None:
                raise HTTPException(status_code=400, detail="ربط الصفقة مسموح لقبض الصفقات فقط")

            if p.trip_id is not None or p.category == "FREIGHT_RECEIPT":
                if p.trip_id is None:
                    raise HTTPException(status_code=400, detail="حدّد الرحلة")
                trip = lock_row_for_update(conn, "trips", "id = ?", (p.trip_id,))
                if not trip or trip["trip_status"] == "CANCELLED":
                    raise HTTPException(status_code=400, detail="الرحلة غير موجودة أو ملغاة")
                if p.category == "FREIGHT_RECEIPT":
                    in_trip_cur = convert_dec(amt_dec, p.currency, trip["currency"], rates_dec)
                    if in_trip_cur is None:
                        raise HTTPException(status_code=400, detail="لا يوجد سعر صرف بين عملة الدفعة وعملة الرحلة")
                    already = _linked_paid_dec(conn, "trip_id", trip["id"], trip["currency"], rates_dec, ("CONFIRMED", "PENDING"), "FREIGHT_RECEIPT")
                    trip_total = q2(trip["freight_revenue"])
                    if q2(already + in_trip_cur) > trip_total:
                        raise HTTPException(status_code=400, detail="المبلغ يتجاوز نولون الرحلة")

            if p.supplier_id is not None and not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (p.supplier_id,)).fetchone():
                raise HTTPException(status_code=400, detail="المورد غير موجود")

            usd_dec = convert_dec(amt_dec, p.currency, FUNCTIONAL_CURRENCY, rates_dec)
            needs_approval = (not is_ceo) and (usd_dec is None or usd_dec > APPROVAL_THRESHOLD_USD)
            status = "PENDING" if needs_approval else "CONFIRMED"

            if status == "CONFIRMED":
                check_funds(conn, acct, p.direction, amt_minor, include_pending_reservation=True)

            fx_info = rates_meta.get(p.currency, {})
            fx_rate_used = fx_info.get("per_usd")
            fx_rate_source = fx_info.get("updated_by")
            fx_effective_at = fx_info.get("updated_at")
            usd_eq_minor = to_minor(usd_dec) if usd_dec is not None else None
            fx_snap_id = latest_fx_snapshot_id(conn, p.currency)
            fx_conv_meta = (
                convert_currency(
                    amt_dec, p.currency, FUNCTIONAL_CURRENCY, rates_dec,
                    fx_snapshot_id=fx_snap_id, rate_source=str(fx_rate_source or "SYSTEM"),
                    rate_timestamp=str(fx_effective_at or now_utc_iso()),
                )
                if usd_dec is not None else None
            )
            fx_snapshot_obj = {
                "rates": {k: str(v) for k, v in sorted(rates_dec.items())},
                "meta": rates_meta,
                "conversion": fx_conv_meta,
                "captured_at": now_s(),
            }

            approved_by = None if needs_approval else (user["username"] if is_ceo else "AUTO")
            approved_at = None if needs_approval else now_m()
            created_at = now_m()

            c = conn.execute(
                """INSERT INTO payments (
                    direction, category, amount, amount_minor, currency, method, account_id,
                    deal_id, trip_id, supplier_id, counterparty, reference, note, status,
                    created_by, created_at, approved_by, approved_at,
                    fx_snapshot_id, fx_snapshot_json, fx_rate_used, fx_rate_source, fx_effective_at, usd_equivalent_minor
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    p.direction, p.category, float(amt_dec), amt_minor, p.currency, p.method, p.account_id,
                    p.deal_id, p.trip_id, p.supplier_id, p.counterparty.strip(), p.reference.strip(), p.note.strip(),
                    status, user["username"], created_at, approved_by, approved_at,
                    fx_snap_id, json.dumps(fx_snapshot_obj, sort_keys=True, ensure_ascii=False, default=str),
                    fx_rate_used, fx_rate_source, fx_effective_at, usd_eq_minor,
                ),
            )
            pid = c.lastrowid
            voucher = f"{'RV' if p.direction == 'IN' else 'PV'}-{pid:06d}"
            conn.execute("UPDATE payments SET voucher_no = ? WHERE id = ?", (voucher, pid))
            record_payment_transition(
                conn, pid, None, status, user["username"],
                reason="Initial payment creation" if status == "CONFIRMED" else "Queued above approval threshold",
            )
            gl_info = None
            if status == "CONFIRMED":
                recompute_links(conn, {"deal_id": p.deal_id, "trip_id": p.trip_id, "category": p.category}, rates_dec)
                gl_info = post_payment_to_gl(
                    conn, payment_id=pid, voucher_no=voucher, direction=p.direction, category=p.category,
                    amount_minor=amt_minor, currency=p.currency, account_type=acct["type"],
                    payment_account_id=int(acct["id"]),
                    gl_account_code=acct["gl_account_code"] if "gl_account_code" in acct.keys() else None,
                    entry_date=created_at[:10], actor=user["username"],
                    fx_rate_to_functional=rates_dec.get(p.currency), fx_snapshot_id=fx_snap_id,
                    func_amount_minor=usd_eq_minor,
                )
            sync_account_projection(conn, int(acct["id"]))

            anomaly_ids = evaluate_payment_anomalies(
                conn, pid=pid, actor=user["username"], direction=p.direction, category=p.category,
                amount_minor=amt_minor, usd_eq_minor=usd_eq_minor, account_id=p.account_id,
                counterparty=p.counterparty, threshold_usd=APPROVAL_THRESHOLD_USD,
            )

            log_audit(
                conn, user["username"], "CREATE_PAYMENT", "payment", pid,
                {"voucher": voucher, "amount": float(amt_dec), "currency": p.currency, "category": p.category,
                 "status": status, "gl_entry_no": gl_info["entry_no"] if gl_info else None},
            )
            enqueue_financial_outbox(
                conn,
                event_type="payment.created",
                aggregate_type="payment",
                aggregate_id=pid,
                payload={"id": pid, "voucher_no": voucher, "status": status, "amount_minor": amt_minor, "currency": p.currency},
            )
            body = {
                "id": pid,
                "voucher_no": voucher,
                "direction": p.direction,
                "category": p.category,
                "amount": float(amt_dec),
                "currency": p.currency,
                "status": status,
                "fx_snapshot_id": fx_snap_id,
                "gl_entry_no": gl_info["entry_no"] if gl_info else None,
                "anomalies_flagged": anomaly_ids,
                "created_by": user["username"],
                "created_at": created_at,
                "message": "تم تسجيل الدفعة" if status == "CONFIRMED" else "الدفعة بانتظار اعتماد المدير التنفيذي",
            }
            complete_idempotency_key(conn, idempotency_key=idempotency_key, status_code=200, response_body=body, result_resource_id=pid)
            return body, {"pid": pid, "voucher": voucher, "status": status, "anomaly_ids": anomaly_ids}

    res, meta = run_with_deadlock_retry(_exec_payment)
    if meta is None:
        return res
    EVENT_BUS.publish(
        "payment.created",
        {"id": meta["pid"], "voucher_no": meta["voucher"], "status": meta["status"], "amount": float(amt_dec), "currency": p.currency},
        {"holding_ceo", "accountant"},
    )
    if meta["anomaly_ids"]:
        EVENT_BUS.publish("anomaly.detected", {"anomaly_ids": meta["anomaly_ids"], "payment_id": meta["pid"]}, {"holding_ceo"})
    if meta["status"] == "PENDING":
        await notify_ntfy("دفعة بانتظار الاعتماد", f"{meta['voucher']} | {float(amt_dec)} {p.currency} | {CAT_LABELS.get(p.category, p.category)}", actor=user["username"])
    return res


@app.post("/api/payments/{pid}/approve")
def approve_payment(
    pid: int,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_role("holding_ceo")),
):
    payload_dict = {"pid": pid, "action": "approve"}

    def _exec_approve():
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            idem_state, idem_replay, _ = reserve_idempotency_key(
                conn,
                user_id=user["id"],
                actor_role=user["role"],
                endpoint=f"POST:/api/payments/{pid}/approve",
                operation_type="APPROVE_PAYMENT",
                resource_scope=f"payment:{pid}",
                idempotency_key=idempotency_key,
                payload=payload_dict,
            )
            if idem_state == "REPLAY" and idem_replay is not None:
                return (
                    JSONResponse(
                        status_code=idem_replay["status_code"],
                        content=idem_replay["body"],
                        headers={"X-Idempotent-Replay": "true"},
                    ),
                    None,
                )
            p = lock_row_for_update(conn, "payments", "id = ?", (pid,))
            if not p:
                raise HTTPException(status_code=404, detail="الدفعة غير موجودة")
            if p["status"] != "PENDING":
                raise HTTPException(status_code=400, detail="الدفعة ليست بانتظار الاعتماد")
            if p["created_by"] == user["username"]:
                raise HTTPException(status_code=400, detail="لا يجوز اعتماد دفعة أنشأتها بنفسك")
            acct = lock_row_for_update(conn, "payment_accounts", "id = ? AND is_active = 1", (p["account_id"],))
            if not acct:
                raise HTTPException(status_code=400, detail="لا يمكن اعتماد دفعة على حساب غير موجود أو غير مفعّل")

            check_funds(conn, acct, p["direction"], int(p["amount_minor"]), include_pending_reservation=False)

            rates_dec = load_rates_dec(conn)
            hist_rates = _extract_snapshot_rates(p["fx_snapshot_json"], rates_dec)
            if p["category"] == "DEAL_RECEIPT" and p["deal_id"]:
                deal = lock_row_for_update(conn, "deals", "id = ?", (p["deal_id"],))
                if not deal or not deal["is_qualified"] or deal["docs_stage"] == "CANCELLED":
                    raise HTTPException(status_code=400, detail="الصفقة المرتبطة غير صالحة أو ملغاة")
                this_in_deal = convert_dec(from_minor(p["amount_minor"]), p["currency"], deal["currency"], hist_rates)
                if this_in_deal is None:
                    raise HTTPException(status_code=400, detail="لا يوجد سعر صرف بين عملة الدفعة وعملة الصفقة")
                already_conf = _linked_paid_dec(conn, "deal_id", deal["id"], deal["currency"], rates_dec, ("CONFIRMED",), "DEAL_RECEIPT")
                if q2(already_conf + this_in_deal) > q2(D(deal["volume"]) * D(deal["unit_price"])):
                    raise HTTPException(status_code=400, detail="اعتماد هذه الدفعة يتجاوز المتبقي على الصفقة")
            elif p["category"] == "FREIGHT_RECEIPT" and p["trip_id"]:
                trip = lock_row_for_update(conn, "trips", "id = ?", (p["trip_id"],))
                if not trip or trip["trip_status"] == "CANCELLED":
                    raise HTTPException(status_code=400, detail="الرحلة المرتبطة غير صالحة أو ملغاة")
                this_in_trip = convert_dec(from_minor(p["amount_minor"]), p["currency"], trip["currency"], hist_rates)
                if this_in_trip is None:
                    raise HTTPException(status_code=400, detail="لا يوجد سعر صرف بين عملة الدفعة وعملة الرحلة")
                already_conf = _linked_paid_dec(conn, "trip_id", trip["id"], trip["currency"], rates_dec, ("CONFIRMED",), "FREIGHT_RECEIPT")
                if q2(already_conf + this_in_trip) > q2(trip["freight_revenue"]):
                    raise HTTPException(status_code=400, detail="اعتماد هذه الدفعة يتجاوز نولون الرحلة")

            approved_at = now_m()
            record_payment_transition(conn, pid, p["status"], "CONFIRMED", user["username"], reason="Executive approval")
            cur_upd = conn.execute(
                "UPDATE payments SET status = 'CONFIRMED', approved_by = ?, approved_at = ? WHERE id = ? AND status = 'PENDING'",
                (user["username"], approved_at, pid),
            )
            if cur_upd.rowcount != 1:
                raise HTTPException(status_code=409, detail="تم تغيير حالة الدفعة بشكل متزامن")
            recompute_links(conn, p, rates_dec)
            gl_info = post_payment_to_gl(
                conn, payment_id=pid, voucher_no=p["voucher_no"], direction=p["direction"], category=p["category"],
                amount_minor=int(p["amount_minor"]), currency=p["currency"], account_type=acct["type"],
                payment_account_id=int(acct["id"]),
                gl_account_code=acct["gl_account_code"] if "gl_account_code" in acct.keys() else None,
                entry_date=approved_at[:10], actor=user["username"],
                fx_rate_to_functional=hist_rates.get(p["currency"]), fx_snapshot_id=p["fx_snapshot_id"],
                func_amount_minor=p["usd_equivalent_minor"],
            )
            sync_account_projection(conn, int(acct["id"]))
            log_audit(conn, user["username"], "APPROVE_PAYMENT", "payment", pid,
                      {"voucher": p["voucher_no"], "amount": dec_f(from_minor(p["amount_minor"])), "currency": p["currency"],
                       "gl_entry_no": gl_info["entry_no"]})
            enqueue_financial_outbox(
                conn,
                event_type="payment.approved",
                aggregate_type="payment",
                aggregate_id=pid,
                payload={"id": pid, "voucher_no": p["voucher_no"], "gl_entry_no": gl_info["entry_no"]},
            )
            body = {
                "id": pid, "status": "CONFIRMED", "approved_by": user["username"], "approved_at": approved_at,
                "gl_entry_no": gl_info["entry_no"], "message": "تم اعتماد الدفعة",
            }
            complete_idempotency_key(conn, idempotency_key=idempotency_key, status_code=200, response_body=body, result_resource_id=pid)
            return body, p["voucher_no"]

    res, voucher_no = run_with_deadlock_retry(_exec_approve)
    if voucher_no is None:
        return res
    EVENT_BUS.publish("payment.approved", {"id": pid, "voucher_no": voucher_no}, {"holding_ceo", "accountant"})
    return res


@app.post("/api/payments/{pid}/reject")
def reject_payment(
    pid: int,
    req: DecisionIn,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_role("holding_ceo")),
):
    payload_dict = {"pid": pid, "reason": req.reason}

    def _exec_reject():
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            idem_state, idem_replay, _ = reserve_idempotency_key(
                conn,
                user_id=user["id"],
                actor_role=user["role"],
                endpoint=f"POST:/api/payments/{pid}/reject",
                operation_type="REJECT_PAYMENT",
                resource_scope=f"payment:{pid}",
                idempotency_key=idempotency_key,
                payload=payload_dict,
            )
            if idem_state == "REPLAY" and idem_replay is not None:
                return JSONResponse(
                    status_code=idem_replay["status_code"],
                    content=idem_replay["body"],
                    headers={"X-Idempotent-Replay": "true"},
                )
            p = lock_row_for_update(conn, "payments", "id = ?", (pid,))
            if not p:
                raise HTTPException(status_code=404, detail="الدفعة غير موجودة")
            if p["status"] != "PENDING":
                raise HTTPException(status_code=400, detail="الدفعة ليست بانتظار الاعتماد")
            decided_at = now_m()
            record_payment_transition(conn, pid, p["status"], "REJECTED", user["username"], reason=req.reason)
            cur_upd = conn.execute(
                "UPDATE payments SET status = 'REJECTED', decided_by = ?, decided_at = ?, decision_note = ? WHERE id = ? AND status = 'PENDING'",
                (user["username"], decided_at, req.reason.strip(), pid),
            )
            if cur_upd.rowcount != 1:
                raise HTTPException(status_code=409, detail="تم تغيير حالة الدفعة بشكل متزامن")
            sync_account_projection(conn, int(p["account_id"]))
            log_audit(conn, user["username"], "REJECT_PAYMENT", "payment", pid,
                      {"voucher": p["voucher_no"], "reason": req.reason.strip()})
            enqueue_financial_outbox(
                conn, event_type="payment.rejected", aggregate_type="payment", aggregate_id=pid,
                payload={"id": pid, "voucher_no": p["voucher_no"], "reason": req.reason.strip()},
            )
            body = {"id": pid, "status": "REJECTED", "decided_by": user["username"], "decided_at": decided_at, "message": "تم رفض الدفعة"}
            complete_idempotency_key(conn, idempotency_key=idempotency_key, status_code=200, response_body=body, result_resource_id=pid)
            return body

    return run_with_deadlock_retry(_exec_reject)


@app.post("/api/payments/{pid}/reverse")
def reverse_payment(
    pid: int,
    req: DecisionIn,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_role("holding_ceo")),
):
    reason = req.reason.strip()
    if len(reason) < 3:
        raise HTTPException(status_code=400, detail="سبب العكس مطلوب (3 أحرف على الأقل)")
    payload_dict = {
        "pid": pid,
        "reason": reason,
        "amount": str(req.amount) if req.amount is not None else None,
        "posting_date": req.posting_date.isoformat() if req.posting_date else None,
    }

    def _exec_reverse():
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            idem_state, idem_replay, _ = reserve_idempotency_key(
                conn,
                user_id=user["id"],
                actor_role=user["role"],
                endpoint=f"POST:/api/payments/{pid}/reverse",
                operation_type="REVERSE_PAYMENT",
                resource_scope=f"payment:{pid}",
                idempotency_key=idempotency_key,
                payload=payload_dict,
            )
            if idem_state == "REPLAY" and idem_replay is not None:
                return (
                    JSONResponse(
                        status_code=idem_replay["status_code"],
                        content=idem_replay["body"],
                        headers={"X-Idempotent-Replay": "true"},
                    ),
                    None,
                )

            p = lock_row_for_update(conn, "payments", "id = ?", (pid,))
            if not p:
                raise HTTPException(status_code=404, detail="الدفعة غير موجودة")
            if p["reversal_of"] is not None:
                raise HTTPException(status_code=400, detail="لا يمكن عكس قيد عكس محاسبي")
            if p["status"] != "CONFIRMED":
                raise HTTPException(status_code=400, detail="يمكن عكس الدفعات المؤكدة فقط")

            orig_minor = int(p["amount_minor"])
            prev_rev_row = conn.execute(
                "SELECT COALESCE(SUM(amount_minor), 0) AS s FROM payments WHERE reversal_of = ? AND status = 'CONFIRMED'",
                (pid,),
            ).fetchone()
            prev_rev_minor = int(prev_rev_row["s"] or 0)
            remaining_minor = orig_minor - prev_rev_minor
            if remaining_minor <= 0:
                raise HTTPException(status_code=409, detail="تم عكس كامل المبلغ الأصلي مسبقاً")

            if req.amount is not None:
                rev_dec, rev_minor = validate_monetary_amount(req.amount, p["currency"], allow_zero=False, reject_excess_precision=True)
                if rev_minor > remaining_minor:
                    raise HTTPException(
                        status_code=400,
                        detail=f"مبلغ العكس ({rev_dec}) يتجاوز الرصيد المتبقي القابل للعكس ({from_minor(remaining_minor)})",
                    )
            else:
                rev_minor = remaining_minor
                rev_dec = from_minor(rev_minor)

            is_full_completion = (prev_rev_minor + rev_minor) == orig_minor
            is_partial = not is_full_completion or prev_rev_minor > 0

            acct = lock_row_for_update(conn, "payment_accounts", "id = ?", (p["account_id"],))
            if not acct:
                raise HTTPException(status_code=400, detail="حساب الدفعة الأصلية غير موجود")

            opposite = "OUT" if p["direction"] == "IN" else "IN"
            if opposite == "OUT":
                check_funds(conn, acct, "OUT", rev_minor, include_pending_reservation=True)

            ts = now_m()
            posting_date = req.posting_date.isoformat() if req.posting_date else ts[:10]

            # Proportional functional USD equivalent using original frozen FX context (no silent drift!)
            rates_dec = load_rates_dec(conn)
            hist_rates = _extract_snapshot_rates(p["fx_snapshot_json"], rates_dec)
            if p["usd_equivalent_minor"] is not None:
                if rev_minor == orig_minor:
                    rev_usd_minor = int(p["usd_equivalent_minor"])
                else:
                    rev_usd_dec = convert_dec(rev_dec, p["currency"], FUNCTIONAL_CURRENCY, hist_rates)
                    rev_usd_minor = to_minor(rev_usd_dec) if rev_usd_dec is not None else None
            else:
                rev_usd_minor = None

            if is_full_completion:
                record_payment_transition(conn, pid, p["status"], "REVERSED", user["username"], reason=reason)
                conn.execute(
                    "UPDATE payments SET status = 'REVERSED', decided_by = ?, decided_at = ?, decision_note = ? WHERE id = ?",
                    (user["username"], ts, reason, pid),
                )

            fx_snap_param = (
                json.dumps(p["fx_snapshot_json"], ensure_ascii=False, default=str)
                if isinstance(p["fx_snapshot_json"], (dict, list))
                else p["fx_snapshot_json"]
            )
            c = conn.execute(
                """INSERT INTO payments (
                    voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
                    deal_id, trip_id, supplier_id, counterparty, reference, note, status,
                    created_by, created_at, approved_by, approved_at, decided_by, decided_at, decision_note,
                    reversal_of, fx_snapshot_id, fx_snapshot_json, fx_rate_used, fx_rate_source, fx_effective_at, usd_equivalent_minor
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    None, opposite, p["category"], float(rev_dec), rev_minor, p["currency"], p["method"], p["account_id"],
                    p["deal_id"], p["trip_id"], p["supplier_id"], p["counterparty"], p["reference"],
                    f"{'PARTIAL ' if is_partial else ''}REVERSAL of {p['voucher_no']}: {reason}",
                    user["username"], ts, user["username"], ts, user["username"], ts, reason,
                    pid, p["fx_snapshot_id"], fx_snap_param, p["fx_rate_used"], p["fx_rate_source"], p["fx_effective_at"], rev_usd_minor,
                ),
            )
            reversal_id = c.lastrowid
            reversal_voucher = f"REV-{reversal_id:06d}"
            conn.execute("UPDATE payments SET voucher_no = ? WHERE id = ?", (reversal_voucher, reversal_id))
            record_payment_transition(conn, reversal_id, None, "CONFIRMED", user["username"], reason=f"Reversal counter-entry of #{pid}: {reason}")
            recompute_links(conn, p, rates_dec)
            gl_rev = post_payment_to_gl(
                conn, payment_id=reversal_id, voucher_no=reversal_voucher, direction=opposite, category=p["category"],
                amount_minor=rev_minor, currency=p["currency"], account_type=acct["type"],
                payment_account_id=int(acct["id"]),
                gl_account_code=acct["gl_account_code"] if "gl_account_code" in acct.keys() else None,
                entry_date=posting_date, actor=user["username"],
                is_reversal=True, is_partial_reversal=is_partial, original_payment_id=pid,
                original_posting_date=str(p["created_at"])[:10], original_amount_minor=orig_minor,
                reversal_reason=reason, fx_rate_to_functional=hist_rates.get(p["currency"]),
                fx_snapshot_id=p["fx_snapshot_id"], func_amount_minor=rev_usd_minor,
            )
            sync_account_projection(conn, int(acct["id"]))
            log_audit(
                conn, user["username"], "REVERSE_PAYMENT", "payment", pid,
                {"voucher": p["voucher_no"], "reversal_voucher": reversal_voucher, "reversal_id": reversal_id,
                 "reversal_type": "PARTIAL" if is_partial else "FULL", "reversed_amount": float(rev_dec),
                 "remaining_reversible": dec_f(from_minor(orig_minor - prev_rev_minor - rev_minor)),
                 "posting_date": posting_date, "reason": reason},
            )
            enqueue_financial_outbox(
                conn, event_type="payment.reversed", aggregate_type="payment", aggregate_id=pid,
                payload={"id": pid, "reversal_id": reversal_id, "reversal_voucher": reversal_voucher,
                         "reversal_amount_minor": rev_minor, "posting_date": posting_date},
            )
            body = {
                "message": "تم عكس الدفعة بقيد مقابل مستقل مع الاحتفاظ بالسجل الأصلي",
                "reversal_id": reversal_id,
                "reversal_voucher": reversal_voucher,
                "reversal_type": "PARTIAL" if is_partial else "FULL",
                "reversed_amount": float(rev_dec),
                "cumulative_reversed": dec_f(from_minor(prev_rev_minor + rev_minor)),
                "remaining_reversible": dec_f(from_minor(orig_minor - prev_rev_minor - rev_minor)),
                "posting_date": posting_date,
                "gl_entry_no": gl_rev["entry_no"],
            }
            complete_idempotency_key(conn, idempotency_key=idempotency_key, status_code=200, response_body=body, result_resource_id=reversal_id)
            return body, reversal_voucher

    res, reversal_voucher = run_with_deadlock_retry(_exec_reverse)
    if reversal_voucher is None:
        return res
    EVENT_BUS.publish("payment.reversed", {"id": pid, "reversal_voucher": reversal_voucher}, {"holding_ceo", "accountant"})
    return res


# ==========================================
# 6. التقارير المالية، الذمم، التدفق النقدي، المستندات
# ==========================================
@app.get("/api/finance")
def finance_data(display: Currency = "USD", user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        rates_dec = load_rates_dec(conn)
        acct_rows = conn.execute("SELECT * FROM payment_accounts ORDER BY id").fetchall()
        accounts = _serialize_accounts_batch(conn, acct_rows)
        acct_map = {a["id"]: {"name": a["name"], "masked_account_ref": a["masked_account_ref"]} for a in accounts}

        total_payments_count = conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
        pay_rows = conn.execute("SELECT * FROM payments ORDER BY id DESC LIMIT ?", (PAGE_LIMIT,)).fetchall()
        payments = [_serialize_payment(r, acct_map) for r in pay_rows]

        deals = conn.execute("SELECT * FROM deals WHERE is_qualified = 1 AND docs_stage != 'CANCELLED'").fetchall()
        flow_rows = conn.execute(
            f"""SELECT substr(CAST(p.created_at AS TEXT), 1, 7) AS month, p.currency, p.direction, SUM(p.amount_minor) AS total_minor
                FROM payments p
                WHERE {EFFECTIVE_LEDGER_FILTER}
                GROUP BY 1, 2, 3
                ORDER BY 1 DESC"""
        ).fetchall()
        pending_count = conn.execute("SELECT COUNT(*) FROM payments WHERE status = 'PENDING'").fetchone()[0]

        summary_rows = conn.execute(
            f"""SELECT p.currency, p.direction, SUM(p.amount_minor) AS total_minor
                FROM payments p
                WHERE {EFFECTIVE_LEDGER_FILTER}
                GROUP BY 1, 2"""
        ).fetchall()
        pending_sum_rows = conn.execute(
            "SELECT currency, direction, SUM(amount_minor) AS total_minor FROM payments WHERE status = 'PENDING' GROUP BY 1, 2"
        ).fetchall()

    balances_dec: dict[str, Decimal] = {}
    for a in accounts:
        cur = a["currency"]
        balances_dec[cur] = q2(balances_dec.get(cur, ZERO) + D(a["balance"]))
    balances = {c: dec_f(v) for c, v in balances_dec.items()}

    confirmed_in: dict[str, float] = {}
    confirmed_out: dict[str, float] = {}
    for r in summary_rows:
        amt = dec_f(from_minor(r["total_minor"]))
        if r["direction"] == "IN":
            confirmed_in[r["currency"]] = amt
        else:
            confirmed_out[r["currency"]] = amt

    pending_in: dict[str, float] = {}
    pending_out: dict[str, float] = {}
    for r in pending_sum_rows:
        amt = dec_f(from_minor(r["total_minor"]))
        if r["direction"] == "IN":
            pending_in[r["currency"]] = amt
        else:
            pending_out[r["currency"]] = amt

    today = date.today()
    recv = []
    recv_by_cur_dec: dict[str, Decimal] = {}
    for d in deals:
        total = q2(D(d["volume"]) * D(d["unit_price"]))
        paid = q2(d["paid_amount"])
        bal = q2(total - paid)
        if bal <= ZERO:
            continue
        due_source = "contractual" if d["due_date"] else f"default_{RECEIVABLE_DUE_DAYS}d"
        try:
            created_date = _parse_ts(d["created_at"]).date()
            due = date.fromisoformat(str(d["due_date"])[:10]) if d["due_date"] else created_date + timedelta(days=RECEIVABLE_DUE_DAYS)
            age = max(0, (today - created_date).days)
            days_past_due = (today - due).days
        except (TypeError, ValueError):
            due = today + timedelta(days=RECEIVABLE_DUE_DAYS)
            age, days_past_due = 0, -RECEIVABLE_DUE_DAYS
        bucket = "0-30" if age <= 30 else "31-60" if age <= 60 else "61-90" if age <= 90 else "90+"
        recv.append({
            "deal_id": d["id"],
            "client_name": d["client_name"],
            "total": dec_f(total),
            "paid": dec_f(paid),
            "balance": dec_f(bal),
            "currency": d["currency"],
            "age_days": age,
            "days_past_due": max(0, days_past_due),
            "due_date": due.isoformat(),
            "due_date_source": due_source,
            "bucket": bucket,
            "overdue": days_past_due > 0,
        })
        recv_by_cur_dec[d["currency"]] = q2(recv_by_cur_dec.get(d["currency"], ZERO) + bal)
    recv.sort(key=lambda r: (-r["days_past_due"], -r["age_days"]))
    recv_by_cur = {c: dec_f(v) for c, v in recv_by_cur_dec.items()}

    flow_map: dict[tuple[str, str], dict] = {}
    for r in flow_rows:
        month, cur, direction, total_minor = r["month"], r["currency"], r["direction"], r["total_minor"]
        entry = flow_map.setdefault((month, cur), {"month": month, "currency": cur, "_in": ZERO, "_out": ZERO})
        if direction == "IN":
            entry["_in"] = from_minor(total_minor)
        else:
            entry["_out"] = from_minor(total_minor)

    cashflow = []
    for entry in flow_map.values():
        net = q2(entry["_in"] - entry["_out"])
        cashflow.append({
            "month": entry["month"],
            "currency": entry["currency"],
            "in": dec_f(entry["_in"]),
            "out": dec_f(entry["_out"]),
            "net": dec_f(net),
        })

    return {
        "display": display,
        "accounts": accounts,
        "payments": payments,
        "total_payments_count": total_payments_count,
        "page_limit": PAGE_LIMIT,
        "balances": balances,
        "balances_total": total_in(balances_dec, display, rates_dec),
        "receivables": recv,
        "receivables_by_cur": recv_by_cur,
        "receivables_total": total_in(recv_by_cur_dec, display, rates_dec),
        "cashflow": cashflow,
        "pending_count": pending_count,
        "approval_threshold_usd": dec_f(APPROVAL_THRESHOLD_USD),
        "summary": {
            "confirmed_in": confirmed_in,
            "confirmed_out": confirmed_out,
            "pending_in": pending_in,
            "pending_out": pending_out,
        },
    }


DOC_CSS = (
    "body{font-family:'Segoe UI',Tahoma,Arial,sans-serif;padding:32px;color:#252525;background:#FFFFFF}"
    ".hdr{border-bottom:3px solid #C49230;padding-bottom:14px;margin-bottom:22px;background:#F8F4EA;padding:18px 20px;border-radius:12px;border:1px solid #E8D5AA}"
    ".hdr h2{margin:0 0 4px 0;color:#252525;font-size:20px}"
    "table{width:100%;border-collapse:collapse;margin-bottom:16px;border:1px solid #E8E5DF}"
    "td,th{border:1px solid #E8E5DF;padding:11px 12px;text-align:start;font-size:13px}"
    "th{background:#F8F4EA;color:#8F6618;font-weight:600}"
    ".badge-ok{color:#8F6618;background:#F8F4EA;border:1px solid #E8D5AA;padding:2px 8px;border-radius:6px;font-weight:600}"
    ".badge-warn{color:#9A6F1C;background:#FDF8EC;border:1px solid #E8D5AA;padding:2px 8px;border-radius:6px;font-weight:600}"
    ".badge-no{color:#B91C1C;background:#FEF2F2;border:1px solid #FECACA;padding:2px 8px;border-radius:6px;font-weight:600}"
)

_CAT_LABELS_EN = {
    "DEAL_RECEIPT": "Deal Receipt", "FREIGHT_RECEIPT": "Freight Receipt", "SUPPLIER_PAYMENT": "Supplier Payment",
    "FUEL": "Fuel", "DRIVER_ALLOWANCE": "Driver Allowance", "MAINTENANCE": "Maintenance",
    "SALARY": "Salary", "PAYROLL": "Payroll", "OTHER_EXPENSE": "Other Expense", "HOLDING_TRANSFER": "Holding Transfer",
}
_METHOD_LABELS_EN = {
    "CASH": "Cash", "BANK_TRANSFER": "Bank Transfer", "MOBILE_WALLET": "Mobile Wallet",
    "CHEQUE": "Cheque", "LC": "LC", "SBLC": "SBLC",
}
_STATUS_LABELS_EN = {
    "CONFIRMED": "Confirmed", "PENDING": "Pending Approval", "REJECTED": "Rejected", "REVERSED": "Reversed",
}


@app.get("/api/docs/voucher/{pid}", response_class=HTMLResponse)
def voucher_doc(
    pid: int,
    lang: Literal["ar", "en"] = "ar",
    user: dict = Depends(require_role("holding_ceo", "accountant")),
):
    en = lang == "en"
    with db() as conn:
        p = _get_payment(conn, pid)
        acct = conn.execute("SELECT name, bank_name, account_ref FROM payment_accounts WHERE id = ?", (p["account_id"],)).fetchone()
        sup = conn.execute("SELECT name FROM suppliers WHERE id = ?", (p["supplier_id"],)).fetchone() if p["supplier_id"] else None
    if p["reversal_of"] is not None:
        title = "Accounting Reversal Voucher" if en else "سند عكس محاسبي"
    else:
        title = ("Receipt Voucher" if p["direction"] == "IN" else "Payment Voucher") if en else ("سند قبض" if p["direction"] == "IN" else "سند صرف")
    links = []
    if p["deal_id"]:
        links.append(f"Deal #{p['deal_id']}" if en else f"صفقة #{p['deal_id']}")
    if p["trip_id"]:
        links.append(f"Trip #{p['trip_id']}" if en else f"رحلة #{p['trip_id']}")
    if sup:
        links.append(f"Supplier: {sup['name']}" if en else f"مورد: {sup['name']}")
    if p["reversal_of"]:
        links.append(f"Reversal of Payment #{p['reversal_of']}" if en else f"عكس الدفعة #{p['reversal_of']}")
    link = " | ".join(links) if links else "-"
    st_label = (_STATUS_LABELS_EN if en else STATUS_LABELS).get(p["status"], p["status"])
    cat_label = (_CAT_LABELS_EN if en else CAT_LABELS).get(p["category"], p["category"])
    meth_label = (_METHOD_LABELS_EN if en else METHOD_LABELS).get(p["method"], p["method"])
    mark = "" if p["status"] == "CONFIRMED" else (
        f"<h3 class='badge-no'>{esc(st_label)} — NOT A FINAL VOUCHER</h3>" if en else f"<h3 class='badge-no'>{esc(st_label)} — ليس سندًا نهائيًا</h3>"
    )
    acct_display = acct["name"] if acct else ""
    if acct and acct["account_ref"]:
        acct_display += f" ({mask_account_ref(acct['account_ref'])})"
    decision_row = ""
    if p["decided_by"] or p["decision_note"]:
        decision_row = (
            f"<tr><th>{'Management Decision' if en else 'قرار الإدارة'}</th><td>{esc(p['decided_by'] or '-')} ({esc(p['decided_at'] or '-')})</td>"
            f"<th>{'Decision Note' if en else 'ملاحظة القرار'}</th><td>{esc(p['decision_note'] or '-')}</td></tr>"
        )
    amt_str = str(from_minor(p["amount_minor"]))
    html_dir = "ltr" if en else "rtl"
    sig = (
        "Accountant Signature: ____________________ &nbsp;&nbsp; Receiver/Payer: ____________________ &nbsp;&nbsp; CEO Approval: ____________________"
        if en else
        "توقيع المحاسب: ____________________ &nbsp;&nbsp; توقيع المستلم/المسلّم: ____________________ &nbsp;&nbsp; اعتماد المدير: ____________________"
    )
    return f"""<!DOCTYPE html><html lang="{lang}" dir="{html_dir}"><head><meta charset="UTF-8"><title>{title} {esc(p['voucher_no'])}</title>
<style>{DOC_CSS}</style></head>
<body><div class="hdr"><h2>{esc(APP_TITLE)} — {title} ({esc(p['voucher_no'])})</h2><div>{esc(APP_SUBTITLE)}</div></div>{mark}
<table>
<tr><th>{'Date' if en else 'التاريخ'}</th><td>{esc(p['created_at'])}</td><th>{'Status' if en else 'الحالة'}</th><td>{esc(st_label)}</td></tr>
<tr><th>{'Category' if en else 'التصنيف'}</th><td>{esc(cat_label)}</td><th>{'Direction' if en else 'الاتجاه'}</th><td>{esc(p['direction'])}</td></tr>
<tr><th>{'Amount' if en else 'المبلغ'}</th><td>{esc(amt_str)} {esc(p['currency'])}</td><th>{'Payment Method' if en else 'طريقة الدفع'}</th><td>{esc(meth_label)}</td></tr>
<tr><th>{'Account' if en else 'الحساب'}</th><td>{esc(acct_display)}</td><th>{'Reference No.' if en else 'المرجع / رقم العملية'}</th><td>{esc(p['reference'])}</td></tr>
<tr><th>{'Counterparty' if en else 'الطرف الآخر'}</th><td>{esc(p['counterparty'])}</td><th>{'Linked To' if en else 'مرتبط بـ'}</th><td>{esc(link)}</td></tr>
<tr><th>{'Notes' if en else 'ملاحظات'}</th><td colspan="3">{esc(p['note'])}</td></tr>
<tr><th>{'Created By' if en else 'أنشأه'}</th><td>{esc(p['created_by'])}</td><th>{'Approved By' if en else 'اعتمده'}</th><td>{esc(p['approved_by'] or '-')} ({esc(p['approved_at'] or '-')})</td></tr>
{decision_row}
</table>
<p style="margin-top:30px;">{sig}</p>
<script>window.print();</script></body></html>"""


@app.get("/api/docs/statement", response_class=HTMLResponse)
def statement_doc(
    client: str = Query(..., min_length=2, max_length=120),
    lang: Literal["ar", "en"] = "ar",
    user: dict = Depends(require_role("holding_ceo", "accountant", "broker")),
):
    en = lang == "en"
    with db() as conn:
        deals = conn.execute(
            "SELECT * FROM deals WHERE client_name = ? AND is_qualified = 1 AND docs_stage != 'CANCELLED' ORDER BY id",
            (client,),
        ).fetchall()
        ids = [d["id"] for d in deals]
        if ids:
            marks = ",".join("?" * len(ids))
            confirmed_pays = conn.execute(
                f"SELECT * FROM payments WHERE deal_id IN ({marks}) AND direction = 'IN' AND status = 'CONFIRMED' ORDER BY id",
                ids,
            ).fetchall()
            other_pays = conn.execute(
                f"SELECT * FROM payments WHERE deal_id IN ({marks}) AND status IN ('PENDING', 'REJECTED', 'REVERSED') ORDER BY id",
                ids,
            ).fetchall()
        else:
            confirmed_pays, other_pays = [], []
    if not deals:
        raise HTTPException(status_code=404, detail="لا توجد صفقات مؤهلة لهذا العميل")

    totals_val: dict[str, Decimal] = {}
    totals_paid: dict[str, Decimal] = {}
    totals_bal: dict[str, Decimal] = {}
    rows = ""
    for d in deals:
        total = q2(D(d["volume"]) * D(d["unit_price"]))
        paid = q2(d["paid_amount"])
        bal = q2(total - paid)
        cur = d["currency"]
        totals_val[cur] = q2(totals_val.get(cur, ZERO) + total)
        totals_paid[cur] = q2(totals_paid.get(cur, ZERO) + paid)
        totals_bal[cur] = q2(totals_bal.get(cur, ZERO) + bal)
        rows += (
            f"<tr><td>#{esc(d['id'])}</td><td>{esc(d['created_at'])}</td><td>{esc(d['due_date'] or '-')}</td>"
            f"<td>{esc(d['product'])}</td><td>{esc(d['volume'])}</td><td>{esc(total)} {esc(cur)}</td>"
            f"<td>{esc(paid)}</td><td>{esc(bal)}</td></tr>"
        )
    meth_map = _METHOD_LABELS_EN if en else METHOD_LABELS
    st_map = _STATUS_LABELS_EN if en else STATUS_LABELS
    deal_pfx = "Deal #" if en else "صفقة #"
    prow = "".join(
        f"<tr><td>{esc(p['voucher_no'])}</td><td>{esc(p['created_at'])}</td><td>{deal_pfx}{esc(p['deal_id'])}</td>"
        f"<td>{esc(from_minor(p['amount_minor']))} {esc(p['currency'])}</td><td>{esc(meth_map.get(p['method'], p['method']))}</td>"
        f"<td><span class='badge-ok'>{'Confirmed' if en else 'مؤكدة'}</span></td></tr>"
        for p in confirmed_pays
    ) or f"<tr><td colspan='6'>{'No confirmed payments' if en else 'لا توجد دفعات مؤكدة'}</td></tr>"

    other_section = ""
    if other_pays:
        orows = "".join(
            f"<tr><td>{esc(p['voucher_no'])}</td><td>{esc(p['created_at'])}</td><td>{deal_pfx}{esc(p['deal_id'])}</td>"
            f"<td>{esc(from_minor(p['amount_minor']))} {esc(p['currency'])}</td>"
            f"<td><span class='badge-no'>{esc(st_map.get(p['status'], p['status']))}</span></td></tr>"
            for p in other_pays
        )
        other_section = (
            f"<h3>{'Pending / Rejected / Reversed Entries (Excluded from Collected Balance)' if en else 'حركات غير مؤكدة / مرفوضة / معكوسة (لا تدخل في الرصيد المحصّل)'}</h3>"
            f"<table><tr><th>{'Voucher' if en else 'السند'}</th><th>{'Date' if en else 'التاريخ'}</th><th>{'Deal' if en else 'الصفقة'}</th><th>{'Amount' if en else 'المبلغ'}</th><th>{'Status' if en else 'الحالة'}</th></tr>{orows}</table>"
        )

    fmt_map = lambda m: " | ".join(f"{esc(v)} {esc(c)}" for c, v in m.items()) or "0"  # noqa: E731
    html_dir = "ltr" if en else "rtl"
    return f"""<!DOCTYPE html><html lang="{lang}" dir="{html_dir}"><head><meta charset="UTF-8"><title>{'Customer Account Statement' if en else 'كشف حساب'}</title>
<style>{DOC_CSS}</style></head>
<body><div class="hdr"><h2>{esc(APP_TITLE)} — {'Customer Account Statement' if en else 'كشف حساب عميل'}</h2><div>{esc(client)} — {esc(now_m())}</div></div>
<h3>{'Deals' if en else 'الصفقات'}</h3>
<table><tr><th>{'Deal' if en else 'الصفقة'}</th><th>{'Created' if en else 'تاريخ الإنشاء'}</th><th>{'Due Date' if en else 'تاريخ الاستحقاق'}</th><th>{'Product' if en else 'المنتج'}</th><th>{'Volume' if en else 'الكمية'}</th><th>{'Total' if en else 'الإجمالي'}</th><th>{'Paid' if en else 'المدفوع'}</th><th>{'Balance Due' if en else 'المتبقي'}</th></tr>{rows}</table>
<h3>{'Confirmed Payments' if en else 'الدفعات المؤكدة'}</h3>
<table><tr><th>{'Voucher' if en else 'السند'}</th><th>{'Date' if en else 'التاريخ'}</th><th>{'Deal' if en else 'الصفقة'}</th><th>{'Amount' if en else 'المبلغ'}</th><th>{'Method' if en else 'الطريقة'}</th><th>{'Status' if en else 'الحالة'}</th></tr>{prow}</table>
{other_section}
<p><strong>{'Total Deals Value:' if en else 'إجمالي قيمة الصفقات:'}</strong> {fmt_map(totals_val)} &nbsp;|&nbsp; <strong>{'Total Confirmed Collected:' if en else 'إجمالي المحصّل المؤكد:'}</strong> {fmt_map(totals_paid)}</p>
<h3>{'Total Balance Due:' if en else 'إجمالي المتبقي:'} {fmt_map(totals_bal)}</h3>
<script>window.print();</script></body></html>"""


# ==========================================
# 7. فحص سلامة سجل التدقيق ومحرك التنبيهات (9 قواعد)
# ==========================================
@app.get("/api/audit/verify")
def verify_audit(user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY id").fetchall()
    prev = ""
    chain_started = False
    checked = 0
    unhashed_legacy_count = 0
    missing_hash_ids: list[int] = []

    for r in rows:
        rh = r["row_hash"]
        if rh is None or rh == "":
            if not chain_started:
                unhashed_legacy_count += 1
            else:
                missing_hash_ids.append(r["id"])
            continue
        chain_started = True
        if len(rh) != 64 or any(ch not in "0123456789abcdef" for ch in rh.lower()):
            return {
                "ok": False,
                "checked": checked,
                "total_rows": len(rows),
                "broken_at": r["id"],
                "unhashed_legacy_count": unhashed_legacy_count,
                "missing_hash_ids": missing_hash_ids,
                "reason": "INVALID_HASH_FORMAT",
            }
        expected = _audit_hash(prev, r["actor"], r["action"], r["entity"], r["entity_id"], r["details_json"], r["created_at"])
        if r["prev_hash"] != prev or rh != expected:
            return {
                "ok": False,
                "checked": checked,
                "total_rows": len(rows),
                "broken_at": r["id"],
                "unhashed_legacy_count": unhashed_legacy_count,
                "missing_hash_ids": missing_hash_ids,
                "reason": "TAMPERED_OR_BROKEN_LINK",
            }
        prev = rh
        checked += 1

    if missing_hash_ids:
        return {
            "ok": False,
            "checked": checked,
            "total_rows": len(rows),
            "broken_at": missing_hash_ids[0],
            "unhashed_legacy_count": unhashed_legacy_count,
            "missing_hash_ids": missing_hash_ids,
            "reason": "MISSING_HASH",
        }
    with db() as conn:
        ext = verify_external_checkpoints(conn)
    ok_final = True if ext.get("external_anchor_ok") is not False else False
    return {
        "ok": ok_final,
        "checked": checked,
        "total_rows": len(rows),
        "broken_at": ext.get("mismatch_audit_id") if not ok_final else None,
        "unhashed_legacy_count": unhashed_legacy_count,
        "missing_hash_ids": [],
        "reason": "OK" if ok_final else ext.get("reason", "EXTERNAL_CHECKPOINT_MISMATCH"),
        "external_checkpoint": ext,
    }


@app.get("/api/alerts")
def alerts(user: dict = Depends(get_current_user)):
    role = user["role"]
    out: list[dict] = []

    def add(sev: str, typ: str, msg: str, roles, entity: str = "system", entity_id=None):
        if role in roles:
            out.append({"severity": sev, "type": typ, "message": msg, "entity": entity, "entity_id": entity_id})

    now = datetime.now()
    today = date.today()
    week = (now.replace(microsecond=0) - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    day = (now.replace(microsecond=0) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")

    with db() as conn:
        # 1. Pending payments
        pend_rows = conn.execute("SELECT id FROM payments WHERE status = 'PENDING' ORDER BY id").fetchall()
        if pend_rows:
            add("high", "اعتماد", f"{len(pend_rows)} دفعة بانتظار اعتماد المدير التنفيذي",
                {"holding_ceo", "accountant"}, "payment", [r["id"] for r in pend_rows])

        # 2. Excessive trip loss
        for r in conn.execute(
            "SELECT id, loss_pct FROM trips WHERE trip_status = 'DELIVERED' AND loss_pct > ? ORDER BY id DESC LIMIT 5",
            (float(LOSS_TOLERANCE_PCT),),
        ).fetchall():
            add("high", "فاقد", f"الرحلة #{r['id']}: الفاقد {r['loss_pct']}% تجاوز الحد المسموح ({LOSS_TOLERANCE_PCT}%)",
                {"holding_ceo", "dispatcher"}, "trip", r["id"])

        # 3. Delayed transit (> TRANSIT_ALERT_HOURS, default 72h)
        for r in conn.execute("SELECT id, truck_plate, created_at FROM trips WHERE trip_status = 'IN_TRANSIT'").fetchall():
            try:
                hrs = (now - _parse_ts(r["created_at"])).total_seconds() / 3600
            except (TypeError, ValueError):
                continue
            if hrs > TRANSIT_ALERT_HOURS:
                add("medium", "رحلة متأخرة", f"الرحلة #{r['id']} ({r['truck_plate']}) في الطريق منذ {int(hrs)} ساعة",
                    {"holding_ceo", "dispatcher"}, "trip", r["id"])

        # 4. Maintenance due
        for r in conn.execute(
            "SELECT id, plate_number FROM trucks WHERE operating_hours - last_service_hours >= service_interval_hours"
        ).fetchall():
            add("medium", "صيانة", f"الشاحنة {r['plate_number']} تجاوزت دورة الصيانة",
                {"holding_ceo", "dispatcher"}, "truck", r["plate_number"])

        # 5. Overdue receivables
        overdue_ids: list[int] = []
        for d in conn.execute("SELECT * FROM deals WHERE is_qualified = 1 AND docs_stage != 'CANCELLED'").fetchall():
            if q2(D(d["volume"]) * D(d["unit_price"]) - D(d["paid_amount"])) > ZERO:
                try:
                    created_date = _parse_ts(d["created_at"]).date()
                    due = date.fromisoformat(str(d["due_date"])[:10]) if d["due_date"] else created_date + timedelta(days=RECEIVABLE_DUE_DAYS)
                    if today > due:
                        overdue_ids.append(d["id"])
                except (TypeError, ValueError):
                    pass
        if overdue_ids:
            add("medium", "ذمم", f"{len(overdue_ids)} صفقة متأخرة السداد (تجاوزت تاريخ الاستحقاق أو مهلة {RECEIVABLE_DUE_DAYS} يومًا)",
                {"holding_ceo", "accountant", "broker"}, "deal", overdue_ids)

        # 6. Deal margin override in last 7 days
        ovr_ids: list[str] = []
        for r in conn.execute(
            "SELECT entity_id, details_json FROM audit_logs WHERE action = 'CREATE_DEAL' AND created_at >= ?", (week,)
        ).fetchall():
            try:
                if _json_dict(r["details_json"]).get("override") is True:
                    ovr_ids.append(r["entity_id"])
            except (TypeError, ValueError):
                pass
        if ovr_ids:
            add("medium", "رقابة", f"{len(ovr_ids)} صفقة بتجاوز حد الهامش خلال 7 أيام",
                {"holding_ceo"}, "deal", ovr_ids)

        # 7. Reversed payments in last 7 days
        rev_rows = conn.execute(
            "SELECT id FROM payments WHERE status = 'REVERSED' AND decided_at >= ?", (week[:16],)
        ).fetchall()
        if rev_rows:
            add("medium", "رقابة", f"{len(rev_rows)} دفعة معكوسة خلال 7 أيام",
                {"holding_ceo"}, "payment", [r["id"] for r in rev_rows])

        # 8. Failed login attempts (>=3 in last 24h)
        fails = conn.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE action = 'LOGIN_FAILED' AND created_at >= ?", (day,)
        ).fetchone()[0]
        if fails >= 3:
            add("high", "أمان", f"{fails} محاولة دخول فاشلة خلال 24 ساعة",
                {"holding_ceo"}, "user", fails)

        # 9. Missing FX rates
        miss_rows = conn.execute(
            "SELECT DISTINCT currency FROM ("
            "SELECT currency FROM deals UNION ALL SELECT currency FROM trips UNION ALL SELECT currency FROM payments"
            ") WHERE currency NOT IN (SELECT currency FROM fx_rates)"
        ).fetchall()
        if miss_rows:
            missing_curs = [r["currency"] for r in miss_rows]
            add("high", "صرف", "توجد معاملات بعملة بلا سعر صرف (الجنيه غالبًا)؛ اضبط السعر لتدخل في الإجماليات",
                {"holding_ceo", "accountant"}, "fx", missing_curs)

    order = {"high": 0, "medium": 1, "info": 2}
    out.sort(key=lambda a: order.get(a["severity"], 3))
    return {"alerts": out}


# ==========================================
# 8. أسعار الصرف، لوحة التحكم، التصدير، الوثائق التشغيلية
# ==========================================
@app.get("/api/fx")
def get_fx(user: dict = Depends(get_current_user)):
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM fx_rates ORDER BY currency").fetchall()]
    return {"rates": rows}


@app.post("/api/fx")
def set_fx(fx: FxIn, user: dict = Depends(require_role("holding_ceo"))):
    if fx.currency == "USD":
        raise HTTPException(status_code=400, detail="الدولار هو العملة المرجعية (السعر ثابت = 1)")
    rate_dec = q6(fx.per_usd)
    with db() as conn:
        old = conn.execute("SELECT per_usd FROM fx_rates WHERE currency = ?", (fx.currency,)).fetchone()
        old_dec = D(old[0]) if old else None
        conn.execute(
            "INSERT INTO fx_rates (currency, per_usd, updated_at, updated_by) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(currency) DO UPDATE SET per_usd = excluded.per_usd, updated_at = excluded.updated_at, updated_by = excluded.updated_by",
            (fx.currency, float(rate_dec), now_m(), user["username"]),
        )
        snap_id = record_fx_snapshot(
            conn, quote_currency=fx.currency, rate_dec=rate_dec,
            source_provider="ARKANOS_TREASURY", source_reference="manual_ceo_update",
            rate_type="MANUAL_OVERRIDE", created_by=user["username"], reason="CEO manual FX update",
        )
        anom_id = evaluate_fx_swing_anomaly(conn, user["username"], fx.currency, old_dec, rate_dec)
        log_audit(conn, user["username"], "SET_FX", "fx", fx.currency,
                  {"from": old[0] if old else None, "to": float(rate_dec), "snapshot_id": snap_id})
    EVENT_BUS.publish("fx.updated", {"currency": fx.currency, "per_usd": float(rate_dec), "snapshot_id": snap_id},
                      {"holding_ceo", "accountant", "broker", "dispatcher"})
    return {"message": "تم تحديث سعر الصرف", "snapshot_id": snap_id, "anomaly_id": anom_id}


TRIP_FINANCIAL_FIELDS = ("freight_revenue", "fuel_cost", "driver_allowance", "maintenance_reserve", "net_profit", "payment_collected")


@app.get("/api/dashboard-data")
def dashboard_data(display: Currency = "USD", user: dict = Depends(get_current_user)):
    role = user["role"]
    is_ceo, is_broker, is_ops = role == "holding_ceo", role == "broker", role == "dispatcher"

    with db() as conn:
        def q(sql, *args):
            return [dict(r) for r in conn.execute(sql, args).fetchall()]

        def cur_map_dec(sql) -> dict[str, Decimal]:
            out: dict[str, Decimal] = {}
            for row in conn.execute(sql).fetchall():
                cur, val = row[0], row[1]
                out[cur] = q2(out.get(cur, ZERO) + D(val or 0))
            return out

        deals = q("SELECT * FROM deals ORDER BY id DESC LIMIT ?", PAGE_LIMIT) if not is_ops else []
        trips = q("SELECT * FROM trips ORDER BY id DESC LIMIT ?", PAGE_LIMIT)
        suppliers = q("SELECT * FROM suppliers ORDER BY id DESC LIMIT ?", PAGE_LIMIT) if not is_ops else []
        trucks = q("SELECT * FROM trucks ORDER BY id DESC") if not is_broker else []
        transfers = q("SELECT * FROM holding_transfers ORDER BY id DESC LIMIT 50") if is_ceo else []
        audits = q("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 40") if is_ceo else []
        leads = q("SELECT * FROM whatsapp_leads ORDER BY id DESC LIMIT 25") if not is_ops else []

        live_trips = "trip_status != 'CANCELLED'"
        live_deals = "docs_stage != 'CANCELLED'"

        # Consolidated single-pass scans (1 query per table instead of 11 redundant full-table scans)
        profit_d: dict[str, Decimal] = {}
        reserve_d: dict[str, Decimal] = {}
        trip_col_d: dict[str, Decimal] = {}
        res_pc: dict[tuple[str, str], Decimal] = {}
        active_count = 0
        for row in conn.execute(
            f"SELECT truck_plate, currency, net_profit, maintenance_reserve, payment_collected, trip_status FROM trips WHERE {live_trips}"
        ).fetchall():
            plate, cur, prof, resv, pcol, st = row[0], row[1], row[2], row[3], row[4], row[5]
            profit_d[cur] = q2(profit_d.get(cur, ZERO) + D(prof or 0))
            reserve_d[cur] = q2(reserve_d.get(cur, ZERO) + D(resv or 0))
            trip_col_d[cur] = q2(trip_col_d.get(cur, ZERO) + D(pcol or 0))
            res_pc[(plate, cur)] = q2(res_pc.get((plate, cur), ZERO) + D(resv or 0))
            if st == "IN_TRANSIT":
                active_count += 1

        maint_d: dict[str, Decimal] = {}
        for row in conn.execute("SELECT truck_plate, currency, cost FROM maintenance_logs").fetchall():
            plate, cur, cost = row[0], row[1], row[2]
            c_dec = D(cost or 0)
            maint_d[cur] = q2(maint_d.get(cur, ZERO) + c_dec)
            res_pc[(plate, cur)] = q2(res_pc.get((plate, cur), ZERO) - c_dec)

        deal_paid_d: dict[str, Decimal] = {}
        comm_d: dict[str, Decimal] = {}
        qual_count = 0
        for row in conn.execute(
            f"SELECT currency, paid_amount, volume, commission_or_margin, is_qualified FROM deals WHERE {live_deals}"
        ).fetchall():
            cur, paid, vol, mrg, is_q = row[0], row[1], row[2], row[3], row[4]
            deal_paid_d[cur] = q2(deal_paid_d.get(cur, ZERO) + D(paid or 0))
            if int(is_q or 0) == 1:
                qual_count += 1
                comm_d[cur] = q2(comm_d.get(cur, ZERO) + (D(vol) * D(mrg)))

        moved_d = cur_map_dec("SELECT currency, amount FROM holding_transfers")
        rate_rows = q("SELECT * FROM fx_rates ORDER BY currency")
        rates_dec: dict[str, Decimal] = {"USD": Decimal("1")}
        for rr in rate_rows:
            rates_dec[str(rr["currency"])] = D(rr["per_usd"])

    for t in trucks:
        since = max(ZERO, D(t["operating_hours"]) - D(t["last_service_hours"]))
        t["hours_since_service"] = float(since.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
        t["service_due"] = since >= D(t["service_interval_hours"])
        t["reserve_balance"] = {c: dec_f(v) for (p, c), v in res_pc.items() if p == t["plate_number"]}

    def merge_dec(*maps, sign=1) -> dict[str, Decimal]:
        out: dict[str, Decimal] = {}
        for i, m in enumerate(maps):
            for c, v in m.items():
                delta = v if i == 0 else (v * sign)
                out[c] = q2(out.get(c, ZERO) + delta)
        return out

    collected_d = merge_dec(trip_col_d, deal_paid_d)
    reserve_bal_d = merge_dec(reserve_d, maint_d, sign=-1)

    if is_broker:
        trips = [{k: v for k, v in t.items() if k not in TRIP_FINANCIAL_FIELDS} for t in trips]

    to_fmap = lambda m: {c: dec_f(v) for c, v in m.items()}  # noqa: E731
    kpis_dec = {
        "total_trip_profit": profit_d if (is_ceo or is_ops) else None,
        "expected_commission": comm_d if (is_ceo or is_broker) else None,
        "qualified_deals": qual_count if not is_ops else None,
        "active_trucks": active_count,
        "reserve_balance": reserve_bal_d if (is_ceo or is_ops) else None,
        "transferred_to_holding": moved_d if is_ceo else None,
        "collected_total": collected_d if is_ceo else None,
    }
    kpis_out = {k: (to_fmap(v) if isinstance(v, dict) else v) for k, v in kpis_dec.items()}

    return {
        "version": APP_VERSION,
        "schema_version": SCHEMA_VERSION,
        "user": user,
        "loss_tolerance_pct": float(LOSS_TOLERANCE_PCT),
        "kpis": kpis_out,
        "deals": deals,
        "trips": trips,
        "suppliers": suppliers,
        "trucks": trucks,
        "holding_transfers": transfers,
        "audit_logs": audits,
        "whatsapp_leads": leads,
        "display": display,
        "rates": {k: float(v) for k, v in rates_dec.items()},
        "rate_rows": rate_rows if is_ceo else [],
        "kpis_total": {k: total_in(v, display, rates_dec) for k, v in kpis_dec.items() if isinstance(v, dict)},
    }


@app.get("/api/export/{report}.csv")
def export_csv(
    report: str,
    q: Optional[str] = None,
    status: Optional[PayStatus] = None,
    direction: Optional[PayDirection] = None,
    category: Optional[PayCategory] = None,
    currency: Optional[Currency] = None,
    account_id: Optional[int] = None,
    deal_id: Optional[int] = None,
    trip_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    role = user["role"]
    args: list = []
    if report == "trips" and role in {"holding_ceo", "dispatcher"}:
        sql = "SELECT * FROM trips ORDER BY id DESC"
    elif report == "deals" and role in {"holding_ceo", "broker"}:
        sql = "SELECT * FROM deals ORDER BY id DESC"
    elif report == "payments" and role in {"holding_ceo", "accountant"}:
        where_sql, args = _build_payment_filter_sql(
            q=q, status=status, direction=direction, category=category, currency=currency,
            account_id=account_id, deal_id=deal_id, trip_id=trip_id, supplier_id=supplier_id,
            date_from=date_from, date_to=date_to,
        )
        sql = f"SELECT * FROM payments WHERE {where_sql} ORDER BY id DESC"
    elif report == "audit" and role == "holding_ceo":
        sql = "SELECT * FROM audit_logs ORDER BY id DESC"
    else:
        raise HTTPException(status_code=403, detail="غير مصرح أو نوع التقرير غير صحيح")

    with db() as conn:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
        log_audit(conn, user["username"], "EXPORT_CSV", "export", report, {"rows": len(rows)})

    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows([{k: csv_safe(v) for k, v in r.items()} for r in rows])
    else:
        buf.write("no_data\n")
    return StreamingResponse(
        iter(["\ufeff" + buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=arkanos_{report}.csv"},
    )


@app.get("/api/docs/waybill/{trip_id}", response_class=HTMLResponse)
def waybill_doc(
    trip_id: int,
    lang: Literal["ar", "en"] = "ar",
    user: dict = Depends(require_role("holding_ceo", "dispatcher")),
):
    en = lang == "en"
    with db() as conn:
        t = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    if not t:
        raise HTTPException(status_code=404, detail="الرحلة غير موجودة")
    delivered = esc(t["delivered_liters"]) if t["delivered_liters"] is not None else ("In Transit" if en else "قيد التنفيذ")
    html_dir = "ltr" if en else "rtl"
    return f"""<!DOCTYPE html><html lang="{lang}" dir="{html_dir}"><head><meta charset="UTF-8"><title>{'Waybill #' if en else 'بوليصة نقل #'}{esc(t['id'])}</title>
<style>{DOC_CSS}</style></head>
<body><div class="hdr"><h2>{esc(APP_TITLE)} — {'Transport & Delivery Waybill' if en else 'بوليصة شحن وتسليم'} (#WB-{esc(t['id'])})</h2><div>{esc(APP_SUBTITLE)}</div></div>
<table><tr><th>{'Truck' if en else 'الشاحنة'}</th><td>{esc(t['truck_plate'])}</td><th>{'Driver' if en else 'السائق'}</th><td>{esc(t['driver_name'])}</td></tr>
<tr><th>{'Route' if en else 'المسار'}</th><td>{esc(t['route'])}</td><th>{'Status' if en else 'الحالة'}</th><td>{esc(t['trip_status'])}</td></tr>
<tr><th>{'Loaded Liters' if en else 'اللترات المحمّلة'}</th><td>{esc(t['loaded_liters'])}</td><th>{'Delivered Liters' if en else 'اللترات المُسلّمة'}</th><td>{delivered}</td></tr>
<tr><th>{'Transit Loss (L / %)' if en else 'الفاقد (لتر / %)'}</th><td>{esc(t['loss_liters'])} {'L' if en else 'لتر'} ({esc(t['loss_pct'])}%)</td><th>{'Freight' if en else 'النولون'}</th><td>{esc(t['freight_revenue'])} {esc(t['currency'])}</td></tr></table>
<p style="margin-top:30px;">{'Operations Signature: _______________________ &nbsp;&nbsp;&nbsp; Receiver Signature: _______________________' if en else 'توقيع التشغيل: _______________________ &nbsp;&nbsp;&nbsp; توقيع المستلم: _______________________'}</p>
<script>window.print();</script></body></html>"""


@app.get("/api/docs/fco/{deal_id}", response_class=HTMLResponse)
def fco_doc(
    deal_id: int,
    lang: Literal["ar", "en"] = "ar",
    user: dict = Depends(require_role("holding_ceo", "broker")),
):
    en = lang == "en"
    with db() as conn:
        d = conn.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
    if not d:
        raise HTTPException(status_code=404, detail="الصفقة غير موجودة")
    total_val = q2(D(d["volume"]) * D(d["unit_price"]))
    html_dir = "ltr" if en else "rtl"
    return f"""<!DOCTYPE html><html lang="{lang}" dir="{html_dir}"><head><meta charset="UTF-8"><title>{'Full Corporate Offer FCO #' if en else 'عرض سعر رسمي FCO #'}{esc(d['id'])}</title>
<style>{DOC_CSS}</style></head>
<body><div class="hdr"><h2>{esc(APP_TITLE)} — {'Full Corporate Offer (FCO)' if en else 'عرض سعر رسمي FCO'} (#FCO-{esc(d['id'])})</h2><div>{esc(APP_SUBTITLE)}</div></div>
<table><tr><th>{'Client' if en else 'العميل'}</th><td>{esc(d['client_name'])}</td><th>{'Product' if en else 'المنتج'}</th><td>{esc(d['product'])}</td></tr>
<tr><th>{'Volume' if en else 'الكمية'}</th><td>{esc(d['volume'])}</td><th>{'Unit Price' if en else 'سعر الوحدة'}</th><td>{esc(d['unit_price'])} {esc(d['currency'])}</td></tr>
<tr><th>{'Estimated Total' if en else 'الإجمالي التقديري'}</th><td>{esc(total_val)} {esc(d['currency'])}</td><th>{'Delivery Location' if en else 'التسليم'}</th><td>{esc(d['delivery_location'])}</td></tr>
<tr><th>{'Payment Terms' if en else 'آلية الدفع'}</th><td>{esc(d['payment_method'])}</td><th>{'Qualification Status' if en else 'حالة التأهيل'}</th><td>{esc(d['status'])}</td></tr></table>
<p style="margin-top:25px;font-size:13px;color:#444;">{f'Execution is subject to verified corporate documentation (LOI / POP / Payment Instrument) under {esc(APP_TITLE)} procedures.' if en else f'يخضع التنفيذ الفعلي لتأكيد الوثائق المعتمدة (LOI / POP / اتفاقية الدفع) وفق إجراءات {esc(APP_TITLE)}.'}</p>
<script>window.print();</script></body></html>"""


# ==========================================
# 8.5. الأمن المؤسسي ومنصة البيانات والذكاء الفوري (Enterprise Security & Data Platform)
# ==========================================
UserRole = Literal["holding_ceo", "accountant", "broker", "dispatcher"]
AnomalyStatus = Literal["OPEN", "INVESTIGATING", "CONFIRMED_INCIDENT", "FALSE_POSITIVE", "RESOLVED"]
DataSourceCategory = Literal[
    "ENERGY_MARKET", "FX_FINANCIAL", "MARITIME_AIS", "PORTS_LOGISTICS",
    "SUPPLIER_INTEL", "NEWS_GEO", "WEATHER", "INTERNAL_OPERATIONAL",
]
DataAccessMethod = Literal["REST", "WEBHOOK", "WEBSOCKET", "POLLING", "MANUAL", "INTERNAL"]


class UserCreateIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=10, max_length=128)
    role: UserRole


class UserRoleIn(BaseModel):
    role: UserRole


class AnomalyDecisionIn(BaseModel):
    status: AnomalyStatus
    note: str = Field(default="", max_length=300)


class DataSourceIn(BaseModel):
    source_id: str = Field(..., min_length=3, max_length=64)
    name: str = Field(..., min_length=2, max_length=120)
    provider: str = Field(..., min_length=2, max_length=80)
    category: DataSourceCategory
    base_url: str = Field(default="", max_length=300)
    endpoint: str = Field(default="", max_length=200)
    access_method: DataAccessMethod = "REST"
    auth_method: str = Field(default="API_KEY", max_length=32)
    geo_coverage: str = Field(default="GLOBAL", max_length=120)
    expected_interval_sec: int = Field(default=3600, ge=60, le=2592000)
    reliability_score: float = Field(default=0.75, ge=0.0, le=1.0, allow_inf_nan=False)
    verification_status: str = Field(default="SOURCE_REPORTED", max_length=32)
    licensing: str = Field(default="", max_length=200)
    quota_limit: int = Field(default=0, ge=0)
    cost_tier: str = Field(default="FREE", max_length=24)
    status: Literal["ACTIVE", "DEGRADED", "UNAVAILABLE", "EXPIRED", "DISABLED", "PENDING_VERIFICATION"] = "PENDING_VERIFICATION"
    fallback_source_id: Optional[str] = None
    upstream_origin: str = Field(default="", max_length=64)


class DataIngestIn(BaseModel):
    source_id: str = Field(..., min_length=3, max_length=64)
    metric_key: str = Field(..., min_length=2, max_length=64)
    numeric_value: Optional[float] = Field(default=None, allow_inf_nan=False)
    text_value: str = Field(default="", max_length=2000)
    unit: str = Field(default="", max_length=32)
    currency: str = Field(default="", max_length=8)
    external_record_id: str = Field(default="", max_length=128)
    source_url: str = Field(default="", max_length=500)
    published_at: Optional[str] = Field(default=None, max_length=32)
    event_time: Optional[str] = Field(default=None, max_length=32)
    raw_payload: dict = Field(default_factory=dict)


class AiQueryIn(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)


# --- User Lifecycle & Granular Permissions ---
@app.get("/api/security/permissions")
def get_permissions(user: dict = Depends(get_current_user)):
    payload = permission_matrix_payload()
    payload["current_user"] = user
    payload["current_permissions"] = payload["roles"].get(user["role"], [])
    return payload


@app.get("/api/users")
def list_users(user: dict = Depends(require_permission("users.manage"))):
    with db() as conn:
        rows = [
            dict(r)
            for r in conn.execute("SELECT id, username, role, is_active, created_at FROM users ORDER BY id").fetchall()
        ]
    return {"users": rows}


@app.post("/api/users")
def create_user(req: UserCreateIn, user: dict = Depends(require_permission("users.manage"))):
    uname = req.username.strip()
    try:
        with db() as conn:
            c = conn.execute(
                "INSERT INTO users (username, password_hash, role, is_active, created_at) VALUES (?, ?, ?, ?, ?)",
                (uname, hash_pw(req.password), req.role, db_bool(conn, True), _utc_ts_str() if is_pg_conn(conn) else now_m()),
            )
            uid = c.lastrowid
            log_audit(conn, user["username"], "CREATE_USER", "user", uid, {"username": uname, "role": req.role})
    except Exception as exc:
        if is_integrity_error(exc):
            raise HTTPException(status_code=400, detail="اسم المستخدم موجود مسبقاً")
        raise
    return {"id": uid, "username": uname, "role": req.role, "message": "تم إنشاء المستخدم"}


@app.post("/api/users/{uid}/toggle")
def toggle_user(uid: int, user: dict = Depends(require_permission("users.manage"))):
    if uid == user["id"]:
        raise HTTPException(status_code=400, detail="لا يمكنك تعطيل حسابك الخاص")
    with db() as conn:
        row = conn.execute("SELECT username, is_active FROM users WHERE id = ?", (uid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="المستخدم غير موجود")
        new_active_bool = not bool(row["is_active"])
        new_active = 1 if new_active_bool else 0
        conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (db_bool(conn, new_active_bool), uid))
        if new_active == 0:
            revoke_user_sessions(conn, uid)
        log_audit(conn, user["username"], "TOGGLE_USER", "user", uid, {"username": row["username"], "is_active": new_active})
    if new_active == 0:
        for tok in [t for t, s in list(SESSIONS.items()) if s["id"] == uid]:
            SESSIONS.pop(tok, None)
    return {"id": uid, "is_active": new_active, "message": "تم تحديث حالة المستخدم وإنهاء جلساته عند الإيقاف"}


@app.post("/api/users/{uid}/role")
def update_user_role(uid: int, req: UserRoleIn, user: dict = Depends(require_permission("users.manage"))):
    if uid == user["id"]:
        raise HTTPException(status_code=400, detail="لا يمكنك تعديل دورك الخاص")
    with db() as conn:
        row = conn.execute("SELECT username, role FROM users WHERE id = ?", (uid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="المستخدم غير موجود")
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (req.role, uid))
        revoke_user_sessions(conn, uid)
        log_audit(conn, user["username"], "CHANGE_ROLE", "user", uid, {"from": row["role"], "to": req.role})
    for tok in [t for t, s in list(SESSIONS.items()) if s["id"] == uid]:
        SESSIONS.pop(tok, None)
    return {"id": uid, "role": req.role, "message": "تم تحديث الدور وإنهاء جلسات المستخدم"}


# --- Signed External Audit Checkpoints & Security Anomalies ---
@app.post("/api/audit/checkpoint")
def audit_checkpoint(user: dict = Depends(require_permission("audit.checkpoint"))):
    with db() as conn:
        cp = create_audit_checkpoint(conn, user["username"])
        log_audit(conn, user["username"], "AUDIT_CHECKPOINT", "audit", cp["checkpoint_id"],
                  {"max_audit_id": cp["max_audit_id"], "external_anchored": cp["external_anchored"]})
    return cp


@app.get("/api/security/anomalies")
def list_anomalies(
    status: Optional[AnomalyStatus] = None,
    user: dict = Depends(require_permission("security.anomalies.view")),
):
    sql = "SELECT * FROM security_anomalies"
    args: list = []
    if status:
        sql += " WHERE status = ?"
        args.append(status)
    sql += " ORDER BY id DESC LIMIT 100"
    with db() as conn:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    return {"anomalies": rows}


@app.post("/api/security/anomalies/{aid}/status")
def update_anomaly_status(
    aid: int,
    req: AnomalyDecisionIn,
    user: dict = Depends(require_permission("security.anomalies.manage")),
):
    with db() as conn:
        row = conn.execute("SELECT id, status FROM security_anomalies WHERE id = ?", (aid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="التنبيه الأمني غير موجود")
        conn.execute(
            "UPDATE security_anomalies SET status = ?, decided_by = ?, decision_note = ? WHERE id = ?",
            (req.status, user["username"], req.note.strip(), aid),
        )
        log_audit(conn, user["username"], "UPDATE_ANOMALY", "security_anomaly", aid,
                  {"from": row["status"], "to": req.status, "note": req.note.strip()})
    return {"id": aid, "status": req.status, "message": "تم تحديث حالة التنبيه الأمني"}


# --- Immutable FX Snapshots ---
@app.get("/api/fx/snapshots")
def list_fx_snapshots(
    currency: Optional[Currency] = None,
    limit: int = Query(default=100, ge=1, le=500),
    user: dict = Depends(require_permission("fx.view")),
):
    sql = "SELECT * FROM fx_snapshots"
    args: list = []
    if currency:
        sql += " WHERE quote_currency = ?"
        args.append(currency)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    return {"snapshots": rows}


# --- Enterprise Data Platform: Registry, Ingestion, Lineage, Freshness, Quality, Reconciliation ---
@app.get("/api/data/sources")
def list_data_sources(user: dict = Depends(require_permission("data_platform.view"))):
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM data_sources ORDER BY category, source_id").fetchall()]
    for r in rows:
        ttl = r["expected_interval_sec"] or DEFAULT_FRESHNESS_TTL.get(r["category"], 3600)
        r["freshness"] = compute_freshness(r["last_success_at"], ttl, r["status"] == "ACTIVE")
    return {"sources": rows}


@app.post("/api/data/sources")
def register_data_source(src: DataSourceIn, user: dict = Depends(require_permission("data_platform.manage"))):
    if src.base_url:
        validate_outbound_url(src.base_url)
    sid = src.source_id.strip().upper()
    with db() as conn:
        conn.execute(
            """INSERT INTO data_sources
               (source_id, name, provider, category, base_url, endpoint, access_method, auth_method,
                geo_coverage, expected_interval_sec, reliability_score, verification_status, licensing,
                quota_limit, cost_tier, status, fallback_source_id, upstream_origin, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source_id) DO UPDATE SET
                 name=excluded.name, provider=excluded.provider, category=excluded.category,
                 base_url=excluded.base_url, endpoint=excluded.endpoint, access_method=excluded.access_method,
                 expected_interval_sec=excluded.expected_interval_sec, reliability_score=excluded.reliability_score,
                 verification_status=excluded.verification_status, licensing=excluded.licensing,
                 quota_limit=excluded.quota_limit, cost_tier=excluded.cost_tier, status=excluded.status,
                 fallback_source_id=excluded.fallback_source_id, upstream_origin=excluded.upstream_origin""",
            (sid, src.name.strip(), src.provider.strip(), src.category, src.base_url.strip(), src.endpoint.strip(),
             src.access_method, src.auth_method, src.geo_coverage, src.expected_interval_sec,
             src.reliability_score, src.verification_status, src.licensing, src.quota_limit,
             src.cost_tier, src.status, src.fallback_source_id, src.upstream_origin.strip().upper(), now_s()),
        )
        log_audit(conn, user["username"], "REGISTER_DATA_SOURCE", "data_source", sid, {"status": src.status, "category": src.category})
    return {"source_id": sid, "status": src.status, "message": "تم تسجيل مصدر البيانات"}


@app.post("/api/data/ingest")
def ingest_data_record(
    req: DataIngestIn,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_permission("data_platform.ingest")),
):
    corr_id = getattr(request.state, "correlation_id", "")
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        res = ingest_external_record(
            conn,
            source_id=req.source_id.strip().upper(),
            metric_key=req.metric_key,
            numeric_value=req.numeric_value,
            text_value=req.text_value,
            unit=req.unit,
            currency=req.currency,
            external_record_id=req.external_record_id,
            source_url=req.source_url,
            published_at=req.published_at,
            event_time=req.event_time,
            raw_payload=req.raw_payload or req.model_dump(),
            correlation_id=corr_id,
            idempotency_key=idempotency_key,
        )
        log_audit(conn, user["username"], "DATA_INGEST", "data_source", req.source_id.strip().upper(),
                  {"event_id": res["event_id"], "status": res["status"], "metric_key": req.metric_key})
    return res


@app.get("/api/data/market")
def get_market_intelligence(
    metric_key: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
    user: dict = Depends(require_permission("data_platform.view")),
):
    sql = "SELECT * FROM canonical_market_data"
    args: list = []
    if metric_key:
        sql += " WHERE metric_key = ?"
        args.append(metric_key.strip().upper())
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    for r in rows:
        r["freshness"] = compute_freshness(r["published_at"], r["freshness_ttl_sec"], r["verification_status"] != "UNVERIFIED")
    return {"records": rows}


@app.get("/api/data/lineage/{record_id}")
def get_record_lineage(record_id: int, user: dict = Depends(require_permission("data_platform.view"))):
    with db() as conn:
        rec = conn.execute("SELECT * FROM canonical_market_data WHERE id = ?", (record_id,)).fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="السجل غير موجود")
        raw = conn.execute("SELECT * FROM raw_ingestions WHERE id = ?", (rec["raw_ingestion_id"],)).fetchone()
        src = conn.execute("SELECT * FROM data_sources WHERE source_id = ?", (rec["source_id"],)).fetchone()
        recons = [
            dict(r) for r in conn.execute(
                "SELECT * FROM reconciliation_decisions WHERE selected_record_id = ? ORDER BY id DESC", (record_id,)
            ).fetchall()
        ]
    rec_d = dict(rec)
    rec_d["freshness"] = compute_freshness(rec["published_at"], rec["freshness_ttl_sec"], rec["verification_status"] != "UNVERIFIED")
    return {
        "canonical_record": rec_d,
        "raw_evidence": dict(raw) if raw else None,
        "source": dict(src) if src else None,
        "reconciliations": recons,
    }


@app.get("/api/data/quality")
def get_data_quality_dashboard(user: dict = Depends(require_permission("data_platform.view"))):
    with db() as conn:
        states = {
            r[0]: r[1]
            for r in conn.execute("SELECT quality_state, COUNT(*) FROM canonical_market_data GROUP BY quality_state").fetchall()
        }
        quarantined = [dict(r) for r in conn.execute("SELECT * FROM quarantined_records ORDER BY id DESC LIMIT 50").fetchall()]
        dead_letters = [dict(r) for r in conn.execute("SELECT * FROM data_events WHERE status = 'DEAD_LETTER' ORDER BY ingested_at DESC LIMIT 50").fetchall()]
    return {
        "quality_counts": states,
        "quarantined_count": len(quarantined),
        "quarantined_records": quarantined,
        "dead_letter_events": dead_letters,
    }


@app.get("/api/data/reconciliations")
def list_reconciliations(user: dict = Depends(require_permission("data_platform.view"))):
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM reconciliation_decisions ORDER BY id DESC LIMIT 50").fetchall()]
    return {"reconciliations": rows}


@app.post("/api/data/events/{event_id}/replay")
def replay_dead_letter_event(event_id: str, user: dict = Depends(require_permission("data_platform.ingest"))):
    with db() as conn:
        ev = conn.execute("SELECT * FROM data_events WHERE event_id = ?", (event_id,)).fetchone()
        if not ev:
            raise HTTPException(status_code=404, detail="الحدث غير موجود")
        conn.execute(
            "UPDATE data_events SET status = 'RECEIVED', retry_count = retry_count + 1 WHERE event_id = ?",
            (event_id,),
        )
        log_audit(conn, user["username"], "REPLAY_DATA_EVENT", "data_event", event_id, {"retry_count": ev["retry_count"] + 1})
    return {"event_id": event_id, "status": "RECEIVED", "retry_count": ev["retry_count"] + 1}


@app.get("/api/data/observability")
def data_observability(user: dict = Depends(require_permission("data_platform.view"))):
    with db() as conn:
        src_status = {r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM data_sources GROUP BY status").fetchall()}
        ev_status = {r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM data_events GROUP BY status").fetchall()}
        raw_cnt = conn.execute("SELECT COUNT(*) FROM raw_ingestions").fetchone()[0]
        can_cnt = conn.execute("SELECT COUNT(*) FROM canonical_market_data").fetchone()[0]
        quar_cnt = conn.execute("SELECT COUNT(*) FROM quarantined_records").fetchone()[0]
        ext_cnt = conn.execute("SELECT COUNT(*) FROM external_actions_log").fetchone()[0]
        open_anom = conn.execute("SELECT COUNT(*) FROM security_anomalies WHERE status = 'OPEN'").fetchone()[0]
    return {
        "sources_by_status": src_status,
        "events_by_status": ev_status,
        "raw_ingestions": raw_cnt,
        "canonical_records": can_cnt,
        "quarantined_records": quar_cnt,
        "external_actions_logged": ext_cnt,
        "open_security_anomalies": open_anom,
        "sse_active_connections": EVENT_BUS.active_connections,
        "database_backend": db_backend_info(DB_PATH),
    }


# --- Real-Time Permission-Filtered SSE Stream ---
@app.get("/api/events/stream")
async def events_stream(
    request: Request,
    once: bool = False,
    last_event_id: Optional[str] = Header(default=None, alias="Last-Event-ID"),
    user: dict = Depends(get_current_user),
):
    role = user["role"]
    last_id = int(last_event_id) if (last_event_id and last_event_id.isdigit()) else 0

    async def gen():
        yield f"event: connected\ndata: {json.dumps({'role': role, 'ts': now_s()})}\n\n"
        for missed in EVENT_BUS.replay_since(last_id, role):
            yield f"id: {missed['id']}\nevent: {missed['type']}\ndata: {json.dumps(missed, ensure_ascii=False)}\n\n"
        if once or _IS_VERCEL:
            return
        q = EVENT_BUS.subscribe(role)
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"id: {evt['id']}\nevent: {evt['type']}\ndata: {json.dumps(evt, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield f": heartbeat {now_s()}\n\n"
        finally:
            EVENT_BUS.unsubscribe(role, q)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# --- AI-Ready Permission-Filtered Read-Only Intelligence Query ---
@app.post("/api/ai/query")
def ai_intelligence_query(req: AiQueryIn, user: dict = Depends(require_permission("ai.query"))):
    with db() as conn:
        result = run_ai_intelligence_query(conn, user, req.question)
        log_audit(conn, user["username"], "AI_QUERY", "ai", "query",
                  {"blocked_injection": result["blocked_injection"], "sources": result["sources"]})
    return result


# --- Optional RFC 6238 TOTP MFA Endpoints ---
class MfaVerifyIn(BaseModel):
    totp_code: str = Field(..., min_length=6, max_length=12)


@app.post("/api/auth/mfa/setup")
def mfa_setup(user: dict = Depends(get_current_user)):
    secret = generate_totp_secret()
    with db() as conn:
        conn.execute("UPDATE users SET totp_secret = ?, mfa_enabled = 0 WHERE id = ?", (secret, user["id"]))
        log_audit(conn, user["username"], "MFA_SETUP_INIT", "user", user["id"], {})
    return {
        "secret": secret,
        "provisioning_uri": totp_provisioning_uri(user["username"], secret),
        "message": "امسح الرمز بتطبيق المصادقة ثم فعّل التحقق الثنائي",
    }


@app.post("/api/auth/mfa/enable")
def mfa_enable(req: MfaVerifyIn, user: dict = Depends(get_current_user)):
    with db() as conn:
        row = conn.execute("SELECT totp_secret FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not row["totp_secret"] or not verify_totp(row["totp_secret"], req.totp_code):
            raise HTTPException(status_code=400, detail="رمز التفعيل غير صحيح")
        conn.execute("UPDATE users SET mfa_enabled = 1 WHERE id = ?", (user["id"],))
        log_audit(conn, user["username"], "MFA_ENABLED", "user", user["id"], {})
    return {"mfa_enabled": True, "message": "تم تفعيل التحقق الثنائي (TOTP MFA)"}


@app.post("/api/auth/mfa/disable")
def mfa_disable(req: MfaVerifyIn, user: dict = Depends(get_current_user)):
    with db() as conn:
        row = conn.execute("SELECT totp_secret, mfa_enabled FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or row["mfa_enabled"] == 0 or not verify_totp(row["totp_secret"], req.totp_code):
            raise HTTPException(status_code=400, detail="رمز التحقق غير صحيح")
        conn.execute("UPDATE users SET mfa_enabled = 0, totp_secret = '' WHERE id = ?", (user["id"],))
        log_audit(conn, user["username"], "MFA_DISABLED", "user", user["id"], {})
    return {"mfa_enabled": False, "message": "تم تعطيل التحقق الثنائي"}


# --- Double-Entry General Ledger, Trial Balance, Fiscal Periods & Bank Reconciliation ---
class JournalLineIn(BaseModel):
    account_code: str = Field(..., min_length=2, max_length=16)
    debit: Decimal = Field(default=Decimal("0"), ge=0, allow_inf_nan=False)
    credit: Decimal = Field(default=Decimal("0"), ge=0, allow_inf_nan=False)
    memo: str = Field(default="", max_length=200)


class JournalEntryIn(BaseModel):
    entry_date: date
    currency: Currency = "USD"
    description: str = Field(..., min_length=3, max_length=300)
    lines: list[JournalLineIn] = Field(..., min_length=2)


class PeriodCloseIn(BaseModel):
    note: str = Field(default="", max_length=300)


class BankReconLineIn(BaseModel):
    reference: str = Field(default="", max_length=80)
    direction: PayDirection
    amount: Decimal = Field(..., gt=0, allow_inf_nan=False)


class BankReconIn(BaseModel):
    payment_account_id: int
    statement_date: date
    statement_closing_balance: Decimal = Field(..., allow_inf_nan=False)
    lines: list[BankReconLineIn] = Field(default_factory=list)


@app.get("/api/gl/accounts")
def list_gl_accounts(user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM gl_accounts ORDER BY code").fetchall()]
    return {"accounts": rows}


@app.get("/api/gl/currencies")
def list_currency_registry(user: dict = Depends(require_role("holding_ceo", "accountant"))):
    return {"functional_currency": FUNCTIONAL_CURRENCY, "currencies": list(CURRENCY_REGISTRY.values())}


@app.post("/api/gl/journal")
def create_manual_journal(req: JournalEntryIn, user: dict = Depends(require_role("holding_ceo"))):
    norm_lines = [
        {"account_code": ln.account_code, "debit_minor": to_minor(ln.debit), "credit_minor": to_minor(ln.credit), "memo": ln.memo}
        for ln in req.lines
    ]
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        je = post_journal_entry(
            conn, entry_date=req.entry_date.isoformat(), currency=req.currency,
            description=req.description, source_type="MANUAL", source_id=f"man-{uuid.uuid4().hex[:10]}",
            lines=norm_lines, actor=user["username"],
        )
        log_audit(conn, user["username"], "POST_GL_JOURNAL", "gl_journal", je["entry_id"],
                  {"entry_no": je["entry_no"], "currency": req.currency, "total_debit": je["total_debit"]})
    return je


@app.get("/api/gl/trial-balance")
def gl_trial_balance(
    currency: Optional[Currency] = None,
    period: Optional[str] = None,
    user: dict = Depends(require_role("holding_ceo", "accountant")),
):
    with db() as conn:
        return compute_trial_balance(conn, currency=currency, period=period)


@app.get("/api/gl/periods")
def list_gl_periods(user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM gl_fiscal_periods ORDER BY period DESC").fetchall()]
    return {"periods": rows}


@app.post("/api/gl/periods/{period}/close")
def close_gl_period(period: str, req: PeriodCloseIn, user: dict = Depends(require_role("holding_ceo"))):
    if len(period) != 7 or period[4] != "-":
        raise HTTPException(status_code=400, detail="صيغة الفترة يجب أن تكون YYYY-MM")
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO gl_fiscal_periods (period, status, closed_by, closed_at_utc, close_note)
               VALUES (?, 'CLOSED', ?, ?, ?)
               ON CONFLICT(period) DO UPDATE SET status='CLOSED', closed_by=excluded.closed_by,
                 closed_at_utc=excluded.closed_at_utc, close_note=excluded.close_note""",
            (period, user["username"], now_utc_iso(), req.note.strip()),
        )
        log_audit(conn, user["username"], "CLOSE_FISCAL_PERIOD", "gl_period", period, {"note": req.note.strip()})
    return {"period": period, "status": "CLOSED", "message": f"تم إغلاق الفترة المحاسبية {period}"}


@app.get("/api/gl/reconcile-check")
@app.get("/api/gl/reconciliation-report")
def gl_reconcile_check(user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        return reconcile_payments_to_gl(conn)


@app.post("/api/gl/reconciliations")
def create_bank_reconciliation(req: BankReconIn, user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        book_minor = account_balance_minor(conn, req.payment_account_id)
        res = run_bank_reconciliation(
            conn,
            payment_account_id=req.payment_account_id,
            statement_date=req.statement_date.isoformat(),
            statement_closing_minor=to_minor(req.statement_closing_balance),
            statement_lines=[ln.model_dump() for ln in req.lines],
            book_closing_minor=book_minor,
            actor=user["username"],
        )
        log_audit(conn, user["username"], "BANK_RECONCILIATION", "payment_account", req.payment_account_id,
                  {"reconciliation_id": res["reconciliation_id"], "status": res["status"], "discrepancy": res["discrepancy"]})
    return res


@app.get("/api/gl/reconciliations")
def list_bank_reconciliations(user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM gl_bank_reconciliations ORDER BY id DESC LIMIT 50").fetchall()]
    return {"reconciliations": rows}


# --- Financial Engine Hardening: 4-Balance Architecture, Policies, Holds, Transfers, Settlements & GL Reconstruction ---
class AccountPolicyPatchIn(BaseModel):
    allow_negative_balance: Optional[bool] = None
    overdraft_limit: Optional[Decimal] = Field(default=None, ge=0, allow_inf_nan=False)
    owner_scope: Optional[str] = Field(default=None, min_length=2, max_length=64)


class AccountReservationIn(BaseModel):
    amount: Decimal = Field(..., gt=0, allow_inf_nan=False)
    purpose: str = Field(..., min_length=3, max_length=80)
    reference_type: str = Field(default="", max_length=40)
    reference_id: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=300)


class AccountTransferIn(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: Decimal = Field(..., gt=0, allow_inf_nan=False)
    conversion_fee: Decimal = Field(default=Decimal("0"), ge=0, allow_inf_nan=False)
    memo: str = Field(default="", max_length=200)


class ObligationSettlementIn(BaseModel):
    obligation_type: Literal["DEAL", "TRIP"]
    obligation_id: int
    payment_account_id: int
    amount: Decimal = Field(..., gt=0, allow_inf_nan=False)
    fee: Decimal = Field(default=Decimal("0"), ge=0, allow_inf_nan=False)
    fx_diff: Decimal = Field(default=Decimal("0"), allow_inf_nan=False)
    notes: str = Field(default="", max_length=300)


class ReconstructBalancesIn(BaseModel):
    repair_projections: bool = False


@app.get("/api/accounts/{account_id}/balances")
def get_account_balances(account_id: int, user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        bal = compute_account_balances(conn, account_id)
        proj = conn.execute("SELECT * FROM account_balance_projections WHERE payment_account_id = ?", (account_id,)).fetchone()
    bal["projection_in_sync"] = bool(
        proj is not None
        and int(proj["ledger_balance_minor"]) == bal["ledger_balance_minor"]
        and int(proj["available_balance_minor"]) == bal["available_balance_minor"]
        and int(proj["reserved_balance_minor"]) == bal["reserved_balance_minor"]
    )
    return bal


@app.patch("/api/accounts/{account_id}/policy")
def update_account_policy(account_id: int, req: AccountPolicyPatchIn, user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        acct = lock_row_for_update(conn, "payment_accounts", "id = ?", (account_id,))
        if not acct:
            raise HTTPException(status_code=404, detail="الحساب غير موجود")
        allow_neg = int(acct["allow_negative_balance"]) if req.allow_negative_balance is None else (1 if req.allow_negative_balance else 0)
        if req.overdraft_limit is not None:
            _, od_minor = validate_monetary_amount(req.overdraft_limit, acct["currency"], allow_zero=True, reject_excess_precision=True)
        else:
            od_minor = int(acct["overdraft_limit_minor"] or 0)
        owner = req.owner_scope.strip() if req.owner_scope is not None else acct["owner_scope"]
        conn.execute(
            "UPDATE payment_accounts SET allow_negative_balance = ?, overdraft_limit_minor = ?, owner_scope = ? WHERE id = ?",
            (allow_neg, od_minor, owner, account_id),
        )
        log_audit(conn, user["username"], "UPDATE_ACCOUNT_POLICY", "account", account_id,
                  {"allow_negative_balance": bool(allow_neg), "overdraft_limit_minor": od_minor, "owner_scope": owner})
        bal = sync_account_projection(conn, account_id)
    return {"payment_account_id": account_id, "allow_negative_balance": bal["allow_negative_balance"],
            "overdraft_limit": bal["overdraft_limit"], "owner_scope": bal["owner_scope"], "message": "تم تحديث سياسة الحساب"}


@app.post("/api/accounts/{account_id}/reservations")
def place_account_reservation(account_id: int, req: AccountReservationIn, user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        res = create_account_reservation(
            conn, payment_account_id=account_id, amount_val=req.amount, purpose=req.purpose,
            actor=user["username"], reference_type=req.reference_type, reference_id=req.reference_id, note=req.note,
        )
        log_audit(conn, user["username"], "CREATE_RESERVATION", "account_reservation", res["reservation_id"],
                  {"account_id": account_id, "amount": res["amount"], "currency": res["currency"], "purpose": req.purpose})
    return res


@app.post("/api/accounts/reservations/{reservation_id}/release")
def release_reservation(reservation_id: int, req: DecisionIn, user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        res = resolve_account_reservation(conn, reservation_id=reservation_id, target_status="RELEASED", actor=user["username"], note=req.reason)
        log_audit(conn, user["username"], "RELEASE_RESERVATION", "account_reservation", reservation_id,
                  {"account_id": res["payment_account_id"], "note": req.reason})
    return res


@app.post("/api/accounts/transfer")
def account_transfer(
    req: AccountTransferIn,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_role("holding_ceo")),
):
    key = (idempotency_key or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="مفتاح التكرار (Idempotency-Key) مطلوب")
    payload_dict = {
        "from_account_id": req.from_account_id, "to_account_id": req.to_account_id,
        "amount": str(req.amount), "conversion_fee": str(req.conversion_fee), "memo": req.memo,
    }
    corr_id = getattr(request.state, "correlation_id", "")

    def _exec_transfer():
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            idem_state, idem_replay, _ = reserve_idempotency_key(
                conn, user_id=user["id"], actor_role=user["role"], endpoint="POST:/api/accounts/transfer",
                operation_type="ACCOUNT_TRANSFER", resource_scope=f"acct:{req.from_account_id}->{req.to_account_id}",
                idempotency_key=key, payload=payload_dict,
            )
            if idem_state == "REPLAY" and idem_replay is not None:
                return JSONResponse(status_code=idem_replay["status_code"], content=idem_replay["body"], headers={"X-Idempotent-Replay": "true"})
            rates_dec = load_rates_dec(conn)
            dst_row = conn.execute("SELECT currency FROM payment_accounts WHERE id = ?", (req.to_account_id,)).fetchone()
            fx_snap_id = latest_fx_snapshot_id(conn, dst_row["currency"]) if dst_row else None
            res = transfer_between_accounts(
                conn, from_account_id=req.from_account_id, to_account_id=req.to_account_id,
                amount_val=req.amount, rates_dec=rates_dec, actor=user["username"],
                entry_date=now_m()[:10], idempotency_key=key, conversion_fee_val=req.conversion_fee,
                fx_snapshot_id=fx_snap_id, memo=req.memo, correlation_id=corr_id,
            )
            log_audit(conn, user["username"], "ACCOUNT_TRANSFER", "account_transfer", res["transfer_ref"],
                      {"from": req.from_account_id, "to": req.to_account_id, "amount": res["source_amount"],
                       "src_cur": res["source_currency"], "dst_cur": res["destination_currency"], "gl_entries": res["gl_entries"]})
            complete_idempotency_key(conn, idempotency_key=key, status_code=200, response_body=res, result_resource_id=res["transfer_ref"])
            return res

    return run_with_deadlock_retry(_exec_transfer)


@app.post("/api/finance/settlements")
def create_settlement(
    req: ObligationSettlementIn,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(require_role("holding_ceo", "accountant")),
):
    key = (idempotency_key or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="مفتاح التكرار (Idempotency-Key) مطلوب للتسوية")
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rates_dec = load_rates_dec(conn)
        res = execute_obligation_settlement(
            conn, obligation_type=req.obligation_type, obligation_id=req.obligation_id,
            payment_account_id=req.payment_account_id, amount_val=req.amount, fee_val=req.fee,
            fx_diff_val=req.fx_diff, idempotency_key=key, entry_date=now_m()[:10],
            actor=user["username"], rates_dec=rates_dec, notes=req.notes,
        )
        if not res["idempotent_replay"]:
            log_audit(conn, user["username"], "EXECUTE_SETTLEMENT", "settlement", res["settlement_no"],
                      {"obligation": f"{req.obligation_type}:{req.obligation_id}", "settled": res["settled_amount"],
                       "remaining": res["remaining_obligation"], "status": res["settlement_status"]})
    return res


@app.get("/api/finance/settlements")
def list_settlements(user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM financial_settlements ORDER BY id DESC LIMIT 100").fetchall()]
    return {"settlements": rows}


@app.post("/api/gl/reconciliation-runs")
def execute_reconciliation_run(user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        res = run_persisted_reconciliation(conn, actor=user["username"])
        log_audit(conn, user["username"], "RUN_RECONCILIATION", "reconciliation_run", res["run_ref"],
                  {"status": res["status"], "discrepancies": res["discrepancy_count"]})
    return res


@app.get("/api/gl/reconciliation-runs")
def list_reconciliation_runs(user: dict = Depends(require_role("holding_ceo", "accountant"))):
    with db() as conn:
        runs = [dict(r) for r in conn.execute("SELECT * FROM reconciliation_runs ORDER BY id DESC LIMIT 50").fetchall()]
        discs = [dict(r) for r in conn.execute("SELECT * FROM reconciliation_discrepancies ORDER BY id DESC LIMIT 100").fetchall()]
    return {"runs": runs, "discrepancies": discs}


@app.post("/api/gl/reconstruct-balances")
def reconstruct_balances(req: ReconstructBalancesIn, user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        res = reconstruct_account_balances_from_gl(conn, repair_projections=req.repair_projections, actor=user["username"])
        log_audit(conn, user["username"], "RECONSTRUCT_BALANCES", "gl_projection", "all",
                  {"repair_projections": req.repair_projections, "drift_detected": res["drift_detected_count"],
                   "repaired": res["projections_repaired"]})
    return res


# --- Master Directive P0/P1: Hierarchical COA, Opening Balances, Official Financial Statements, FX Revaluation & Outbox Worker ---
class GlAccountCreateIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=16)
    name: str = Field(..., min_length=2, max_length=120)
    classification: Literal["ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"]
    normal_side: Literal["DEBIT", "CREDIT"]
    is_postable: bool = True
    parent_code: Optional[str] = Field(default=None, max_length=16)
    allowed_currency: Optional[str] = Field(default=None, max_length=3)


class OpeningBalanceLineIn(BaseModel):
    account_code: str = Field(..., min_length=2, max_length=16)
    payment_account_id: Optional[int] = None
    debit: Decimal = Field(default=Decimal("0"), ge=0, allow_inf_nan=False)
    credit: Decimal = Field(default=Decimal("0"), ge=0, allow_inf_nan=False)
    memo: str = Field(default="", max_length=200)


class OpeningBalanceIn(BaseModel):
    fiscal_year: str = Field(..., min_length=4, max_length=4)
    entry_date: date
    currency: Currency = "USD"
    document_ref: str = Field(..., min_length=3, max_length=120)
    lines: list[OpeningBalanceLineIn] = Field(..., min_length=2)


class FxRevalIn(BaseModel):
    period: str = Field(..., min_length=7, max_length=7)
    entry_date: date
    closing_rates: Optional[dict[str, Decimal]] = None


@app.post("/api/gl/accounts")
def create_coa_account(req: GlAccountCreateIn, user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        res = create_gl_account(
            conn, code=req.code, name=req.name, classification=req.classification,
            normal_side=req.normal_side, is_postable=req.is_postable,
            parent_code=req.parent_code, allowed_currency=req.allowed_currency,
        )
        log_audit(conn, user["username"], "CREATE_GL_ACCOUNT", "gl_account", res["code"], res)
    return res


@app.post("/api/gl/opening-balances")
def create_opening_balances(req: OpeningBalanceIn, user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rates_dec = load_rates_dec(conn)
        res = post_opening_balances(
            conn, fiscal_year=req.fiscal_year, entry_date=req.entry_date.isoformat(),
            currency=req.currency, lines=[ln.model_dump() for ln in req.lines],
            document_ref=req.document_ref, actor=user["username"], rates_dec=rates_dec,
        )
        log_audit(conn, user["username"], "POST_OPENING_BALANCES", "gl_journal", res["entry_id"],
                  {"fiscal_year": req.fiscal_year, "currency": req.currency, "document_ref": req.document_ref,
                   "entry_no": res["entry_no"], "total_debit": res["total_debit"]})
    return res


@app.get("/api/gl/financial-statements")
def get_financial_statements(
    period: Optional[str] = None,
    as_of_date: Optional[str] = None,
    user: dict = Depends(require_role("holding_ceo", "accountant")),
):
    with db() as conn:
        return compute_financial_statements(conn, period=period, as_of_date=as_of_date)


@app.post("/api/gl/fx-revaluation")
def execute_fx_revaluation(req: FxRevalIn, user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rates_dec = load_rates_dec(conn)
        if req.closing_rates:
            for k, v in req.closing_rates.items():
                rates_dec[k.strip().upper()] = D(v)
        res = run_fx_period_revaluation(
            conn, period=req.period, entry_date=req.entry_date.isoformat(),
            closing_rates=rates_dec, actor=user["username"],
        )
        log_audit(conn, user["username"], "FX_PERIOD_REVALUATION", "gl_period", req.period,
                  {"journal_posted": res["journal_posted"], "entry_no": res.get("entry_no"),
                   "net_fx_impact_usd": res["net_fx_impact_usd"]})
    return res


@app.get("/api/gl/outbox")
def list_financial_outbox(
    status: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
    user: dict = Depends(require_role("holding_ceo")),
):
    sql = "SELECT * FROM financial_outbox WHERE 1=1"
    args: list = []
    if status:
        sql += " AND status = ?"
        args.append(status.strip().upper())
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    return {"events": rows}


@app.post("/api/gl/outbox/process")
def run_outbox_worker_once(
    batch_size: int = Query(default=25, ge=1, le=100),
    user: dict = Depends(require_role("holding_ceo")),
):
    def _dispatch_to_bus(evt: dict):
        EVENT_BUS.publish(evt["event_type"], evt["payload"], {"holding_ceo", "accountant"})

    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        res = process_outbox_batch(conn, worker_id=f"api-worker:{user['username']}", handler=_dispatch_to_bus, batch_size=batch_size)
        log_audit(conn, user["username"], "PROCESS_OUTBOX", "financial_outbox", "batch",
                  {"claimed": res["claimed"], "dispatched": res["dispatched"], "dead_lettered": res["dead_lettered"]})
    return res


@app.post("/api/gl/outbox/{event_id}/replay")
def replay_outbox_event(event_id: str, user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        res = replay_dead_letter_outbox(conn, event_id=event_id, actor=user["username"])
        log_audit(conn, user["username"], "REPLAY_OUTBOX", "financial_outbox", event_id, res)
    return res


# --- Operational Observability & Latency Metrics ---
def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 2)


@app.get("/api/metrics")
def system_metrics(user: dict = Depends(require_role("holding_ceo"))):
    routes = {}
    for k, arr in METRICS_LATENCIES.items():
        routes[k] = {
            "count": len(arr),
            "errors": METRICS_ERRORS.get(k, 0),
            "p50_ms": _pct(arr, 50),
            "p95_ms": _pct(arr, 95),
            "p99_ms": _pct(arr, 99),
        }
    mem_mb = None
    cpu_pct = None
    try:
        import psutil
        proc = psutil.Process(os.getpid())
        mem_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
        cpu_pct = proc.cpu_percent(interval=0.0)
    except Exception:
        pass
    t_db0 = time.perf_counter()
    with db() as conn:
        conn.execute("SELECT 1").fetchone()
        db_ping_ms = round((time.perf_counter() - t_db0) * 1000.0, 2)
        open_anom = conn.execute("SELECT COUNT(*) FROM security_anomalies WHERE status = 'OPEN'").fetchone()[0]
        active_sess = conn.execute("SELECT COUNT(*) FROM user_sessions WHERE expires_at > ?", (time.time(),)).fetchone()[0]
        pending_outbox = conn.execute("SELECT COUNT(*) FROM financial_outbox WHERE status = 'PENDING'").fetchone()[0]
        stuck_idem = conn.execute(
            "SELECT COUNT(*) FROM idempotency_keys WHERE state = 'PROCESSING' AND lease_expires_at_utc < ?",
            (now_utc_iso(),),
        ).fetchone()[0]
        recon = reconcile_payments_to_gl(conn)
    return {
        "total_requests": METRICS_TOTAL_REQUESTS,
        "counters": dict(METRICS_COUNTERS),
        "routes": routes,
        "process_rss_mb": mem_mb,
        "process_cpu_pct": cpu_pct,
        "db_ping_ms": db_ping_ms,
        "active_sessions": active_sess,
        "sse_active_connections": EVENT_BUS.active_connections,
        "open_security_anomalies": open_anom,
        "pending_outbox_events": pending_outbox,
        "stuck_idempotency_keys": stuck_idem,
        "gl_reconciled": recon["ok"],
        "gl_discrepancies_count": recon["total_discrepancies"],
        "database_backend": db_backend_info(DB_PATH),
    }


# ==========================================
# 9. واجهة التحكم (Web UI — v5.0-ENTERPRISE)
# ==========================================
from ui_frontend import UI_HTML
from ui_i18n import I18N_ASSET_HASH, I18N_ASSET_JS, I18N_ASSET_PATH


_UI_ETAG = f'W/"arkanos-{APP_RELEASE}-{hashlib.sha256(UI_HTML.encode("utf-8")).hexdigest()[:12]}"'
_UI_CACHE_HEADERS = {
    "Cache-Control": "public, max-age=300, s-maxage=86400, stale-while-revalidate=604800",
    "ETag": _UI_ETAG,
    "Vary": "Accept-Encoding",
}
_I18N_ETAG = f'W/"i18n-{I18N_ASSET_HASH}"'
_IMMUTABLE_JS_HEADERS = {
    "Cache-Control": "public, max-age=31536000, immutable",
    "ETag": _I18N_ETAG,
    "Vary": "Accept-Encoding",
}


@app.get("/favicon.ico", include_in_schema=False)
def favicon_ico():
    return Response(status_code=204, headers={"Cache-Control": "public, max-age=86400"})


@app.get(I18N_ASSET_PATH, include_in_schema=False)
def i18n_asset(request: Request):
    if request.headers.get("if-none-match") == _I18N_ETAG:
        return Response(status_code=304, headers=_IMMUTABLE_JS_HEADERS)
    return Response(content=I18N_ASSET_JS, media_type="application/javascript; charset=utf-8", headers=_IMMUTABLE_JS_HEADERS)


@app.head("/")
def home_head():
    return Response(status_code=200, media_type="text/html; charset=utf-8", headers=_UI_CACHE_HEADERS)


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    if request.headers.get("if-none-match") == _UI_ETAG:
        return Response(status_code=304, headers=_UI_CACHE_HEADERS)
    return HTMLResponse(content=UI_HTML, headers=_UI_CACHE_HEADERS)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
