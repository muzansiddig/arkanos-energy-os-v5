"""
ARKANOS ENERGY OS v5.0-ENTERPRISE
Production Readiness, Session Security, Vercel Runtime, PostgreSQL Migrations (001-004),
Multi-Instance Durability & Zero-Data-Loss SQLite -> PostgreSQL Migration Test Suite

Tests:
1. HMAC-SHA256 Session Security Matrix (valid, invalid sig, truncated legacy sig, tampered payload,
   expired, max_exp, missing secret, wrong secret, secret rotation, session rotation /api/auth/refresh,
   logout revocation of cookie & Bearer token, session fixation prevention, cookie attributes,
   concurrent validation, cross-instance revocation).
2. Vercel Serverless & Production Config Guards (disabling /tmp SQLite fallback in production,
   rejecting hardcoded/shared session secrets, URL precedence, Neon sslmode=require, credential redaction,
   auto-Secure cookie on Vercel).
3. Full FastAPI App End-to-End on REAL PostgreSQL 16 (startup via DATABASE_URL, boolean parity,
   deal/payment/GL posting, audit hash chain & checkpoint verification on JSONB/TIMESTAMPTZ,
   cross-instance login/logout/rate-limit, concurrent transactions, restart zero-data-loss).
4. Database Migrations 001..004 Five-Scenario Verification on Live PostgreSQL 16:
   (A) Empty DB, (B) Existing DB with business rows, (C) Partially completed migration state,
   (D) Repeated idempotent execution, (E) Failed migration transaction rollback & clean recovery.
5. Zero-Data-Loss SQLite -> PostgreSQL Data Migration & Deterministic Financial Reconciliation
   (read-only source hash preserved, verified encrypted backup + isolated restore, exact counts,
   PK coverage, payment totals, account balances, balanced GL totals, audit tail hash, sequence alignment).
"""

import base64
import hashlib
import importlib
import json
import os
import pathlib
import shutil
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import backup_manager as bm
import db_layer
import security_engine as se
from sqlite_to_postgres_migrator import migrate_sqlite_to_postgres

H = {"X-Requested-With": "arkanos"}
PG_ADMIN_URL = os.getenv("ARKANOS_PRD_PG_URL") or os.getenv("ARKANOS_MASTER_PG_URL") or ""


def _reload_app(extra_env: dict[str, str], unset_keys: tuple[str, ...] = ()):
    saved = {}
    all_keys = set(extra_env.keys()) | set(unset_keys)
    for k in all_keys:
        saved[k] = os.environ.get(k)
    for k in unset_keys:
        os.environ.pop(k, None)
    for k, v in extra_env.items():
        os.environ[k] = v
    db_layer.reset_pg_pool()
    if "arkanos_energy_os_v5_0" in sys.modules:
        m = importlib.reload(sys.modules["arkanos_energy_os_v5_0"])
    else:
        import arkanos_energy_os_v5_0 as m
    m.SESSIONS.clear()
    m.REVOKED_SESSION_JTIS.clear()
    m.LOGIN_ATTEMPTS.clear()
    return m, saved


def _restore_env(saved: dict[str, str | None]):
    db_layer.reset_pg_pool()
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _login(m, user: str, pw: str) -> TestClient:
    c = TestClient(m.app, base_url="https://testserver")
    c.headers.update(H)
    r = c.post("/api/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return c


# =====================================================================
# 1. HMAC-SHA256 SESSION SECURITY MATRIX
# =====================================================================
def test_prd_01_hmac_session_security_matrix(tmp_path):
    primary_sec = "PrdSessionSecretPrimary_9a8b7c6d5e4f3a2b1c0d!"
    rotated_sec = "PrdSessionSecretRotated_1f2e3d4c5b6a798091a2!"
    db_path = str(tmp_path / "sess_matrix.db")
    m, saved = _reload_app(
        {
            "ARKANOS_ENV": "development",
            "ARKANOS_DB": db_path,
            "ARKANOS_BACKUP_DIR": str(tmp_path / "bk"),
            "ARKANOS_SESSION_SECRET": primary_sec,
            "ARKANOS_AUDIT_SIGNING_KEY": "audit-signing-key-distinct-32bytes!",
            "ARKANOS_CEO_PASS": "CeoPass12345",
            "ARKANOS_ACC_PASS": "AccPass12345",
            "ARKANOS_BROKER_PASS": "BrokerPass12345",
            "ARKANOS_OPS_PASS": "OpsPass12345",
            "ARKANOS_WEBHOOK_SECRET": "whsecret1234567890",
            "ARKANOS_COOKIE_SECURE": "1",
        },
        unset_keys=("ARKANOS_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "VERCEL", "VERCEL_ENV", "ARKANOS_SESSION_SECRET_PREVIOUS"),
    )
    try:
        # 1a. Direct cryptographic unit checks
        tok, claims = se.create_signed_session_token(
            1, "ceo", "holding_ceo", ttl_sec=3600, max_lifetime_sec=7200, env={"ARKANOS_SESSION_SECRET": primary_sec}
        )
        assert tok.startswith("v5s.")
        parts = tok.split(".")
        assert len(parts) == 3 and len(parts[2]) == 64  # Full 256-bit HMAC-SHA256!
        assert len(claims["jti"]) >= 32  # 256-bit random jti

        # Valid token passes
        v_ok = se.verify_signed_session_token(tok, env={"ARKANOS_SESSION_SECRET": primary_sec})
        assert v_ok is not None and v_ok["username"] == "ceo" and v_ok["verified_with_previous_key"] is False

        # Invalid signature rejected
        bad_sig = f"{parts[0]}.{parts[1]}.{'0' * 64}"
        assert se.verify_signed_session_token(bad_sig, env={"ARKANOS_SESSION_SECRET": primary_sec}) is None

        # Legacy truncated 32-char signature rejected
        trunc_sig = f"{parts[0]}.{parts[1]}.{parts[2][:32]}"
        assert se.verify_signed_session_token(trunc_sig, env={"ARKANOS_SESSION_SECRET": primary_sec}) is None

        # Modified payload (privilege escalation attempt) rejected
        tampered_claims = dict(claims, role="holding_ceo", uid=999)
        tampered_b64 = base64.urlsafe_b64encode(json.dumps(tampered_claims).encode()).decode().rstrip("=")
        tampered_tok = f"v5s.{tampered_b64}.{parts[2]}"
        assert se.verify_signed_session_token(tampered_tok, env={"ARKANOS_SESSION_SECRET": primary_sec}) is None

        # Expired session rejected
        assert se.verify_signed_session_token(tok, now_ts=claims["exp"] + 1, env={"ARKANOS_SESSION_SECRET": primary_sec}) is None

        # Missing secret fails closed when allow_ephemeral_dev=False OR in production
        assert se.verify_signed_session_token(tok, env={"ARKANOS_ENV": "production"}) is None
        assert se.verify_signed_session_token(tok, env={}, allow_ephemeral_dev=False) is None

        # Wrong secret rejected
        assert se.verify_signed_session_token(tok, env={"ARKANOS_SESSION_SECRET": rotated_sec}) is None

        # Zero-downtime secret rotation: new primary + previous secret accepts prior token & marks rotated
        v_rot = se.verify_signed_session_token(
            tok, env={"ARKANOS_SESSION_SECRET": rotated_sec, "ARKANOS_SESSION_SECRET_PREVIOUS": primary_sec}
        )
        assert v_rot is not None and v_rot["verified_with_previous_key"] is True

        # 1b. HTTP Login, Cookie Attributes, Session Fixation, Rotation, Logout & Concurrent Validation
        # Also verify Secure cookie is NOT sent over plain http://, and IS sent over https://
        c_http = TestClient(m.app, base_url="http://testserver")
        c_http.headers.update(H)
        assert c_http.post("/api/auth/login", json={"username": "ceo", "password": "CeoPass12345"}).status_code == 200
        assert c_http.get("/api/auth/me").status_code == 401  # Secure cookie withheld on plain HTTP!

        c = TestClient(m.app, base_url="https://testserver")
        c.headers.update(H)
        r_login = c.post("/api/auth/login", json={"username": "ceo", "password": "CeoPass12345"})
        assert r_login.status_code == 200
        set_cookie = r_login.headers.get("set-cookie", "")
        assert "HttpOnly" in set_cookie
        assert "SameSite=strict" in set_cookie
        assert "Secure" in set_cookie
        assert "Path=/" in set_cookie
        orig_tok = c.cookies.get("arkanos_energy_session")
        assert orig_tok and orig_tok.startswith("v5s.")

        # Simulated restart (in-memory SESSIONS cleared) -> still valid via DB + HMAC
        m.SESSIONS.clear()
        assert c.get("/api/auth/me").status_code == 200

        # Concurrent session validation across 8 parallel requests
        def _hit_me(_):
            return TestClient(m.app).get(
                "/api/auth/me", headers={**H, "Authorization": f"Bearer {orig_tok}"}
            ).status_code

        with ThreadPoolExecutor(max_workers=8) as ex:
            codes = list(ex.map(_hit_me, range(16)))
        assert all(code == 200 for code in codes)

        # Session rotation (/api/auth/refresh) mints new token and IMMEDIATELY revokes old token
        r_ref = c.post("/api/auth/refresh")
        assert r_ref.status_code == 200 and r_ref.json()["rotated"] is True
        new_tok = c.cookies.get("arkanos_energy_session")
        assert new_tok and new_tok != orig_tok
        assert TestClient(m.app).get("/api/auth/me", headers={**H, "Authorization": f"Bearer {orig_tok}"}).status_code == 401
        assert TestClient(m.app).get("/api/auth/me", headers={**H, "Authorization": f"Bearer {new_tok}"}).status_code == 200

        # Logout via Bearer header revokes immediately (NO stateless bypass!)
        r_out = TestClient(m.app).post("/api/auth/logout", headers={**H, "Authorization": f"Bearer {new_tok}"})
        assert r_out.status_code == 200
        assert TestClient(m.app).get("/api/auth/me", headers={**H, "Authorization": f"Bearer {new_tok}"}).status_code == 401
        # Even after clearing in-memory caches, logged-out token MUST stay rejected!
        m.SESSIONS.clear()
        m.REVOKED_SESSION_JTIS.clear()
        assert TestClient(m.app).get("/api/auth/me", headers={**H, "Authorization": f"Bearer {new_tok}"}).status_code == 401

        # Session fixation check: logging in while sending a pre-existing valid token revokes the prior one
        c2 = _login(m, "accountant", "AccPass12345")
        first_acc_tok = c2.cookies.get("arkanos_energy_session")
        r_relogin = c2.post("/api/auth/login", json={"username": "accountant", "password": "AccPass12345"})
        assert r_relogin.status_code == 200
        second_acc_tok = c2.cookies.get("arkanos_energy_session")
        assert second_acc_tok != first_acc_tok
        assert TestClient(m.app).get("/api/auth/me", headers={**H, "Authorization": f"Bearer {first_acc_tok}"}).status_code == 401
    finally:
        _restore_env(saved)


# =====================================================================
# 2. VERCEL RUNTIME & POSTGRESQL PRODUCTION GUARDS
# =====================================================================
def test_prd_02_vercel_runtime_and_postgres_guards():
    # Production MUST reject missing PostgreSQL (disables /tmp SQLite fallback)
    errs_no_pg = se.validate_production_config(
        {
            "ARKANOS_ENV": "production",
            "ARKANOS_COOKIE_SECURE": "1",
            "ARKANOS_SESSION_SECRET": "ProdSessionSecret_LongStrongKey_99887766!",
            "ARKANOS_AUDIT_SIGNING_KEY": "ProdAuditSigningKey_Distinct_32Bytes!",
            "ARKANOS_WEBHOOK_SECRET": "ProdWebhookSecret_123456",
            "ARKANOS_BACKUP_KEY": bm.generate_backup_key(),
        }
    )
    assert any("PostgreSQL is required" in e for e in errs_no_pg)

    # Vercel production MUST ALSO reject missing PostgreSQL & missing session secret
    errs_vercel_prod = se.validate_production_config({"VERCEL": "1", "VERCEL_ENV": "production"})
    assert any("PostgreSQL is required" in e for e in errs_vercel_prod)
    assert any("ARKANOS_SESSION_SECRET" in e for e in errs_vercel_prod)

    # Hardcoded legacy fallback or key reuse MUST be rejected
    errs_reuse = se.validate_production_config(
        {
            "ARKANOS_ENV": "production",
            "DATABASE_URL": "postgresql://u:p@ep-abc.us-east-2.aws.neon.tech/neondb",
            "ARKANOS_COOKIE_SECURE": "1",
            "ARKANOS_SESSION_SECRET": "arkanos-vercel-ephemeral-session-key-1234",
            "ARKANOS_AUDIT_SIGNING_KEY": "ProdAuditSigningKey_Distinct_32Bytes!",
            "ARKANOS_WEBHOOK_SECRET": "ProdWebhookSecret_123456",
            "ARKANOS_BACKUP_KEY": bm.generate_backup_key(),
        }
    )
    assert any("ARKANOS_SESSION_SECRET" in e for e in errs_reuse)

    # Valid production config passes cleanly with ZERO errors
    errs_ok = se.validate_production_config(
        {
            "ARKANOS_ENV": "production",
            "DATABASE_URL": "postgresql://u:p@ep-abc.us-east-2.aws.neon.tech/neondb",
            "ARKANOS_COOKIE_SECURE": "1",
            "ARKANOS_SESSION_SECRET": "ProdSessionSecret_LongStrongKey_99887766!",
            "ARKANOS_AUDIT_SIGNING_KEY": "ProdAuditSigningKey_Distinct_32Bytes!",
            "ARKANOS_WEBHOOK_SECRET": "ProdWebhookSecret_123456",
            "ARKANOS_BACKUP_KEY": bm.generate_backup_key(),
        }
    )
    assert errs_ok == []

    # Neon remote PostgreSQL URL normalization enforces sslmode=require & connect_timeout
    norm_neon = db_layer.normalize_postgres_url("postgres://neonuser:TopSecretPass@ep-cool.us-east-2.aws.neon.tech/neondb")
    assert norm_neon.startswith("postgresql://")
    assert "sslmode=require" in norm_neon
    assert "connect_timeout=10" in norm_neon

    # Credential redaction never exposes password
    redacted = db_layer.redact_database_url(norm_neon)
    assert "TopSecretPass" not in redacted
    assert "neonuser:***@ep-cool.us-east-2.aws.neon.tech/neondb" in redacted


# =====================================================================
# 3. FULL FASTAPI APP ON REAL POSTGRESQL 16 (MULTI-INSTANCE & RESTART)
# =====================================================================
@pytest.mark.skipif(not PG_ADMIN_URL, reason="Set ARKANOS_PRD_PG_URL to execute live PostgreSQL 16 app tests")
def test_prd_03_full_app_on_real_postgres16_multi_instance_and_restart(tmp_path):
    import psycopg

    # Create an isolated database on the live PG16 server
    db_name = f"arkanos_prd_app_{int(time.time())}"
    base_url = PG_ADMIN_URL.rsplit("/", 1)[0]
    admin = psycopg.connect(PG_ADMIN_URL, autocommit=True)
    admin.execute(f'CREATE DATABASE "{db_name}"')
    admin.close()
    target_url = f"{base_url}/{db_name}"

    try:
        # Apply migrations 001..004 cleanly
        cn = psycopg.connect(target_url, autocommit=True)
        for mig in (
            "001_v5_enterprise_postgres.sql",
            "002_v5_p0_financial_integrity_postgres.sql",
            "003_v5_financial_engine_hardening_postgres.sql",
            "004_v5_master_hardening_postgres.sql",
        ):
            cn.execute((ROOT / "migrations" / mig).read_text(encoding="utf-8"))
        cn.close()

        # Boot REAL FastAPI application against live PostgreSQL 16 via DATABASE_URL!
        env_cfg = {
            "ARKANOS_ENV": "production",
            "DATABASE_URL": target_url,
            "ARKANOS_COOKIE_SECURE": "1",
            "ARKANOS_SESSION_SECRET": "Pg16ProdSessionSecret_VeryStrong_32Chars!",
            "ARKANOS_AUDIT_SIGNING_KEY": "Pg16ProdAuditSigningKey_Distinct_32Bytes!",
            "ARKANOS_WEBHOOK_SECRET": "Pg16WebhookSecret_123456",
            "ARKANOS_BACKUP_KEY": bm.generate_backup_key(),
            "ARKANOS_CEO_PASS": "CeoStrongPass123!",
            "ARKANOS_ACC_PASS": "AccStrongPass123!",
            "ARKANOS_BROKER_PASS": "BrokStrongPass123!",
            "ARKANOS_OPS_PASS": "OpsStrongPass123!",
            "ARKANOS_BACKUP_DIR": str(tmp_path / "pg_bk"),
        }
        m_a, saved = _reload_app(
            env_cfg,
            unset_keys=("ARKANOS_DATABASE_URL", "POSTGRES_URL", "VERCEL", "VERCEL_ENV", "ARKANOS_AUDIT_CHECKPOINT_FILE"),
        )
        try:
            # 1. Health reports durable PostgreSQL mode
            hlth = TestClient(m_a.app).get("/api/health").json()
            assert hlth["status"] == "ok"
            assert hlth["storage_mode"] == "postgresql_durable"
            assert hlth["durable_multi_instance"] is True
            assert hlth["session_mode"] == "postgresql_hmac_backed"

            # 2. Full financial workflow on live PostgreSQL 16 (boolean, NUMERIC, JSONB, TIMESTAMPTZ, GL)
            ceo_a = _login(m_a, "ceo", "CeoStrongPass123!")
            acc_a = _login(m_a, "accountant", "AccStrongPass123!")
            ceo_tok = ceo_a.cookies.get("arkanos_energy_session")

            r_sup = ceo_a.post("/api/suppliers", json={
                "name": "PG16 Red Sea Oil", "country": "UAE", "supply_mode": "VESSEL", "pop_verified": True
            })
            assert r_sup.status_code == 200, r_sup.text
            sid = r_sup.json()["id"]

            r_deal = ceo_a.post("/api/deals", json={
                "supplier_id": sid, "deal_type": "B2C_TRUCK", "client_name": "PG16 Energy Corp",
                "product": "Diesel EN590", "volume": 20000, "unit_price": 1.25, "commission_or_margin": 0.15,
                "currency": "USD", "delivery_location": "Port Sudan", "payment_method": "LC",
            })
            assert r_deal.status_code == 200, r_deal.text
            did = r_deal.json()["id"]

            idem = f"pg16-pay-{int(time.time())}"
            r_pay = acc_a.post(
                "/api/payments",
                json={
                    "direction": "IN", "category": "DEAL_RECEIPT", "amount": "12500.00", "currency": "USD",
                    "method": "CASH", "account_id": 1, "deal_id": did, "counterparty": "PG16 Energy Corp",
                },
                headers={**H, "Idempotency-Key": idem},
            )
            assert r_pay.status_code == 200, r_pay.text
            pid = r_pay.json()["id"]
            assert r_pay.json()["status"] == "PENDING"

            # Duplicate idempotent submission returns exact same payment ID without duplicating
            r_pay_dup = acc_a.post(
                "/api/payments",
                json={
                    "direction": "IN", "category": "DEAL_RECEIPT", "amount": "12500.00", "currency": "USD",
                    "method": "CASH", "account_id": 1, "deal_id": did, "counterparty": "PG16 Energy Corp",
                },
                headers={**H, "Idempotency-Key": idem},
            )
            assert r_pay_dup.status_code == 200 and r_pay_dup.json()["id"] == pid

            # CEO approves -> balanced GL entry posted atomically on PostgreSQL 16!
            r_app = ceo_a.post(f"/api/payments/{pid}/approve", json={"reason": "PG16 verified"})
            assert r_app.status_code == 200, r_app.text

            # Audit hash chain + HMAC checkpoint verify 100% on PostgreSQL JSONB + TIMESTAMPTZ!
            r_cp = ceo_a.post("/api/audit/checkpoint")
            assert r_cp.status_code == 200, r_cp.text
            r_av = ceo_a.get("/api/audit/verify").json()
            assert r_av["ok"] is True, r_av

            # User creation + toggle (PostgreSQL BOOLEAN) works cleanly
            r_u = ceo_a.post("/api/users", json={"username": "pg_auditor", "password": "StrongPassword99!", "role": "accountant"})
            assert r_u.status_code == 200, r_u.text
            assert ceo_a.post(f"/api/users/{r_u.json()['id']}/toggle").json()["is_active"] == 0

            # 3. SIMULATED INSTANCE B / FULL SERVER RESTART (reload module, clear ALL RAM caches)
            m_b, _ = _reload_app(
                env_cfg,
                unset_keys=("ARKANOS_DATABASE_URL", "POSTGRES_URL", "VERCEL", "VERCEL_ENV", "ARKANOS_AUDIT_CHECKPOINT_FILE"),
            )
            # Session created on Instance A validates immediately on Instance B!
            r_me_b = TestClient(m_b.app).get("/api/auth/me", headers={**H, "Authorization": f"Bearer {ceo_tok}"})
            assert r_me_b.status_code == 200 and r_me_b.json()["username"] == "ceo"

            # Financial records & GL Trial Balance survived restart with ZERO loss!
            tb = TestClient(m_b.app).get(
                "/api/gl/trial-balance", headers={**H, "Authorization": f"Bearer {ceo_tok}"}
            ).json()
            assert tb["all_balanced"] is True
            assert Decimal(tb["functional_total_debit_usd"]) == Decimal("12500.00")
            assert Decimal(tb["functional_total_credit_usd"]) == Decimal("12500.00")

            # Logout on Instance B IMMEDIATELY invalidates session on Instance A!
            r_out_b = TestClient(m_b.app).post("/api/auth/logout", headers={**H, "Authorization": f"Bearer {ceo_tok}"})
            assert r_out_b.status_code == 200
            assert TestClient(m_a.app).get("/api/auth/me", headers={**H, "Authorization": f"Bearer {ceo_tok}"}).status_code == 401

            # Cross-instance brute-force throttle: 3 fails on Instance A + 2 fails on Instance B -> 6th blocked (429)!
            for _ in range(3):
                assert TestClient(m_a.app).post("/api/auth/login", json={"username": "broker", "password": "wrong-password"}, headers=H).status_code == 401
            m_b.LOGIN_ATTEMPTS.clear()  # Fresh instance B RAM
            for _ in range(2):
                assert TestClient(m_b.app).post("/api/auth/login", json={"username": "broker", "password": "wrong-password"}, headers=H).status_code == 401
            m_b.LOGIN_ATTEMPTS.clear()
            assert TestClient(m_b.app).post("/api/auth/login", json={"username": "broker", "password": "wrong-password"}, headers=H).status_code == 429
        finally:
            _restore_env(saved)
    finally:
        admin = psycopg.connect(PG_ADMIN_URL, autocommit=True)
        admin.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (db_name,),
        )
        admin.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
        admin.close()


# =====================================================================
# 4. MIGRATIONS 001..004 FIVE-SCENARIO AUDIT ON LIVE POSTGRESQL 16
# =====================================================================
@pytest.mark.skipif(not PG_ADMIN_URL, reason="Set ARKANOS_PRD_PG_URL to execute live PostgreSQL 16 migration tests")
def test_prd_04_migrations_001_to_004_five_scenarios_pg16():
    import psycopg

    base_url = PG_ADMIN_URL.rsplit("/", 1)[0]
    migs = [
        (ROOT / "migrations" / f).read_text(encoding="utf-8")
        for f in (
            "001_v5_enterprise_postgres.sql",
            "002_v5_p0_financial_integrity_postgres.sql",
            "003_v5_financial_engine_hardening_postgres.sql",
            "004_v5_master_hardening_postgres.sql",
        )
    ]

    def _create_db(tag: str) -> tuple[str, str]:
        name = f"arkanos_mig_{tag}_{int(time.time() * 1000) % 1000000}"
        adm = psycopg.connect(PG_ADMIN_URL, autocommit=True)
        adm.execute(f'CREATE DATABASE "{name}"')
        adm.close()
        return name, f"{base_url}/{name}"

    def _drop_db(name: str):
        adm = psycopg.connect(PG_ADMIN_URL, autocommit=True)
        adm.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (name,),
        )
        adm.execute(f'DROP DATABASE IF EXISTS "{name}"')
        adm.close()

    # Scenario A (Empty DB) + Scenario D (Repeated execution)
    db_a, url_a = _create_db("empty_repeat")
    try:
        cn = psycopg.connect(url_a, autocommit=True)
        for sql in migs:
            cn.execute(sql)
        # Re-run ALL 4 migrations a second time (Scenario D: Idempotency)
        for sql in migs:
            cn.execute(sql)
        vers = {r[0] for r in cn.execute("SELECT version FROM schema_migrations").fetchall()}
        assert {"001_v5_enterprise", "002_v5_p0_fin", "003_v5_fin_engine", "004_v5_master_hardening"} <= vers
        assert cn.execute("SELECT COUNT(*) FROM gl_accounts").fetchone()[0] == 15
        assert cn.execute("SELECT COUNT(*) FROM currency_registry").fetchone()[0] == 8
        cn.close()
    finally:
        _drop_db(db_a)

    # Scenario B (Existing DB with representative rows) + Scenario C (Partial migration state) + Scenario E (Failed migration rollback & recovery)
    db_b, url_b = _create_db("existing_partial_fail")
    try:
        cn = psycopg.connect(url_b, autocommit=True)
        # Apply 001 and insert representative business data before 002/003/004!
        cn.execute(migs[0])
        cn.execute("INSERT INTO users (username, password_hash, role) VALUES ('legacy_ceo', 'h', 'holding_ceo')")
        cn.execute("INSERT INTO payment_accounts (name, type, currency, system_code) VALUES ('USD Vault', 'CASH', 'USD', 'DEFAULT_CASH_USD')")
        cn.execute("INSERT INTO payment_accounts (name, type, currency, system_code) VALUES ('LC Line', 'LC_FACILITY', 'USD', 'LC_1')")
        cn.execute(
            "INSERT INTO payments (voucher_no, direction, category, amount, amount_minor, currency, method, account_id, status, created_by) "
            "VALUES ('RV-00001', 'IN', 'DEAL_RECEIPT', 5000.00, 500000, 'USD', 'CASH', 1, 'CONFIRMED', 'legacy_ceo')"
        )
        # Apply 002 over existing records
        cn.execute(migs[1])

        # Scenario C: Simulate partially completed 003 (one column pre-added)
        cn.execute("ALTER TABLE payment_accounts ADD COLUMN IF NOT EXISTS owner_scope VARCHAR(64) NOT NULL DEFAULT 'ARKANOS_ENERGY'")
        # Scenario E: Simulate a failed migration transaction mid-flight -> MUST roll back cleanly!
        try:
            with psycopg.connect(url_b) as tx_cn:
                tx_cn.execute("ALTER TABLE payment_accounts ADD COLUMN temp_broken_col TEXT")
                tx_cn.execute("SELECT * FROM non_existent_table_trigger_failure")
                tx_cn.commit()
        except Exception:
            pass
        # Verify failed migration rolled back completely (no orphan temp column, existing data intact!)
        col_check = cn.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name = 'payment_accounts' AND column_name = 'temp_broken_col'"
        ).fetchone()
        assert col_check is None

        # Clean recovery: apply 003 & 004 cleanly over partially migrated DB with live data!
        cn.execute(migs[2])
        cn.execute(migs[3])

        # Verify ZERO data loss & LC_FACILITY policy auto-upgraded!
        assert cn.execute("SELECT COUNT(*) FROM users WHERE username = 'legacy_ceo'").fetchone()[0] == 1
        assert cn.execute("SELECT amount_minor FROM payments WHERE voucher_no = 'RV-00001'").fetchone()[0] == 500000
        lc_row = cn.execute("SELECT gl_account_code, allow_negative_balance FROM payment_accounts WHERE system_code = 'LC_1'").fetchone()
        assert lc_row == ("2100", 1)
        cn.close()
    finally:
        _drop_db(db_b)


# =====================================================================
# 5. ZERO-DATA-LOSS SQLITE -> POSTGRESQL MIGRATION & RECONCILIATION
# =====================================================================
@pytest.mark.skipif(not PG_ADMIN_URL, reason="Set ARKANOS_PRD_PG_URL to execute live SQLite -> PG16 data migration test")
def test_prd_05_zero_data_loss_sqlite_to_pg16_migration_and_reconciliation(tmp_path):
    import psycopg

    # Build a rich, representative SQLite database (with suppliers, deals, confirmed & reversed payments,
    # balanced GL entries/lines, partial reversal allocation, outbox, audit logs, and signed audit checkpoint)
    src_sqlite = tmp_path / "real_business_source.db"
    m_sql, saved = _reload_app(
        {
            "ARKANOS_ENV": "development",
            "ARKANOS_DB": str(src_sqlite),
            "ARKANOS_BACKUP_DIR": str(tmp_path / "src_bk"),
            "ARKANOS_SESSION_SECRET": "LocalMigrationTestSecret_32Bytes!!",
            "ARKANOS_AUDIT_SIGNING_KEY": "LocalMigrationAuditKey_32Bytes!!!!",
            "ARKANOS_CEO_PASS": "CeoPass12345",
            "ARKANOS_ACC_PASS": "AccPass12345",
            "ARKANOS_BROKER_PASS": "BrokerPass12345",
            "ARKANOS_OPS_PASS": "OpsPass12345",
            "ARKANOS_WEBHOOK_SECRET": "whsecret1234567890",
        },
        unset_keys=("ARKANOS_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "VERCEL", "VERCEL_ENV"),
    )
    try:
        ceo = _login(m_sql, "ceo", "CeoPass12345")
        acc = _login(m_sql, "accountant", "AccPass12345")
        assert ceo.post("/api/suppliers", json={"name": "RedSea Energy", "country": "KSA", "supply_mode": "VESSEL", "pop_verified": True}).status_code == 200
        did = ceo.post("/api/deals", json={
            "supplier_id": 1, "deal_type": "B2C_TRUCK", "client_name": "Khartoum Fuels",
            "product": "Diesel", "volume": 30000, "unit_price": 1.10, "commission_or_margin": 0.12,
            "currency": "USD", "delivery_location": "Khartoum", "payment_method": "LC",
        }).json()["id"]
        # Receipt #1 (confirmed) + partial reversal
        r_p1 = acc.post("/api/payments", json={
            "direction": "IN", "category": "DEAL_RECEIPT", "amount": "8000.00", "currency": "USD",
            "method": "CASH", "account_id": 1, "deal_id": did, "counterparty": "Khartoum Fuels",
        })
        assert r_p1.status_code == 200, r_p1.text
        p1 = r_p1.json()["id"]
        assert ceo.post(f"/api/payments/{p1}/approve", json={"reason": "Bank confirmed"}).status_code == 200
        assert ceo.post(f"/api/payments/{p1}/reverse", json={"reason": "Partial fee adjustment", "amount": "500.00"}).status_code == 200
        # Receipt #2 (SAR foreign currency linked to a SAR deal)
        did_sar = ceo.post("/api/deals", json={
            "supplier_id": 1, "deal_type": "B2C_TRUCK", "client_name": "Jeddah Buyer",
            "product": "Diesel", "volume": 15000, "unit_price": 4.00, "commission_or_margin": 0.40,
            "currency": "SAR", "delivery_location": "Jeddah", "payment_method": "KSA_BANK",
        }).json()["id"]
        r_p2 = acc.post("/api/payments", json={
            "direction": "IN", "category": "DEAL_RECEIPT", "amount": "3750.00", "currency": "SAR",
            "method": "CASH", "account_id": 2, "deal_id": did_sar, "counterparty": "Jeddah Buyer",
        })
        assert r_p2.status_code == 200, r_p2.text
        p2 = r_p2.json()["id"]
        assert p2 > 0
        assert ceo.post("/api/audit/checkpoint").status_code == 200
    finally:
        _restore_env(saved)

    # Create clean migrated PostgreSQL 16 target database
    db_name = f"arkanos_migrate_target_{int(time.time())}"
    base_url = PG_ADMIN_URL.rsplit("/", 1)[0]
    admin = psycopg.connect(PG_ADMIN_URL, autocommit=True)
    admin.execute(f'CREATE DATABASE "{db_name}"')
    admin.close()
    target_url = f"{base_url}/{db_name}"

    try:
        cn = psycopg.connect(target_url, autocommit=True)
        for mig in (
            "001_v5_enterprise_postgres.sql",
            "002_v5_p0_financial_integrity_postgres.sql",
            "003_v5_financial_engine_hardening_postgres.sql",
            "004_v5_master_hardening_postgres.sql",
        ):
            cn.execute((ROOT / "migrations" / mig).read_text(encoding="utf-8"))
        cn.close()

        bk_key = bm.generate_backup_key()
        report = migrate_sqlite_to_postgres(
            str(src_sqlite),
            target_url,
            backup_dir=str(tmp_path / "pre_mig_bk"),
            encryption_key=bk_key,
        )
        assert report["ok"] is True, json.dumps(report, indent=2)
        assert report["backup"]["encrypted"] is True
        assert report["backup"]["isolated_restore_verified"] is True
        assert report["reconciliation"]["discrepancy_count"] == 0
        assert report["reconciliation"]["audit_tail_match"] is True

        # Verify subsequent writes on PostgreSQL succeed with aligned BIGSERIAL sequences (no ID collision!)
        m_pg, saved2 = _reload_app(
            {
                "ARKANOS_ENV": "production",
                "DATABASE_URL": target_url,
                "ARKANOS_COOKIE_SECURE": "1",
                "ARKANOS_SESSION_SECRET": "PgPostMigSecret_LongStrongKey_32Chars!",
                "ARKANOS_AUDIT_SIGNING_KEY": "LocalMigrationAuditKey_32Bytes!!!!",
                "ARKANOS_WEBHOOK_SECRET": "PgPostMigWebhook_123456",
                "ARKANOS_BACKUP_KEY": bk_key,
                "ARKANOS_CEO_PASS": "CeoPass12345",
                "ARKANOS_ACC_PASS": "AccPass12345",
                "ARKANOS_BROKER_PASS": "BrokerPass12345",
                "ARKANOS_OPS_PASS": "OpsPass12345",
            },
            unset_keys=("ARKANOS_DATABASE_URL", "POSTGRES_URL", "VERCEL", "VERCEL_ENV"),
        )
        try:
            ceo_pg = _login(m_pg, "ceo", "CeoPass12345")
            r_new_sup = ceo_pg.post("/api/suppliers", json={"name": "Post-Cutover Supplier", "country": "Oman", "supply_mode": "VESSEL"})
            assert r_new_sup.status_code == 200 and r_new_sup.json()["id"] > 1
            tb_pg = ceo_pg.get("/api/gl/trial-balance").json()
            assert tb_pg["all_balanced"] is True
        finally:
            _restore_env(saved2)
    finally:
        admin = psycopg.connect(PG_ADMIN_URL, autocommit=True)
        admin.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (db_name,),
        )
        admin.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
        admin.close()


# =====================================================================
# 6. READ-ONLY FREEZE MODE, STRICT CORS, RELEASE TRACKING & JSON LOGGING
# =====================================================================
def test_prd_06_read_only_freeze_cors_release_and_json_logging(tmp_path):
    db_path = str(tmp_path / "freeze_cors.db")
    m, saved = _reload_app(
        {
            "ARKANOS_ENV": "development",
            "ARKANOS_DB": db_path,
            "ARKANOS_BACKUP_DIR": str(tmp_path / "bk"),
            "ARKANOS_SESSION_SECRET": "FreezeCorsTestSecret_LongStrong_32Bytes!",
            "ARKANOS_AUDIT_SIGNING_KEY": "FreezeCorsAuditKey_Distinct_32Bytes!!!!",
            "ARKANOS_CEO_PASS": "CeoPass12345",
            "ARKANOS_ACC_PASS": "AccPass12345",
            "ARKANOS_BROKER_PASS": "BrokerPass12345",
            "ARKANOS_OPS_PASS": "OpsPass12345",
            "ARKANOS_WEBHOOK_SECRET": "whsecret1234567890",
            "ARKANOS_ALLOWED_ORIGINS": "https://arkanos-energy-os-v5.vercel.app,*",
            "ARKANOS_READ_ONLY_FREEZE": "1",
            "ARKANOS_RELEASE": "v5.0.0-rc1",
            "ARKANOS_LOG_FORMAT": "json",
            "ARKANOS_COOKIE_SECURE": "0",
        },
        unset_keys=("ARKANOS_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "VERCEL", "VERCEL_ENV"),
    )
    try:
        # 1. Health reports release & active read_only_freeze
        c = TestClient(m.app)
        h = c.get("/api/health", headers={"Origin": "https://arkanos-energy-os-v5.vercel.app"})
        assert h.status_code == 200
        hj = h.json()
        assert hj["release"] == "v5.0.0-rc1"
        assert hj["read_only_freeze"] is True
        # Strict CORS allows explicit allowlisted origin and rejects '*' wildcard / untrusted origins
        assert h.headers.get("access-control-allow-origin") == "https://arkanos-energy-os-v5.vercel.app"
        h_bad = c.get("/api/health", headers={"Origin": "https://evil.example.com"})
        assert h_bad.headers.get("access-control-allow-origin") is None

        # 2. Login & read-only GETs + CSV export STILL WORK under freeze
        ceo = _login(m, "ceo", "CeoPass12345")
        assert ceo.get("/api/auth/me").status_code == 200
        assert ceo.get("/api/finance").status_code == 200
        assert ceo.get("/api/export/payments.csv").status_code == 200

        # 3. Mutating financial/operational endpoints are BLOCKED with 503 + X-Arkanos-Read-Only: true
        for path, body in (
            ("/api/suppliers", {"name": "Blocked Sup", "country": "UAE", "supply_mode": "VESSEL"}),
            ("/api/deals", {
                "deal_type": "B2C_TRUCK", "client_name": "Blocked Client", "product": "Diesel",
                "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.1,
                "delivery_location": "Port", "payment_method": "LC",
            }),
            ("/api/payments", {
                "direction": "IN", "category": "DEAL_RECEIPT", "amount": "100.00",
                "currency": "USD", "method": "CASH", "account_id": 1,
            }),
        ):
            r = ceo.post(path, json=body)
            assert r.status_code == 503, f"Expected 503 on {path}, got {r.status_code}"
            assert r.json()["error_code"] == "READ_ONLY_MAINTENANCE_FREEZE"
            assert r.headers.get("x-arkanos-read-only") == "true"

        # 4. Logout still works under freeze
        assert ceo.post("/api/auth/logout").status_code == 200
    finally:
        _restore_env(saved)
