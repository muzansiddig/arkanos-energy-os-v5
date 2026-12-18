"""
TEST SCENARIO 01 — FINANCIAL PAYMENT EXECUTION (ACC-01)
Verifies real payment creation, validation rejection, approval threshold workflow,
immutable FX snapshot preservation, double-entry GL posting, audit history, and
independent SQL balance verification.
"""

from __future__ import annotations

import sqlite3
from decimal import Decimal

from tests.acceptance.conftest import (
    fresh_app,
    independent_sql_account_balance,
    independent_sql_deal_receivable,
    independent_sql_trial_balance,
    login_client,
)


def test_acc_01_financial_payment_execution_and_validation(tmp_path):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")
    acc = login_client(m, "accountant", "AccPass12345")

    # Precondition: Create supplier & qualified USD deal ($20,000)
    assert ceo.post("/api/suppliers", json={
        "name": "Gulf Energy Trading", "country": "UAE",
        "supply_mode": "VESSEL", "chain_hops": 1, "pop_verified": True,
    }).status_code == 200

    d_res = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "Red Sea Fuels Co", "product": "Diesel",
        "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.12,
        "delivery_location": "Port Sudan", "payment_method": "LC",
    })
    assert d_res.status_code == 200
    deal_id = d_res.json()["id"]

    # Negative validation tests: invalid inputs MUST be rejected cleanly
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": -100,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": deal_id,
    }).status_code in (400, 422)

    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 25000,  # exceeds deal total $20,000
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": deal_id,
    }).status_code == 400

    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 100.123,  # excess precision for USD (2 dp)
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": deal_id,
    }).status_code == 400

    # 1. Accountant submits 3,000 USD receipt (below $5,000 threshold -> auto-CONFIRMED & posted to GL)
    p1_res = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 3000.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": deal_id,
        "counterparty": "Red Sea Fuels Co", "reference": "INV-2026-001",
    }, headers={"Idempotency-Key": "acc01-pay-1"})
    assert p1_res.status_code == 200, p1_res.text
    p1 = p1_res.json()
    assert p1["status"] == "CONFIRMED"
    assert p1["gl_entry_no"].startswith("JE-")

    # 2. CEO creates a SAR Bank account (with masked last-4 ref) and Accountant submits 7,500 SAR receipt (= 2,000 USD at default 3.75 SAR/USD)
    sar_acct = ceo.post("/api/accounts", json={
        "name": "حساب بنك الرياض SAR", "type": "BANK", "currency": "SAR",
        "bank_name": "Riyad Bank", "account_ref": "4821",
    }).json()
    p2_res = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 7500.00,
        "currency": "SAR", "method": "BANK_TRANSFER", "account_id": sar_acct["id"], "deal_id": deal_id,
        "counterparty": "Red Sea Fuels Co", "reference": "INV-2026-002-SAR",
    }, headers={"Idempotency-Key": "acc01-pay-2"})
    assert p2_res.status_code == 200, p2_res.text
    p2 = p2_res.json()
    assert p2["status"] == "CONFIRMED"
    assert p2["gl_entry_no"].startswith("JE-")

    # 3. Accountant submits 6,000 USD receipt (> $5,000 threshold -> PENDING, NO GL entry yet!)
    p3_res = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": deal_id,
        "counterparty": "Red Sea Fuels Co", "reference": "INV-2026-003",
    }, headers={"Idempotency-Key": "acc01-pay-3"})
    assert p3_res.status_code == 200
    p3 = p3_res.json()
    assert p3["status"] == "PENDING"

    # Verify PENDING payment did NOT create a premature GL journal entry
    cn = sqlite3.connect(db_path)
    cn.row_factory = sqlite3.Row
    assert cn.execute(
        "SELECT COUNT(*) FROM gl_journal_entries WHERE source_type='PAYMENT' AND source_id=?",
        (str(p3["id"]),),
    ).fetchone()[0] == 0

    # 4. CEO approves p3 -> transitions to CONFIRMED and posts balanced GL entry
    ap3 = ceo.post(f"/api/payments/{p3['id']}/approve", headers={"Idempotency-Key": "acc01-app-3"})
    assert ap3.status_code == 200
    assert ap3.json()["status"] == "CONFIRMED"
    assert ap3.json()["gl_entry_no"].startswith("JE-")

    # INDEPENDENT DATABASE & ACCOUNTING VERIFICATION
    # (a) Exact row counts: 3 payments, 3 posted GL entries, 3 audit records for payments
    assert cn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 3
    assert cn.execute("SELECT COUNT(*) FROM gl_journal_entries WHERE status='POSTED'").fetchone()[0] == 3

    # (b) Verify FX snapshot persisted on SAR payment
    p2_row = cn.execute("SELECT currency, amount_minor, usd_equivalent_minor, fx_snapshot_id, fx_snapshot_json FROM payments WHERE id=?", (p2["id"],)).fetchone()
    assert p2_row["currency"] == "SAR"
    assert p2_row["amount_minor"] == 750000
    assert p2_row["usd_equivalent_minor"] == 200000  # 7500 / 3.75 = 2000.00 USD
    assert p2_row["fx_snapshot_id"] is not None
    assert "3.75" in p2_row["fx_snapshot_json"]

    # (c) Verify audit trail contains payment creation & approval events and passes cryptographic check
    audit_actions = [r[0] for r in cn.execute("SELECT action FROM audit_logs WHERE entity='payment'").fetchall()]
    assert audit_actions.count("CREATE_PAYMENT") == 3
    assert audit_actions.count("APPROVE_PAYMENT") == 1
    cn.close()
    assert ceo.get("/api/audit/verify").json()["ok"] is True

    # (d) Independent SQL account balances == API account balances
    ind_usd = independent_sql_account_balance(db_path, 1)
    ind_sar = independent_sql_account_balance(db_path, sar_acct["id"])
    assert ind_usd["confirmed"] == Decimal("9000.00")  # 3000 + 6000
    assert ind_sar["confirmed"] == Decimal("7500.00")

    api_accts = {a["id"]: a for a in ceo.get("/api/accounts").json()["accounts"]}
    assert Decimal(str(api_accts[1]["balance"])).quantize(Decimal("0.01")) == ind_usd["confirmed"]
    assert Decimal(str(api_accts[sar_acct["id"]]["balance"])).quantize(Decimal("0.01")) == ind_sar["confirmed"]

    # (e) Independent SQL deal receivable == expected ($20,000 - $3,000 - $2,000 - $6,000 = $9,000)
    ind_rec = independent_sql_deal_receivable(db_path, deal_id)
    assert ind_rec["paid"] == Decimal("11000.00")
    assert ind_rec["remaining"] == Decimal("9000.00")

    # (f) Independent SQL Trial Balance is 100% balanced in both transaction & functional USD currency
    ind_tb = independent_sql_trial_balance(db_path)
    assert ind_tb["is_balanced"] is True
    assert ind_tb["total_func_debit"] == Decimal("11000.00")
    assert ind_tb["total_func_credit"] == Decimal("11000.00")
    # Cash & Bank Treasury (1000) debited 11,000 USD functional; Accounts Receivable Deals (1100) credited 11,000 USD
    assert ind_tb["by_code"]["1000"]["func_dr"] == Decimal("11000.00")
    assert ind_tb["by_code"]["1100"]["func_cr"] == Decimal("11000.00")
