"""
ADDITIONAL MANDATORY ACCEPTANCE SCENARIOS (SECTION 11.1 – 11.4):
  - 11.1 Authorization & Segregation of Duties (RBAC deny-by-default, self-approval blocked, user deactivation & role change session revocation)
  - 11.2 Fiscal Period Integrity (posting into closed period blocked at API & GL layer; open period allowed)
  - 11.3 Exchange-Rate Snapshot Integrity (historical transactions immutable across FX rate updates; invalid rates rejected; FX swing anomaly recorded)
  - 11.4 Data Import & Quality Controls (valid import, duplicate deduplication, invalid payload quarantine, conflict reconciliation, freshness/staleness)
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal

from tests.acceptance.conftest import fresh_app, independent_sql_deal_receivable, login_client


def test_acc_09_1_authorization_sod_deactivation_and_role_change(tmp_path):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")
    acc = login_client(m, "accountant", "AccPass12345")
    broker = login_client(m, "broker", "BrokerPass12345")
    disp = login_client(m, "dispatcher", "OpsPass12345")

    # Deny-by-default privilege boundaries
    assert broker.get("/api/payments").status_code == 403
    assert broker.get("/api/gl/trial-balance").status_code == 403
    assert disp.get("/api/payments").status_code == 403
    assert acc.post("/api/fx", json={"currency": "SAR", "per_usd": 3.80}).status_code == 403
    assert acc.post("/api/accounts", json={"name": "Unauthorized", "type": "CASH", "currency": "USD"}).status_code == 403
    assert acc.get("/api/users").status_code == 403
    assert acc.get("/api/audit/verify").status_code == 403

    # Segregation of Duties: creator CANNOT approve own pending payment; accountant CANNOT approve
    d_id = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "SoD Client", "product": "Diesel",
        "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]
    p = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": d_id, "counterparty": "SoD Client",
    }).json()
    assert p["status"] == "PENDING"
    assert acc.post(f"/api/payments/{p['id']}/approve").status_code == 403

    # Self-approval blocked at backend even for CEO if created_by == approver
    cn = sqlite3.connect(db_path)
    cn.execute("UPDATE payments SET created_by='ceo' WHERE id=?", (p["id"],))
    cn.commit()
    cn.close()
    assert ceo.post(f"/api/payments/{p['id']}/approve").status_code == 400

    # Role change & user deactivation MUST immediately revoke existing sessions!
    u_res = ceo.post("/api/users", json={"username": "temp_acc", "password": "TempUser12345", "role": "accountant"})
    assert u_res.status_code == 200
    uid = u_res.json()["id"]
    temp_client = login_client(m, "temp_acc", "TempUser12345")
    assert temp_client.get("/api/payments").status_code == 200

    # Role change immediately enforces new role (or revokes active session)
    assert ceo.post(f"/api/users/{uid}/role", json={"role": "broker"}).status_code == 200
    assert temp_client.get("/api/payments").status_code in (401, 403)

    # Re-login as broker -> denied financial routes, then deactivate -> session immediately revoked!
    temp_client2 = login_client(m, "temp_acc", "TempUser12345")
    assert temp_client2.get("/api/payments").status_code == 403
    assert ceo.post(f"/api/users/{uid}/toggle").status_code == 200
    assert temp_client2.get("/api/auth/me").status_code == 401


def test_acc_09_2_fiscal_period_integrity(tmp_path):
    m, _, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")

    # Post valid manual journal entry into open period 2026-03
    je_open = ceo.post("/api/gl/journal", json={
        "entry_date": "2026-03-10", "description": "Open March entry", "currency": "USD",
        "lines": [
            {"account_code": "1000", "debit": 500.00, "credit": 0.0, "memo": "Cash"},
            {"account_code": "4000", "debit": 0.0, "credit": 500.00, "memo": "Rev"},
        ],
    })
    assert je_open.status_code == 200, je_open.text

    # Close period 2026-03
    cl = ceo.post("/api/gl/periods/2026-03/close", json={"note": "Q1 closed"})
    assert cl.status_code == 200 and cl.json()["status"] == "CLOSED"

    # Attempt posting into closed period 2026-03 -> MUST BE REJECTED!
    je_closed = ceo.post("/api/gl/journal", json={
        "entry_date": "2026-03-25", "description": "Backdated closed entry", "currency": "USD",
        "lines": [
            {"account_code": "1000", "debit": 100.00, "credit": 0.0, "memo": "Cash"},
            {"account_code": "4000", "debit": 0.0, "credit": 100.00, "memo": "Rev"},
        ],
    })
    assert je_closed.status_code == 400

    # Posting into open period 2026-04 still succeeds cleanly
    je_next = ceo.post("/api/gl/journal", json={
        "entry_date": "2026-04-02", "description": "Open April entry", "currency": "USD",
        "lines": [
            {"account_code": "1000", "debit": 250.00, "credit": 0.0, "memo": "Cash"},
            {"account_code": "4000", "debit": 0.0, "credit": 250.00, "memo": "Rev"},
        ],
    })
    assert je_next.status_code == 200


def test_acc_09_3_fx_snapshot_immutability_and_validation(tmp_path):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")
    acc = login_client(m, "accountant", "AccPass12345")

    # Invalid FX rates rejected (zero / negative)
    assert ceo.post("/api/fx", json={"currency": "SAR", "per_usd": 0}).status_code in (400, 422)
    assert ceo.post("/api/fx", json={"currency": "SAR", "per_usd": -3.75}).status_code in (400, 422)

    deal_id = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "FXClient", "product": "Diesel",
        "volume": 10000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]
    sar_id = ceo.post("/api/accounts", json={
        "name": "حساب بنك الصرف SAR", "type": "BANK", "currency": "SAR",
        "bank_name": "Alinma", "account_ref": "3344",
    }).json()["id"]

    # Record 3,750 SAR receipt at 3.75 SAR/USD -> exact $1,000.00 USD
    p = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 3750.00,
        "currency": "SAR", "method": "BANK_TRANSFER", "account_id": sar_id, "deal_id": deal_id,
    }).json()
    assert p["status"] == "CONFIRMED"

    # Change live FX dramatically: SAR 3.75 -> 5.00 (+33.3% triggers anomaly!)
    fx_upd = ceo.post("/api/fx", json={"currency": "SAR", "per_usd": 5.00})
    assert fx_upd.status_code == 200
    assert fx_upd.json()["anomaly_id"] is not None

    # Historical payment & deal receivable MUST remain exactly $1,000.00 paid / $9,000.00 remaining!
    rec = independent_sql_deal_receivable(db_path, deal_id)
    assert rec["paid"] == Decimal("1000.00")
    assert rec["remaining"] == Decimal("9000.00")


def test_acc_09_4_data_import_deduplication_quarantine_reconciliation_and_freshness(tmp_path):
    m, _, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")

    assert ceo.post("/api/data/sources", json={
        "source_id": "ACC_BENCH_OIL", "name": "Official Benchmark Oil", "provider": "EIA",
        "category": "ENERGY_MARKET", "access_method": "POLLING", "reliability_score": 0.96,
        "verification_status": "OFFICIAL_BENCHMARK", "status": "ACTIVE", "expected_interval_sec": 3600,
    }).status_code == 200
    assert ceo.post("/api/data/sources", json={
        "source_id": "ACC_IND_OIL", "name": "Indicative Market Feed", "provider": "IndFeed",
        "category": "ENERGY_MARKET", "access_method": "POLLING", "reliability_score": 0.60,
        "verification_status": "INDICATIVE", "status": "ACTIVE", "expected_interval_sec": 3600,
    }).status_code == 200

    # 1. Invalid negative price quarantined cleanly (never enters canonical market table!)
    bad = ceo.post("/api/data/ingest", json={
        "source_id": "ACC_BENCH_OIL", "metric_key": "OIL:BRENT", "numeric_value": -12.5,
        "unit": "USD/bbl", "currency": "USD", "external_record_id": "bad-acc-1",
    }).json()
    assert bad["status"] == "QUARANTINED"

    # 2. Valid import + idempotent duplicate deduplication
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ok1 = ceo.post("/api/data/ingest", json={
        "source_id": "ACC_BENCH_OIL", "metric_key": "OIL:BRENT", "numeric_value": 80.00,
        "unit": "USD/bbl", "currency": "USD", "external_record_id": "ok-acc-1", "published_at": now_ts,
    }, headers={"Idempotency-Key": "acc09-ing-1"}).json()
    assert ok1["status"] == "DISTRIBUTED"

    ok1_dup = ceo.post("/api/data/ingest", json={
        "source_id": "ACC_BENCH_OIL", "metric_key": "OIL:BRENT", "numeric_value": 80.00,
        "unit": "USD/bbl", "currency": "USD", "external_record_id": "ok-acc-1", "published_at": now_ts,
    }, headers={"Idempotency-Key": "acc09-ing-1"}).json()
    assert ok1_dup["duplicate"] is True

    # 3. Conflicting indicative source (>5% spread) -> Official Benchmark wins & manual review flagged
    conf = ceo.post("/api/data/ingest", json={
        "source_id": "ACC_IND_OIL", "metric_key": "OIL:BRENT", "numeric_value": 86.00,
        "unit": "USD/bbl", "currency": "USD", "external_record_id": "ind-acc-1", "published_at": now_ts,
    }).json()
    assert conf["reconciliation"]["selected_source_id"] == "ACC_BENCH_OIL"
    assert conf["reconciliation"]["requires_manual_review"] is True

    # 4. Stale data explicitly classified STALE/EXPIRED
    stale_ts = (datetime.now() - timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")
    ceo.post("/api/data/ingest", json={
        "source_id": "ACC_BENCH_OIL", "metric_key": "OIL:JETFUEL", "numeric_value": 92.00,
        "unit": "USD/bbl", "currency": "USD", "external_record_id": "stale-acc-1", "published_at": stale_ts,
    })
    recs = ceo.get("/api/data/market", params={"metric_key": "OIL:JETFUEL"}).json()["records"]
    assert recs[0]["freshness"]["is_stale"] is True
    assert recs[0]["freshness"]["freshness_state"] in ("STALE", "EXPIRED")
