"""
ARKANOS ENERGY OS v5.0-ENTERPRISE — P0 Master Financial Integrity & Verification Suite

Exercises ALL SIX P0 Financial Integrity requirements across:
  - Unit & Property-Based Testing (Hypothesis) for Financial Accuracy & FX Precision
  - Full FastAPI Integration & Failure-Injection Testing (SQLite WAL)
  - REAL LIVE POSTGRESQL 16 Multi-Connection Concurrency, Locking, Trigger, Deadlock,
    Idempotency, Partial/Closed-Period Reversal & Reconciliation Verification!

Run:
    python -m pytest -v test_financial_integrity_p0.py
"""

import importlib
import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import accounting_gl as gl
import db_layer
import security_engine as sec

H = {"X-Requested-With": "arkanos"}
PG_TEST_URL = os.getenv(
    "ARKANOS_TEST_PG_URL",
    "postgresql://arkanos_test:ArkanosPgTest!2026@127.0.0.1:56432/arkanos_fin_test",
)


def _pg_available() -> bool:
    try:
        import psycopg
        with psycopg.connect(PG_TEST_URL, connect_timeout=3) as cn:
            cn.execute("SELECT 1")
        return True
    except Exception:
        return False


PG_IS_LIVE = _pg_available()


def _fresh_app(tmp_path):
    db_path = str(tmp_path / "fin_p0.db")
    os.environ.update({
        "ARKANOS_DB": db_path,
        "ARKANOS_BACKUP_DIR": str(tmp_path / "bk"),
        "ARKANOS_AUDIT_SIGNING_KEY": "p0-fin-integrity-signing-key-32bytes!",
        "ARKANOS_CEO_PASS": "CeoPass12345",
        "ARKANOS_ACC_PASS": "AccPass12345",
        "ARKANOS_BROKER_PASS": "BrokerPass12345",
        "ARKANOS_OPS_PASS": "OpsPass12345",
        "ARKANOS_WEBHOOK_SECRET": "p0whsecret",
        "ARKANOS_APPROVAL_THRESHOLD_USD": "5000",
    })
    os.environ.pop("ARKANOS_DATABASE_URL", None)
    if "arkanos_energy_os_v5_0" in sys.modules:
        m = importlib.reload(sys.modules["arkanos_energy_os_v5_0"])
    else:
        import arkanos_energy_os_v5_0 as m
    m.SESSIONS.clear()
    m.LOGIN_ATTEMPTS.clear()
    return m, db_path


def _login(m, u: str, pw: str) -> TestClient:
    c = TestClient(m.app)
    c.headers.update(H)
    r = c.post("/api/auth/login", json={"username": u, "password": pw})
    assert r.status_code == 200, r.text
    return c


# =====================================================================
# P0-1: FINANCIAL ACCURACY, CURRENCY REGISTRY & HYPOTHESIS PROPERTY TESTS
# =====================================================================
@settings(max_examples=80, deadline=None)
@given(
    currency=st.sampled_from(["USD", "SAR", "AED", "SDG", "EUR", "KWD", "BHD", "JPY"]),
    minor=st.integers(min_value=1, max_value=10**9),
)
def test_p0_01_property_currency_minor_roundtrip_and_determinism(currency, minor):
    """Every registered currency (0, 2, 3 dp) round-trips minor <-> Decimal with zero drift."""
    dec_amt = gl.from_currency_minor(minor, currency)
    validated_dec, roundtrip_minor = gl.validate_monetary_amount(dec_amt, currency, reject_excess_precision=True)
    assert validated_dec == dec_amt
    assert roundtrip_minor == minor


@settings(max_examples=60, deadline=None)
@given(
    amt_minor=st.integers(min_value=100, max_value=10**9),
    rate_int=st.integers(min_value=100000, max_value=2000000000),  # 0.100000 to 2000.000000
)
def test_p0_02_property_fx_conversion_deterministic_and_bounded(amt_minor, rate_int):
    """FX conversion is 100% deterministic, uses single boundary rounding, and preserves metadata."""
    amt = gl.from_currency_minor(amt_minor, "SAR")
    rate = (Decimal(rate_int) / Decimal("1000000")).quantize(Decimal("0.000001"))
    rates = {"USD": Decimal("1"), "SAR": rate}
    c1 = gl.convert_currency(amt, "SAR", "USD", rates, fx_snapshot_id=42, rate_source="TEST")
    c2 = gl.convert_currency(amt, "SAR", "USD", rates, fx_snapshot_id=42, rate_source="TEST")
    assert c1["converted_amount"] == c2["converted_amount"]
    assert c1["converted_minor"] == c2["converted_minor"]
    assert c1["fx_snapshot_id"] == 42 and c1["rounding_policy"] == "ROUND_HALF_UP"


def test_p0_03_financial_accuracy_boundaries_and_rejections(tmp_path):
    # Multi-precision currency registry (0 dp JPY, 2 dp USD, 3 dp KWD/BHD)
    assert gl.validate_monetary_amount("1000", "JPY") == (Decimal("1000"), 1000)
    assert gl.validate_monetary_amount("12.345", "KWD") == (Decimal("12.345"), 12345)
    assert gl.validate_monetary_amount("99.95", "USD") == (Decimal("99.95"), 9995)

    # Reject excess precision (never silently truncate/round invalid input!)
    for bad_val, cur in (("10.123", "USD"), ("10.5", "JPY"), ("10.1234", "KWD")):
        with pytest.raises(HTTPException) as ei:
            gl.validate_monetary_amount(bad_val, cur, reject_excess_precision=True)
        assert ei.value.status_code == 400

    # Reject NaN, ±Infinity, None, bool, invalid strings, unsupported currency, over-limit, negative/zero
    for bad in (float("nan"), float("inf"), float("-inf"), "NaN", "Infinity", "abc", None, True, False, 0, -1, "10000000001"):
        with pytest.raises(HTTPException) as ei:
            gl.validate_monetary_amount(bad, "USD")
        assert ei.value.status_code == 400

    with pytest.raises(HTTPException) as ei:
        gl.validate_monetary_amount("10.00", "ZZZ")
    assert ei.value.status_code == 400

    # API-level excess precision & registry check
    m, _ = _fresh_app(tmp_path)
    ceo = _login(m, "ceo", "CeoPass12345")
    acc = _login(m, "accountant", "AccPass12345")
    cur_reg = acc.get("/api/gl/currencies").json()
    assert cur_reg["functional_currency"] == "USD"
    assert any(c["code"] == "KWD" and c["minor_units"] == 3 for c in cur_reg["currencies"])
    assert any(c["code"] == "JPY" and c["minor_units"] == 0 for c in cur_reg["currencies"])

    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "AccC", "product": "Diesel",
        "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200
    # Excess precision 100.125 USD rejected (400)
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": "100.125", "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }).status_code == 400


# =====================================================================
# P0-2, P0-3, P0-4, P0-6: DOUBLE-ENTRY IMMUTABILITY, OUTBOX, PARTIAL &
# CLOSED-PERIOD REVERSALS, FAILURE INJECTION & 10-CATEGORY RECONCILIATION
# =====================================================================
def test_p0_04_partial_and_closed_period_reversals_immutability_and_outbox(tmp_path):
    m, db_path = _fresh_app(tmp_path)
    ceo = _login(m, "ceo", "CeoPass12345")
    acc = _login(m, "accountant", "AccPass12345")

    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "RevClient", "product": "Diesel",
        "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200

    # 1. Create SAR payment (15,000 SAR @ 3.75 = 4,000 USD) -> verifies functional USD dual-currency GL!
    p1 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": "15000.00", "currency": "SAR",
        "method": "CASH", "account_id": 2, "deal_id": 1, "reference": "SAR-MULTI-1",
    }).json()
    assert p1["status"] == "CONFIRMED" and p1["gl_entry_no"].startswith("JE-")
    pid = p1["id"]

    tb = acc.get("/api/gl/trial-balance").json()
    assert tb["all_balanced"] is True and tb["functional_balanced"] is True
    assert tb["functional_total_debit_usd"] == 4000.0
    assert tb["functional_total_credit_usd"] == 4000.0

    # Verify transactional financial_outbox persisted atomically
    cn = sqlite3.connect(db_path)
    cn.row_factory = sqlite3.Row
    outbox_cnt = cn.execute("SELECT COUNT(*) FROM financial_outbox WHERE event_type IN ('payment.created', 'gl.journal.posted')").fetchone()[0]
    assert outbox_cnt >= 2

    # Verify DB-level immutability triggers block UPDATE/DELETE on gl_journal_lines & gl_journal_entries!
    with pytest.raises(sqlite3.IntegrityError, match="GL_LINE_IMMUTABLE"):
        cn.execute("UPDATE gl_journal_lines SET debit_minor = 999 WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="GL_LINE_IMMUTABLE"):
        cn.execute("DELETE FROM gl_journal_lines WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="GL_ENTRY_IMMUTABLE"):
        cn.execute("UPDATE gl_journal_entries SET total_debit_minor = 999 WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="GL_ENTRY_IMMUTABLE"):
        cn.execute("DELETE FROM gl_journal_entries WHERE id = 1")
    cn.close()

    # 2. Partial reversal #1: reverse 5,000 SAR of 15,000 SAR
    r_part1 = ceo.post(f"/api/payments/{pid}/reverse", json={"reason": "Partial short-delivery", "amount": "5000.00"})
    assert r_part1.status_code == 200
    j1 = r_part1.json()
    assert j1["reversal_type"] == "PARTIAL"
    assert j1["reversed_amount"] == 5000.0 and j1["cumulative_reversed"] == 5000.0 and j1["remaining_reversible"] == 10000.0
    # Account balance = 10,000 SAR; Deal paid = 10,000 / 3.75 = 2,666.67 USD
    a2 = [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == 2][0]
    assert a2["balance"] == 10000.0
    d1 = ceo.get("/api/dashboard-data").json()["deals"][0]
    assert d1["paid_amount"] == 2666.67

    # Attempt partial reversal exceeding remaining (10,001 > 10,000) -> rejected 400!
    assert ceo.post(f"/api/payments/{pid}/reverse", json={"reason": "Over-reverse", "amount": "10001.00"}).status_code == 400

    # 3. Closed-period reversal: close current fiscal period, verify direct reversal in closed period FAILS,
    #    then reverse remaining 10,000 SAR into NEXT OPEN fiscal period -> SUCCEEDS without altering closed period!
    today = date.today()
    cur_period = today.strftime("%Y-%m")
    next_month_date = (today.replace(day=28) + timedelta(days=5)).replace(day=1)
    assert ceo.post(f"/api/gl/periods/{cur_period}/close", json={"note": "Close period for test"}).status_code == 200

    # Reversal defaulting to closed current date fails (400)
    assert ceo.post(f"/api/payments/{pid}/reverse", json={"reason": "Blocked in closed period", "amount": "10000.00"}).status_code == 400

    # Reversal posted into authorized OPEN next month succeeds!
    r_part2 = ceo.post(f"/api/payments/{pid}/reverse", json={
        "reason": "Remaining reversal in open period",
        "amount": "10000.00",
        "posting_date": next_month_date.isoformat(),
    })
    assert r_part2.status_code == 200
    j2 = r_part2.json()
    assert j2["remaining_reversible"] == 0.0
    assert j2["posting_date"] == next_month_date.isoformat()

    # Final balances net to exact zero & reconciliation is 100% clean!
    a2_end = [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == 2][0]
    assert a2_end["balance"] == 0.0
    d1_end = ceo.get("/api/dashboard-data").json()["deals"][0]
    assert d1_end["paid_amount"] == 0.0
    rec = ceo.get("/api/gl/reconciliation-report").json()
    assert rec["ok"] is True and rec["total_discrepancies"] == 0


def test_p0_05_failure_injection_idempotency_crash_recovery_and_reconciliation(tmp_path):
    m, db_path = _fresh_app(tmp_path)
    ceo = _login(m, "ceo", "CeoPass12345")
    acc = _login(m, "accountant", "AccPass12345")

    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "FailClient", "product": "Diesel",
        "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200

    # 1. Atomic rollback when GL posting fails mid-transaction (closed period or simulated exception)
    with m.db() as conn:
        bal_before = m.account_balance_minor(conn, 1)
        outbox_before = conn.execute("SELECT COUNT(*) FROM financial_outbox").fetchone()[0]
    try:
        with m.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            gl.post_journal_entry(
                conn, entry_date="2026-12-18", currency="USD", description="Will rollback",
                source_type="MANUAL", source_id="rb-1",
                lines=[{"account_code": "1000", "debit_minor": 50000}, {"account_code": "3000", "credit_minor": 50000}],
                actor="ceo",
            )
            raise RuntimeError("Simulated mid-commit audit/DB failure")
    except RuntimeError:
        pass
    with m.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM gl_journal_entries WHERE source_id = 'rb-1'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM financial_outbox").fetchone()[0] == outbox_before
        assert m.account_balance_minor(conn, 1) == bal_before

    # 2. Idempotency State Machine: active PROCESSING rejected (409), cross-user replay rejected (409),
    #    expired PROCESSING crash recovery checks uncertain_commit_lookup FIRST!
    with m.db() as conn:
        st1, rep1, _ = gl.reserve_idempotency_key(
            conn, user_id=2, actor_role="accountant", endpoint="POST:/api/payments",
            operation_type="CREATE_PAYMENT", resource_scope="account:1",
            idempotency_key="crash-key-1", payload={"amount": "100.00"}, lease_seconds=60,
        )
        assert st1 == "ACQUIRED" and rep1 is None

    # Active lease -> concurrent retry receives 409 (never executes twice!)
    with pytest.raises(HTTPException) as ei_proc:
        with m.db() as conn:
            gl.reserve_idempotency_key(
                conn, user_id=2, actor_role="accountant", endpoint="POST:/api/payments",
                operation_type="CREATE_PAYMENT", resource_scope="account:1",
                idempotency_key="crash-key-1", payload={"amount": "100.00"},
            )
    assert ei_proc.value.status_code == 409

    # Cross-user replay attempt -> rejected (409), never leaks response!
    with pytest.raises(HTTPException) as ei_xuser:
        with m.db() as conn:
            gl.reserve_idempotency_key(
                conn, user_id=1, actor_role="holding_ceo", endpoint="POST:/api/payments",
                operation_type="CREATE_PAYMENT", resource_scope="account:1",
                idempotency_key="crash-key-1", payload={"amount": "100.00"},
            )
    assert ei_xuser.value.status_code == 409

    # Simulate crash (expire lease) WITH committed payment found via uncertain_commit_lookup -> recovers WITHOUT re-executing!
    with m.db() as conn:
        conn.execute("UPDATE idempotency_keys SET lease_expires_at_utc = '2020-01-01T00:00:00Z' WHERE idempotency_key = 'crash-key-1'")
    with m.db() as conn:
        st_rec, rep_rec, _ = gl.reserve_idempotency_key(
            conn, user_id=2, actor_role="accountant", endpoint="POST:/api/payments",
            operation_type="CREATE_PAYMENT", resource_scope="account:1",
            idempotency_key="crash-key-1", payload={"amount": "100.00"},
            uncertain_commit_lookup=lambda c, k: (200, {"id": 999, "recovered": True}, "999"),
        )
        assert st_rec == "REPLAY" and rep_rec["body"]["id"] == 999 and rep_rec["body"]["recovered"] is True

    # 3. 10-Category Reconciliation detects injected discrepancies WITHOUT mutating records!
    with m.db() as conn:
        # Inject stuck expired PROCESSING key + confirmed payment with no GL entry
        conn.execute(
            """INSERT INTO idempotency_keys
               (idempotency_key, scope_key, user_id, actor_role, endpoint, operation_type, resource_scope,
                request_hash, state, status_code, response_json, lease_expires_at_utc, created_at)
               VALUES ('stuck-1', '1:OP:stuck-1', 1, 'holding_ceo', 'POST:/x', 'OP', 'x', 'h', 'PROCESSING', 0, '{}', '2020-01-01T00:00:00Z', '2020-01-01')"""
        )
        conn.execute(
            """INSERT INTO payments
               (voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
                status, created_by, created_at)
               VALUES ('RV-999111', 'IN', 'DEAL_RECEIPT', 50, 5000, 'USD', 'CASH', 1, 'CONFIRMED', 'ceo', '2026-12-18 00:00')"""
        )
        rec = gl.reconcile_payments_to_gl(conn)
    assert rec["ok"] is False
    cats = set(rec["discrepancies_by_category"].keys())
    assert "PAYMENT_MISSING_GL" in cats
    assert "MISSING_AUDIT_RECORD" in cats
    assert "STUCK_IDEMPOTENCY_PROCESSING" in cats
    # Verify structured discrepancy schema
    d0 = rec["discrepancies"][0]
    for fld in ("record_ref", "category", "expected", "actual", "severity", "detected_at_utc", "suggested_investigation", "resolution_status"):
        assert fld in d0


# =====================================================================
# REAL LIVE POSTGRESQL 16 MULTI-CONNECTION SUITE (ALL 10 CONCURRENCY
# SCENARIOS, DEADLOCK RECOVERY, DB TRIGGERS & PYTHON<->PG PARITY!)
# =====================================================================
@pytest.mark.skipif(not PG_IS_LIVE, reason="Live PostgreSQL 16 test instance not reachable")
def test_p0_06_live_postgresql_16_triggers_parity_and_all_10_concurrency_scenarios():
    import psycopg
    from psycopg.rows import dict_row

    def open_pg():
        return db_layer.open_connection("", PG_TEST_URL)

    # Reset transactional tables cleanly on live PG 16 test DB (preserving schema + seed COA/currencies)
    with psycopg.connect(PG_TEST_URL, autocommit=True) as admin:
        admin.execute("""
            TRUNCATE TABLE
                gl_reversal_allocations, gl_journal_lines, gl_journal_entries,
                gl_bank_reconciliations, financial_outbox, idempotency_keys,
                payment_state_transitions, payments, payment_accounts, deals,
                trips, trucks, suppliers, webhook_nonces, audit_logs,
                fx_snapshots, fx_rates, user_sessions, users
            RESTART IDENTITY CASCADE
        """)
        admin.execute("DELETE FROM gl_fiscal_periods")
        # Seed minimal actors, accounts, deal, and FX
        admin.execute("INSERT INTO users (username, password_hash, role) VALUES ('ceo', 'h', 'holding_ceo'), ('acc', 'h', 'accountant')")
        admin.execute("INSERT INTO payment_accounts (name, type, currency) VALUES ('PG Cash USD', 'CASH', 'USD'), ('PG Cash SAR', 'CASH', 'SAR')")
        admin.execute("INSERT INTO fx_rates (currency, per_usd, updated_by) VALUES ('USD', 1.000000, 'ceo'), ('SAR', 3.750000, 'ceo')")
        admin.execute(
            """INSERT INTO deals (deal_type, client_name, product, volume, unit_price, commission_or_margin,
                                  currency, delivery_location, payment_method, is_qualified)
               VALUES ('B2C_TRUCK', 'PGClient', 'Diesel', 100000, 1.0000, 0.1000, 'USD', 'Port', 'LC', 1)"""
        )

    # --- A. Python <-> PostgreSQL NUMERIC(18,6) Arithmetic Parity ---
    with psycopg.connect(PG_TEST_URL, row_factory=dict_row) as cn:
        pg_val = cn.execute("SELECT ROUND((NUMERIC '15000.00' / NUMERIC '3.750000'), 2) AS usd").fetchone()["usd"]
        py_conv = gl.convert_currency(Decimal("15000.00"), "SAR", "USD", {"USD": Decimal("1"), "SAR": Decimal("3.750000")})
        assert pg_val == Decimal(py_conv["converted_amount"]) == Decimal("4000.00")

    # --- B. PostgreSQL Deferred Constraint Trigger & Immutability Triggers ---
    # 1. Unbalanced GL entry inserted directly without matching lines MUST ABORT AT COMMIT!
    with pytest.raises(Exception, match="GL_BALANCE_VIOLATION"):
        conn = open_pg()
        try:
            conn.execute("INSERT INTO gl_fiscal_periods (period, status) VALUES ('2026-12', 'OPEN') ON CONFLICT DO NOTHING")
            conn.execute(
                """INSERT INTO gl_journal_entries
                   (entry_no, entry_date, period, currency, functional_currency, fx_rate_applied,
                    description, source_type, source_id, posting_purpose, total_debit_minor, total_credit_minor,
                    total_func_debit_minor, total_func_credit_minor, created_by)
                   VALUES ('JE-BAD', '2026-12-18', '2026-12', 'USD', 'USD', 1.0, 'Unbalanced', 'MANUAL', 'bad-1',
                           'MANUAL', 10000, 10000, 10000, 10000, 'ceo')"""
            )
            # Commit with ZERO lines -> PostgreSQL deferred trigger rejects!
            conn.commit()
        finally:
            conn.rollback()
            conn.close()

    # 2. Valid balanced GL posting commits cleanly; then UPDATE & DELETE are ABORTED by PostgreSQL triggers!
    conn = open_pg()
    je = gl.post_journal_entry(
        conn, entry_date="2026-12-18", currency="USD", description="Seed funding JE",
        source_type="MANUAL", source_id="pg-seed-1", posting_purpose="MANUAL_POSTING",
        lines=[{"account_code": "1000", "debit_minor": 400000}, {"account_code": "3000", "credit_minor": 400000}],
        actor="ceo",
    )
    conn.commit()
    with pytest.raises(Exception, match="GL_LINE_IMMUTABLE"):
        conn.execute("UPDATE gl_journal_lines SET debit_minor = 1 WHERE entry_id = ?", (je["entry_id"],))
    conn.rollback()
    with pytest.raises(Exception, match="GL_ENTRY_IMMUTABLE"):
        conn.execute("UPDATE gl_journal_entries SET total_debit_minor = 1 WHERE id = ?", (je["entry_id"],))
    conn.rollback()
    with pytest.raises(Exception, match="GL_ENTRY_IMMUTABLE"):
        conn.execute("DELETE FROM gl_journal_entries WHERE id = ?", (je["entry_id"],))
    conn.rollback()
    conn.close()

    # --- C. ALL 10 MANDATORY CONCURRENT SCENARIOS ON INDEPENDENT POSTGRESQL CONNECTIONS ---

    # Scenario 1: Concurrent identical payment requests with same Idempotency-Key -> EXACTLY 1 executed!
    def scen1_post_idem(idx: int) -> str:
        c = open_pg()
        try:
            st, rep, _ = gl.reserve_idempotency_key(
                c, user_id=2, actor_role="accountant", endpoint="POST:/api/payments",
                operation_type="CREATE_PAYMENT", resource_scope="account:1",
                idempotency_key="pg-idem-001", payload={"amount": "4000.00", "account_id": 1},
            )
            if st == "REPLAY":
                c.commit()
                return "REPLAY"
            cur = c.execute(
                """INSERT INTO payments
                   (voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
                    deal_id, status, created_by, usd_equivalent_minor)
                   VALUES ('RV-PG-001', 'IN', 'DEAL_RECEIPT', 4000.00, 400000, 'USD', 'CASH', 1, 1, 'CONFIRMED', 'acc', 400000)"""
            )
            pid = cur.lastrowid
            gl.post_payment_to_gl(
                c, payment_id=pid, voucher_no="RV-PG-001", direction="IN", category="DEAL_RECEIPT",
                amount_minor=400000, currency="USD", account_type="CASH", entry_date="2026-12-18",
                actor="acc", func_amount_minor=400000,
            )
            gl.complete_idempotency_key(c, idempotency_key="pg-idem-001", status_code=200, response_body={"id": pid}, result_resource_id=pid)
            c.commit()
            return "CREATED"
        except HTTPException as he:
            c.rollback()
            return f"HTTP_{he.status_code}"
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=6) as ex:
        s1_res = list(ex.map(scen1_post_idem, range(6)))
    assert s1_res.count("CREATED") == 1, s1_res
    assert all(x in ("CREATED", "REPLAY", "HTTP_409") for x in s1_res)

    # Scenario 2: 8 independent PG connections withdrawing $1,000 from $4,000 account under SELECT FOR UPDATE -> max 4!
    def scen2_withdraw(idx: int) -> bool:
        c = open_pg()
        try:
            acct = db_layer.lock_row_for_update(c, "payment_accounts", "id = ?", (1,))
            bal = int(c.execute(
                "SELECT COALESCE(SUM(CASE direction WHEN 'IN' THEN amount_minor ELSE -amount_minor END), 0) AS b "
                "FROM payments WHERE account_id = 1 AND status = 'CONFIRMED'"
            ).fetchone()["b"])
            if bal < 100000:
                c.rollback()
                return False
            vno = f"PV-PG-W{idx:03d}"
            cur = c.execute(
                """INSERT INTO payments
                   (voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
                    status, created_by, usd_equivalent_minor)
                   VALUES (?, 'OUT', 'FUEL', 1000.00, 100000, 'USD', 'CASH', 1, 'CONFIRMED', 'ceo', 100000)""",
                (vno,),
            )
            gl.post_payment_to_gl(
                c, payment_id=cur.lastrowid, voucher_no=vno, direction="OUT", category="FUEL",
                amount_minor=100000, currency="USD", account_type=acct["type"], entry_date="2026-12-18",
                actor="ceo", func_amount_minor=100000,
            )
            c.commit()
            return True
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=8) as ex:
        s2_res = list(ex.map(scen2_withdraw, range(8)))
    assert s2_res.count(True) == 4 and s2_res.count(False) == 4

    # Scenario 3: 6 concurrent approvals of the same PENDING payment -> EXACTLY 1 succeeds!
    c_seed = open_pg()
    pend_pid = c_seed.execute(
        """INSERT INTO payments
           (voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
            deal_id, status, created_by, usd_equivalent_minor)
           VALUES ('RV-PG-PEND', 'IN', 'DEAL_RECEIPT', 6000.00, 600000, 'USD', 'CASH', 1, 1, 'PENDING', 'acc', 600000)"""
    ).lastrowid
    c_seed.commit()
    c_seed.close()

    def scen3_approve(_):
        c = open_pg()
        try:
            p = db_layer.lock_row_for_update(c, "payments", "id = ?", (pend_pid,))
            if p["status"] != "PENDING":
                c.rollback()
                return False
            upd = c.execute("UPDATE payments SET status = 'CONFIRMED', approved_by = 'ceo' WHERE id = ? AND status = 'PENDING'", (pend_pid,))
            if upd.rowcount != 1:
                c.rollback()
                return False
            gl.post_payment_to_gl(
                c, payment_id=pend_pid, voucher_no="RV-PG-PEND", direction="IN", category="DEAL_RECEIPT",
                amount_minor=600000, currency="USD", account_type="CASH", entry_date="2026-12-18",
                actor="ceo", func_amount_minor=600000,
            )
            c.commit()
            return True
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=6) as ex:
        s3_res = list(ex.map(scen3_approve, range(6)))
    assert s3_res.count(True) == 1 and s3_res.count(False) == 5

    # Scenario 4: 6 simultaneous duplicate webhook deliveries (same nonce) -> EXACTLY 1 accepted!
    now_ts_str = str(int(time.time()))
    def scen4_webhook(_):
        c = open_pg()
        try:
            sec.check_webhook_replay(c, now_ts_str, "pg-wh-nonce-same")
            c.commit()
            return 200
        except HTTPException as he:
            c.rollback()
            return he.status_code
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=6) as ex:
        s4_res = list(ex.map(scen4_webhook, range(6)))
    assert s4_res.count(200) == 1 and s4_res.count(409) == 5

    # Scenario 5: 6 workers posting same source event -> EXACTLY 1 GL entry (ux_gl_source_purpose)!
    def scen5_dup_source(_):
        c = open_pg()
        try:
            gl.post_journal_entry(
                c, entry_date="2026-12-18", currency="USD", description="Concurrent same source",
                source_type="MANUAL", source_id="same-src-evt", posting_purpose="MANUAL_POSTING",
                lines=[{"account_code": "1000", "debit_minor": 1000}, {"account_code": "3000", "credit_minor": 1000}],
                actor="ceo",
            )
            c.commit()
            return 200
        except HTTPException as he:
            c.rollback()
            return he.status_code
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=6) as ex:
        s5_res = list(ex.map(scen5_dup_source, range(6)))
    assert s5_res.count(200) == 1 and s5_res.count(409) == 5

    # Scenario 6 & 9: Concurrent partial reversals (6 connections x $2,000 against $6,000 pend_pid) -> EXACTLY 3 succeed!
    def scen6_partial_rev(idx: int):
        c = open_pg()
        try:
            p = db_layer.lock_row_for_update(c, "payments", "id = ?", (pend_pid,))
            db_layer.lock_row_for_update(c, "payment_accounts", "id = ?", (1,))
            prev_s = int(c.execute(
                "SELECT COALESCE(SUM(amount_minor), 0) AS s FROM payments WHERE reversal_of = ? AND status = 'CONFIRMED'",
                (pend_pid,),
            ).fetchone()["s"])
            if prev_s + 200000 > int(p["amount_minor"]):
                c.rollback()
                return False
            rvno = f"REV-PG-P{idx:03d}"
            rcur = c.execute(
                """INSERT INTO payments
                   (voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
                    deal_id, status, created_by, reversal_of, usd_equivalent_minor)
                   VALUES (?, 'OUT', 'DEAL_RECEIPT', 2000.00, 200000, 'USD', 'CASH', 1, 1, 'CONFIRMED', 'ceo', ?, 200000)""",
                (rvno, pend_pid),
            )
            if prev_s + 200000 == int(p["amount_minor"]):
                c.execute("UPDATE payments SET status = 'REVERSED' WHERE id = ?", (pend_pid,))
            gl.post_payment_to_gl(
                c, payment_id=rcur.lastrowid, voucher_no=rvno, direction="OUT", category="DEAL_RECEIPT",
                amount_minor=200000, currency="USD", account_type="CASH", entry_date="2026-12-18",
                actor="ceo", is_reversal=True, is_partial_reversal=True, original_payment_id=pend_pid,
                original_amount_minor=600000, reversal_reason="Concurrent partial rev", func_amount_minor=200000,
            )
            c.commit()
            return True
        except HTTPException:
            c.rollback()
            return False
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=6) as ex:
        s6_res = list(ex.map(scen6_partial_rev, range(6)))
    assert s6_res.count(True) == 3 and s6_res.count(False) == 3

    # Scenario 7: Reversal racing with outgoing withdrawal on Account 1 (fund $2,000, race $2,000 withdrawal vs $2,000 reversal -> only 1 wins!)
    c_s7 = open_pg()
    s7_pid = c_s7.execute(
        """INSERT INTO payments
           (voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
            deal_id, status, created_by, usd_equivalent_minor)
           VALUES ('RV-PG-S7', 'IN', 'DEAL_RECEIPT', 2000.00, 200000, 'USD', 'CASH', 1, 1, 'CONFIRMED', 'ceo', 200000)"""
    ).lastrowid
    gl.post_payment_to_gl(
        c_s7, payment_id=s7_pid, voucher_no="RV-PG-S7", direction="IN", category="DEAL_RECEIPT",
        amount_minor=200000, currency="USD", account_type="CASH", entry_date="2026-12-18",
        actor="ceo", func_amount_minor=200000,
    )
    c_s7.commit()
    c_s7.close()

    barrier7 = threading.Barrier(2)
    def scen7_race(kind: str):
        c = open_pg()
        try:
            barrier7.wait(timeout=5)
            db_layer.lock_row_for_update(c, "payment_accounts", "id = ?", (1,))
            bal = int(c.execute(
                "SELECT COALESCE(SUM(CASE direction WHEN 'IN' THEN amount_minor ELSE -amount_minor END), 0) AS b "
                "FROM payments WHERE account_id = 1 AND (status = 'CONFIRMED' OR (status = 'REVERSED' AND EXISTS (SELECT 1 FROM payments r WHERE r.reversal_of = payments.id AND r.status = 'CONFIRMED')))"
            ).fetchone()["b"])
            if bal < 200000:
                c.rollback()
                return False
            if kind == "withdraw":
                vno = "PV-PG-S7-W"
                rcur = c.execute(
                    """INSERT INTO payments (voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
                       status, created_by, usd_equivalent_minor)
                       VALUES (?, 'OUT', 'FUEL', 2000.00, 200000, 'USD', 'CASH', 1, 'CONFIRMED', 'ceo', 200000)""", (vno,)
                )
                gl.post_payment_to_gl(
                    c, payment_id=rcur.lastrowid, voucher_no=vno, direction="OUT", category="FUEL",
                    amount_minor=200000, currency="USD", account_type="CASH", entry_date="2026-12-18",
                    actor="ceo", func_amount_minor=200000,
                )
            else:
                vno = "REV-PG-S7"
                c.execute("UPDATE payments SET status = 'REVERSED' WHERE id = ?", (s7_pid,))
                rcur = c.execute(
                    """INSERT INTO payments (voucher_no, direction, category, amount, amount_minor, currency, method, account_id,
                       deal_id, status, created_by, reversal_of, usd_equivalent_minor)
                       VALUES (?, 'OUT', 'DEAL_RECEIPT', 2000.00, 200000, 'USD', 'CASH', 1, 1, 'CONFIRMED', 'ceo', ?, 200000)""",
                    (vno, s7_pid),
                )
                gl.post_payment_to_gl(
                    c, payment_id=rcur.lastrowid, voucher_no=vno, direction="OUT", category="DEAL_RECEIPT",
                    amount_minor=200000, currency="USD", account_type="CASH", entry_date="2026-12-18",
                    actor="ceo", is_reversal=True, original_payment_id=s7_pid,
                    original_amount_minor=200000, reversal_reason="Race test", func_amount_minor=200000,
                )
            c.commit()
            return True
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=2) as ex:
        s7_res = list(ex.map(scen7_race, ["withdraw", "reverse"]))
    assert s7_res.count(True) == 1 and s7_res.count(False) == 1

    # Scenario 8: Concurrent fiscal period closure racing with journal posting in that period -> strictly serialized!
    barrier8 = threading.Barrier(2)
    def scen8_period_race(kind: str):
        c = open_pg()
        try:
            barrier8.wait(timeout=5)
            if kind == "close":
                c.execute("INSERT INTO gl_fiscal_periods (period, status) VALUES ('2026-11', 'OPEN') ON CONFLICT DO NOTHING")
                db_layer.lock_row_for_update(c, "gl_fiscal_periods", "period = ?", ("2026-11",))
                c.execute("UPDATE gl_fiscal_periods SET status = 'CLOSED', closed_by = 'ceo' WHERE period = '2026-11'")
                c.commit()
                return "CLOSED"
            else:
                gl.post_journal_entry(
                    c, entry_date="2026-11-15", currency="USD", description="Period race JE",
                    source_type="MANUAL", source_id="period-race-1", posting_purpose="MANUAL_POSTING",
                    lines=[{"account_code": "1000", "debit_minor": 500}, {"account_code": "3000", "credit_minor": 500}],
                    actor="ceo",
                )
                c.commit()
                return "POSTED"
        except HTTPException:
            c.rollback()
            return "BLOCKED_BY_CLOSE"
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=2) as ex:
        s8_res = list(ex.map(scen8_period_race, ["close", "post"]))
    assert "CLOSED" in s8_res and s8_res[1] in ("POSTED", "BLOCKED_BY_CLOSE")

    # Scenario 10: REAL PostgreSQL Deadlock (40P01) Induction & Automatic Recovery via run_with_deadlock_retry!
    barrier10 = threading.Barrier(2)
    deadlock_seen = {"count": 0}
    first_try = {"a": True, "b": True}

    def scen10_deadlock_worker(worker: str):
        def _tx():
            c = open_pg()
            try:
                first_id, second_id = (1, 2) if worker == "a" else (2, 1)
                db_layer.lock_row_for_update(c, "payment_accounts", "id = ?", (first_id,))
                if first_try[worker]:
                    first_try[worker] = False
                    barrier10.wait(timeout=5)
                db_layer.lock_row_for_update(c, "payment_accounts", "id = ?", (second_id,))
                c.execute("UPDATE payment_accounts SET version = version + 1 WHERE id = ?", (first_id,))
                c.commit()
                return "OK"
            except Exception as exc:
                c.rollback()
                if db_layer.is_retryable_concurrency_error(exc):
                    deadlock_seen["count"] += 1
                raise
            finally:
                c.close()
        return db_layer.run_with_deadlock_retry(_tx, max_retries=4, base_delay=0.05)

    with ThreadPoolExecutor(max_workers=2) as ex:
        s10_res = list(ex.map(scen10_deadlock_worker, ["a", "b"]))
    assert s10_res == ["OK", "OK"]
    assert deadlock_seen["count"] >= 1  # Proves a real PG 40P01 deadlock occurred AND recovered!

    # --- D. Final Post-Stress Invariants on Live PostgreSQL 16 ---
    c_ver = open_pg()
    tb_pg = gl.compute_trial_balance(c_ver)
    assert tb_pg["all_balanced"] is True and tb_pg["functional_balanced"] is True
    # Check zero unbalanced entries & zero reversal over-runs across entire PG database
    bad_rev = c_ver.execute(
        "SELECT COUNT(*) AS n FROM gl_reversal_allocations WHERE cumulative_reversed_minor > original_amount_minor"
    ).fetchone()["n"]
    assert bad_rev == 0
    # Final Account 1 balance must be exact 0.00 (no overdraft, no lost update!)
    final_bal = int(c_ver.execute(
        "SELECT COALESCE(SUM(CASE direction WHEN 'IN' THEN amount_minor ELSE -amount_minor END), 0) AS b "
        "FROM payments WHERE account_id = 1 AND (status = 'CONFIRMED' OR (status = 'REVERSED' AND EXISTS (SELECT 1 FROM payments r WHERE r.reversal_of = payments.id AND r.status = 'CONFIRMED')))"
    ).fetchone()["b"])
    assert final_bal == 0
    c_ver.close()
