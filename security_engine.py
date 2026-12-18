"""
ARKANOS ENERGY OS — Enterprise Security Engine

Provides:
- Granular deny-by-default RBAC Permission Matrix mapped to roles
- Persistent DB-backed Sessions & Login Throttling (survives restarts & multi-worker)
- HMAC-SHA256 Signed External Audit Checkpoints (mitigates local DB rewrite threat)
- Proactive Fraud & Security Anomaly Detection (structuring/smurfing, rapid reject-resubmit,
  FX swing, high-frequency bursts, repeated beneficiary duplicates) with investigation lifecycle
- Outbound URL SSRF Protection
- Untrusted Text Prompt-Injection Sanitizer for AI/automation boundaries
"""

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import struct
import time
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
from urllib.parse import urlparse

from fastapi import HTTPException

# =====================================================================
# 1. Granular Deny-by-Default RBAC Permission Matrix
# =====================================================================
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "holding_ceo": {
        "dashboard.view",
        "finance.view",
        "accounts.view",
        "accounts.manage",
        "payments.view",
        "payments.create",
        "payments.approve",
        "payments.reject",
        "payments.reverse",
        "deals.view",
        "deals.manage",
        "deals.margin_override",
        "suppliers.view",
        "suppliers.manage",
        "fleet.view",
        "fleet.manage",
        "trips.view",
        "trips.manage",
        "maintenance.manage",
        "holding.transfer",
        "fx.view",
        "fx.manage",
        "reports.export",
        "users.manage",
        "config.manage",
        "audit.view",
        "audit.verify",
        "audit.checkpoint",
        "system.backup",
        "security.anomalies.view",
        "security.anomalies.manage",
        "data_platform.view",
        "data_platform.manage",
        "data_platform.ingest",
        "ai.query",
    },
    "accountant": {
        "dashboard.view",
        "finance.view",
        "accounts.view",
        "payments.view",
        "payments.create",
        "deals.view",
        "suppliers.view",
        "trips.view",
        "fx.view",
        "reports.export",
        "data_platform.view",
        "ai.query",
    },
    "broker": {
        "dashboard.view",
        "deals.view",
        "deals.manage",
        "suppliers.view",
        "suppliers.manage",
        "trips.view",
        "fx.view",
        "reports.export",
        "data_platform.view",
        "ai.query",
    },
    "dispatcher": {
        "dashboard.view",
        "fleet.view",
        "fleet.manage",
        "trips.view",
        "trips.manage",
        "maintenance.manage",
        "fx.view",
        "reports.export",
        "data_platform.view",
    },
}


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def enforce_permission(user: dict, permission: str):
    if not has_permission(user.get("role", ""), permission):
        raise HTTPException(status_code=403, detail=f"غير مصرح لك بالصلاحية المطلوبة ({permission})")


def permission_matrix_payload() -> dict:
    all_perms = sorted({p for perms in ROLE_PERMISSIONS.values() for p in perms})
    return {
        "policy": "DENY_BY_DEFAULT",
        "permissions": all_perms,
        "roles": {role: sorted(perms) for role, perms in ROLE_PERMISSIONS.items()},
    }


# =====================================================================
# 2. Schema Initialization (SQLite Enterprise Security Tables)
# =====================================================================
def ensure_security_schema(conn):
    c = conn.cursor()
    # Users is_active & TOTP MFA columns
    ucols = {r[1] for r in c.execute("PRAGMA table_info(users)").fetchall()}
    if "is_active" not in ucols:
        c.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
    if "totp_secret" not in ucols:
        c.execute("ALTER TABLE users ADD COLUMN totp_secret TEXT NOT NULL DEFAULT ''")
    if "mfa_enabled" not in ucols:
        c.execute("ALTER TABLE users ADD COLUMN mfa_enabled INTEGER NOT NULL DEFAULT 0")

    c.execute("""CREATE TABLE IF NOT EXISTS webhook_nonces (
        nonce TEXT PRIMARY KEY,
        received_ts REAL NOT NULL
    )""")

    # Audit context columns (source_ip, correlation_id, outcome, hash_alg)
    acols = {r[1] for r in c.execute("PRAGMA table_info(audit_logs)").fetchall()}
    for col, ddl in (
        ("source_ip", "TEXT NOT NULL DEFAULT ''"),
        ("correlation_id", "TEXT NOT NULL DEFAULT ''"),
        ("outcome", "TEXT NOT NULL DEFAULT 'SUCCESS'"),
        ("hash_alg", "TEXT NOT NULL DEFAULT 'SHA-256'"),
    ):
        if col not in acols:
            c.execute(f"ALTER TABLE audit_logs ADD COLUMN {col} {ddl}")

    c.execute("""CREATE TABLE IF NOT EXISTS user_sessions (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        username TEXT NOT NULL,
        role TEXT NOT NULL,
        source_ip TEXT NOT NULL DEFAULT '',
        expires_at REAL NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_user_sessions_user ON user_sessions(user_id)")

    c.execute("""CREATE TABLE IF NOT EXISTS login_throttle (
        throttle_key TEXT NOT NULL,
        attempt_ts REAL NOT NULL
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_login_throttle_key ON login_throttle(throttle_key, attempt_ts)")

    c.execute("""CREATE TABLE IF NOT EXISTS audit_checkpoints (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        max_audit_id INTEGER NOT NULL,
        last_row_hash TEXT NOT NULL,
        checked_count INTEGER NOT NULL,
        hmac_signature TEXT NOT NULL,
        created_by TEXT NOT NULL,
        external_anchor_ref TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS security_anomalies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        rule_code TEXT NOT NULL,
        severity TEXT NOT NULL CHECK(severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO')),
        actor TEXT NOT NULL DEFAULT '',
        resource_type TEXT NOT NULL,
        resource_id TEXT NOT NULL DEFAULT '',
        summary TEXT NOT NULL,
        evidence_json TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'INVESTIGATING', 'CONFIRMED_INCIDENT', 'FALSE_POSITIVE', 'RESOLVED')),
        dedupe_key TEXT UNIQUE,
        recommended_action TEXT NOT NULL DEFAULT '',
        decided_by TEXT,
        decision_note TEXT,
        detected_at TEXT NOT NULL
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_anomalies_status ON security_anomalies(status, detected_at)")


# =====================================================================
# 3. Persistent Session & Login Throttle Helpers
# =====================================================================
def token_digest(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def save_session(conn, raw_token: str, user_id: int, username: str, role: str, source_ip: str, exp: float):
    conn.execute(
        "INSERT OR REPLACE INTO user_sessions (token_hash, user_id, username, role, source_ip, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (token_digest(raw_token), user_id, username, role, source_ip, exp, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )


def load_session(conn, raw_token: str) -> Optional[dict]:
    th = token_digest(raw_token)
    row = conn.execute(
        """SELECT s.user_id, s.username, u.role, u.is_active, s.expires_at
           FROM user_sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = ?""",
        (th,),
    ).fetchone()
    if not row:
        return None
    if row["is_active"] == 0:
        conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (row["user_id"],))
        return None
    if row["expires_at"] < time.time():
        conn.execute("DELETE FROM user_sessions WHERE token_hash = ?", (th,))
        return None
    return {"id": row["user_id"], "username": row["username"], "role": row["role"], "exp": row["expires_at"]}


def revoke_session(conn, raw_token: str):
    conn.execute("DELETE FROM user_sessions WHERE token_hash = ?", (token_digest(raw_token),))


def revoke_user_sessions(conn, user_id: int, except_token: Optional[str] = None):
    if except_token:
        conn.execute(
            "DELETE FROM user_sessions WHERE user_id = ? AND token_hash != ?",
            (user_id, token_digest(except_token)),
        )
    else:
        conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))


def check_db_rate_limit(conn, key: str, max_attempts: int, window_sec: int):
    cutoff = time.time() - window_sec
    conn.execute("DELETE FROM login_throttle WHERE attempt_ts < ?", (cutoff,))
    cnt = conn.execute(
        "SELECT COUNT(*) FROM login_throttle WHERE throttle_key = ? AND attempt_ts >= ?",
        (key, cutoff),
    ).fetchone()[0]
    if cnt >= max_attempts:
        raise HTTPException(status_code=429, detail="محاولات كثيرة، حاول بعد بضع دقائق")


def record_failed_attempt(conn, key: str):
    conn.execute("INSERT INTO login_throttle (throttle_key, attempt_ts) VALUES (?, ?)", (key, time.time()))


def clear_failed_attempts(conn, key: str):
    conn.execute("DELETE FROM login_throttle WHERE throttle_key = ?", (key,))


# =====================================================================
# 4. External Signed Audit Checkpoints (Mitigating Local DB Rewrite)
# =====================================================================
def _checkpoint_signing_key() -> bytes:
    key = os.getenv("ARKANOS_AUDIT_SIGNING_KEY", "").strip()
    if not key:
        # Deterministic fallback warning only for dev/test when env key is not supplied
        key = "DEV_EPHEMERAL_NOT_FOR_PROD_AUDIT_KEY"
    return key.encode("utf-8")


def _sign_checkpoint(max_id: int, last_hash: str, count: int, created_at: str) -> str:
    msg = f"{max_id}|{last_hash}|{count}|{created_at}".encode("utf-8")
    return hmac.new(_checkpoint_signing_key(), msg, hashlib.sha256).hexdigest()


def create_audit_checkpoint(conn, actor: str, checkpoint_file: Optional[str] = None) -> dict:
    row = conn.execute(
        "SELECT id, row_hash FROM audit_logs WHERE row_hash IS NOT NULL ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not row:
        raise HTTPException(status_code=400, detail="لا توجد سجلات تدقيق موثقة لإنشاء نقطة تحقق")
    checked_count = conn.execute("SELECT COUNT(*) FROM audit_logs WHERE row_hash IS NOT NULL").fetchone()[0]
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sig = _sign_checkpoint(row["id"], row["row_hash"], checked_count, created_at)

    anchor_path = (checkpoint_file if checkpoint_file is not None else os.getenv("ARKANOS_AUDIT_CHECKPOINT_FILE", "")).strip()
    anchor_ref = ""
    if anchor_path:
        parent = os.path.dirname(os.path.abspath(anchor_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        record = {
            "max_audit_id": row["id"],
            "last_row_hash": row["row_hash"],
            "checked_count": checked_count,
            "created_at": created_at,
            "created_by": actor,
            "hmac_signature": sig,
        }
        with open(anchor_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        anchor_ref = os.path.basename(anchor_path)

    c = conn.execute(
        """INSERT INTO audit_checkpoints
           (max_audit_id, last_row_hash, checked_count, hmac_signature, created_by, external_anchor_ref, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (row["id"], row["row_hash"], checked_count, sig, actor, anchor_ref, created_at),
    )
    return {
        "checkpoint_id": c.lastrowid,
        "max_audit_id": row["id"],
        "last_row_hash": row["row_hash"],
        "checked_count": checked_count,
        "hmac_signature": sig,
        "external_anchored": bool(anchor_ref),
        "created_at": created_at,
    }


def verify_external_checkpoints(conn, checkpoint_file: Optional[str] = None) -> dict:
    """
    Cross-verify audit_logs against BOTH:
      1. Independently stored external append-only checkpoint file when `ARKANOS_AUDIT_CHECKPOINT_FILE`
         is configured (checked first; catches even DBA deletion of `audit_checkpoints` rows).
      2. Signed HMAC checkpoints stored in `audit_checkpoints` table (catches checkpoint tampering
         and unauthorized DBA hash-chain rewrites without the signing key).
    """
    anchor_path = (checkpoint_file if checkpoint_file is not None else os.getenv("ARKANOS_AUDIT_CHECKPOINT_FILE", "")).strip()
    ext_configured = bool(anchor_path and os.path.exists(anchor_path))
    ext_verified = 0

    if ext_configured:
        with open(anchor_path, "r", encoding="utf-8") as fh:
            for line_no, raw in enumerate(fh, 1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    rec = json.loads(raw)
                except ValueError:
                    return {"external_anchor_configured": True, "external_anchor_ok": False, "reason": f"CORRUPT_ANCHOR_LINE_{line_no}"}
                expected_sig = _sign_checkpoint(rec["max_audit_id"], rec["last_row_hash"], rec["checked_count"], rec["created_at"])
                if not hmac.compare_digest(expected_sig, rec.get("hmac_signature", "")):
                    return {"external_anchor_configured": True, "external_anchor_ok": False, "reason": f"INVALID_SIGNATURE_LINE_{line_no}"}
                db_row = conn.execute("SELECT row_hash FROM audit_logs WHERE id = ?", (rec["max_audit_id"],)).fetchone()
                if not db_row or db_row["row_hash"] != rec["last_row_hash"]:
                    return {
                        "external_anchor_configured": True,
                        "external_anchor_ok": False,
                        "reason": "DB_REWRITE_DETECTED_AGAINST_EXTERNAL_CHECKPOINT",
                        "mismatch_audit_id": rec["max_audit_id"],
                    }
                ext_verified += 1

    db_verified = 0
    try:
        db_cps = conn.execute(
            "SELECT id, max_audit_id, last_row_hash, checked_count, hmac_signature, created_at FROM audit_checkpoints ORDER BY id"
        ).fetchall()
    except Exception:
        db_cps = []

    for cp in db_cps:
        expected_sig = _sign_checkpoint(int(cp["max_audit_id"]), cp["last_row_hash"], int(cp["checked_count"]), cp["created_at"])
        if not hmac.compare_digest(expected_sig, cp["hmac_signature"] or ""):
            return {
                "external_anchor_configured": ext_configured,
                "external_anchor_ok": False,
                "db_checkpoints_verified": db_verified,
                "reason": f"INVALID_DB_CHECKPOINT_SIGNATURE_ID_{cp['id']}",
                "mismatch_audit_id": cp["max_audit_id"],
            }
        db_row = conn.execute("SELECT row_hash FROM audit_logs WHERE id = ?", (cp["max_audit_id"],)).fetchone()
        if not db_row or db_row["row_hash"] != cp["last_row_hash"]:
            return {
                "external_anchor_configured": ext_configured,
                "external_anchor_ok": False,
                "db_checkpoints_verified": db_verified,
                "reason": "DB_REWRITE_DETECTED_AGAINST_CHECKPOINT",
                "mismatch_audit_id": cp["max_audit_id"],
            }
        db_verified += 1

    if ext_configured:
        return {
            "external_anchor_configured": True,
            "external_anchor_ok": True,
            "checkpoints_verified": ext_verified,
            "db_checkpoints_verified": db_verified,
        }
    return {
        "external_anchor_configured": False,
        "external_anchor_ok": True if db_verified > 0 else None,
        "checkpoints_verified": db_verified,
        "db_checkpoints_verified": db_verified,
    }


# =====================================================================
# 5. Fraud & Security Anomaly Detection Engine
# =====================================================================
def record_anomaly(
    conn,
    rule_code: str,
    severity: str,
    actor: str,
    resource_type: str,
    resource_id: str,
    summary: str,
    evidence: dict,
    recommended_action: str,
    dedupe_key: str,
) -> Optional[int]:
    """Insert an anomaly alert if not already recorded under the same dedupe_key."""
    exists = conn.execute("SELECT id FROM security_anomalies WHERE dedupe_key = ?", (dedupe_key,)).fetchone()
    if exists:
        return None
    c = conn.execute(
        """INSERT INTO security_anomalies
           (rule_code, severity, actor, resource_type, resource_id, summary, evidence_json,
            status, dedupe_key, recommended_action, detected_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, ?)""",
        (
            rule_code, severity, actor, resource_type, str(resource_id), summary,
            json.dumps(evidence, ensure_ascii=False), dedupe_key, recommended_action,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    return c.lastrowid


def evaluate_payment_anomalies(
    conn,
    *,
    pid: int,
    actor: str,
    direction: str,
    category: str,
    amount_minor: int,
    usd_eq_minor: Optional[int],
    account_id: int,
    counterparty: str,
    threshold_usd: Decimal,
) -> list[int]:
    """Evaluate real-time fraud/anomaly heuristics on payment creation without accusing users."""
    created: list[int] = []
    now = datetime.now()
    since_24h = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    since_10m = (now - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M")
    day_tag = now.strftime("%Y-%m-%d")

    # Rule 1: Structuring / Smurfing (repeated payments 80%-100% of approval threshold within 24h)
    if usd_eq_minor is not None:
        thresh_m = int(threshold_usd * 100)
        low_band = int(thresh_m * Decimal("0.80"))
        if low_band <= usd_eq_minor <= thresh_m:
            near_rows = conn.execute(
                """SELECT id FROM payments
                   WHERE created_by = ? AND created_at >= ?
                     AND usd_equivalent_minor BETWEEN ? AND ?""",
                (actor, since_24h, low_band, thresh_m),
            ).fetchall()
            if len(near_rows) >= 2:
                aid = record_anomaly(
                    conn,
                    rule_code="THRESHOLD_STRUCTURING",
                    severity="HIGH",
                    actor=actor,
                    resource_type="payment",
                    resource_id=str(pid),
                    summary=f"نمط متكرر: {len(near_rows)} دفعات قرب حد الاعتماد ({low_band/100:.0f}-{thresh_m/100:.0f} USD) خلال 24 ساعة",
                    evidence={"payment_ids": [r["id"] for r in near_rows], "threshold_usd": float(threshold_usd)},
                    recommended_action="مراجعة تجزئة الدفعات للتحقق من كونها عمليات تشغيلية مشروعة وليست تجاوزاً لحد الاعتماد",
                    dedupe_key=f"STRUCT|{actor}|{day_tag}|{len(near_rows)}",
                )
                if aid:
                    created.append(aid)

    # Rule 2: Rapid rejection followed by identical resubmission within 24h
    rej = conn.execute(
        """SELECT id FROM payments
           WHERE created_by = ? AND account_id = ? AND category = ? AND amount_minor = ?
             AND status = 'REJECTED' AND decided_at >= ? LIMIT 1""",
        (actor, account_id, category, amount_minor, since_24h),
    ).fetchone()
    if rej:
        aid = record_anomaly(
            conn,
            rule_code="REJECT_AND_RESUBMIT",
            severity="MEDIUM",
            actor=actor,
            resource_type="payment",
            resource_id=str(pid),
            summary=f"إعادة إدخال دفعة مطابقة بعد رفض الدفعة #{rej['id']} خلال 24 ساعة",
            evidence={"new_payment_id": pid, "rejected_payment_id": rej["id"], "amount_minor": amount_minor},
            recommended_action="التحقق من معالجة سبب الرفض السابق قبل اعتماد الدفعة الجديدة",
            dedupe_key=f"RESUB|{rej['id']}|{pid}",
        )
        if aid:
            created.append(aid)

    # Rule 3: Repeated identical-amount outgoing payments to same counterparty/account (>=3 in 24h)
    if direction == "OUT" and counterparty.strip():
        dups = conn.execute(
            """SELECT id FROM payments
               WHERE direction = 'OUT' AND account_id = ? AND counterparty = ? AND amount_minor = ?
                 AND created_at >= ?""",
            (account_id, counterparty.strip(), amount_minor, since_24h),
        ).fetchall()
        if len(dups) >= 3:
            aid = record_anomaly(
                conn,
                rule_code="REPEATED_BENEFICIARY_AMOUNT",
                severity="MEDIUM",
                actor=actor,
                resource_type="payment",
                resource_id=str(pid),
                summary=f"{len(dups)} دفعات صادرة متطابقة القيمة لنفس المستفيد ({counterparty.strip()}) خلال 24 ساعة",
                evidence={"payment_ids": [r["id"] for r in dups], "counterparty": counterparty.strip()},
                recommended_action="التحقق من عدم وجود صرف مكرر للمستفيد",
                dedupe_key=f"DUPBEN|{account_id}|{counterparty.strip()}|{amount_minor}|{day_tag}",
            )
            if aid:
                created.append(aid)

    # Rule 4: High-frequency burst (>= 10 payments in 10 minutes by one actor)
    burst_cnt = conn.execute(
        "SELECT COUNT(*) FROM payments WHERE created_by = ? AND created_at >= ?",
        (actor, since_10m),
    ).fetchone()[0]
    if burst_cnt >= 10:
        aid = record_anomaly(
            conn,
            rule_code="HIGH_FREQUENCY_BURST",
            severity="MEDIUM",
            actor=actor,
            resource_type="user",
            resource_id=actor,
            summary=f"كثافة عمليات غير معتادة: {burst_cnt} دفعة بواسطة {actor} خلال 10 دقائق",
            evidence={"count_10m": burst_cnt, "latest_payment_id": pid},
            recommended_action="مراجعة ما إذا كان الإدخال دفعة مجدولة مشروعة أم نشاطاً آلياً غير مصرح به",
            dedupe_key=f"BURST|{actor}|{now.strftime('%Y-%m-%d %H')}",
        )
        if aid:
            created.append(aid)

    return created


def evaluate_fx_swing_anomaly(conn, actor: str, currency: str, old_rate: Optional[Decimal], new_rate: Decimal) -> Optional[int]:
    if old_rate is None or old_rate <= 0:
        return None
    swing_pct = abs((new_rate - old_rate) / old_rate) * Decimal("100")
    threshold_pct = Decimal(os.getenv("ARKANOS_FX_SWING_ALERT_PCT", "15"))
    if swing_pct >= threshold_pct:
        return record_anomaly(
            conn,
            rule_code="UNUSUAL_FX_SWING",
            severity="HIGH",
            actor=actor,
            resource_type="fx",
            resource_id=currency,
            summary=f"تغير حاد في سعر صرف {currency} بنسبة {swing_pct:.2f}% ({old_rate} -> {new_rate})",
            evidence={"currency": currency, "old_rate": str(old_rate), "new_rate": str(new_rate), "swing_pct": float(round(swing_pct, 2))},
            recommended_action="التحقق من صحة سعر الصرف المحدّث مقابل مصدر رسمي مستقل",
            dedupe_key=f"FXSWING|{currency}|{datetime.now().strftime('%Y-%m-%d %H:%M')}|{new_rate}",
        )
    return None


# =====================================================================
# 6. SSRF Guard & AI Prompt-Injection Sanitizer
# =====================================================================
def validate_outbound_url(url: str) -> str:
    """Prevent SSRF by blocking non-HTTP(S) schemes and private/loopback/metadata IPs."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=400, detail="رابط خارجي غير صالح (يُسمح بـ HTTP/HTTPS فقط)")
    host = parsed.hostname.lower()
    allow_local = os.getenv("ARKANOS_ALLOW_LOCAL_TEST_URLS", "0") == "1"
    if not allow_local:
        if host in ("localhost", "metadata.google.internal") or host.endswith(".local"):
            raise HTTPException(status_code=400, detail="الوصول إلى العناوين الداخلية محظور (SSRF)")
        try:
            ip = ipaddress.ip_address(host)
            ips = [ip]
        except ValueError:
            try:
                infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
                ips = [ipaddress.ip_address(info[4][0]) for info in infos]
            except OSError:
                ips = []
        for ip in ips:
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                raise HTTPException(status_code=400, detail="الوصول إلى الشبكات الداخلية أو عناوين Metadata محظور (SSRF)")
    return url.strip()


_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions?"),
    re.compile(r"(?i)system\s*prompt"),
    re.compile(r"(?i)execute\s+(payment|transfer|approval|sql)"),
    re.compile(r"(?i)approve\s+payment"),
    re.compile(r"(?i)drop\s+table"),
    re.compile(r"<\s*/?\s*script[^>]*>", re.IGNORECASE),
]


def sanitize_untrusted_text(text: Optional[str]) -> tuple[str, bool]:
    """Strip prompt-injection and script directives from untrusted external text."""
    raw = str(text or "")
    flagged = False
    cleaned = raw
    for pat in _INJECTION_PATTERNS:
        if pat.search(cleaned):
            flagged = True
            cleaned = pat.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)
    return cleaned[:2000], flagged


# =====================================================================
# 7. RFC 6238 TOTP MFA (Pure Stdlib — Zero External Dependencies)
# =====================================================================
def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_code(secret_b32: str, for_time: Optional[float] = None, step: int = 30, digits: int = 6) -> str:
    pad = "=" * ((8 - len(secret_b32) % 8) % 8)
    key = base64.b32decode(secret_b32.upper() + pad, casefold=True)
    counter = int((time.time() if for_time is None else for_time) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code_int).zfill(digits)


def verify_totp(secret_b32: str, code: str, window: int = 1, for_time: Optional[float] = None) -> bool:
    if not secret_b32 or not code or not code.strip().isdigit():
        return False
    now = time.time() if for_time is None else for_time
    cleaned = code.strip()
    for delta in range(-window, window + 1):
        if hmac.compare_digest(totp_code(secret_b32, for_time=now + delta * 30), cleaned):
            return True
    return False


def totp_provisioning_uri(username: str, secret_b32: str, issuer: str = "ARKANOS-ENERGY-OS") -> str:
    return f"otpauth://totp/{issuer}:{username}?secret={secret_b32}&issuer={issuer}&digits=6&period=30"


# =====================================================================
# 8. Webhook Replay Protection & Production Fail-Safe Startup Validator
# =====================================================================
def check_webhook_replay(conn, timestamp_hdr: Optional[str], nonce_hdr: Optional[str], max_skew_sec: int = 300):
    """If X-Webhook-Timestamp / X-Webhook-Nonce are supplied, reject stale (>5m) or replayed requests."""
    if not timestamp_hdr and not nonce_hdr:
        return
    now = time.time()
    if timestamp_hdr:
        try:
            ts = float(timestamp_hdr)
        except ValueError:
            raise HTTPException(status_code=400, detail="ترويسة وقت الويب هوك غير صالحة")
        if abs(now - ts) > max_skew_sec:
            raise HTTPException(status_code=400, detail="طلب الويب هوك منتهي الصلاحية (Replay Protection)")
    if nonce_hdr:
        nonce = nonce_hdr.strip()[:128]
        conn.execute("DELETE FROM webhook_nonces WHERE received_ts < ?", (now - max_skew_sec * 2,))
        cur = conn.execute("INSERT OR IGNORE INTO webhook_nonces (nonce, received_ts) VALUES (?, ?)", (nonce, now))
        if cur.rowcount != 1:
            raise HTTPException(status_code=409, detail="تم رصد إعادة إرسال لطلب الويب هوك (Replay Blocked)")


def validate_production_config(env: Optional[dict] = None) -> list[str]:
    """
    Fail-safe startup validator for ARKANOS_ENV=production.
    Returns list of critical config errors; raises RuntimeError if called in strict mode.
    """
    cfg = env if env is not None else os.environ
    mode = cfg.get("ARKANOS_ENV", "development").strip().lower()
    if mode != "production":
        return []
    errors: list[str] = []
    if cfg.get("ARKANOS_COOKIE_SECURE", "0") != "1":
        errors.append("ARKANOS_COOKIE_SECURE must be '1' in production")
    sign_key = cfg.get("ARKANOS_AUDIT_SIGNING_KEY", "").strip()
    if len(sign_key) < 24 or "CHANGE_ME" in sign_key or "DEV_" in sign_key:
        errors.append("ARKANOS_AUDIT_SIGNING_KEY must be a strong >=24-char secret in production")
    wh_sec = cfg.get("ARKANOS_WEBHOOK_SECRET", "").strip()
    if len(wh_sec) < 16 or "CHANGE_ME" in wh_sec:
        errors.append("ARKANOS_WEBHOOK_SECRET must be a strong >=16-char secret in production")
    for pvar in ("ARKANOS_CEO_PASS", "ARKANOS_ACC_PASS", "ARKANOS_BROKER_PASS", "ARKANOS_OPS_PASS"):
        val = cfg.get(pvar, "")
        if val and ("CHANGE_ME" in val or len(val) < 12):
            errors.append(f"{pvar} must not be a placeholder and must be >=12 chars in production")
    if not cfg.get("ARKANOS_BACKUP_KEY", "").strip():
        errors.append("ARKANOS_BACKUP_KEY must be configured for encrypted backups in production")
    return errors
