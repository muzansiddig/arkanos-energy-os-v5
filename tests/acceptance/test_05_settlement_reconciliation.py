"""
TEST SCENARIO 05 — FINANCIAL SETTLEMENT & RECONCILIATION (ACC-05)
Builds a deterministic multi-currency controlled dataset:
  - Deal #1 (USD): $10,000.00 -> Paid $3,500.00 USD + 7,500.00 SAR (@ 3.75 = $2,000.00 USD) = $5,500.00 paid, $4,500.00 remaining
  - FX rate updated SAR: 3.75 -> 4.00 (proves Deal #1 historical $2,000 USD settlement stays FROZEN!)
  - Deal #2 (USD): $8,000.00 -> Paid 8,000.00 SAR (@ new 4.00 = $2,000.00 USD) + $2,500.00 USD, then $2,500.00 USD fully reversed -> $2,000.00 net paid, $6,000.00 remaining
  - Outgoing Supplier Payment: $1,200.00 USD from Cash USD account
  - Bank Reconciliation on Cash USD account (exact match + detected discrepancy test)
Independently computes EVERY expected figure and proves exact 0.00 variance!
"""

from __future__ import annotations

from decimal import Decimal

from tests.acceptance.conftest import (
    fresh_app,
    independent_sql_account_balance,
    independent_sql_deal_receivable,
    independent_sql_trial_balance,
    login_client,
)


def test_acc_05_controlled_multicurrency_settlement_and_reconciliation(tmp_path):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")
    acc = login_client(m, "accountant", "AccPass12345")

    sup = ceo.post("/api/suppliers", json={
        "name": "Controlled Supplier SA", "country": "Saudi Arabia",
        "supply_mode": "VESSEL", "chain_hops": 1, "pop_verified": True,
    }).json()

    d1 = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "Alpha Distributors", "product": "Diesel",
        "volume": 10000, "unit_price": 1.0, "commission_or_margin": 0.10,
        "delivery_location": "Port Sudan", "payment_method": "LC",
    }).json()["id"]

    d2 = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "Beta Logistics", "product": "Gasoil",
        "volume": 10000, "unit_price": 0.80, "commission_or_margin": 0.15,
        "delivery_location": "Atbara", "payment_method": "LC",
    }).json()["id"]

    accts = ceo.get("/api/accounts").json()["accounts"]
    usd_cash_id = next(a["id"] for a in accts if a["currency"] == "USD" and a["type"] == "CASH")
    sar_acct_id = ceo.post("/api/accounts", json={
        "name": "حساب بنك SAR", "type": "BANK", "currency": "SAR",
        "bank_name": "Al Rajhi", "account_ref": "7712",
    }).json()["id"]

    # Deal #1 receipts at SAR=3.75
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 3500.00,
        "currency": "USD", "method": "CASH", "account_id": usd_cash_id, "deal_id": d1,
    }).status_code == 200
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 7500.00,  # 7500 / 3.75 = $2,000.00
        "currency": "SAR", "method": "BANK_TRANSFER", "account_id": sar_acct_id, "deal_id": d1,
    }).status_code == 200

    # Update live FX rate SAR: 3.75 -> 4.00
    assert ceo.post("/api/fx", json={"currency": "SAR", "per_usd": 4.00}).status_code == 200

    # Deal #2 receipts at new SAR=4.00
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 8000.00,  # 8000 / 4.00 = $2,000.00
        "currency": "SAR", "method": "BANK_TRANSFER", "account_id": sar_acct_id, "deal_id": d2,
    }).status_code == 200
    p_d2_usd = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 2500.00,
        "currency": "USD", "method": "CASH", "account_id": usd_cash_id, "deal_id": d2,
    }).json()
    # Full reversal of the $2,500 Deal #2 receipt
    assert ceo.post(f"/api/payments/{p_d2_usd['id']}/reverse", json={"reason": "Client cheque bounced"}).status_code == 200

    # Outgoing supplier payment ($1,200.00 USD)
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "SUPPLIER_PAYMENT", "amount": 1200.00,
        "currency": "USD", "method": "CASH", "account_id": usd_cash_id, "supplier_id": sup["id"],
        "counterparty": "Controlled Supplier SA",
    }).status_code == 200

    # =====================================================================
    # INDEPENDENT EXPECTED MATHEMATICAL PROOF vs API & SQL
    # =====================================================================
    # 1. Expected Account Balances:
    #    USD Cash: +3500 +2500 -2500 (rev) -1200 = $2,300.00
    #    SAR Acct: +7500 +8000 = 15,500.00 SAR
    exp_usd_cash = Decimal("2300.00")
    exp_sar_acct = Decimal("15500.00")

    assert independent_sql_account_balance(db_path, usd_cash_id)["confirmed"] == exp_usd_cash
    assert independent_sql_account_balance(db_path, sar_acct_id)["confirmed"] == exp_sar_acct

    api_accts = {a["id"]: Decimal(str(a["balance"])).quantize(Decimal("0.01")) for a in ceo.get("/api/accounts").json()["accounts"]}
    assert api_accts[usd_cash_id] == exp_usd_cash
    assert api_accts[sar_acct_id] == exp_sar_acct

    # 2. Expected Deal Receivables (with historical FX snapshots frozen!):
    #    Deal #1: Total $10,000.00 - Paid ($3,500 + $2,000 @ 3.75) = $4,500.00 remaining
    #    Deal #2: Total $8,000.00  - Paid ($2,000 @ 4.00 + $2,500 - $2,500) = $6,000.00 remaining
    ind_d1 = independent_sql_deal_receivable(db_path, d1)
    ind_d2 = independent_sql_deal_receivable(db_path, d2)
    assert ind_d1 == {"total": Decimal("10000.00"), "paid": Decimal("5500.00"), "remaining": Decimal("4500.00")}
    assert ind_d2 == {"total": Decimal("8000.00"), "paid": Decimal("2000.00"), "remaining": Decimal("6000.00")}

    api_fin = ceo.get("/api/finance").json()
    rec_by_id = {r["deal_id"]: r for r in api_fin["receivables"]}
    assert Decimal(str(rec_by_id[d1]["paid"])).quantize(Decimal("0.01")) == Decimal("5500.00")
    assert Decimal(str(rec_by_id[d1]["balance"])).quantize(Decimal("0.01")) == Decimal("4500.00")
    assert Decimal(str(rec_by_id[d2]["paid"])).quantize(Decimal("0.01")) == Decimal("2000.00")
    assert Decimal(str(rec_by_id[d2]["balance"])).quantize(Decimal("0.01")) == Decimal("6000.00")

    # 3. Operational Payments <-> General Ledger Reconciliation: 0 discrepancies!
    gl_recon = ceo.get("/api/gl/reconcile-check").json()
    assert gl_recon["ok"] is True and gl_recon["total_discrepancies"] == 0

    # 4. Independent GL Trial Balance (Functional USD):
    #    Cash & Bank Treasury (1000): +3500 +2000 +2000 +2500 -2500 -1200 = net Dr $6,300.00
    #    Accounts Receivable Deals (1100): net Cr $7,500.00
    #    Supplier Purchases (5000): net Dr $1,200.00
    ind_tb = independent_sql_trial_balance(db_path)
    assert ind_tb["is_balanced"] is True
    net_treasury = ind_tb["by_code"]["1000"]["func_dr"] - ind_tb["by_code"]["1000"]["func_cr"]
    net_ar = ind_tb["by_code"]["1100"]["func_cr"] - ind_tb["by_code"]["1100"]["func_dr"]
    net_cogs = ind_tb["by_code"]["5000"]["func_dr"] - ind_tb["by_code"]["5000"]["func_cr"]
    assert net_treasury == Decimal("6300.00")
    assert net_ar == Decimal("7500.00")
    assert net_cogs == Decimal("1200.00")

    # 5. Bank Statement Reconciliation: exact closing balance (0.00 discrepancy) AND discrepancy detection ($2,150 -> -$150.00)
    br_match = ceo.post("/api/gl/reconciliations", json={
        "payment_account_id": usd_cash_id, "statement_date": "2026-12-18",
        "statement_closing_balance": 2300.00,
    })
    assert br_match.status_code == 200, br_match.text
    assert Decimal(str(br_match.json()["discrepancy"])).quantize(Decimal("0.01")) == Decimal("0.00")

    br_diff = ceo.post("/api/gl/reconciliations", json={
        "payment_account_id": usd_cash_id, "statement_date": "2026-12-18",
        "statement_closing_balance": 2150.00,
    })
    assert br_diff.status_code == 200, br_diff.text
    assert br_diff.json()["status"] == "DISCREPANCY"
    assert Decimal(str(br_diff.json()["discrepancy"])).quantize(Decimal("0.01")) == Decimal("-150.00")
