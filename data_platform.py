"""
ARKANOS ENERGY OS — Enterprise Data Platform & Real-Time Intelligence Engine

Implements:
- Immutable Exchange-Rate Snapshots (fx_snapshots) with source, type, freshness & verification
- Centralized Data Source Registry (data_sources) with health, reliability, licensing & quotas
- Raw Evidence Archive (raw_ingestions) with SHA-256 content hashing & full provenance
- Event Lifecycle Engine (data_events) with deduplication, retries, dead-letter & replay
- Data Validation & Quarantine Engine (quarantined_records)
- Live Freshness & Staleness Evaluation (FRESH / RECENTLY_UPDATED / DELAYED / STALE / EXPIRED)
- Multi-Source Reconciliation & Conflict Resolution Engine (reconciliation_decisions)
- Outbound External Actions Audit Log (external_actions_log)
- Real-Time In-Process Event Bus for Permission-Filtered Server-Sent Events (SSE)
- AI-Ready Permission-Filtered, Provenance-Backed Read-Only Intelligence Query Engine
"""

import asyncio
import hashlib
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from fastapi import HTTPException

from db_layer import db_bool, is_pg_conn
from security_engine import sanitize_untrusted_text, validate_outbound_url

SUPPORTED_CURRENCIES = {"USD", "SAR", "AED", "SDG"}
VALID_SOURCE_CATEGORIES = {
    "ENERGY_MARKET", "FX_FINANCIAL", "MARITIME_AIS", "PORTS_LOGISTICS",
    "SUPPLIER_INTEL", "NEWS_GEO", "WEATHER", "INTERNAL_OPERATIONAL",
}
VALID_SOURCE_STATUSES = {
    "ACTIVE", "DEGRADED", "UNAVAILABLE", "EXPIRED", "DISABLED", "PENDING_VERIFICATION",
}
SOURCE_PRIORITY = {
    "OFFICIAL_BENCHMARK": 3,
    "VERIFIED_API": 2,
    "SOURCE_REPORTED": 1,
    "INDICATIVE": 0,
    "UNVERIFIED": 0,
}

# Configurable freshness thresholds (seconds) per category
DEFAULT_FRESHNESS_TTL: dict[str, int] = {
    "FX_FINANCIAL": 3600,        # 1 hour
    "ENERGY_MARKET": 14400,      # 4 hours
    "MARITIME_AIS": 1800,        # 30 min
    "PORTS_LOGISTICS": 21600,    # 6 hours
    "WEATHER": 3600,             # 1 hour
    "NEWS_GEO": 7200,            # 2 hours
    "SUPPLIER_INTEL": 86400,     # 24 hours
    "INTERNAL_OPERATIONAL": 300, # 5 min
}


def _now_s() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_json(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


# =====================================================================
# 1. Real-Time Event Bus (Permission-Filtered SSE)
# =====================================================================
class LiveEventBus:
    """In-process pub/sub broker for Server-Sent Events (SSE) with role filtering."""

    def __init__(self):
        self._subscribers: list[tuple[str, asyncio.Queue]] = []
        self._recent: list[dict] = []
        self._seq = 0

    def publish(self, event_type: str, data: dict, allowed_roles: set[str]):
        self._seq += 1
        evt = {
            "id": self._seq,
            "type": event_type,
            "timestamp": _now_s(),
            "allowed_roles": sorted(allowed_roles),
            "data": data,
        }
        self._recent.append(evt)
        if len(self._recent) > 100:
            self._recent = self._recent[-100:]
        for role, q in list(self._subscribers):
            if role in allowed_roles:
                try:
                    q.put_nowait(evt)
                except asyncio.QueueFull:
                    pass
        return evt

    def subscribe(self, role: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=50)
        self._subscribers.append((role, q))
        return q

    def unsubscribe(self, role: str, q: asyncio.Queue):
        try:
            self._subscribers.remove((role, q))
        except ValueError:
            pass

    def replay_since(self, last_event_id: int, role: str) -> list[dict]:
        return [e for e in self._recent if e["id"] > last_event_id and role in e["allowed_roles"]]

    @property
    def active_connections(self) -> int:
        return len(self._subscribers)


EVENT_BUS = LiveEventBus()


# =====================================================================
# 2. Schema Setup & Honest Default Source Catalog
# =====================================================================
def ensure_data_platform_schema(conn):
    c = conn.cursor()

    if not is_pg_conn(conn):
        _ensure_sqlite_data_platform_ddl(c)
    _seed_data_platform_defaults(c)


def _ensure_sqlite_data_platform_ddl(c):
    # Add fx_snapshot_id column to payments if missing
    pcols = {r[1] for r in c.execute("PRAGMA table_info(payments)").fetchall()}
    if "fx_snapshot_id" not in pcols:
        c.execute("ALTER TABLE payments ADD COLUMN fx_snapshot_id INTEGER")

    c.execute("""CREATE TABLE IF NOT EXISTS fx_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        base_currency TEXT NOT NULL DEFAULT 'USD',
        quote_currency TEXT NOT NULL CHECK(quote_currency IN ('USD', 'SAR', 'AED', 'SDG')),
        exchange_rate TEXT NOT NULL,
        source_provider TEXT NOT NULL,
        source_reference TEXT NOT NULL DEFAULT '',
        retrieved_at TEXT NOT NULL,
        effective_at TEXT NOT NULL,
        rate_type TEXT NOT NULL CHECK(rate_type IN ('OFFICIAL_PEG', 'MANUAL_OVERRIDE', 'EXTERNAL_INDICATIVE', 'COMMERCIAL_QUOTE')),
        freshness_status TEXT NOT NULL DEFAULT 'FRESH',
        verification_status TEXT NOT NULL DEFAULT 'VERIFIED',
        created_by TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT ''
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_fx_snapshots_quote ON fx_snapshots(quote_currency, id DESC)")

    c.execute("""CREATE TABLE IF NOT EXISTS data_sources (
        source_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        provider TEXT NOT NULL,
        category TEXT NOT NULL,
        base_url TEXT NOT NULL DEFAULT '',
        endpoint TEXT NOT NULL DEFAULT '',
        access_method TEXT NOT NULL,
        auth_method TEXT NOT NULL DEFAULT 'NONE',
        data_types_json TEXT NOT NULL DEFAULT '[]',
        geo_coverage TEXT NOT NULL DEFAULT 'GLOBAL',
        expected_interval_sec INTEGER NOT NULL DEFAULT 3600,
        observed_interval_sec INTEGER,
        last_success_at TEXT,
        last_failure_at TEXT,
        source_published_at TEXT,
        latency_ms INTEGER,
        reliability_score REAL NOT NULL DEFAULT 0.50 CHECK(reliability_score >= 0 AND reliability_score <= 1),
        verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
        licensing TEXT NOT NULL DEFAULT '',
        quota_limit INTEGER NOT NULL DEFAULT 0,
        quota_used INTEGER NOT NULL DEFAULT 0,
        cost_tier TEXT NOT NULL DEFAULT 'FREE',
        status TEXT NOT NULL DEFAULT 'PENDING_VERIFICATION',
        fallback_source_id TEXT,
        upstream_origin TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""")
    dscols = {r[1] for r in c.execute("PRAGMA table_info(data_sources)").fetchall()}
    if "upstream_origin" not in dscols:
        c.execute("ALTER TABLE data_sources ADD COLUMN upstream_origin TEXT NOT NULL DEFAULT ''")

    c.execute("""CREATE TABLE IF NOT EXISTS raw_ingestions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_id TEXT NOT NULL,
        external_record_id TEXT NOT NULL DEFAULT '',
        source_url TEXT NOT NULL DEFAULT '',
        retrieval_method TEXT NOT NULL,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        published_at TEXT,
        event_time TEXT,
        retrieved_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        raw_payload_json TEXT NOT NULL,
        FOREIGN KEY (source_id) REFERENCES data_sources(source_id) ON DELETE RESTRICT
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_raw_source_hash ON raw_ingestions(source_id, content_hash)")

    c.execute("""CREATE TABLE IF NOT EXISTS data_events (
        event_id TEXT PRIMARY KEY,
        event_type TEXT NOT NULL,
        source_id TEXT NOT NULL,
        correlation_id TEXT NOT NULL DEFAULT '',
        schema_version TEXT NOT NULL DEFAULT '1.0',
        idempotency_key TEXT UNIQUE,
        status TEXT NOT NULL,
        retry_count INTEGER NOT NULL DEFAULT 0,
        error_message TEXT NOT NULL DEFAULT '',
        event_time TEXT,
        ingested_at TEXT NOT NULL,
        processed_at TEXT,
        payload_json TEXT NOT NULL
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_data_events_status ON data_events(status, ingested_at)")

    c.execute("""CREATE TABLE IF NOT EXISTS quarantined_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        raw_ingestion_id INTEGER,
        source_id TEXT NOT NULL,
        validation_rule TEXT NOT NULL,
        error_category TEXT NOT NULL,
        error_description TEXT NOT NULL,
        raw_payload_json TEXT NOT NULL,
        processing_status TEXT NOT NULL DEFAULT 'QUARANTINED',
        detected_at TEXT NOT NULL
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS canonical_market_data (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        raw_ingestion_id INTEGER,
        source_id TEXT NOT NULL,
        metric_key TEXT NOT NULL,
        category TEXT NOT NULL,
        numeric_value TEXT,
        text_value TEXT NOT NULL DEFAULT '',
        unit TEXT NOT NULL DEFAULT '',
        currency TEXT NOT NULL DEFAULT '',
        quality_state TEXT NOT NULL CHECK(quality_state IN ('VALID', 'VALID_WITH_WARNINGS', 'SUSPECT', 'INVALID', 'UNVERIFIED')),
        verification_status TEXT NOT NULL DEFAULT 'SOURCE_REPORTED',
        data_version INTEGER NOT NULL DEFAULT 1,
        published_at TEXT,
        event_time TEXT,
        effective_at TEXT,
        ingested_at TEXT NOT NULL,
        ingested_at_utc TEXT NOT NULL DEFAULT '',
        processed_at_utc TEXT NOT NULL DEFAULT '',
        freshness_ttl_sec INTEGER NOT NULL DEFAULT 3600,
        transformation_history_json TEXT NOT NULL DEFAULT '[]',
        content_hash TEXT NOT NULL,
        FOREIGN KEY (source_id) REFERENCES data_sources(source_id) ON DELETE RESTRICT
    )""")
    cmcols = {r[1] for r in c.execute("PRAGMA table_info(canonical_market_data)").fetchall()}
    for col, ddl in (("effective_at", "TEXT"), ("ingested_at_utc", "TEXT NOT NULL DEFAULT ''"), ("processed_at_utc", "TEXT NOT NULL DEFAULT ''")):
        if col not in cmcols:
            c.execute(f"ALTER TABLE canonical_market_data ADD COLUMN {col} {ddl}")
    c.execute("CREATE INDEX IF NOT EXISTS ix_canonical_metric ON canonical_market_data(metric_key, id DESC)")

    c.execute("""CREATE TABLE IF NOT EXISTS reconciliation_decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        metric_key TEXT NOT NULL,
        selected_record_id INTEGER,
        selected_source_id TEXT NOT NULL,
        selected_value TEXT NOT NULL,
        policy_applied TEXT NOT NULL,
        spread_pct REAL NOT NULL DEFAULT 0.0,
        requires_manual_review INTEGER NOT NULL DEFAULT 0,
        alternatives_json TEXT NOT NULL,
        reason TEXT NOT NULL,
        decided_at TEXT NOT NULL
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS external_actions_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor TEXT NOT NULL,
        destination TEXT NOT NULL,
        action TEXT NOT NULL,
        payload_hash TEXT NOT NULL,
        status TEXT NOT NULL,
        response_ref TEXT NOT NULL DEFAULT '',
        retry_count INTEGER NOT NULL DEFAULT 0,
        auth_context TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""")


def _seed_data_platform_defaults(c):
    # Seed baseline immutable fx_snapshots for initial fx_rates if empty
    if not c.execute("SELECT 1 FROM fx_snapshots LIMIT 1").fetchone():
        ts = _now_s()
        for r in c.execute("SELECT currency, per_usd, updated_at, updated_by FROM fx_rates").fetchall():
            rate_type = "OFFICIAL_PEG" if r["currency"] in ("USD", "SAR", "AED") else "MANUAL_OVERRIDE"
            c.execute(
                """INSERT INTO fx_snapshots
                   (base_currency, quote_currency, exchange_rate, source_provider, source_reference,
                    retrieved_at, effective_at, rate_type, freshness_status, verification_status, created_by, reason)
                   VALUES ('USD', ?, ?, 'ARKANOS_TREASURY', 'initial_seed', ?, ?, ?, 'FRESH', 'VERIFIED', ?, 'Initial baseline rate')""",
                (r["currency"], str(Decimal(str(r["per_usd"])).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)),
                 ts, r["updated_at"], rate_type, r["updated_by"]),
            )

    # Seed honest Data Source Registry (external sources explicitly marked PENDING_VERIFICATION until configured!)
    ts = _now_s()
    default_sources = [
        ("INTERNAL_TREASURY_FX", "ARKANOS Treasury FX Desk", "ARKANOS HOLDING", "FX_FINANCIAL",
         "", "", "MANUAL", "RBAC_CEO", '["USD","SAR","AED","SDG"]', "MENA/SUDAN", 86400, 0.95,
         "OFFICIAL_BENCHMARK", "Internal Authoritative", 0, "INTERNAL", "ACTIVE", None),
        ("EIA_PETROLEUM_API", "U.S. EIA Open Data — Petroleum Spot Prices", "U.S. EIA", "ENERGY_MARKET",
         "https://api.eia.gov", "/v2/petroleum/pri/spt/data/", "POLLING", "API_KEY", '["BRENT","WTI","DIESEL_ULSD"]',
         "GLOBAL", 86400, 0.95, "OFFICIAL_BENCHMARK", "Public Domain (EIA API Key Required)", 5000, "FREE",
         "PENDING_VERIFICATION", "WORLD_BANK_COMMODITIES"),
        ("WORLD_BANK_COMMODITIES", "World Bank Pink Sheet Commodities", "World Bank", "ENERGY_MARKET",
         "https://api.worldbank.org", "/v2/sources/2", "POLLING", "NONE", '["CRUDE_AVG","BRENT","DIESEL"]',
         "GLOBAL", 2592000, 0.90, "OFFICIAL_BENCHMARK", "CC-BY-4.0 (Monthly)", 1000, "FREE",
         "PENDING_VERIFICATION", None),
        ("EXCHANGE_RATE_INDICATIVE", "Indicative FX Feed (Non-Executable)", "External FX Provider", "FX_FINANCIAL",
         "https://open.er-api.com", "/v6/latest/USD", "POLLING", "API_KEY_OR_FREE", '["USD","SAR","AED","SDG"]',
         "GLOBAL", 3600, 0.70, "INDICATIVE", "Indicative only — not executable commercial rate", 1500, "FREEMIUM",
         "PENDING_VERIFICATION", "INTERNAL_TREASURY_FX"),
        ("MARITIME_AIS_COMMERCIAL", "Commercial Maritime AIS Feed", "Licensed AIS Provider", "MARITIME_AIS",
         "https://api.marinetraffic.com", "/api/exportvessel", "POLLING", "API_KEY", '["VESSEL_POS","PORT_CALLS"]',
         "RED_SEA_PORT_SUDAN", 1800, 0.85, "VERIFIED_API", "Commercial License Required", 1000, "PAID",
         "DISABLED", None),
        ("OPEN_METEO_PORT_WEATHER", "Open-Meteo Marine & Port Weather", "Open-Meteo", "WEATHER",
         "https://marine-api.open-meteo.com", "/v1/marine", "POLLING", "NONE", '["WAVE_HEIGHT","WIND","STORM_WARN"]',
         "PORT_SUDAN_RED_SEA", 3600, 0.80, "SOURCE_REPORTED", "CC-BY-4.0 (Non-commercial / Paid commercial)", 10000, "FREEMIUM",
         "PENDING_VERIFICATION", None),
    ]
    for src in default_sources:
        c.execute(
            """INSERT OR IGNORE INTO data_sources
               (source_id, name, provider, category, base_url, endpoint, access_method, auth_method,
                data_types_json, geo_coverage, expected_interval_sec, reliability_score, verification_status,
                licensing, quota_limit, cost_tier, status, fallback_source_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (*src, ts),
        )


# =====================================================================
# 3. Immutable FX Snapshots
# =====================================================================
def record_fx_snapshot(
    conn,
    *,
    quote_currency: str,
    rate_dec: Decimal,
    source_provider: str,
    source_reference: str,
    rate_type: str,
    created_by: str,
    reason: str = "",
    effective_at: Optional[str] = None,
    verification_status: str = "VERIFIED",
) -> int:
    ts = _now_s()
    c = conn.execute(
        """INSERT INTO fx_snapshots
           (base_currency, quote_currency, exchange_rate, source_provider, source_reference,
            retrieved_at, effective_at, rate_type, freshness_status, verification_status, created_by, reason)
           VALUES ('USD', ?, ?, ?, ?, ?, ?, ?, 'FRESH', ?, ?, ?)""",
        (
            quote_currency,
            str(rate_dec.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)),
            source_provider,
            source_reference,
            ts,
            effective_at or ts,
            rate_type,
            verification_status,
            created_by,
            reason,
        ),
    )
    return c.lastrowid


def latest_fx_snapshot_id(conn, quote_currency: str) -> Optional[int]:
    row = conn.execute(
        "SELECT id FROM fx_snapshots WHERE quote_currency = ? ORDER BY id DESC LIMIT 1",
        (quote_currency,),
    ).fetchone()
    return row["id"] if row else None


# =====================================================================
# 4. Freshness & Staleness Evaluation
# =====================================================================
def compute_freshness(timestamp_str: Optional[str], ttl_sec: int, verified: bool = True) -> dict:
    if not verified:
        return {"freshness_state": "UNVERIFIED", "age_sec": None, "is_stale": True}
    if not timestamp_str:
        return {"freshness_state": "UNAVAILABLE", "age_sec": None, "is_stale": True}
    ts = None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            ts = datetime.strptime(timestamp_str[:19], fmt)
            break
        except ValueError:
            continue
    if ts is None:
        return {"freshness_state": "UNVERIFIED", "age_sec": None, "is_stale": True}
    age = max(0, int((datetime.now() - ts).total_seconds()))
    if age <= ttl_sec * 0.25:
        state = "FRESH"
    elif age <= ttl_sec:
        state = "RECENTLY_UPDATED"
    elif age <= ttl_sec * 2:
        state = "DELAYED"
    elif age <= ttl_sec * 6:
        state = "STALE"
    else:
        state = "EXPIRED"
    return {"freshness_state": state, "age_sec": age, "is_stale": state in ("DELAYED", "STALE", "EXPIRED", "UNAVAILABLE", "UNVERIFIED")}


# =====================================================================
# 5. Ingestion, Validation, Quarantine, Provenance & Reconciliation
# =====================================================================
def ingest_external_record(
    conn,
    *,
    source_id: str,
    metric_key: str,
    numeric_value: Optional[float],
    text_value: str,
    unit: str,
    currency: str,
    external_record_id: str,
    source_url: str,
    published_at: Optional[str],
    event_time: Optional[str],
    raw_payload: dict,
    correlation_id: str = "",
    idempotency_key: Optional[str] = None,
) -> dict:
    """Controlled lifecycle: RECEIVED -> VALIDATED -> DEDUPLICATED -> NORMALIZED -> STORED -> RECONCILED."""
    src = conn.execute("SELECT * FROM data_sources WHERE source_id = ?", (source_id,)).fetchone()
    if not src:
        raise HTTPException(status_code=404, detail=f"المصدر غير مسجل في سجل المصادر: {source_id}")
    if src["status"] == "DISABLED":
        raise HTTPException(status_code=400, detail=f"المصدر معطّل حالياً: {source_id}")
    if source_url:
        validate_outbound_url(source_url)

    ts = _now_s()
    event_id = f"evt-{uuid.uuid4().hex[:16]}"
    content_hash = _sha256_json({
        "source_id": source_id, "metric_key": metric_key, "numeric_value": numeric_value,
        "text_value": text_value, "unit": unit, "currency": currency,
        "external_record_id": external_record_id, "published_at": published_at,
    })

    # Idempotency / duplicate event check
    if idempotency_key:
        prev_ev = conn.execute("SELECT event_id, status FROM data_events WHERE idempotency_key = ?", (idempotency_key,)).fetchone()
        if prev_ev:
            return {"event_id": prev_ev["event_id"], "status": "DEDUPLICATED", "duplicate": True}

    dup_raw = conn.execute(
        "SELECT id FROM raw_ingestions WHERE source_id = ? AND content_hash = ? LIMIT 1",
        (source_id, content_hash),
    ).fetchone()
    if dup_raw:
        conn.execute(
            """INSERT INTO data_events (event_id, event_type, source_id, correlation_id, idempotency_key,
               status, event_time, ingested_at, processed_at, payload_json)
               VALUES (?, 'market.duplicate', ?, ?, ?, 'DEDUPLICATED', ?, ?, ?, ?)""",
            (event_id, source_id, correlation_id, idempotency_key, event_time or ts, ts, ts, json.dumps(raw_payload)),
        )
        return {"event_id": event_id, "status": "DEDUPLICATED", "duplicate": True, "raw_ingestion_id": dup_raw["id"]}

    # Store immutable raw evidence FIRST (never silently discard!)
    r_cur = conn.execute(
        """INSERT INTO raw_ingestions
           (source_id, external_record_id, source_url, retrieval_method, schema_version,
            published_at, event_time, retrieved_at, content_hash, raw_payload_json)
           VALUES (?, ?, ?, ?, '1.0', ?, ?, ?, ?, ?)""",
        (source_id, external_record_id, source_url, src["access_method"],
         published_at, event_time or ts, ts, content_hash, json.dumps(raw_payload, ensure_ascii=False)),
    )
    raw_id = r_cur.lastrowid

    # Data Quality Validation
    validation_errors: list[tuple[str, str, str]] = []
    warnings: list[str] = []
    clean_text, injection_flagged = sanitize_untrusted_text(text_value)
    if injection_flagged:
        warnings.append("UNTRUSTED_DIRECTIVE_SANITIZED")

    val_dec: Optional[Decimal] = None
    if numeric_value is not None:
        try:
            val_dec = Decimal(str(numeric_value))
            if not val_dec.is_finite() or val_dec <= 0:
                validation_errors.append(("POSITIVE_RANGE", "RANGE_ERROR", f"Numeric value must be finite & > 0 (got {numeric_value})"))
        except (InvalidOperation, ValueError):
            validation_errors.append(("NUMERIC_TYPE", "TYPE_ERROR", f"Invalid numeric value: {numeric_value}"))
    elif not clean_text.strip():
        validation_errors.append(("NON_EMPTY_VALUE", "NULL_ERROR", "Either numeric_value or text_value is required"))

    if currency and currency.upper() not in SUPPORTED_CURRENCIES:
        validation_errors.append(("SUPPORTED_CURRENCY", "DOMAIN_ERROR", f"Unsupported currency: {currency}"))

    if not metric_key or len(metric_key.strip()) < 2:
        validation_errors.append(("METRIC_KEY_REQUIRED", "SCHEMA_ERROR", "metric_key is required"))

    # Quarantine invalid records (never silently contaminate canonical tables!)
    if validation_errors:
        rule, err_cat, err_desc = validation_errors[0]
        q_cur = conn.execute(
            """INSERT INTO quarantined_records
               (raw_ingestion_id, source_id, validation_rule, error_category, error_description,
                raw_payload_json, processing_status, detected_at)
               VALUES (?, ?, ?, ?, ?, ?, 'QUARANTINED', ?)""",
            (raw_id, source_id, rule, err_cat, err_desc, json.dumps(raw_payload, ensure_ascii=False), ts),
        )
        conn.execute(
            """INSERT INTO data_events (event_id, event_type, source_id, correlation_id, idempotency_key,
               status, retry_count, error_message, event_time, ingested_at, processed_at, payload_json)
               VALUES (?, 'market.quarantined', ?, ?, ?, 'DEAD_LETTER', 1, ?, ?, ?, ?, ?)""",
            (event_id, source_id, correlation_id, idempotency_key, err_desc, event_time or ts, ts, ts, json.dumps(raw_payload)),
        )
        conn.execute("UPDATE data_sources SET last_failure_at = ? WHERE source_id = ?", (ts, source_id))
        return {
            "event_id": event_id,
            "status": "QUARANTINED",
            "quarantine_id": q_cur.lastrowid,
            "raw_ingestion_id": raw_id,
            "validation_rule": rule,
            "error": err_desc,
        }

    # Check historical outlier warning (>50% jump vs latest canonical value from same source)
    quality_state = "VALID_WITH_WARNINGS" if warnings else "VALID"
    transformations = [
        {"step": "normalize_currency", "value": currency.upper() if currency else ""},
        {"step": "sanitize_text", "flagged": injection_flagged},
    ]
    if val_dec is not None:
        prev_c = conn.execute(
            "SELECT numeric_value FROM canonical_market_data WHERE metric_key = ? AND source_id = ? ORDER BY id DESC LIMIT 1",
            (metric_key.strip().upper(), source_id),
        ).fetchone()
        if prev_c and prev_c["numeric_value"]:
            prev_d = Decimal(prev_c["numeric_value"])
            if prev_d > 0 and abs(val_dec - prev_d) / prev_d > Decimal("0.50"):
                quality_state = "SUSPECT"
                warnings.append("OUTLIER_GT_50_PCT")
                transformations.append({"step": "outlier_check", "previous": str(prev_d), "flagged": True})

    # Determine version increment & freshness TTL
    prev_ver = conn.execute(
        "SELECT COALESCE(MAX(data_version), 0) FROM canonical_market_data WHERE metric_key = ? AND source_id = ?",
        (metric_key.strip().upper(), source_id),
    ).fetchone()[0]
    ttl = src["expected_interval_sec"] or DEFAULT_FRESHNESS_TTL.get(src["category"], 3600)

    utc_now = _now_utc_iso()
    c_cur = conn.execute(
        """INSERT INTO canonical_market_data
           (raw_ingestion_id, source_id, metric_key, category, numeric_value, text_value, unit, currency,
            quality_state, verification_status, data_version, published_at, event_time, effective_at,
            ingested_at, ingested_at_utc, processed_at_utc, freshness_ttl_sec, transformation_history_json, content_hash)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            raw_id, source_id, metric_key.strip().upper(), src["category"],
            str(val_dec.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)) if val_dec is not None else None,
            clean_text.strip(), unit.strip(), currency.upper() if currency else "",
            quality_state, src["verification_status"], prev_ver + 1,
            published_at or ts, event_time or ts, published_at or event_time or ts,
            ts, utc_now, utc_now, ttl,
            json.dumps(transformations, ensure_ascii=False), content_hash,
        ),
    )
    rec_id = c_cur.lastrowid

    # Update source health & quota
    conn.execute(
        """UPDATE data_sources
           SET last_success_at = ?, source_published_at = ?, quota_used = quota_used + 1,
               status = CASE WHEN status = 'PENDING_VERIFICATION' THEN 'ACTIVE' ELSE status END
           WHERE source_id = ?""",
        (ts, published_at or ts, source_id),
    )

    conn.execute(
        """INSERT INTO data_events (event_id, event_type, source_id, correlation_id, idempotency_key,
           status, event_time, ingested_at, processed_at, payload_json)
           VALUES (?, 'market.ingested', ?, ?, ?, 'DISTRIBUTED', ?, ?, ?, ?)""",
        (event_id, source_id, correlation_id, idempotency_key, event_time or ts, ts, ts, json.dumps(raw_payload)),
    )

    # Trigger Multi-Source Reconciliation if numeric_value exists
    reconciliation = None
    if val_dec is not None:
        reconciliation = reconcile_metric(conn, metric_key.strip().upper())

    EVENT_BUS.publish(
        "market.ingested",
        {"record_id": rec_id, "metric_key": metric_key.strip().upper(), "source_id": source_id,
         "value": str(val_dec) if val_dec is not None else clean_text, "quality_state": quality_state},
        {"holding_ceo", "accountant", "broker", "dispatcher"},
    )
    return {
        "event_id": event_id,
        "status": "DISTRIBUTED",
        "record_id": rec_id,
        "raw_ingestion_id": raw_id,
        "quality_state": quality_state,
        "warnings": warnings,
        "reconciliation": reconciliation,
    }


def reconcile_metric(conn, metric_key: str) -> Optional[dict]:
    """Compare latest valid records across distinct sources and select authoritative value via explicit policy."""
    rows = conn.execute(
        """SELECT c.*, s.reliability_score, s.verification_status AS src_verif, s.upstream_origin
           FROM canonical_market_data c
           JOIN data_sources s ON s.source_id = c.source_id
           WHERE c.metric_key = ? AND c.numeric_value IS NOT NULL AND c.quality_state != 'INVALID'
           ORDER BY c.id DESC""",
        (metric_key,),
    ).fetchall()
    # Keep latest record per distinct source
    by_source: dict[str, dict] = {}
    for r in rows:
        if r["source_id"] not in by_source:
            by_source[r["source_id"]] = dict(r)
    if len(by_source) < 2:
        return None

    candidates = list(by_source.values())
    # Section 5.2: Detect non-independent providers redistributing the same upstream origin
    origins = {(c.get("upstream_origin") or c["source_id"]).strip().upper() for c in candidates}
    independent_origins_count = len(origins)
    non_independent_warning = independent_origins_count < len(candidates)

    # Explicit policy: highest source verification tier -> highest reliability_score -> most recent published_at
    # Never blindly average conflicting sources!
    def rank_key(item: dict):
        tier = SOURCE_PRIORITY.get(item["src_verif"], 0)
        suspect_penalty = 0 if item["quality_state"] == "SUSPECT" else 1
        return (suspect_penalty, tier, float(item["reliability_score"]), item["published_at"] or "")

    candidates.sort(key=rank_key, reverse=True)
    winner = candidates[0]
    vals = [Decimal(c["numeric_value"]) for c in candidates]
    lo, hi = min(vals), max(vals)
    spread_pct = float(((hi - lo) / lo * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if lo > 0 else 0.0
    needs_review = spread_pct > 2.0  # >2% discrepancy flags manual review

    alts = [
        {"record_id": c["id"], "source_id": c["source_id"], "value": c["numeric_value"],
         "reliability": c["reliability_score"], "verification": c["src_verif"], "quality": c["quality_state"],
         "upstream_origin": c.get("upstream_origin") or c["source_id"]}
        for c in candidates[1:]
    ]
    reason = (
        f"Selected {winner['source_id']} ({winner['src_verif']}, reliability={winner['reliability_score']}) "
        f"over {len(alts)} alternative source(s); spread={spread_pct}%"
        + (" [NON_INDEPENDENT_UPSTREAM_WARNING]" if non_independent_warning else "")
    )
    c = conn.execute(
        """INSERT INTO reconciliation_decisions
           (metric_key, selected_record_id, selected_source_id, selected_value, policy_applied,
            spread_pct, requires_manual_review, alternatives_json, reason, decided_at)
           VALUES (?, ?, ?, ?, 'PRIORITY_VERIFICATION_THEN_RELIABILITY', ?, ?, ?, ?, ?)""",
        (metric_key, winner["id"], winner["source_id"], winner["numeric_value"],
         spread_pct, db_bool(conn, needs_review), json.dumps(alts, ensure_ascii=False), reason, _now_s()),
    )
    return {
        "decision_id": c.lastrowid,
        "metric_key": metric_key,
        "selected_source_id": winner["source_id"],
        "selected_value": winner["numeric_value"],
        "spread_pct": spread_pct,
        "requires_manual_review": needs_review,
        "independent_origins_count": independent_origins_count,
        "non_independent_warning": non_independent_warning,
        "alternatives": alts,
    }


def log_external_action(
    conn,
    *,
    actor: str,
    destination: str,
    action: str,
    payload: Any,
    status: str,
    response_ref: str = "",
    retry_count: int = 0,
    auth_context: str = "",
):
    conn.execute(
        """INSERT INTO external_actions_log
           (actor, destination, action, payload_hash, status, response_ref, retry_count, auth_context, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (actor, destination, action, _sha256_json(payload), status, response_ref[:200], retry_count, auth_context, _now_s()),
    )


# =====================================================================
# 6. AI-Ready Permission-Filtered, Provenance-Backed Query Interface
# =====================================================================
def run_ai_intelligence_query(conn, user: dict, question: str) -> dict:
    """
    Read-only, permission-filtered, provenance-backed intelligence interface.
    - Sanitizes prompt-injection attempts.
    - Explicitly distinguishes VERIFIED_FACT, SOURCE_REPORTED, and UNKNOWN.
    - NEVER executes financial transactions, approvals, or role changes.
    """
    clean_q, inj_detected = sanitize_untrusted_text(question)
    role = user["role"]
    q_low = clean_q.lower()
    facts: list[dict] = []
    sources_used: list[str] = []

    if inj_detected:
        return {
            "query": clean_q,
            "blocked_injection": True,
            "classification": "REJECTED_UNTRUSTED_DIRECTIVE",
            "answer": "تم رصد توجيه غير موثوق داخل النص؛ واجهة الذكاء التحليلي للقراءة فقط ولا تنفذ أي أوامر مالية أو إدارية.",
            "facts": [],
            "sources": [],
            "generated_at": _now_s(),
            "read_only_enforced": True,
        }

    # Financial summary only for holding_ceo & accountant
    if any(k in q_low for k in ("balance", "payment", "pending", "رصيد", "دفع", "مالية", "finance")):
        if role in ("holding_ceo", "accountant"):
            pend = conn.execute("SELECT COUNT(*) FROM payments WHERE status = 'PENDING'").fetchone()[0]
            conf = conn.execute("SELECT COUNT(*) FROM payments WHERE status = 'CONFIRMED'").fetchone()[0]
            facts.append({
                "fact_type": "VERIFIED_FACT",
                "domain": "finance",
                "source": "internal:payments",
                "value": {"confirmed_payments": conf, "pending_approvals": pend},
                "timestamp": _now_s(),
            })
            sources_used.append("internal:payments")
        else:
            facts.append({
                "fact_type": "ACCESS_RESTRICTED",
                "domain": "finance",
                "source": "rbac_guard",
                "value": "Financial records are restricted for your role.",
                "timestamp": _now_s(),
            })

    # Market & FX intelligence (available to all authorized roles with explicit freshness)
    if any(k in q_low for k in ("fx", "rate", "oil", "brent", "diesel", "market", "صرف", "سعر", "نفط", "سوق")):
        fx_rows = conn.execute("SELECT currency, per_usd, updated_at, updated_by FROM fx_rates ORDER BY currency").fetchall()
        facts.append({
            "fact_type": "VERIFIED_FACT",
            "domain": "fx_rates",
            "source": "internal:fx_rates",
            "value": [dict(r) for r in fx_rows],
            "timestamp": _now_s(),
        })
        sources_used.append("internal:fx_rates")

        mkt_rows = conn.execute(
            "SELECT id, source_id, metric_key, numeric_value, unit, currency, quality_state, verification_status, published_at, freshness_ttl_sec "
            "FROM canonical_market_data ORDER BY id DESC LIMIT 10"
        ).fetchall()
        for mr in mkt_rows:
            fr = compute_freshness(mr["published_at"], mr["freshness_ttl_sec"], mr["verification_status"] != "UNVERIFIED")
            facts.append({
                "fact_type": "SOURCE_REPORTED",
                "domain": "external_market",
                "source": mr["source_id"],
                "record_id": mr["id"],
                "value": {"metric": mr["metric_key"], "value": mr["numeric_value"], "unit": mr["unit"], "currency": mr["currency"]},
                "freshness": fr,
                "quality_state": mr["quality_state"],
                "timestamp": mr["published_at"],
            })
            if mr["source_id"] not in sources_used:
                sources_used.append(mr["source_id"])

    if not facts:
        facts.append({
            "fact_type": "UNKNOWN",
            "domain": "general",
            "source": "none",
            "value": "No matching verified internal or ingested external records found for this query.",
            "timestamp": _now_s(),
        })

    return {
        "query": clean_q,
        "blocked_injection": False,
        "actor_role": role,
        "model": "arkanos-deterministic-grounded-v1",
        "read_only_enforced": True,
        "facts": facts,
        "sources": sources_used,
        "generated_at": _now_s(),
    }
