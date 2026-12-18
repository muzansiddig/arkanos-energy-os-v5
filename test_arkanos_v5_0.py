"""
ARKANOS ENERGY OS v5.0-ENTERPRISE — Comprehensive Automated Test Suite

Covers all 15 test categories in the Master Engineering Execution Prompt:
1. Original v4.3 Regression + v5.0 Baseline Scenarios
2. Authorization & Role-Based Access Control (RBAC)
3. Payment Creation & Input Validation
4. Deal Partial/Full/Overpayment/Cancel Workflows
5. Approval Workflow & Segregation of Duties
6. Payment Rejection Workflow
7. Account Management & Default Account Initialization
8. Balance Validation, Pending Reservations, Overdraft Protection
9. Freight Receipt & Trip Collection Workflow
10. Currency, Historical FX Preservation, and Decimal Precision
11. Reversal Integrity & Accounting Reconciliation
12. Financial Reporting, Search/Filtering, Pagination, CSV Export, Vouchers & Statements
13. Alerts Engine (All 9 Rules, Boundaries & Windows)
14. Audit Log Hash Chain Verification & Tamper/Missing-Hash Detection
15. Reliability: Real v4.3->v5.0 Migration, Rollback, Backup/Restore, Concurrency,
    Idempotency, DB Constraints, Large History (>200), Sensitive Data & Frontend UI Checks

Run:
    python -m pytest -v test_arkanos_v5_0.py
"""

import csv
import importlib
import io
import os
import shutil
import sqlite3
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

H = {"X-Requested-With": "arkanos"}


def _fresh_app(tmp_dir: str, extra_env: dict | None = None):
    """Load arkanos_energy_os_v5_0 against a clean temporary SQLite database."""
    db_path = os.path.join(tmp_dir, "arkanos_test.db")
    backup_dir = os.path.join(tmp_dir, "backups")
    env = {
        "ARKANOS_DB": db_path,
        "ARKANOS_BACKUP_DIR": backup_dir,
        "ARKANOS_CEO_PASS": "CeoPass12345",
        "ARKANOS_BROKER_PASS": "BrokerPass12345",
        "ARKANOS_OPS_PASS": "OpsPass12345",
        "ARKANOS_ACC_PASS": "AccPass12345",
        "ARKANOS_WEBHOOK_SECRET": "whsecret",
        "ARKANOS_MIN_MARGIN_VESSEL": "2.0",
        "ARKANOS_APPROVAL_THRESHOLD_USD": "5000",
        "ARKANOS_RECEIVABLE_DUE_DAYS": "30",
        "ARKANOS_TRANSIT_ALERT_HOURS": "72",
    }
    if extra_env:
        env.update(extra_env)
    os.environ.update(env)
    if "arkanos_energy_os_v5_0" in sys.modules:
        m = importlib.reload(sys.modules["arkanos_energy_os_v5_0"])
    else:
        import arkanos_energy_os_v5_0 as m
    # Clear rate limits & sessions between isolated tests
    m.SESSIONS.clear()
    m.LOGIN_ATTEMPTS.clear()
    return m, db_path, backup_dir


def _client(m, user=None, pw=None) -> TestClient:
    c = TestClient(m.app)
    c.headers.update(H)
    if user:
        r = c.post("/api/auth/login", json={"username": user, "password": pw})
        assert r.status_code == 200, f"Login failed for {user}: {r.text}"
    return c


# =====================================================================
# 1. FULL v4.3 REGRESSION + ORIGINAL v5.0 BASELINE SCENARIOS
# =====================================================================
def test_01_v4_3_regression_and_v5_0_baseline(tmp_path):
    m, db_path, _ = _fresh_app(str(tmp_path))
    anon = TestClient(m.app)

    # CSRF protection
    assert anon.post("/api/auth/login", json={"username": "ceo", "password": "x"}).status_code == 403
    bad = _client(m)
    assert bad.post("/api/auth/login", json={"username": "ceo", "password": "wrong"}).status_code == 401

    ceo = _client(m, "ceo", "CeoPass12345")
    broker = _client(m, "broker", "BrokerPass12345")
    ops = _client(m, "dispatcher", "OpsPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    # Trucks & Trips: hours added on delivery only
    assert ceo.post("/api/trucks", json={"plate_number": "A1"}).status_code == 200
    trip = {
        "truck_plate": "A1", "driver_name": "<b>x</b>", "route": "a->b",
        "loaded_liters": 1000, "freight_revenue": 100, "hours_used": 10, "currency": "SAR",
    }
    assert ceo.post("/api/trips", json=trip).status_code == 200
    d = ceo.get("/api/dashboard-data").json()
    assert d["version"] == "5.0-ENTERPRISE"
    assert d["trucks"][0]["operating_hours"] == 0
    assert ceo.post("/api/trips/1/deliver", json={"delivered_liters": 2000}).status_code == 400
    assert ceo.post("/api/trips/1/deliver", json={"delivered_liters": 990}).status_code == 200
    assert ceo.post("/api/trips/1/deliver", json={}).status_code == 400
    d = ceo.get("/api/dashboard-data").json()
    assert d["trucks"][0]["operating_hours"] == 10

    # Cancelled trip excluded from profits
    assert ceo.post("/api/trips", json={**trip, "currency": "USD"}).status_code == 200
    assert ceo.post("/api/trips/2/cancel").status_code == 200
    d = ceo.get("/api/dashboard-data").json()
    assert d["kpis"]["total_trip_profit"] == {"SAR": 75.0}

    # Separate currencies for maintenance & reserve
    assert ops.post("/api/maintenance", json={"truck_plate": "A1", "cost": 5, "currency": "SAR"}).status_code == 200
    d = ceo.get("/api/dashboard-data").json()
    assert d["kpis"]["reserve_balance"] == {"SAR": 20.0}
    assert d["trucks"][0]["reserve_balance"] == {"SAR": 20.0}

    # Deal margin floor & v5 payment-only enforcement
    deal = {
        "deal_type": "B2B_VESSEL", "client_name": "Client", "product": "Diesel",
        "volume": 6000, "unit_price": 700, "commission_or_margin": 1.0,
        "delivery_location": "Port", "payment_method": "LC",
    }
    assert broker.post("/api/deals", json=deal).status_code == 400
    assert broker.post("/api/deals", json={**deal, "commission_or_margin": 3.0}).status_code == 200
    assert broker.patch("/api/deals/1", json={"paid_amount": 100}).status_code == 400
    assert broker.patch("/api/deals/1", json={"docs_stage": "CANCELLED"}).status_code == 200
    assert ceo.get("/api/dashboard-data").json()["kpis"]["expected_commission"] == {}

    # Role isolation
    b = broker.get("/api/dashboard-data").json()
    assert "net_profit" not in b["trips"][0] and b["trucks"] == []
    o = ops.get("/api/dashboard-data").json()
    assert o["deals"] == [] and o["suppliers"] == []
    assert broker.get("/api/export/trips.csv").status_code == 403
    assert ops.get("/api/export/deals.csv").status_code == 403

    # XSS protection in waybill
    assert "<b>x" not in ceo.get("/api/docs/waybill/1").text

    # WhatsApp webhook
    assert anon.post("/webhook/whatsapp", json={"from": "1", "body": "باخرة"}).status_code == 403
    ok = anon.post("/webhook/whatsapp", json={"from": "1", "body": "باخرة"}, headers={"X-Webhook-Secret": "whsecret"})
    assert ok.status_code == 200 and ok.json()["intent"] == "VESSEL"

    # Change password
    assert ceo.post("/api/auth/change-password", json={"old_password": "bad", "new_password": "NewPass12345"}).status_code == 400
    assert ceo.post("/api/auth/change-password", json={"old_password": "CeoPass12345", "new_password": "NewPass12345"}).status_code == 200
    _client(m, "ceo", "NewPass12345")

    # Audit log contains failed login
    logs = ceo.get("/api/dashboard-data").json()["audit_logs"]
    assert any(a["action"] == "LOGIN_FAILED" for a in logs)

    # FX rates
    d = ceo.get("/api/dashboard-data?display=USD").json()
    assert d["kpis_total"]["total_trip_profit"]["total"] == 20.0
    assert broker.post("/api/fx", json={"currency": "SDG", "per_usd": 600}).status_code == 403
    assert ceo.post("/api/fx", json={"currency": "USD", "per_usd": 2}).status_code == 400
    assert ceo.post("/api/fx", json={"currency": "SDG", "per_usd": 600}).status_code == 200
    assert ceo.get("/api/dashboard-data?display=SDG").json()["kpis_total"]["total_trip_profit"]["total"] == 12000.0
    assert ceo.get("/api/dashboard-data?display=AED").json()["kpis_total"]["total_trip_profit"]["total"] == 73.45

    # ===== v5.0 Core Payment, Approval, Reversal, Freight & Audit Flow =====
    assert broker.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 1, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 2,
    }).status_code == 403
    assert broker.post("/api/deals", json={
        **deal, "deal_type": "B2C_TRUCK", "volume": 20000, "unit_price": 1,
        "commission_or_margin": 0.1, "due_date": "2026-12-01",
    }).status_code == 200  # Deal #2: 20,000 USD

    def pay(c, **kw):
        body = {
            "direction": "IN", "category": "DEAL_RECEIPT", "amount": 1000,
            "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": 2,
        }
        body.update(kw)
        return c.post("/api/payments", json=body)

    # USD 3,000 partial receipt -> auto CONFIRMED
    r = pay(acc, amount=3000)
    assert r.status_code == 200 and r.json()["status"] == "CONFIRMED"
    assert r.json()["voucher_no"].startswith("RV-")
    deal2 = [x for x in ceo.get("/api/dashboard-data").json()["deals"] if x["id"] == 2][0]
    assert deal2["paid_amount"] == 3000.0 and deal2["settlement_status"] == "PARTIAL"

    # USD 6,000 receipt -> PENDING (above 5,000 threshold)
    r = pay(acc, amount=6000)
    assert r.status_code == 200 and r.json()["status"] == "PENDING"
    pid_pending = r.json()["id"]
    assert acc.post(f"/api/payments/{pid_pending}/approve").status_code == 403
    assert pay(acc, amount=20000).status_code == 400
    assert pay(acc, method="BANK_TRANSFER").status_code == 400
    assert pay(acc, currency="SAR").status_code == 400
    # Still 3000 before approval
    deal2 = [x for x in ceo.get("/api/dashboard-data").json()["deals"] if x["id"] == 2][0]
    assert deal2["paid_amount"] == 3000.0

    # CEO approves -> deal2 becomes 9000
    assert ceo.post(f"/api/payments/{pid_pending}/approve").status_code == 200
    assert ceo.post(f"/api/payments/{pid_pending}/approve").status_code == 400  # duplicate approval rejected
    deal2 = [x for x in ceo.get("/api/dashboard-data").json()["deals"] if x["id"] == 2][0]
    assert deal2["paid_amount"] == 9000.0

    # Insufficient balance outgoing payment
    out = acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 20000, "currency": "USD",
        "method": "CASH", "account_id": 1,
    })
    assert out.status_code == 200 and out.json()["status"] == "PENDING"
    assert ceo.post(f"/api/payments/{out.json()['id']}/approve").status_code == 400
    assert ceo.post(f"/api/payments/{out.json()['id']}/reject", json={"reason": "no funds"}).status_code == 200

    # Small outgoing payment (1000 USD) -> balance becomes 8000
    small = acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 1000, "currency": "USD",
        "method": "CASH", "account_id": 1,
    })
    assert small.status_code == 200 and small.json()["status"] == "CONFIRMED"
    assert small.json()["voucher_no"].startswith("PV-")
    fin = acc.get("/api/finance").json()
    assert [a for a in fin["accounts"] if a["id"] == 1][0]["balance"] == 8000.0
    assert fin["receivables_by_cur"]["USD"] == 11000.0
    rec2 = [x for x in fin["receivables"] if x["deal_id"] == 2][0]
    assert rec2["due_date"] == "2026-12-01" and rec2["overdue"] is True

    # SAR 100 freight receipt on Trip #1
    fr = acc.post("/api/payments", json={
        "direction": "IN", "category": "FREIGHT_RECEIPT", "amount": 100,
        "currency": "SAR", "method": "CASH", "account_id": 2, "trip_id": 1,
    })
    assert fr.status_code == 200 and fr.json()["status"] == "CONFIRMED"
    trip1 = [x for x in ceo.get("/api/dashboard-data").json()["trips"] if x["id"] == 1][0]
    assert trip1["payment_collected"] == 100.0

    # Reversal of 3,000 USD receipt:
    # - Deal paid recalculates 9000 -> 6000
    # - Independent REV- counter-entry created
    # - Account balance accurately becomes 8000 - 3000 = 5000 (fixing the double-subtraction bug!)
    # - Cashflow net for USD also equals 5000 (exact reconciliation!)
    first_pay = [p for p in fin["payments"] if p["amount"] == 3000.0][0]["id"]
    assert ceo.post(f"/api/payments/{first_pay}/reverse", json={"reason": ""}).status_code == 400
    rev_resp = ceo.post(f"/api/payments/{first_pay}/reverse", json={"reason": "خطأ في الإدخال"})
    assert rev_resp.status_code == 200
    assert rev_resp.json()["reversal_voucher"].startswith("REV-")
    deal2 = [x for x in ceo.get("/api/dashboard-data").json()["deals"] if x["id"] == 2][0]
    assert deal2["paid_amount"] == 6000.0
    fin_after = ceo.get("/api/finance").json()
    assert any(x.get("reversal_of") == first_pay and x["voucher_no"].startswith("REV-") for x in fin_after["payments"])
    usd_acct_bal = [a for a in fin_after["accounts"] if a["id"] == 1][0]["balance"]
    assert usd_acct_bal == 5000.0
    usd_cf_net = sum(r["net"] for r in fin_after["cashflow"] if r["currency"] == "USD")
    assert usd_cf_net == 5000.0

    # Account restrictions
    assert acc.post("/api/accounts", json={"name": "بنك", "type": "BANK", "currency": "USD", "account_ref": "1234567890"}).status_code == 403
    assert ceo.post("/api/accounts", json={"name": "بنك", "type": "BANK", "currency": "USD", "account_ref": "1234567890"}).status_code == 400
    assert ceo.post("/api/accounts", json={"name": "بنك", "type": "BANK", "currency": "USD", "account_ref": "7890"}).status_code == 200

    # Linkage rules
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 1, "currency": "USD",
        "method": "CASH", "account_id": 1, "trip_id": 1,
    }).status_code == 400
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "SUPPLIER_PAYMENT", "amount": 1, "currency": "USD",
        "method": "CASH", "account_id": 1,
    }).status_code == 400

    # Documents, exports, alerts, audit verification
    assert ceo.get("/api/docs/voucher/1").status_code == 200
    assert acc.get("/api/docs/statement", params={"client": "Client"}).status_code == 200
    assert acc.get("/api/export/payments.csv").status_code == 200
    assert broker.get("/api/export/payments.csv").status_code == 403
    assert any(a["type"] == "اعتماد" for a in acc.get("/api/alerts").json()["alerts"]) is False
    assert ceo.get("/api/audit/verify").json()["ok"] is True
    ad = acc.get("/api/dashboard-data")
    assert ad.status_code == 200 and ad.json()["kpis"]["total_trip_profit"] is None

    # Security headers
    assert ceo.get("/").headers["X-Frame-Options"] == "DENY"


# =====================================================================
# 2. AUTHORIZATION MATRIX (RBAC & PRIVILEGE ESCALATION)
# =====================================================================
def test_02_authorization_matrix(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    unauth = _client(m)
    ceo = _client(m, "ceo", "CeoPass12345")
    broker = _client(m, "broker", "BrokerPass12345")
    ops = _client(m, "dispatcher", "OpsPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    # Unauthenticated blocked
    for path in ("/api/finance", "/api/accounts", "/api/payments", "/api/alerts", "/api/audit/verify"):
        assert unauth.get(path).status_code == 401

    # Broker & Dispatcher blocked from finance
    for c in (broker, ops):
        assert c.get("/api/finance").status_code == 403
        assert c.get("/api/accounts").status_code == 403
        assert c.get("/api/payments").status_code == 403
        assert c.post("/api/accounts", json={"name": "Test", "type": "CASH", "currency": "USD"}).status_code == 403
        assert c.post("/api/payments", json={
            "direction": "OUT", "category": "FUEL", "amount": 10, "currency": "USD", "method": "CASH", "account_id": 1,
        }).status_code == 403
        assert c.get("/api/export/payments.csv").status_code == 403
        assert c.get("/api/audit/verify").status_code == 403
        assert c.post("/api/system/backup").status_code == 403
        assert c.post("/api/holding/transfer", json={"amount": 10, "currency": "USD"}).status_code == 403

    # Accountant allowed read finance/payments/accounts & create payments, blocked from executive actions
    assert acc.get("/api/finance").status_code == 200
    assert acc.get("/api/accounts").status_code == 200
    assert acc.get("/api/payments").status_code == 200
    assert acc.post("/api/accounts", json={"name": "AccBank", "type": "BANK", "currency": "USD"}).status_code == 403
    assert acc.post("/api/accounts/1/toggle").status_code == 403
    assert acc.get("/api/audit/verify").status_code == 403
    assert acc.post("/api/system/backup").status_code == 403
    assert acc.post("/api/fx", json={"currency": "SDG", "per_usd": 600}).status_code == 403
    assert acc.post("/api/holding/transfer", json={"amount": 100, "currency": "USD"}).status_code == 403
    assert acc.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C1", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 403
    assert acc.post("/api/trucks", json={"plate_number": "Z9"}).status_code == 403

    # Seed a payment to test approve/reject/reverse RBAC
    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C1", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200
    p1 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }).json()["id"]
    for c in (acc, broker, ops):
        assert c.post(f"/api/payments/{p1}/approve").status_code == 403
        assert c.post(f"/api/payments/{p1}/reject", json={"reason": "nope"}).status_code == 403
        assert c.post(f"/api/payments/{p1}/reverse", json={"reason": "nope"}).status_code == 403


# =====================================================================
# 3. PAYMENT CREATION VALIDATION
# =====================================================================
def test_03_payment_creation_validation(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    assert ceo.post("/api/suppliers", json={"name": "Sup1", "country": "UAE"}).status_code == 200
    assert ceo.post("/api/trucks", json={"plate_number": "T1"}).status_code == 200
    assert ceo.post("/api/trips", json={
        "truck_plate": "T1", "driver_name": "Ali", "route": "A->B",
        "loaded_liters": 5000, "freight_revenue": 1000, "currency": "USD",
    }).status_code == 200
    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C1", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200

    # Valid receipts to fund USD cash account (id=1)
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 4000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }).status_code == 200
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "FREIGHT_RECEIPT", "amount": 500, "currency": "USD",
        "method": "CASH", "account_id": 1, "trip_id": 1,
    }).status_code == 200

    # Valid supplier payment & all operational expense categories
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "SUPPLIER_PAYMENT", "amount": 500, "currency": "USD",
        "method": "CASH", "account_id": 1, "supplier_id": 1,
    }).status_code == 200
    for cat in ("FUEL", "DRIVER_ALLOWANCE", "MAINTENANCE", "SALARY", "OTHER_EXPENSE"):
        r = acc.post("/api/payments", json={
            "direction": "OUT", "category": cat, "amount": 100, "currency": "USD",
            "method": "CASH", "account_id": 1,
        })
        assert r.status_code == 200 and r.json()["status"] == "CONFIRMED"

    # Invalid category / direction / amount / currency / method / account
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "INVALID_CAT", "amount": 10, "currency": "USD", "method": "CASH", "account_id": 1,
    }).status_code == 422
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "DEAL_RECEIPT", "amount": 10, "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": 1,
    }).status_code == 400
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "FUEL", "amount": 10, "currency": "USD", "method": "CASH", "account_id": 1,
    }).status_code == 400
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 0, "currency": "USD", "method": "CASH", "account_id": 1,
    }).status_code == 422
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": -5, "currency": "USD", "method": "CASH", "account_id": 1,
    }).status_code == 422
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 10, "currency": "EUR", "method": "CASH", "account_id": 1,
    }).status_code == 422
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 10, "currency": "USD", "method": "CASH", "account_id": 999,
    }).status_code == 400
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 10, "currency": "USD", "method": "BANK_TRANSFER", "account_id": 1,
    }).status_code == 400
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "SUPPLIER_PAYMENT", "amount": 10, "currency": "USD", "method": "CASH", "account_id": 1, "supplier_id": 999,
    }).status_code == 400


# =====================================================================
# 4. DEAL PAYMENT LIFECYCLE
# =====================================================================
def test_04_deal_payment_lifecycle(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    # Direct paid_amount on deal creation rejected
    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C1", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC", "paid_amount": 500,
    }).status_code == 400

    # Valid qualified deal (10,000 USD)
    d1 = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C1", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]

    # Unqualified deal (UNVERIFIED)
    d_unq = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C2", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "UNVERIFIED",
    }).json()["id"]

    # Cancelled deal
    d_can = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C3", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]
    assert ceo.patch(f"/api/deals/{d_can}", json={"docs_stage": "CANCELLED"}).status_code == 200

    # Reject unqualified, cancelled, nonexistent deals
    for bad_did in (d_unq, d_can, 9999):
        assert acc.post("/api/payments", json={
            "direction": "IN", "category": "DEAL_RECEIPT", "amount": 100, "currency": "USD",
            "method": "CASH", "account_id": 1, "deal_id": bad_did,
        }).status_code == 400

    # Partial payment 3,000
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 3000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": d1,
    }).status_code == 200
    deal_row = [x for x in ceo.get("/api/dashboard-data").json()["deals"] if x["id"] == d1][0]
    assert deal_row["paid_amount"] == 3000.0 and deal_row["settlement_status"] == "PARTIAL"

    # Overpayment rejected (7,000.01 > remaining 7,000)
    assert ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 7000.01, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": d1,
    }).status_code == 400

    # Exact remaining 7,000 -> PAID
    assert ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 7000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": d1,
    }).status_code == 200
    deal_row = [x for x in ceo.get("/api/dashboard-data").json()["deals"] if x["id"] == d1][0]
    assert deal_row["paid_amount"] == 10000.0 and deal_row["settlement_status"] == "PAID"


# =====================================================================
# 5 & 6. APPROVAL WORKFLOW, SEGREGATION OF DUTIES & REJECTION
# =====================================================================
def test_05_and_06_approval_sod_and_rejection(tmp_path):
    m, db_path, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C1", "product": "Diesel",
        "volume": 20000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200

    # Exactly 5000 USD -> CONFIRMED (not > threshold)
    r_eq = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 5000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    })
    assert r_eq.status_code == 200 and r_eq.json()["status"] == "CONFIRMED"

    # 6000 USD -> PENDING
    r_hi = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    })
    assert r_hi.status_code == 200 and r_hi.json()["status"] == "PENDING"
    pid = r_hi.json()["id"]

    # Confirmed balance unchanged (5000), deal paid unchanged (5000)
    assert [a for a in acc.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]["balance"] == 5000.0
    assert ceo.get("/api/dashboard-data").json()["deals"][0]["paid_amount"] == 5000.0

    # Reject a pending payment & verify record preservation + zero balance impact
    r_rej = ceo.post(f"/api/payments/{pid}/reject", json={"reason": "Missing bank slip"})
    assert r_rej.status_code == 200
    p_det = ceo.get(f"/api/payments/{pid}").json()
    assert p_det["status"] == "REJECTED"
    assert p_det["decided_by"] == "ceo"
    assert p_det["decision_note"] == "Missing bank slip"
    assert p_det["decided_at"] is not None
    assert [a for a in acc.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]["balance"] == 5000.0
    # Cannot approve or reject a rejected payment
    assert ceo.post(f"/api/payments/{pid}/approve").status_code == 400
    assert ceo.post(f"/api/payments/{pid}/reject", json={"reason": "again"}).status_code == 400

    # Segregation of Duties: creator cannot approve their own pending payment
    r_hi2 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    })
    pid2 = r_hi2.json()["id"]
    cn = sqlite3.connect(db_path)
    cn.execute("UPDATE payments SET created_by = 'ceo' WHERE id = ?", (pid2,))
    cn.commit()
    cn.close()
    assert ceo.post(f"/api/payments/{pid2}/approve").status_code == 400


# =====================================================================
# 7. ACCOUNT MANAGEMENT & SAFE DEFAULT INITIALIZATION
# =====================================================================
def test_07_account_management_and_defaults(tmp_path):
    m, db_path, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    # 4 default CASH accounts seeded (USD, SAR, AED, SDG)
    accts = ceo.get("/api/accounts").json()["accounts"]
    assert len(accts) == 4
    assert {a["currency"] for a in accts} == {"USD", "SAR", "AED", "SDG"}
    assert all(a["type"] == "CASH" and a["is_active"] == 1 for a in accts)

    # Re-running init_db does NOT duplicate default accounts or overwrite custom accounts
    res = ceo.post("/api/accounts", json={
        "name": "UAE Bank USD", "type": "BANK", "currency": "USD",
        "bank_name": "Emirates NBD", "account_ref": "4321",
    })
    assert res.status_code == 200
    bank_id = res.json()["id"]
    assert res.json()["masked_account_ref"] == "••••4321"

    m.init_db()
    accts2 = ceo.get("/api/accounts").json()["accounts"]
    assert len(accts2) == 5

    # Deactivate account: blocked for new payments & blocked for approving existing pending payment
    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C1", "product": "Diesel",
        "volume": 20000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "UAE_BANK",
    }).status_code == 200
    p_hist = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 1000, "currency": "USD",
        "method": "BANK_TRANSFER", "account_id": bank_id, "deal_id": 1,
    })
    assert p_hist.status_code == 200
    p_pend = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000, "currency": "USD",
        "method": "BANK_TRANSFER", "account_id": bank_id, "deal_id": 1,
    }).json()["id"]

    # Deactivate bank account
    tog = ceo.post(f"/api/accounts/{bank_id}/toggle")
    assert tog.status_code == 200 and tog.json()["is_active"] == 0

    # New payment on inactive account rejected
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 500, "currency": "USD",
        "method": "BANK_TRANSFER", "account_id": bank_id, "deal_id": 1,
    }).status_code == 400
    # Approving pending payment on inactive account rejected
    assert ceo.post(f"/api/payments/{p_pend}/approve").status_code == 400
    # Historical payment still accessible
    assert acc.get(f"/api/payments/{p_hist.json()['id']}").status_code == 200

    # Re-activate allows approval
    assert ceo.post(f"/api/accounts/{bank_id}/toggle").json()["is_active"] == 1
    assert ceo.post(f"/api/payments/{p_pend}/approve").status_code == 200

    # DB foreign key ON DELETE RESTRICT prevents deleting account with history
    cn = sqlite3.connect(db_path)
    cn.execute("PRAGMA foreign_keys = ON;")
    with pytest.raises(sqlite3.IntegrityError):
        cn.execute("DELETE FROM payment_accounts WHERE id = ?", (bank_id,))
    cn.close()


# =====================================================================
# 8. BALANCES, PENDING RESERVATIONS & LC FACILITY
# =====================================================================
def test_08_balances_pending_reservation_and_lc(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "C1", "product": "Diesel",
        "volume": 20000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200
    # Fund USD cash account with 8,000
    assert ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 8000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }).status_code == 200

    # Accountant submits PENDING OUT 6,000 -> reserves 6,000 of the 8,000
    pend = acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 6000, "currency": "USD",
        "method": "CASH", "account_id": 1,
    })
    assert pend.status_code == 200 and pend.json()["status"] == "PENDING"
    a1 = [a for a in acc.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]
    assert a1["balance"] == 8000.0
    assert a1["pending_out_reserved"] == 6000.0
    assert a1["available_balance"] == 2000.0

    # Auto-confirmed OUT 3,000 rejected because only 2,000 available!
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 3000, "currency": "USD",
        "method": "CASH", "account_id": 1,
    }).status_code == 400

    # Auto-confirmed OUT 1,500 succeeds (available becomes 500, confirmed becomes 6,500)
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 1500, "currency": "USD",
        "method": "CASH", "account_id": 1,
    }).status_code == 200

    # CEO approves PENDING 6,000 (confirmed 6,500 >= 6,000 -> succeeds, final balance = 500)
    assert ceo.post(f"/api/payments/{pend.json()['id']}/approve").status_code == 200
    a1 = [a for a in acc.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]
    assert a1["balance"] == 500.0 and a1["pending_out_reserved"] == 0.0 and a1["available_balance"] == 500.0

    # Attempting to reverse the 8,000 IN receipt when balance is only 500 is blocked (prevents overdraft!)
    assert ceo.post("/api/payments/1/reverse", json={"reason": "test overdraft block"}).status_code == 400

    # LC_FACILITY allows LC outflow without pre-funded positive cash balance
    lc_id = ceo.post("/api/accounts", json={
        "name": "LC Line", "type": "LC_FACILITY", "currency": "USD", "bank_name": "FAB",
    }).json()["id"]
    assert ceo.post("/api/suppliers", json={"name": "Refinery", "country": "UAE"}).status_code == 200
    r_lc = ceo.post("/api/payments", json={
        "direction": "OUT", "category": "SUPPLIER_PAYMENT", "amount": 50000, "currency": "USD",
        "method": "LC", "account_id": lc_id, "supplier_id": 1,
    })
    assert r_lc.status_code == 200 and r_lc.json()["status"] == "CONFIRMED"


# =====================================================================
# 9. FREIGHT RECEIPTS & TRIP COLLECTION
# =====================================================================
def test_09_freight_receipts(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    assert ceo.post("/api/trucks", json={"plate_number": "K1"}).status_code == 200
    # Direct payment_collected rejected on trip create & deliver
    assert ceo.post("/api/trips", json={
        "truck_plate": "K1", "driver_name": "D1", "route": "A->B",
        "loaded_liters": 1000, "freight_revenue": 100, "currency": "SAR", "payment_collected": 50,
    }).status_code == 400
    t1 = ceo.post("/api/trips", json={
        "truck_plate": "K1", "driver_name": "D1", "route": "A->B",
        "loaded_liters": 1000, "freight_revenue": 100, "currency": "SAR",
    }).json()["id"]
    assert ceo.post(f"/api/trips/{t1}/deliver", json={"delivered_liters": 1000, "payment_collected": 100}).status_code == 400
    assert ceo.post(f"/api/trips/{t1}/deliver", json={"delivered_liters": 1000}).status_code == 200

    # Cancelled trip rejected for freight receipt
    t2 = ceo.post("/api/trips", json={
        "truck_plate": "K1", "driver_name": "D1", "route": "A->C",
        "loaded_liters": 1000, "freight_revenue": 100, "currency": "SAR",
    }).json()["id"]
    assert ceo.post(f"/api/trips/{t2}/cancel").status_code == 200
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "FREIGHT_RECEIPT", "amount": 50,
        "currency": "SAR", "method": "CASH", "account_id": 2, "trip_id": t2,
    }).status_code == 400

    # Partial 40 SAR, overpayment 61 SAR rejected, remaining 60 SAR -> 100 SAR
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "FREIGHT_RECEIPT", "amount": 40,
        "currency": "SAR", "method": "CASH", "account_id": 2, "trip_id": t1,
    }).status_code == 200
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "FREIGHT_RECEIPT", "amount": 61,
        "currency": "SAR", "method": "CASH", "account_id": 2, "trip_id": t1,
    }).status_code == 400
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "FREIGHT_RECEIPT", "amount": 60,
        "currency": "SAR", "method": "CASH", "account_id": 2, "trip_id": t1,
    }).status_code == 200
    trip1 = [t for t in ceo.get("/api/dashboard-data").json()["trips"] if t["id"] == t1][0]
    assert trip1["payment_collected"] == 100.0


# =====================================================================
# 10. CURRENCY, HISTORICAL FX PRESERVATION & DECIMAL PRECISION
# =====================================================================
def test_10_currency_historical_fx_and_decimal_precision(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    # Deal in USD (10,000 USD)
    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "FXClient", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200

    # Missing SDG FX rate blocks cross-currency payment to USD deal
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 600000,
        "currency": "SDG", "method": "CASH", "account_id": 4, "deal_id": 1,
    }).status_code == 400

    # Set SDG rate = 600 per USD; pay 600,000 SDG (= 1,000 USD)
    assert ceo.post("/api/fx", json={"currency": "SDG", "per_usd": 600}).status_code == 200
    p1 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 600000,
        "currency": "SDG", "method": "CASH", "account_id": 4, "deal_id": 1,
    }).json()
    assert p1["status"] == "CONFIRMED"
    det1 = acc.get(f"/api/payments/{p1['id']}").json()
    assert det1["fx_rate_used"] == "600.000000"
    assert det1["fx_rate_source"] == "ceo"
    assert det1["usd_equivalent"] == 1000.0
    assert ceo.get("/api/dashboard-data").json()["deals"][0]["paid_amount"] == 1000.0

    # Now change SDG rate to 1200 per USD and add a second payment of 600,000 SDG (= 500 USD)
    assert ceo.post("/api/fx", json={"currency": "SDG", "per_usd": 1200}).status_code == 200
    p2 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 600000,
        "currency": "SDG", "method": "CASH", "account_id": 4, "deal_id": 1,
    }).json()
    assert p2["status"] == "CONFIRMED"
    # Historical FX preserved: Deal paid MUST be 1000 + 500 = 1500.00 USD (NOT 500 + 500 = 1000!)
    assert ceo.get("/api/dashboard-data").json()["deals"][0]["paid_amount"] == 1500.0

    # Decimal Precision: 0.10 + 0.20 = 0.30, repeated small values (50 * 0.07 = 3.50), large values
    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "PrecClient", "product": "Diesel",
        "volume": 1000000, "unit_price": 1000, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200  # Deal #2: 1,000,000,000 USD
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 0.10, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 2,
    }).status_code == 200
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 0.20, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 2,
    }).status_code == 200
    for _ in range(50):
        assert acc.post("/api/payments", json={
            "direction": "IN", "category": "DEAL_RECEIPT", "amount": 0.07, "currency": "USD",
            "method": "CASH", "account_id": 1, "deal_id": 2,
        }).status_code == 200
    # Large value
    assert ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 123456789.12, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 2,
    }).status_code == 200
    # Exact expected = 0.10 + 0.20 + 3.50 + 123456789.12 = 123456792.92
    expected_bal = 123456792.92
    assert [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]["balance"] == expected_bal
    d2 = [x for x in ceo.get("/api/dashboard-data").json()["deals"] if x["id"] == 2][0]
    assert d2["paid_amount"] == expected_bal

    # Direct Decimal rounding policy test (ROUND_HALF_UP)
    assert m.q2(Decimal("1.005")) == Decimal("1.01")
    assert m.q2(Decimal("2.345")) == Decimal("2.35")


# =====================================================================
# 11. REVERSAL INTEGRITY
# =====================================================================
def test_11_reversal_integrity(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    assert ceo.post("/api/trucks", json={"plate_number": "R1"}).status_code == 200
    assert ceo.post("/api/trips", json={
        "truck_plate": "R1", "driver_name": "Driver1", "route": "A->B",
        "loaded_liters": 1000, "freight_revenue": 500, "currency": "USD",
    }).status_code == 200
    p_in = acc.post("/api/payments", json={
        "direction": "IN", "category": "FREIGHT_RECEIPT", "amount": 500, "currency": "USD",
        "method": "CASH", "account_id": 1, "trip_id": 1,
    }).json()["id"]
    p_out = acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": 200, "currency": "USD",
        "method": "CASH", "account_id": 1,
    }).json()["id"]
    assert [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]["balance"] == 300.0

    # Reverse OUT payment (200) -> balance returns to 500.0
    rev_out = ceo.post(f"/api/payments/{p_out}/reverse", json={"reason": "Duplicate fuel entry"})
    assert rev_out.status_code == 200
    rev_out_id = rev_out.json()["reversal_id"]
    assert [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]["balance"] == 500.0

    # Duplicate reversal rejected (400 because status is now REVERSED)
    assert ceo.post(f"/api/payments/{p_out}/reverse", json={"reason": "Second reverse"}).status_code == 400
    # Reversing a reversal counter-entry rejected (400)
    assert ceo.post(f"/api/payments/{rev_out_id}/reverse", json={"reason": "Reverse the reversal"}).status_code == 400

    # Reverse IN freight payment (500) -> balance becomes 0.0, trip payment_collected becomes 0.0
    assert ceo.post(f"/api/payments/{p_in}/reverse", json={"reason": "Bounced receipt"}).status_code == 200
    assert [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]["balance"] == 0.0
    assert ceo.get("/api/dashboard-data").json()["trips"][0]["payment_collected"] == 0.0
    fin = ceo.get("/api/finance").json()
    assert sum(r["net"] for r in fin["cashflow"] if r["currency"] == "USD") == 0.0


# =====================================================================
# 12. REPORTING, SEARCH/FILTERING, CSV EXPORT, VOUCHERS & STATEMENTS
# =====================================================================
def test_12_reporting_filtering_csv_and_documents(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "Alpha Co", "product": "Diesel",
        "volume": 20000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
        "due_date": (date.today() + timedelta(days=15)).isoformat(),
    }).status_code == 200

    # Confirmed + Pending + Formula-injection reference
    p1 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 2500, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1, "counterparty": "=HYPERLINK(\"bad\")", "reference": "REF-ALPHA",
    }).json()["id"]
    p2 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 7000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1, "counterparty": "Alpha Co", "reference": "REF-PEND",
    }).json()["id"]
    p3 = acc.post("/api/payments", json={
        "direction": "OUT", "category": "SALARY", "amount": 500, "currency": "USD",
        "method": "CASH", "account_id": 1, "counterparty": "Staff", "reference": "SAL-01",
    }).json()["id"]

    # Filter tests on GET /api/payments
    assert acc.get("/api/payments", params={"status": "PENDING"}).json()["total"] == 1
    assert acc.get("/api/payments", params={"direction": "OUT"}).json()["total"] == 1
    assert acc.get("/api/payments", params={"category": "SALARY"}).json()["total"] == 1
    assert acc.get("/api/payments", params={"q": "REF-ALPHA"}).json()["total"] == 1
    assert acc.get("/api/payments", params={"deal_id": 1}).json()["total"] == 2
    today_str = date.today().isoformat()
    assert acc.get("/api/payments", params={"date_from": today_str, "date_to": today_str}).json()["total"] == 3
    assert acc.get("/api/payments", params={"date_from": "2099-01-01"}).json()["total"] == 0

    # Payment detail endpoint
    det = acc.get(f"/api/payments/{p1}").json()
    assert det["voucher_no"] == "RV-000001" and det["reference"] == "REF-ALPHA"

    # Filtered CSV export + Excel injection protection
    csv_resp = acc.get("/api/export/payments.csv", params={"direction": "IN", "status": "CONFIRMED"})
    assert csv_resp.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_resp.text.lstrip("\ufeff"))))
    assert len(rows) == 1
    assert rows[0]["counterparty"].startswith("'=")

    # Vouchers distinguish CONFIRMED vs PENDING
    v_conf = acc.get(f"/api/docs/voucher/{p1}").text
    assert "RV-000001" in v_conf and "ليس سندًا نهائيًا" not in v_conf
    v_pend = acc.get(f"/api/docs/voucher/{p2}").text
    assert "ليس سندًا نهائيًا" in v_pend
    v_out = acc.get(f"/api/docs/voucher/{p3}").text
    assert "سند صرف" in v_out and "PV-000003" in v_out

    # Customer Statement separates confirmed vs pending
    stmt = acc.get("/api/docs/statement", params={"client": "Alpha Co"}).text
    assert "RV-000001" in stmt and "RV-000002" in stmt and "حركات غير مؤكدة" in stmt


# =====================================================================
# 13. ALERTS ENGINE — ALL 9 ORIGINAL RULES
# =====================================================================
def test_13_alerts_engine_all_9_rules(tmp_path):
    m, db_path, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    # Setup entities to trigger all 9 alert rules:
    # (4) Maintenance due truck
    assert ceo.post("/api/trucks", json={"plate_number": "M1", "operating_hours": 0, "service_interval_hours": 50}).status_code == 200
    # (2) Excessive trip loss (>0.50%) + adds 60 operating hours (triggers maintenance due >= 50)
    assert ceo.post("/api/trips", json={
        "truck_plate": "M1", "driver_name": "D1", "route": "A->B",
        "loaded_liters": 1000, "freight_revenue": 100, "hours_used": 60, "currency": "USD",
    }).status_code == 200
    assert ceo.post("/api/trips/1/deliver", json={"delivered_liters": 980}).status_code == 200  # 2% loss > 0.50%

    # (3) Delayed transit (>72h)
    assert ceo.post("/api/trips", json={
        "truck_plate": "M1", "driver_name": "D2", "route": "B->C",
        "loaded_liters": 1000, "freight_revenue": 100, "currency": "USD",
    }).status_code == 200
    old_ts = (datetime.now() - timedelta(hours=80)).strftime("%Y-%m-%d %H:%M")
    cn = sqlite3.connect(db_path)
    cn.execute("UPDATE trips SET created_at = ? WHERE id = 2", (old_ts,))
    cn.commit()
    cn.close()

    # (5) Overdue receivable + (6) Deal margin override in last 7 days + (9) Missing FX rate (SDG)
    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "LateClient", "product": "Diesel",
        "volume": 20000, "unit_price": 1, "commission_or_margin": 0.01, "override_margin": True,
        "delivery_location": "Port", "payment_method": "LC",
        "due_date": (date.today() - timedelta(days=5)).isoformat(), "currency": "USD",
    }).status_code == 200
    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "SdgClient", "product": "Diesel",
        "volume": 20000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC", "currency": "SDG",
    }).status_code == 200

    # (1) Pending payment + (7) Reversed payment in last 7 days
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }).status_code == 200
    p_rev = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 1000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }).json()["id"]
    assert ceo.post(f"/api/payments/{p_rev}/reverse", json={"reason": "Audit alert test"}).status_code == 200

    # (8) 3 failed login attempts within 24h
    bad = _client(m)
    for _ in range(3):
        assert bad.post("/api/auth/login", json={"username": "broker", "password": "wrong"}).status_code == 401

    alerts = ceo.get("/api/alerts").json()["alerts"]
    types_msgs = [(a["type"], a["message"], a["entity"]) for a in alerts]
    assert any(t == "اعتماد" for t, _, _ in types_msgs), f"Missing pending alert: {types_msgs}"
    assert any(t == "فاقد" for t, _, _ in types_msgs), f"Missing trip loss alert: {types_msgs}"
    assert any(t == "رحلة متأخرة" for t, _, _ in types_msgs), f"Missing delayed transit alert: {types_msgs}"
    assert any(t == "صيانة" for t, _, _ in types_msgs), f"Missing maintenance alert: {types_msgs}"
    assert any(t == "ذمم" for t, _, _ in types_msgs), f"Missing overdue receivables alert: {types_msgs}"
    assert any(t == "رقابة" and "تجاوز حد الهامش" in msg for t, msg, _ in types_msgs), f"Missing margin override alert: {types_msgs}"
    assert any(t == "رقابة" and "معكوسة" in msg for t, msg, _ in types_msgs), f"Missing reversed alert: {types_msgs}"
    assert any(t == "أمان" for t, _, _ in types_msgs), f"Missing failed login alert: {types_msgs}"
    assert any(t == "صرف" for t, _, _ in types_msgs), f"Missing FX alert: {types_msgs}"
    # Every alert carries entity metadata
    assert all("entity" in a and "entity_id" in a for a in alerts)


# =====================================================================
# 14. AUDIT LOG HASH CHAIN VERIFICATION
# =====================================================================
def test_14_audit_hash_chain_verification(tmp_path):
    m, db_path, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")

    assert ceo.post("/api/trucks", json={"plate_number": "H1"}).status_code == 200
    assert ceo.post("/api/trucks", json={"plate_number": "H2"}).status_code == 200
    assert ceo.post("/api/trucks", json={"plate_number": "H3"}).status_code == 200

    # 1. Valid chain passes
    v1 = ceo.get("/api/audit/verify").json()
    assert v1["ok"] is True and v1["checked"] >= 3 and v1["reason"] == "OK"

    # 2. Missing hash on latest row detected!
    cn = sqlite3.connect(db_path)
    max_id = cn.execute("SELECT MAX(id) FROM audit_logs").fetchone()[0]
    orig_hash = cn.execute("SELECT row_hash FROM audit_logs WHERE id = ?", (max_id,)).fetchone()[0]
    cn.execute("UPDATE audit_logs SET row_hash = NULL WHERE id = ?", (max_id,))
    cn.commit()
    v_miss = ceo.get("/api/audit/verify").json()
    assert v_miss["ok"] is False and v_miss["reason"] == "MISSING_HASH" and max_id in v_miss["missing_hash_ids"]

    # Restore, then test broken prev_hash
    cn.execute("UPDATE audit_logs SET row_hash = ? WHERE id = ?", (orig_hash, max_id))
    orig_prev = cn.execute("SELECT prev_hash FROM audit_logs WHERE id = ?", (max_id,)).fetchone()[0]
    cn.execute("UPDATE audit_logs SET prev_hash = '0000' WHERE id = ?", (max_id,))
    cn.commit()
    v_prev = ceo.get("/api/audit/verify").json()
    assert v_prev["ok"] is False and v_prev["broken_at"] == max_id and v_prev["reason"] == "TAMPERED_OR_BROKEN_LINK"

    # Restore, then test modified historical record
    cn.execute("UPDATE audit_logs SET prev_hash = ? WHERE id = ?", (orig_prev, max_id))
    mid_id = cn.execute("SELECT MIN(id) + 1 FROM audit_logs").fetchone()[0]
    cn.execute("UPDATE audit_logs SET details_json = 'tampered' WHERE id = ?", (mid_id,))
    cn.commit()
    cn.close()
    v_tamp = ceo.get("/api/audit/verify").json()
    assert v_tamp["ok"] is False and v_tamp["broken_at"] == mid_id


# =====================================================================
# 15. RELIABILITY: MIGRATION, BACKUP/RESTORE, CONCURRENCY, IDEMPOTENCY,
#     CONSTRAINTS, LARGE HISTORY (>200), FRONTEND & SENSITIVE DATA
# =====================================================================
def test_15_migration_from_real_v4_3_and_backup_restore(tmp_path):
    # Step A: Create an actual v4.3 SQLite DB using arkanos_energy_os_v4_3
    v4_db = str(tmp_path / "legacy_v4_3.db")
    os.environ.update({
        "ARKANOS_DB": v4_db,
        "ARKANOS_CEO_PASS": "CeoPass12345",
        "ARKANOS_BROKER_PASS": "BrokerPass12345",
        "ARKANOS_OPS_PASS": "OpsPass12345",
        "ARKANOS_WEBHOOK_SECRET": "whsecret",
    })
    if "arkanos_energy_os_v4_3" in sys.modules:
        v4 = importlib.reload(sys.modules["arkanos_energy_os_v4_3"])
    else:
        import arkanos_energy_os_v4_3 as v4
    c4 = _client(v4, "ceo", "CeoPass12345")
    assert c4.post("/api/trucks", json={"plate_number": "LEG-1"}).status_code == 200
    assert c4.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "LegacyClient", "product": "Diesel",
        "volume": 15000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200

    # Step B: Dry-run migration leaves v4.3 untouched
    import migrate_v4_3_to_v5_0 as mig
    dry = mig.run_migration(v4_db, str(tmp_path / "mig_backups"), dry_run=True)
    assert dry["dry_run"] is True and dry["verification"]["ok"] is True
    cn = sqlite3.connect(v4_db)
    tables_before = {r[0] for r in cn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    cn.close()
    assert "payments" not in tables_before

    # Step C: Live migration creates backup & upgrades cleanly
    live = mig.run_migration(v4_db, str(tmp_path / "mig_backups"), dry_run=False)
    assert live["backup_path"] and os.path.exists(live["backup_path"])
    assert live["verification"]["ok"] is True
    assert live["verification"]["payment_accounts_count"] == 4

    # Step D: Idempotent second migration run creates zero duplicates
    live2 = mig.run_migration(v4_db, str(tmp_path / "mig_backups"), dry_run=False)
    assert live2["verification"]["payment_accounts_count"] == 4
    assert live2["migration"]["seeded_accounts"] == []

    # Step D2: Migration failure rollback test (invalid/corrupted DB rolls back atomically)
    bad_db = str(tmp_path / "bad_mig.db")
    cn_bad = sqlite3.connect(bad_db)
    cn_bad.execute("CREATE TABLE only_one (id INTEGER PRIMARY KEY)")
    cn_bad.commit()
    cn_bad.close()
    with pytest.raises(RuntimeError):
        mig.run_migration(bad_db, str(tmp_path / "mig_backups"), dry_run=False)
    cn_bad = sqlite3.connect(bad_db)
    bad_tables = {r[0] for r in cn_bad.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    cn_bad.close()
    assert "payments" not in bad_tables  # Rolled back cleanly on verification failure!

    # Step E: Boot v5.0 on migrated DB & verify legacy data preserved + legacy audit rows handled
    os.environ["ARKANOS_DB"] = v4_db
    os.environ["ARKANOS_ACC_PASS"] = "AccPass12345"
    os.environ["ARKANOS_BACKUP_DIR"] = str(tmp_path / "v5_backups")
    m5 = importlib.reload(sys.modules["arkanos_energy_os_v5_0"]) if "arkanos_energy_os_v5_0" in sys.modules else importlib.import_module("arkanos_energy_os_v5_0")
    m5.SESSIONS.clear()
    ceo5 = _client(m5, "ceo", "CeoPass12345")
    dash = ceo5.get("/api/dashboard-data").json()
    assert any(d["client_name"] == "LegacyClient" for d in dash["deals"])
    assert any(t["plate_number"] == "LEG-1" for t in dash["trucks"])

    # Backup & Restore test
    bk = ceo5.post("/api/system/backup")
    assert bk.status_code == 200
    bk_file = bk.json()["file"]
    assert os.path.exists(bk_file)

    # Audit verify passes with legacy unhashed prefix counted cleanly
    av = ceo5.get("/api/audit/verify").json()
    assert av["ok"] is True and av["unhashed_legacy_count"] >= 2 and av["checked"] >= 1

    # Restore backup after modifying live DB
    assert ceo5.post("/api/trucks", json={"plate_number": "POST-BK"}).status_code == 200
    shutil.copyfile(bk_file, v4_db)
    # Remove WAL/SHM sidecars if present before reading restored file
    for ext in ("-wal", "-shm"):
        if os.path.exists(v4_db + ext):
            os.remove(v4_db + ext)
    dash_restored = ceo5.get("/api/dashboard-data").json()
    assert not any(t["plate_number"] == "POST-BK" for t in dash_restored["trucks"])
    assert any(t["plate_number"] == "LEG-1" for t in dash_restored["trucks"])


def test_16_idempotency_concurrency_constraints_large_history_and_ui(tmp_path):
    m, db_path, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "ConcClient", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200

    # --- Idempotency ---
    body = {
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 4000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }
    r1 = acc.post("/api/payments", json=body, headers={"Idempotency-Key": "idem-pay-001"})
    r2 = acc.post("/api/payments", json=body, headers={"Idempotency-Key": "idem-pay-001"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]
    assert r2.headers.get("X-Idempotent-Replay") == "true"
    # Same key with different payload -> 409 Conflict
    r3 = acc.post("/api/payments", json={**body, "amount": 1000}, headers={"Idempotency-Key": "idem-pay-001"})
    assert r3.status_code == 409
    assert [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]["balance"] == 4000.0

    # --- Concurrency: 6 simultaneous withdrawals of 1,000 against 4,000 balance -> max 4 succeed! ---
    def do_withdraw(idx):
        c = _client(m, "ceo", "CeoPass12345")
        return c.post("/api/payments", json={
            "direction": "OUT", "category": "FUEL", "amount": 1000, "currency": "USD",
            "method": "CASH", "account_id": 1, "reference": f"W-{idx}",
        }).status_code

    with ThreadPoolExecutor(max_workers=6) as ex:
        statuses = list(ex.map(do_withdraw, range(6)))
    assert statuses.count(200) == 4
    assert statuses.count(400) == 2
    assert [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == 1][0]["balance"] == 0.0

    # --- Concurrency: 4 simultaneous approvals of same pending payment -> exactly 1 succeeds! ---
    pend_id = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }).json()["id"]

    def do_approve(_):
        c = _client(m, "ceo", "CeoPass12345")
        return c.post(f"/api/payments/{pend_id}/approve").status_code

    with ThreadPoolExecutor(max_workers=4) as ex:
        app_statuses = list(ex.map(do_approve, range(4)))
    assert app_statuses.count(200) == 1
    assert app_statuses.count(400) == 3

    # --- Concurrency: 5 simultaneous deal collections of 4,000 against 10,000 deal -> max 2 succeed (8,000 <= 10,000)! ---
    d2_id = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "ConcDeal2", "product": "Diesel",
        "volume": 10000, "unit_price": 1, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]

    def do_collect(idx):
        c = _client(m, "ceo", "CeoPass12345")
        return c.post("/api/payments", json={
            "direction": "IN", "category": "DEAL_RECEIPT", "amount": 4000, "currency": "USD",
            "method": "CASH", "account_id": 1, "deal_id": d2_id, "reference": f"C-{idx}",
        }).status_code

    with ThreadPoolExecutor(max_workers=5) as ex:
        col_statuses = list(ex.map(do_collect, range(5)))
    assert col_statuses.count(200) == 2
    assert col_statuses.count(400) == 3
    deal2_row = [x for x in ceo.get("/api/dashboard-data").json()["deals"] if x["id"] == d2_id][0]
    assert deal2_row["paid_amount"] == 8000.0

    # --- Direct DB integrity constraints ---
    cn = sqlite3.connect(db_path)
    cn.execute("PRAGMA foreign_keys = ON;")
    # Invalid FK
    with pytest.raises(sqlite3.IntegrityError):
        cn.execute(
            "INSERT INTO payments (voucher_no, direction, category, amount, amount_minor, currency, method, account_id, status, created_by, created_at) "
            "VALUES ('RV-999999', 'IN', 'DEAL_RECEIPT', 10, 1000, 'USD', 'CASH', 99999, 'CONFIRMED', 'ceo', '2026-01-01 00:00')"
        )
    cn.rollback()
    # Duplicate voucher_no
    with pytest.raises(sqlite3.IntegrityError):
        cn.execute(
            "INSERT INTO payments (voucher_no, direction, category, amount, amount_minor, currency, method, account_id, status, created_by, created_at) "
            "VALUES ('RV-000001', 'IN', 'DEAL_RECEIPT', 10, 1000, 'USD', 'CASH', 1, 'CONFIRMED', 'ceo', '2026-01-01 00:00')"
        )
    cn.rollback()
    # CHECK constraint: negative amount
    with pytest.raises(sqlite3.IntegrityError):
        cn.execute(
            "INSERT INTO payments (voucher_no, direction, category, amount, amount_minor, currency, method, account_id, status, created_by, created_at) "
            "VALUES ('PV-999998', 'OUT', 'FUEL', -5, -500, 'USD', 'CASH', 1, 'CONFIRMED', 'ceo', '2026-01-01 00:00')"
        )
    cn.rollback()
    # Transaction rollback atomicity check
    try:
        cn.execute("BEGIN IMMEDIATE")
        cn.execute("INSERT INTO trucks (plate_number, created_at) VALUES ('ROLLBACK-1', '2026-01-01 00:00')")
        raise RuntimeError("simulated mid-tx failure")
    except RuntimeError:
        cn.rollback()
    assert cn.execute("SELECT 1 FROM trucks WHERE plate_number = 'ROLLBACK-1'").fetchone() is None
    cn.close()

    # --- Large Payment History (>200 rows): PAGE_LIMIT=200 vs complete CSV export ---
    for i in range(205):
        r = ceo.post("/api/payments", json={
            "direction": "OUT", "category": "OTHER_EXPENSE", "amount": 1, "currency": "USD",
            "method": "CASH", "account_id": 1, "reference": f"BULK-{i}",
        })
        assert r.status_code == 200
    fin = ceo.get("/api/finance").json()
    assert len(fin["payments"]) == 200
    assert fin["total_payments_count"] >= 210
    p_page2 = ceo.get("/api/payments", params={"limit": 50, "offset": 200}).json()
    assert len(p_page2["payments"]) >= 10
    csv_all = ceo.get("/api/export/payments.csv").text.lstrip("\ufeff")
    csv_rows = list(csv.DictReader(io.StringIO(csv_all)))
    assert len(csv_rows) == fin["total_payments_count"]  # NEVER silently truncated at 200!

    # --- Sensitive Data Exposure & Frontend UI Checks ---
    html_page = ceo.get("/").text
    assert "5.0-ENTERPRISE" in html_page
    assert "payDeal(" in html_page
    assert 'id="t_col"' not in html_page  # manual payment_collected removed from trip form
    assert 'id="pnl_pay_form"' in html_page
    assert 'id="pnl_accounts"' in html_page
    assert 'id="pnl_alerts"' in html_page
    assert 'id="btn_verify"' in html_page
    assert 'id="f_status"' in html_page
    # Regression check for browser-discovered req() CSRF header merge defect
    assert "const { headers = {}, ...rest } = opts;" in html_page
    assert "...rest," in html_page
    assert "password_hash" not in str(ceo.get("/api/dashboard-data").json())


# =====================================================================
# 17. PHASE 5 — END-TO-END CROSS-MODULE BUSINESS WORKFLOWS (ALL 6)
# =====================================================================
def test_17_end_to_end_business_workflows(tmp_path):
    m, _, _ = _fresh_app(str(tmp_path))
    ceo = _client(m, "ceo", "CeoPass12345")
    broker = _client(m, "broker", "BrokerPass12345")
    ops = _client(m, "dispatcher", "OpsPass12345")
    acc = _client(m, "accountant", "AccPass12345")

    # Workflow 1: Supplier -> Deal -> Receipt (over threshold) -> Approve -> Deal Settlement -> Account Balance
    sup_id = broker.post("/api/suppliers", json={
        "name": "Gulf Oil Supply", "country": "UAE", "supply_mode": "DEPOT_TANK", "pop_verified": True,
    }).json()["id"]
    deal_id = broker.post("/api/deals", json={
        "supplier_id": sup_id, "deal_type": "B2C_TRUCK", "client_name": "Nile Mining",
        "product": "Diesel EN590", "volume": 10000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "currency": "USD", "delivery_location": "Atbara", "payment_method": "UAE_BANK",
    }).json()["id"]
    bank_id = ceo.post("/api/accounts", json={
        "name": "ENBD USD", "type": "BANK", "currency": "USD", "bank_name": "ENBD", "account_ref": "8899",
    }).json()["id"]
    rec1 = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 10000, "currency": "USD",
        "method": "BANK_TRANSFER", "account_id": bank_id, "deal_id": deal_id,
    }).json()
    assert rec1["status"] == "PENDING"
    assert ceo.post(f"/api/payments/{rec1['id']}/approve").status_code == 200
    deal_row = [d for d in ceo.get("/api/dashboard-data").json()["deals"] if d["id"] == deal_id][0]
    assert deal_row["paid_amount"] == 10000.0 and deal_row["settlement_status"] == "PAID"
    assert [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == bank_id][0]["balance"] == 10000.0

    # Workflow 2: Truck -> Trip -> Freight Receipt (over threshold) -> Approve -> Trip Settlement
    assert ops.post("/api/trucks", json={"plate_number": "WF-1"}).status_code == 200
    trip_id = ops.post("/api/trips", json={
        "truck_plate": "WF-1", "driver_name": "Hassan", "route": "Port->Khartoum",
        "loaded_liters": 30000, "freight_revenue": 6000, "currency": "USD",
    }).json()["id"]
    fr1 = acc.post("/api/payments", json={
        "direction": "IN", "category": "FREIGHT_RECEIPT", "amount": 6000, "currency": "USD",
        "method": "BANK_TRANSFER", "account_id": bank_id, "trip_id": trip_id,
    }).json()
    assert fr1["status"] == "PENDING"
    assert ceo.post(f"/api/payments/{fr1['id']}/approve").status_code == 200
    trip_row = [t for t in ceo.get("/api/dashboard-data").json()["trips"] if t["id"] == trip_id][0]
    assert trip_row["payment_collected"] == 6000.0
    assert [a for a in ceo.get("/api/accounts").json()["accounts"] if a["id"] == bank_id][0]["balance"] == 16000.0

    # Workflow 3: Outgoing Payment -> Reserve Balance -> Approve -> Verify Account Balance
    out1 = acc.post("/api/payments", json={
        "direction": "OUT", "category": "SUPPLIER_PAYMENT", "amount": 7000, "currency": "USD",
        "method": "BANK_TRANSFER", "account_id": bank_id, "supplier_id": sup_id,
    }).json()
    assert out1["status"] == "PENDING"
    b_acct = [a for a in acc.get("/api/accounts").json()["accounts"] if a["id"] == bank_id][0]
    assert b_acct["balance"] == 16000.0 and b_acct["pending_out_reserved"] == 7000.0 and b_acct["available_balance"] == 9000.0
    assert ceo.post(f"/api/payments/{out1['id']}/approve").status_code == 200
    b_acct = [a for a in acc.get("/api/accounts").json()["accounts"] if a["id"] == bank_id][0]
    assert b_acct["balance"] == 9000.0 and b_acct["pending_out_reserved"] == 0.0 and b_acct["available_balance"] == 9000.0

    # Workflow 4: Reject Pending Payment -> Reserved Funds Released
    out2 = acc.post("/api/payments", json={
        "direction": "OUT", "category": "SUPPLIER_PAYMENT", "amount": 8000, "currency": "USD",
        "method": "BANK_TRANSFER", "account_id": bank_id, "supplier_id": sup_id,
    }).json()
    assert out2["status"] == "PENDING"
    assert [a for a in acc.get("/api/accounts").json()["accounts"] if a["id"] == bank_id][0]["available_balance"] == 1000.0
    assert ceo.post(f"/api/payments/{out2['id']}/reject", json={"reason": "Invoice mismatch"}).status_code == 200
    b_acct = [a for a in acc.get("/api/accounts").json()["accounts"] if a["id"] == bank_id][0]
    assert b_acct["balance"] == 9000.0 and b_acct["pending_out_reserved"] == 0.0 and b_acct["available_balance"] == 9000.0

    # Workflow 5: Reverse Confirmed Payment -> Original, Reversal, Account Balance & Cash Flow Match
    rev = ceo.post(f"/api/payments/{out1['id']}/reverse", json={"reason": "Bank transfer returned"})
    assert rev.status_code == 200 and rev.json()["reversal_voucher"].startswith("REV-")
    orig = ceo.get(f"/api/payments/{out1['id']}").json()
    assert orig["status"] == "REVERSED" and orig["reversed_by_entry"]["id"] == rev.json()["reversal_id"]
    fin = ceo.get("/api/finance").json()
    assert [a for a in fin["accounts"] if a["id"] == bank_id][0]["balance"] == 16000.0
    assert sum(r["net"] for r in fin["cashflow"] if r["currency"] == "USD") == 16000.0

    # Workflow 6: Historical FX Snapshot -> Update FX Rates -> Historical Calculation Unchanged
    deal_fx = broker.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "FXWorkflow", "product": "Diesel",
        "volume": 10000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "currency": "USD", "delivery_location": "Port", "payment_method": "KSA_BANK",
    }).json()["id"]
    # SAR rate is 3.75 -> 3750 SAR == 1000 USD
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 3750, "currency": "SAR",
        "method": "CASH", "account_id": 2, "deal_id": deal_fx,
    }).status_code == 200
    assert ceo.post("/api/fx", json={"currency": "SAR", "per_usd": 5.0}).status_code == 200
    # Add second payment of 5000 SAR == 1000 USD at new rate
    assert acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 5000, "currency": "SAR",
        "method": "CASH", "account_id": 2, "deal_id": deal_fx,
    }).status_code == 200
    d_fx_row = [d for d in ceo.get("/api/dashboard-data").json()["deals"] if d["id"] == deal_fx][0]
    assert d_fx_row["paid_amount"] == 2000.0


# =====================================================================
# 18. SECURITY VALIDATION, HEALTH CHECK & PERFORMANCE BENCHMARK
# =====================================================================
def test_18_security_validation_health_and_performance(tmp_path):
    import time as _time

    m, _, _ = _fresh_app(str(tmp_path))
    anon = TestClient(m.app)

    # 1. Health endpoint (read-only, no secrets exposed)
    h = anon.get("/api/health")
    assert h.status_code == 200
    hj = h.json()
    assert hj["status"] == "ok" and hj["version"] == "5.0-ENTERPRISE" and hj["db"] == "ok"

    # 2. Login rate-limiting (5 failed attempts -> 6th returns 429)
    bad = _client(m)
    for _ in range(5):
        assert bad.post("/api/auth/login", json={"username": "ceo", "password": "wrong"}).status_code == 401
    assert bad.post("/api/auth/login", json={"username": "ceo", "password": "wrong"}).status_code == 429
    m.LOGIN_ATTEMPTS.clear()
    with m.db() as conn:
        conn.execute("DELETE FROM login_throttle")

    # 3. Session TTL expiry returns 401
    ceo = _client(m, "ceo", "CeoPass12345")
    assert ceo.get("/api/auth/me").status_code == 200
    for sess in m.SESSIONS.values():
        sess["exp"] = _time.time() - 10
    with m.db() as conn:
        conn.execute("UPDATE user_sessions SET expires_at = ?", (_time.time() - 10,))
    assert ceo.get("/api/auth/me").status_code == 401

    # Fresh login for remaining checks
    ceo = _client(m, "ceo", "CeoPass12345")

    # 4. SQL Injection resistance across search, filters & entity fields
    sqli = "' OR '1'='1'; DROP TABLE payments; --"
    assert ceo.post("/api/suppliers", json={"name": sqli, "country": "UAE"}).status_code == 200
    assert ceo.get("/api/payments", params={"q": sqli}).status_code == 200
    assert ceo.get("/api/payments", params={"q": sqli}).json()["total"] == 0
    assert ceo.get("/api/health").status_code == 200  # tables intact

    # 5. XSS resistance across deal, voucher, and customer statement
    xss = '<script>alert("xss")</script>'
    did = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": xss, "product": "Diesel",
        "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]
    pid = ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 5000, "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": did, "counterparty": xss, "note": xss,
    }).json()["id"]
    v_html = ceo.get(f"/api/docs/voucher/{pid}").text
    s_html = ceo.get("/api/docs/statement", params={"client": xss}).text
    fco_html = ceo.get(f"/api/docs/fco/{did}").text
    assert "<script>alert" not in v_html and "&lt;script&gt;" in v_html
    assert "<script>alert" not in s_html and "&lt;script&gt;" in s_html
    assert "<script>alert" not in fco_html and "&lt;script&gt;" in fco_html

    # 6. Performance benchmark (300 payments + dashboard/filter/CSV timing)
    t0 = _time.perf_counter()
    for i in range(300):
        r = ceo.post("/api/payments", json={
            "direction": "OUT", "category": "OTHER_EXPENSE", "amount": 1.0, "currency": "USD",
            "method": "CASH", "account_id": 1, "reference": f"PERF-{i}",
        })
        assert r.status_code == 200
    t_write = _time.perf_counter() - t0

    t1 = _time.perf_counter()
    fin = ceo.get("/api/finance").json()
    t_fin = _time.perf_counter() - t1

    t2 = _time.perf_counter()
    filt = ceo.get("/api/payments", params={"q": "PERF-150", "direction": "OUT"}).json()
    t_filt = _time.perf_counter() - t2

    t3 = _time.perf_counter()
    csv_text = ceo.get("/api/export/payments.csv").text
    t_csv = _time.perf_counter() - t3

    assert fin["total_payments_count"] == 301
    assert filt["total"] == 1
    assert len(list(csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff"))))) == 301
    assert t_fin < 2.0, f"/api/finance too slow: {t_fin:.3f}s"
    assert t_filt < 1.0, f"/api/payments filter too slow: {t_filt:.3f}s"
    assert t_csv < 2.0, f"/api/export/payments.csv too slow: {t_csv:.3f}s"
    assert t_write < 30.0, f"300 sequential payments too slow: {t_write:.3f}s"


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-v", __file__]))
