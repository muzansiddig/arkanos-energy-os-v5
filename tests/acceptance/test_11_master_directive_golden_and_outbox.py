"""
MASTER DIRECTIVE GOLDEN FINANCIAL, PROPERTY-BASED, OUTBOX WORKER & PG16 E2E SUITE:
  1. Unified Money value object: strict currency isolation, zero float coercion,
     Hypothesis property test proving penny-exact allocate() across 0/2/3-dp currencies!
  2. Hierarchical COA: non-postable parent guard & currency-restricted leaf enforcement!
  3. Golden Financial Reference Scenario (hand-calculated):
     Opening Balance + Deal Revenue + Fuel Expense + Multi-Currency SAR Receipt +
     Period-End Unrealized FX Revaluation -> Independent Balance Sheet & Income Statement proof!
  4. Transactional Outbox Worker: dispatch, exponential backoff retry, DEAD_LETTER, and replay!
  5. Live PostgreSQL 16 E2E against migrations 001 + 002 + 003 + 004 (incl. FOR UPDATE SKIP LOCKED)!
"""

from __future__ import annotations

import os
from decimal import Decimal

import pytest
from hypothesis import given, settings, strategies as st

import accounting_gl as gl
import db_layer
from tests.acceptance.conftest import fresh_app, login_client

PG_MASTER_URL = os.getenv(
    "ARKANOS_MASTER_PG_URL",
    "postgresql://arkanos_m:master_strong_pw_2026@127.0.0.1:56436/arkanos_master",
)


def _pg_master_live() -> bool:
    try:
        import psycopg
        with psycopg.connect(PG_MASTER_URL, connect_timeout=3) as cn:
            cn.execute("SELECT 1")
        return True
    except Exception:
        return False


PG_MASTER_LIVE = _pg_master_live()


# =====================================================================
# 1. PROPERTY-BASED & UNIT TESTS FOR UNIFIED MONEY VALUE OBJECT
# =====================================================================
@settings(max_examples=80, deadline=None)
@given(
    currency=st.sampled_from(["JPY", "USD", "SAR", "KWD", "BHD"]),
    minor=st.integers(min_value=-10**8, max_value=10**8),
    weights=st.lists(st.integers(min_value=1, max_value=100), min_size=1, max_size=7),
)
def test_md_01_property_money_exact_allocation_and_roundtrip(currency, minor, weights):
    """Penny-exact allocation preserves exact total across 0/2/3-decimal currencies with zero drift."""
    m = gl.Money.from_minor(minor, currency)
    parts = m.allocate(weights)
    assert len(parts) == len(weights)
    total = gl.Money.from_minor(0, currency)
    for p in parts:
        total = total + p
    assert total == m
    assert gl.Money.from_dict(m.to_dict()) == m


def test_md_02_money_currency_isolation_and_float_rejection():
    usd = gl.Money("100.00", "USD")
    sar = gl.Money("375.00", "SAR")
    kwd = gl.Money("12.345", "KWD")
    jpy = gl.Money("1500", "JPY")

    assert kwd.minor_units == 12345 and kwd.precision == 3
    assert jpy.minor_units == 1500 and jpy.precision == 0
    assert usd.format_display() == "$100.00 USD"

    # Implicit cross-currency arithmetic & comparison MUST raise ValueError
    with pytest.raises(ValueError, match="Currency mismatch"):
        _ = usd + sar
    with pytest.raises(ValueError, match="Currency mismatch"):
        _ = usd < sar

    # Binary float multiplication MUST raise TypeError
    with pytest.raises(TypeError, match="float"):
        _ = usd * 0.15

    # Exact Decimal multiplication & penny-exact split of $100.00 across 3 equal shares -> 33.34 + 33.33 + 33.33
    split3 = usd.allocate([1, 1, 1])
    assert [str(p.amount) for p in split3] == ["33.34", "33.33", "33.33"]
    assert (split3[0] + split3[1] + split3[2]) == usd


# =====================================================================
# 2. GOLDEN FINANCIAL SCENARIO: HIERARCHICAL COA, OPENING BALANCES,
#    MULTI-CURRENCY FX REVALUATION & OFFICIAL FINANCIAL STATEMENTS
# =====================================================================
def test_md_03_golden_financial_statements_coa_opening_balances_and_fx_reval(tmp_path):
    m, _, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")
    acc = login_client(m, "accountant", "AccPass12345")

    # 1. Hierarchical COA: create non-postable parent ("100" Assets Summary) & currency-restricted leaf ("1050" SAR Only)
    assert acc.post("/api/gl/accounts", json={
        "code": "100", "name": "Assets Parent", "classification": "ASSET", "normal_side": "DEBIT", "is_postable": False,
    }).status_code == 403

    r_parent = ceo.post("/api/gl/accounts", json={
        "code": "100", "name": "Total Assets Summary", "classification": "ASSET",
        "normal_side": "DEBIT", "is_postable": False,
    })
    assert r_parent.status_code == 200, r_parent.text

    r_child = ceo.post("/api/gl/accounts", json={
        "code": "1050", "name": "SAR Restricted Escrow", "classification": "ASSET",
        "normal_side": "DEBIT", "is_postable": True, "parent_code": "100", "allowed_currency": "SAR",
    })
    assert r_child.status_code == 200, r_child.text

    # Posting directly to non-postable parent "100" MUST be rejected!
    assert ceo.post("/api/gl/journal", json={
        "entry_date": "2026-01-05", "currency": "USD", "description": "Illegal parent post",
        "lines": [{"account_code": "100", "debit": "100.00"}, {"account_code": "3000", "credit": "100.00"}],
    }).status_code == 400

    # Posting USD to SAR-restricted account "1050" MUST be rejected!
    assert ceo.post("/api/gl/journal", json={
        "entry_date": "2026-01-05", "currency": "USD", "description": "Wrong currency post",
        "lines": [{"account_code": "1050", "debit": "100.00"}, {"account_code": "3000", "credit": "100.00"}],
    }).status_code == 400

    # 2. GOLDEN SCENARIO STEP A: Formal Opening Balance FY2026 ($50,000.00 USD Cash / $50,000.00 Equity)
    ob = ceo.post("/api/gl/opening-balances", json={
        "fiscal_year": "2026", "entry_date": "2026-01-01", "currency": "USD",
        "document_ref": "AUDITED-BS-2025-12-31",
        "lines": [
            {"account_code": "1000", "payment_account_id": 1, "debit": "50000.00"},
            {"account_code": "3000", "credit": "50000.00"},
        ],
    })
    assert ob.status_code == 200, ob.text
    # Duplicate opening balance for FY2026 USD MUST be rejected (409)!
    assert ceo.post("/api/gl/opening-balances", json={
        "fiscal_year": "2026", "entry_date": "2026-01-01", "currency": "USD",
        "document_ref": "DUP-BS",
        "lines": [
            {"account_code": "1000", "payment_account_id": 1, "debit": "50000.00"},
            {"account_code": "3000", "credit": "50000.00"},
        ],
    }).status_code == 409

    # 3. GOLDEN SCENARIO STEP B: Revenue ($12,000.00) & Fuel Expense ($3,250.50)
    assert ceo.post("/api/gl/journal", json={
        "entry_date": "2026-01-10", "currency": "USD", "description": "Golden Vessel Commission Revenue",
        "lines": [{"account_code": "1000", "debit": "12000.00"}, {"account_code": "4000", "credit": "12000.00"}],
    }).status_code == 200
    assert ceo.post("/api/gl/journal", json={
        "entry_date": "2026-01-15", "currency": "USD", "description": "Golden Fleet Fuel Expense",
        "lines": [{"account_code": "5100", "debit": "3250.50"}, {"account_code": "1000", "credit": "3250.50"}],
    }).status_code == 200

    # 4. GOLDEN SCENARIO STEP C: Foreign Monetary Account (7,500.00 SAR @ 3.75 = $2,000.00 USD Revenue)
    sar_id = ceo.post("/api/accounts", json={
        "name": "SAR Treasury Bank", "type": "BANK", "currency": "SAR",
        "bank_name": "SNB", "account_ref": "8800",
    }).json()["id"]
    with m.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        gl.post_journal_entry(
            conn, entry_date="2026-01-20", currency="SAR",
            description="Golden SAR Deal Revenue", source_type="GOLDEN", source_id="sar-rev-1",
            actor="ceo", fx_rate_to_functional=Decimal("3.750000"),
            lines=[
                {"account_code": "1000", "payment_account_id": sar_id, "debit_minor": 750000, "credit_minor": 0, "memo": "SAR In"},
                {"account_code": "4000", "debit_minor": 0, "credit_minor": 750000, "memo": "SAR Rev"},
            ],
        )

    # 5. GOLDEN SCENARIO STEP D: Period-End Unrealized FX Revaluation at closing rate SAR=4.00
    # Carrying value = 7,500 / 3.75 = $2,000.00; Revalued = 7,500 / 4.00 = $1,875.00 -> Unrealized FX Loss = -$125.00!
    reval = ceo.post("/api/gl/fx-revaluation", json={
        "period": "2026-01", "entry_date": "2026-01-31", "closing_rates": {"SAR": "4.00"},
    })
    assert reval.status_code == 200, reval.text
    rv = reval.json()
    assert rv["journal_posted"] is True
    assert Decimal(str(rv["total_unrealized_loss_usd"])) == Decimal("125.00")
    assert Decimal(str(rv["net_fx_impact_usd"])) == Decimal("-125.00")

    # Duplicate FX revaluation for 2026-01 MUST be rejected (409)!
    assert ceo.post("/api/gl/fx-revaluation", json={
        "period": "2026-01", "entry_date": "2026-01-31", "closing_rates": {"SAR": "4.00"},
    }).status_code == 409

    # 6. GOLDEN STATEMENT PROOF (Hand-calculated expected values vs API):
    #    Revenue  = 12,000.00 + 2,000.00 = 14,000.00
    #    Expenses =  3,250.50 +   125.00 =  3,375.50
    #    Net Inc  = 14,000.00 - 3,375.50 = 10,624.50
    #    Assets   = 50,000.00 + 12,000.00 - 3,250.50 + 2,000.00 - 125.00 = 60,624.50
    #    Equity + Net Income = 50,000.00 + 10,624.50 = 60,624.50
    fs = acc.get("/api/gl/financial-statements", params={"period": "2026-01"}).json()
    inc = fs["income_statement"]
    bs = fs["balance_sheet"]
    assert Decimal(str(inc["total_revenue_usd"])) == Decimal("14000.00")
    assert Decimal(str(inc["total_expense_usd"])) == Decimal("3375.50")
    assert Decimal(str(inc["net_income_usd"])) == Decimal("10624.50")
    assert Decimal(str(bs["total_assets_usd"])) == Decimal("60624.50")
    assert Decimal(str(bs["total_equity_usd"])) == Decimal("50000.00")
    assert Decimal(str(bs["total_liabilities_and_equity_usd"])) == Decimal("60624.50")
    assert bs["accounting_equation_balanced"] is True
    assert bs["equation_variance_minor"] == 0
    assert fs["trial_balance_reconciled"] is True


# =====================================================================
# 3. TRANSACTIONAL OUTBOX WORKER: DISPATCH, BACKOFF, DEAD-LETTER & REPLAY
# =====================================================================
def test_md_04_transactional_outbox_worker_retry_dead_letter_and_replay(tmp_path):
    m, _, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")

    # Seed 1 outbox event via manual journal entry
    assert ceo.post("/api/gl/journal", json={
        "entry_date": "2026-12-18", "currency": "USD", "description": "Outbox test entry",
        "lines": [{"account_code": "1000", "debit": "250.00"}, {"account_code": "4000", "credit": "250.00"}],
    }).status_code == 200

    # Normal API outbox process dispatches it cleanly
    proc1 = ceo.post("/api/gl/outbox/process").json()
    assert proc1["claimed"] == 1 and proc1["dispatched"] == 1 and proc1["dead_lettered"] == 0

    # Seed a 2nd outbox event and simulate failing external webhook consumer -> retry -> DEAD_LETTER -> replay!
    assert ceo.post("/api/gl/journal", json={
        "entry_date": "2026-12-18", "currency": "USD", "description": "Outbox DLQ test entry",
        "lines": [{"account_code": "1000", "debit": "100.00"}, {"account_code": "4000", "credit": "100.00"}],
    }).status_code == 200

    def _failing_consumer(evt):
        raise ConnectionError("Downstream ERP unreachable")

    with m.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        r1 = gl.process_outbox_batch(conn, worker_id="w1", handler=_failing_consumer, max_attempts=2, base_backoff_sec=0)
        assert r1["retried"] == 1 and r1["dead_lettered"] == 0
        # Second failure exhausts max_attempts=2 -> routed to DEAD_LETTER!
        r2 = gl.process_outbox_batch(conn, worker_id="w1", handler=_failing_consumer, max_attempts=2, base_backoff_sec=0)
        assert r2["dead_lettered"] == 1
        dlq_event_id = r2["event_ids"][0]

    dlq_list = ceo.get("/api/gl/outbox", params={"status": "DEAD_LETTER"}).json()["events"]
    assert len(dlq_list) == 1 and dlq_list[0]["event_id"] == dlq_event_id

    # Controlled CEO replay re-queues to PENDING -> next worker batch dispatches cleanly!
    rep = ceo.post(f"/api/gl/outbox/{dlq_event_id}/replay")
    assert rep.status_code == 200 and rep.json()["status"] == "PENDING"
    proc2 = ceo.post("/api/gl/outbox/process").json()
    assert proc2["dispatched"] == 1 and proc2["dead_lettered"] == 0


# =====================================================================
# 4. LIVE POSTGRESQL 16 E2E (MIGRATIONS 001 + 002 + 003 + 004)
# =====================================================================
@pytest.mark.skipif(not PG_MASTER_LIVE, reason="Live PostgreSQL 16 master DB not running")
def test_md_05_pg16_e2e_coa_opening_balances_statements_reval_and_skip_locked_outbox():
    import psycopg
    with psycopg.connect(PG_MASTER_URL, autocommit=True) as cn:
        cn.execute("ALTER TABLE gl_journal_lines DISABLE TRIGGER trg_gl_lines_immutable")
        cn.execute("ALTER TABLE gl_journal_entries DISABLE TRIGGER trg_gl_entries_immutable")
        cn.execute("ALTER TABLE gl_journal_entries DISABLE TRIGGER trg_gl_entry_balance_check")
        try:
            cn.execute(
                """TRUNCATE TABLE
                    reconciliation_discrepancies, reconciliation_runs, financial_settlements,
                    account_balance_projections, account_reservations,
                    gl_reversal_allocations, gl_journal_lines, gl_journal_entries,
                    gl_bank_reconciliations, gl_fiscal_periods, financial_outbox,
                    payment_state_transitions, idempotency_keys, payments, payment_accounts, audit_logs
                   RESTART IDENTITY CASCADE"""
            )
            cn.execute("DELETE FROM gl_accounts WHERE code IN ('100', '1050')")
            cn.execute(
                """INSERT INTO payment_accounts
                   (name, type, currency, bank_name, account_ref, is_active, created_at, owner_scope, gl_account_code)
                   VALUES
                   ('PG USD Treasury', 'BANK', 'USD', 'PG Bank', '1111', 1, '2026-01-01 00:00', 'ARKANOS_ENERGY', '1000'),
                   ('PG SAR Treasury', 'BANK', 'SAR', 'PG SAR', '2222', 1, '2026-01-01 00:00', 'ARKANOS_ENERGY', '1000')"""
            )
        finally:
            cn.execute("ALTER TABLE gl_journal_lines ENABLE TRIGGER trg_gl_lines_immutable")
            cn.execute("ALTER TABLE gl_journal_entries ENABLE TRIGGER trg_gl_entries_immutable")
            cn.execute("ALTER TABLE gl_journal_entries ENABLE TRIGGER trg_gl_entry_balance_check")

    with db_layer.transaction("", PG_MASTER_URL) as conn:
        # 1. Non-postable parent COA + currency-restricted leaf
        gl.create_gl_account(conn, code="100", name="Assets Summary", classification="ASSET", normal_side="DEBIT", is_postable=False)
        gl.create_gl_account(conn, code="1050", name="SAR Only", classification="ASSET", normal_side="DEBIT", is_postable=True, parent_code="100", allowed_currency="SAR")
        with pytest.raises(Exception):
            gl.post_journal_entry(
                conn, entry_date="2026-01-02", currency="USD", description="Bad parent",
                source_type="TEST", source_id="bad-1", actor="ceo",
                lines=[{"account_code": "100", "debit_minor": 1000, "credit_minor": 0},
                       {"account_code": "3000", "debit_minor": 0, "credit_minor": 1000}],
            )

        # 2. Opening Balance + SAR Revenue + FX Revaluation -> Balanced Statements on Live PG16!
        gl.post_opening_balances(
            conn, fiscal_year="2026", entry_date="2026-01-01", currency="USD",
            document_ref="PG-OPEN-2026", actor="ceo", rates_dec={"USD": Decimal("1")},
            lines=[{"account_code": "1000", "payment_account_id": 1, "debit": "25000.00"},
                   {"account_code": "3000", "credit": "25000.00"}],
        )
        gl.post_journal_entry(
            conn, entry_date="2026-01-15", currency="SAR", description="PG SAR Inflow",
            source_type="PG_REV", source_id="sar-1", actor="ceo", fx_rate_to_functional=Decimal("3.750000"),
            lines=[{"account_code": "1000", "payment_account_id": 2, "debit_minor": 375000, "credit_minor": 0},
                   {"account_code": "4000", "debit_minor": 0, "credit_minor": 375000}],
        )
        rv = gl.run_fx_period_revaluation(
            conn, period="2026-01", entry_date="2026-01-31",
            closing_rates={"SAR": Decimal("4.000000")}, actor="ceo",
        )
        assert rv["journal_posted"] is True and Decimal(str(rv["total_unrealized_loss_usd"])) == Decimal("62.50")

        fs = gl.compute_financial_statements(conn, period="2026-01")
        assert fs["balance_sheet"]["accounting_equation_balanced"] is True
        assert Decimal(str(fs["income_statement"]["net_income_usd"])) == Decimal("937.50")  # 1000 - 62.50
        assert Decimal(str(fs["balance_sheet"]["total_assets_usd"])) == Decimal("25937.50")

        # 3. Live PG16 FOR UPDATE SKIP LOCKED Outbox Worker
        delivered: list[str] = []
        res = gl.process_outbox_batch(conn, worker_id="pg-worker-1", handler=lambda e: delivered.append(e["event_id"]))
        assert res["dispatched"] == 3 and len(delivered) == 3
