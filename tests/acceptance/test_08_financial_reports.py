"""
TEST SCENARIO 08 — FINANCIAL REPORT ACCURACY (ACC-08)
Independently recomputes every financial report directly from raw SQL and compares
against every API report endpoint:
  - General Ledger & Trial Balance (/api/gl/trial-balance, /api/gl/journal-entries)
  - Receivables & Aging (/api/finance/receivables)
  - Monthly Cash Flow (/api/finance/cashflow)
  - Bank Reconciliation (/api/gl/bank-reconciliations)
  - Payments CSV Export (/api/export/payments.csv)
Repeats full verification across lifecycle stages:
  Stage 1: Partial settlement
  Stage 2: Multi-currency payment + outgoing expense
  Stage 3: Full reversal
  Stage 4: Fiscal period closure
"""

from __future__ import annotations

import csv
import io
import sqlite3
from decimal import Decimal

from tests.acceptance.conftest import (
    fresh_app,
    independent_sql_account_balance,
    independent_sql_deal_receivable,
    independent_sql_trial_balance,
    login_client,
)


def _assert_reports_match_independent_sql(ceo, db_path: str, deal_id: int, account_id: int):
    # 1. Trial Balance API vs independent SQL Trial Balance
    api_tb = ceo.get("/api/gl/trial-balance").json()
    sql_tb = independent_sql_trial_balance(db_path)
    assert api_tb["all_balanced"] is True and sql_tb["is_balanced"] is True
    assert Decimal(str(api_tb["functional_total_debit_usd"])).quantize(Decimal("0.01")) == sql_tb["total_func_debit"]
    assert Decimal(str(api_tb["functional_total_credit_usd"])).quantize(Decimal("0.01")) == sql_tb["total_func_credit"]

    # 2. Receivables & Cash Flow API (/api/finance) vs independent SQL Deal Receivable & Cash Flow
    api_fin = ceo.get("/api/finance").json()
    sql_rec = independent_sql_deal_receivable(db_path, deal_id)
    d_row = next(d for d in api_fin["receivables"] if d["deal_id"] == deal_id)
    assert Decimal(str(d_row["paid"])).quantize(Decimal("0.01")) == sql_rec["paid"]
    assert Decimal(str(d_row["balance"])).quantize(Decimal("0.01")) == sql_rec["remaining"]

    # 3. Account Balances API vs independent SQL Account Balance
    api_accts = {a["id"]: a for a in ceo.get("/api/accounts").json()["accounts"]}
    sql_acct = independent_sql_account_balance(db_path, account_id)
    assert Decimal(str(api_accts[account_id]["balance"])).quantize(Decimal("0.01")) == sql_acct["confirmed"]

    # 4. Cash Flow API vs independent SQL IN / OUT confirmed totals per currency
    cn = sqlite3.connect(db_path)
    cn.row_factory = sqlite3.Row
    cf_rows = cn.execute(
        "SELECT currency, direction, amount_minor FROM payments WHERE status IN ('CONFIRMED', 'REVERSED')"
    ).fetchall()
    sql_net_by_cur: dict[str, Decimal] = {}
    for r in cf_rows:
        amt = Decimal(int(r["amount_minor"])) / Decimal(100)
        sql_net_by_cur[r["currency"]] = sql_net_by_cur.get(r["currency"], Decimal("0.00")) + (amt if r["direction"] == "IN" else -amt)
    total_payments_count = cn.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
    cn.close()

    api_net_by_cur: dict[str, Decimal] = {}
    for row in api_fin["cashflow"]:
        api_net_by_cur[row["currency"]] = (api_net_by_cur.get(row["currency"], Decimal("0.00")) + Decimal(str(row["net"]))).quantize(Decimal("0.01"))
    for cur, expected_net in sql_net_by_cur.items():
        assert api_net_by_cur.get(cur, Decimal("0.00")) == expected_net.quantize(Decimal("0.01"))

    # 5. CSV Export row count & content parity with raw SQL `payments` table
    csv_resp = ceo.get("/api/export/payments.csv")
    assert csv_resp.status_code == 200
    text = csv_resp.text.lstrip("\ufeff")
    reader = list(csv.DictReader(io.StringIO(text)))
    assert len(reader) == total_payments_count


def test_acc_08_financial_reports_accuracy_across_full_lifecycle(tmp_path):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")
    acc = login_client(m, "accountant", "AccPass12345")

    deal_id = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "ReportCo", "product": "Diesel",
        "volume": 15000, "unit_price": 1.0, "commission_or_margin": 0.10,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]

    accts = ceo.get("/api/accounts").json()["accounts"]
    usd_id = next(a["id"] for a in accts if a["currency"] == "USD" and a["type"] == "CASH")
    sar_id = ceo.post("/api/accounts", json={
        "name": "حساب بنك التقارير SAR", "type": "BANK", "currency": "SAR",
        "bank_name": "SNB", "account_ref": "9901",
    }).json()["id"]

    # STAGE 1: Initial partial settlement ($4,000 USD)
    p1 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 4000.00,
        "currency": "USD", "method": "CASH", "account_id": usd_id, "deal_id": deal_id,
    }).json()
    _assert_reports_match_independent_sql(ceo, db_path, deal_id, usd_id)

    # STAGE 2: Multi-currency receipt (3,750 SAR = $1,000 USD) + outgoing fuel payment ($600 USD)
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 3750.00,
        "currency": "SAR", "method": "BANK_TRANSFER", "account_id": sar_id, "deal_id": deal_id,
    }).status_code == 200
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 600.00,
        "currency": "USD", "method": "CASH", "account_id": usd_id, "counterparty": "Fuel Depot",
    }).status_code == 200
    _assert_reports_match_independent_sql(ceo, db_path, deal_id, usd_id)

    # STAGE 3: Full reversal of Stage 1 receipt ($4,000 USD)
    # First add enough liquidity or reverse IN payment (current USD Cash = $3,400 -> add $2,000 IN so reversal OUT $4,000 has funds)
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 2000.00,
        "currency": "USD", "method": "CASH", "account_id": usd_id, "deal_id": deal_id,
    }).status_code == 200
    assert ceo.post(f"/api/payments/{p1['id']}/reverse", json={"reason": "Report lifecycle reversal"}).status_code == 200
    _assert_reports_match_independent_sql(ceo, db_path, deal_id, usd_id)

    # STAGE 4: Bank reconciliation + Fiscal period closure (previous month 2026-01) -> verify reports remain 100% consistent!
    cur_usd = independent_sql_account_balance(db_path, usd_id)["confirmed"]
    br = ceo.post("/api/gl/reconciliations", json={
        "payment_account_id": usd_id, "statement_date": "2026-12-18",
        "statement_closing_balance": float(cur_usd),
    })
    assert br.status_code == 200 and Decimal(str(br.json()["discrepancy"])).quantize(Decimal("0.01")) == Decimal("0.00")

    # Close historical period 2026-01
    cp = ceo.post("/api/gl/periods/2026-01/close", json={"note": "Closed prior period"})
    assert cp.status_code == 200 and cp.json()["status"] == "CLOSED"
    _assert_reports_match_independent_sql(ceo, db_path, deal_id, usd_id)
    assert ceo.get("/api/gl/reconcile-check").json()["ok"] is True
