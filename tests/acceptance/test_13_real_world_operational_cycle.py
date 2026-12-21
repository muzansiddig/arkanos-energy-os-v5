"""
ARKANOS ENERGY OS v5.0-ENTERPRISE — Real-World Operational Acceptance Test Suite (PG17)

Verifies EVERY critical business, financial, logistics, IAM, accounting, export,
restart-persistence, and graceful DB-outage workflow end-to-end against live PostgreSQL.
"""
from __future__ import annotations

import datetime
import hashlib
import hmac
import importlib
import json
import os
import sys
import uuid

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from db_layer import close_postgres_pools, open_connection  # noqa: E402

HDR = {"X-Requested-With": "arkanos"}
PG_URL = (
    os.getenv("ARKANOS_TEST_POSTGRES_URL")
    or os.getenv("ARKANOS_TEST_PG_URL")
    or os.getenv("ARKANOS_PG_TEST_URL")
    or ""
).strip()


def _reload_app_for_pg(monkeypatch, pg_url: str, *, session_secret: str = "rw-prod-session-secret-0123456789abcdef"):
    close_postgres_pools()
    monkeypatch.setenv("ARKANOS_ENV", "production")
    monkeypatch.setenv("ARKANOS_COOKIE_SECURE", "1")
    monkeypatch.setenv("ARKANOS_RESET_PASSWORDS", "1")
    monkeypatch.setenv("ARKANOS_BACKUP_KEY", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    monkeypatch.setenv("DATABASE_URL", pg_url)
    monkeypatch.setenv("ARKANOS_DATABASE_URL", pg_url)
    monkeypatch.setenv("ARKANOS_SESSION_SECRET", session_secret)
    monkeypatch.setenv("ARKANOS_AUDIT_SIGNING_KEY", "rw-audit-signing-key-0123456789abcdef")
    monkeypatch.setenv("ARKANOS_WEBHOOK_SECRET", "rw-webhook-secret-0123456789abcdef")
    monkeypatch.setenv("ARKANOS_CEO_PASS", "CeoRealWorld#2026!")
    monkeypatch.setenv("ARKANOS_ACC_PASS", "AccRealWorld#2026!")
    monkeypatch.setenv("ARKANOS_BROKER_PASS", "BrokRealWorld#2026!")
    monkeypatch.setenv("ARKANOS_OPS_PASS", "OpsRealWorld#2026!")
    monkeypatch.setenv("ARKANOS_ALLOWED_ORIGINS", "https://arkanos-energy-os-v5.vercel.app")
    monkeypatch.delenv("ARKANOS_AUDIT_CHECKPOINT_FILE", raising=False)
    monkeypatch.delenv("ARKANOS_READ_ONLY_FREEZE", raising=False)

    import security_engine
    importlib.reload(security_engine)
    import arkanos_energy_os_v5_0 as app_mod
    importlib.reload(app_mod)
    app_mod.init_db()
    return app_mod


def _login(client: TestClient, username: str, password: str):
    r = client.post("/api/auth/login", json={"username": username, "password": password}, headers=HDR)
    assert r.status_code == 200, f"login failed for {username}: {r.status_code} {r.text}"
    return r.json()


from urllib.parse import urlparse, urlunparse
from contextlib import contextmanager


@contextmanager
def _isolated_pg_db(base_url: str):
    """Create a fresh isolated PostgreSQL database, apply migrations 001..004, and drop it after the test."""
    import psycopg

    parsed = urlparse(base_url)
    admin_url = urlunparse(parsed._replace(path="/postgres"))
    iso_db = f"arkanos_rw_{uuid.uuid4().hex[:8]}"
    iso_url = urlunparse(parsed._replace(path=f"/{iso_db}"))
    with psycopg.connect(admin_url, autocommit=True) as cn:
        cn.execute(f'CREATE DATABASE "{iso_db}"')
    try:
        mig_dir = os.path.join(ROOT, "migrations")
        with psycopg.connect(iso_url, autocommit=True) as cn:
            for fn in sorted(f for f in os.listdir(mig_dir) if f.endswith(".sql")):
                sql = open(os.path.join(mig_dir, fn), encoding="utf-8").read()
                cn.execute(sql)
        yield iso_url
    finally:
        close_postgres_pools()
        with psycopg.connect(admin_url, autocommit=True) as cn:
            cn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                (iso_db,),
            )
            cn.execute(f'DROP DATABASE IF EXISTS "{iso_db}"')


@pytest.mark.skipif(not PG_URL, reason="ARKANOS_TEST_POSTGRES_URL not configured")
def test_rw_01_full_enterprise_business_cycle_postgres(monkeypatch):
    """Complete real-world business cycle across ALL modules on live PostgreSQL 16/17."""
    with _isolated_pg_db(PG_URL) as iso_url:
        _run_rw_01_body(monkeypatch, iso_url)


def _run_rw_01_body(monkeypatch, target_pg_url: str):
    m = _reload_app_for_pg(monkeypatch, target_pg_url)
    today_iso = datetime.date.today().isoformat()

    ceo = TestClient(m.app, base_url="https://testserver")
    acc = TestClient(m.app, base_url="https://testserver")
    broker = TestClient(m.app, base_url="https://testserver")
    ops = TestClient(m.app, base_url="https://testserver")

    # 1. Auth & RBAC enforcement
    _login(ceo, "ceo", "CeoRealWorld#2026!")
    _login(acc, "accountant", "AccRealWorld#2026!")
    _login(broker, "broker", "BrokRealWorld#2026!")
    _login(ops, "dispatcher", "OpsRealWorld#2026!")

    assert ceo.get("/api/auth/me").json()["username"] == "ceo"
    assert broker.get("/api/finance").status_code == 403
    assert ops.get("/api/users").status_code == 403
    anon = TestClient(m.app, base_url="https://testserver")
    assert anon.get("/api/dashboard-data").status_code == 401

    # Refresh token rotation
    r_ref = ceo.post("/api/auth/refresh", headers=HDR)
    assert r_ref.status_code == 200, r_ref.text
    assert r_ref.json().get("token") or r_ref.json().get("rotated") is True

    # 2. Initial Dashboard, Finance, Alerts on live PG
    r_dash0 = ceo.get("/api/dashboard-data?display=USD")
    assert r_dash0.status_code == 200, r_dash0.text
    r_fin0 = ceo.get("/api/finance?display=USD")
    assert r_fin0.status_code == 200, r_fin0.text
    r_al0 = ceo.get("/api/alerts")
    assert r_al0.status_code == 200, r_al0.text

    # 3. Commercial: Supplier + Deal (with CEO margin override) + PATCH + FCO HTML
    r_sup = broker.post(
        "/api/suppliers",
        json={"name": "Red Sea Refining Corp", "country": "UAE", "supply_mode": "VESSEL", "chain_hops": 1, "pop_verified": True},
        headers=HDR,
    )
    assert r_sup.status_code == 200, r_sup.text
    sup_id = r_sup.json()["id"]

    r_deal = ceo.post(
        "/api/deals",
        json={
            "supplier_id": sup_id,
            "deal_type": "B2B_VESSEL",
            "client_name": "Nile Power Utilities",
            "client_phone": "+249912345678",
            "product": "EN590 10PPM",
            "volume": 50000,
            "unit_price": 750.0,
            "commission_or_margin": 4.0,  # below floor -> CEO override tests JSONB audit alert!
            "currency": "USD",
            "delivery_location": "Port Sudan",
            "payment_method": "LC",
            "docs_stage": "FCO_SENT",
            "override_margin": True,
            "due_date": "2026-01-15",  # overdue date to verify PG receivable aging & alerts!
        },
        headers=HDR,
    )
    assert r_deal.status_code == 200, r_deal.text
    deal_id = r_deal.json()["id"]

    r_patch = broker.patch(f"/api/deals/{deal_id}", json={"docs_stage": "CONTRACTED"}, headers=HDR)
    assert r_patch.status_code == 200, r_patch.text
    assert broker.get(f"/api/docs/fco/{deal_id}").status_code == 200

    # 4. Logistics & Fleet: Truck + Trip + Deliver + Waybill + Maintenance + Cancel second trip
    plate = f"SD-RW-{uuid.uuid4().hex[:5].upper()}"
    r_tk = ops.post("/api/trucks", json={"plate_number": plate, "truck_type": "TANKER", "operating_hours": 100, "service_interval_hours": 500}, headers=HDR)
    assert r_tk.status_code == 200, r_tk.text

    r_tr = ops.post(
        "/api/trips",
        json={
            "truck_plate": plate, "driver_name": "Hassan Ali", "route": "Port Sudan -> Atbara",
            "loaded_liters": 40000, "hours_used": 14, "currency": "USD",
            "freight_revenue": 4200, "fuel_cost": 900, "driver_allowance": 300,
        },
        headers=HDR,
    )
    assert r_tr.status_code == 200, r_tr.text
    trip_id = r_tr.json()["id"]
    assert ops.get(f"/api/docs/waybill/{trip_id}").status_code == 200

    # Deliver with measurable loss
    r_del = ops.post(f"/api/trips/{trip_id}/deliver", json={"delivered_liters": 39800}, headers=HDR)
    assert r_del.status_code == 200, r_del.text

    # Maintenance log
    r_mnt = ops.post(
        "/api/maintenance",
        json={"truck_plate": plate, "service_type": "OIL_CHANGE", "cost": 250, "currency": "USD", "hours_at_service": 114},
        headers=HDR,
    )
    assert r_mnt.status_code == 200, r_mnt.text

    # Second trip kept IN_TRANSIT then verified by alerts, then cancelled
    r_tr2 = ops.post(
        "/api/trips",
        json={
            "truck_plate": plate, "driver_name": "Omar", "route": "Port Sudan -> Kassala",
            "loaded_liters": 20000, "hours_used": 8, "currency": "USD",
            "freight_revenue": 2000, "fuel_cost": 400, "driver_allowance": 150,
        },
        headers=HDR,
    )
    assert r_tr2.status_code == 200, r_tr2.text
    trip2_id = r_tr2.json()["id"]
    assert ceo.get("/api/alerts").status_code == 200
    assert ops.post(f"/api/trips/{trip2_id}/cancel", headers=HDR).status_code == 200

    # 5. Financial & Treasury Lifecycle: Create Bank Account + Payments + Idempotency Replay + Approval + Filter + Transfer + Holding + FX
    r_new_acct = ceo.post(
        "/api/accounts",
        json={"name": "Arkanos USD Operating Bank", "type": "BANK", "currency": "USD", "bank_name": "Emirates NBD", "account_ref": "8842"},
        headers={**HDR, "Idempotency-Key": f"rw-acct-{uuid.uuid4().hex[:8]}"},
    )
    assert r_new_acct.status_code == 200, r_new_acct.text
    r_accts = ceo.get("/api/accounts").json()["accounts"]
    usd_bank = next(a for a in r_accts if a["id"] == r_new_acct.json()["id"])
    usd_cash = next(a for a in r_accts if a["currency"] == "USD" and a["type"] == "CASH")

    # Accountant records large incoming deal receipt -> PENDING -> CEO approves (SoD!)
    idem_pay = f"rw-pay-{uuid.uuid4().hex[:10]}"
    pay_payload = {
        "direction": "IN",
        "category": "DEAL_RECEIPT",
        "amount": "25000.00",
        "currency": "USD",
        "method": "BANK_TRANSFER",
        "account_id": usd_bank["id"],
        "deal_id": deal_id,
        "counterparty": "Nile Power Utilities",
        "reference": "SWIFT-RW-001",
        "note": "Initial deal tranche",
    }
    r_p1 = acc.post("/api/payments", json=pay_payload, headers={**HDR, "Idempotency-Key": idem_pay})
    assert r_p1.status_code == 200, r_p1.text
    pid1 = r_p1.json()["id"]
    assert r_p1.json()["status"] == "PENDING"

    # Idempotency replay on PG (verifies JSONB response_json replay!)
    r_p1_rep = acc.post("/api/payments", json=pay_payload, headers={**HDR, "Idempotency-Key": idem_pay})
    assert r_p1_rep.status_code == 200
    assert r_p1_rep.headers.get("X-Idempotent-Replay") == "true"
    assert r_p1_rep.json()["id"] == pid1

    # CEO approves
    r_app = ceo.post(f"/api/payments/{pid1}/approve", headers={**HDR, "Idempotency-Key": f"rw-app-{uuid.uuid4().hex[:8]}"})
    assert r_app.status_code == 200, r_app.text
    assert r_app.json()["status"] == "CONFIRMED"

    # Date-filtered payments search on PG (tests CAST(created_at AS TEXT))
    r_list = ceo.get(f"/api/payments?date_from=2020-01-01&date_to={today_iso}&q=SWIFT-RW")
    assert r_list.status_code == 200, r_list.text
    assert any(p["id"] == pid1 for p in r_list.json()["payments"])

    # Voucher HTML + Customer Statement HTML
    assert ceo.get(f"/api/docs/voucher/{pid1}").status_code == 200
    assert ceo.get("/api/docs/statement?client=Nile+Power+Utilities").status_code == 200

    # Inter-account treasury transfer (USD Bank -> USD Cash)
    r_trf = ceo.post(
        "/api/accounts/transfer",
        json={"from_account_id": usd_bank["id"], "to_account_id": usd_cash["id"], "amount": "5000.00", "memo": "Cash desk float"},
        headers={**HDR, "Idempotency-Key": f"rw-trf-{uuid.uuid4().hex[:8]}"},
    )
    assert r_trf.status_code == 200, r_trf.text

    # Outgoing payment + full reversal regression test on live PG17 (verifies JSONB fx_snapshot_json round-trip!)
    r_p_rev_src = ceo.post(
        "/api/payments",
        json={
            "direction": "OUT", "category": "FUEL", "amount": "1200.00", "currency": "USD",
            "method": "BANK_TRANSFER", "account_id": usd_bank["id"], "counterparty": "Bunker Test",
        },
        headers={**HDR, "Idempotency-Key": f"rw-rev-src-{uuid.uuid4().hex[:8]}"},
    )
    assert r_p_rev_src.status_code == 200, r_p_rev_src.text
    r_rev = ceo.post(
        f"/api/payments/{r_p_rev_src.json()['id']}/reverse",
        json={"reason": "PG17 JSONB reversal regression verification"},
        headers={**HDR, "Idempotency-Key": f"rw-rev-act-{uuid.uuid4().hex[:8]}"},
    )
    assert r_rev.status_code == 200, f"PG17 payment reversal failed: {r_rev.status_code} {r_rev.text}"

    # Holding transfer + FX update
    r_ht = ceo.post(
        "/api/holding/transfer",
        json={"amount": 1000.0, "currency": "USD", "allocation_target": "GOLD_RESERVE", "notes": "Monthly sweep"},
        headers={**HDR, "Idempotency-Key": f"rw-ht-{uuid.uuid4().hex[:8]}"},
    )
    assert r_ht.status_code == 200, r_ht.text
    assert ceo.post("/api/fx", json={"currency": "SAR", "per_usd": 3.75}, headers=HDR).status_code == 200
    assert ceo.get("/api/fx/snapshots").status_code == 200

    # 6. General Ledger, Financial Statements & Reconciliation
    tb = ceo.get("/api/gl/trial-balance").json()
    assert tb["all_balanced"] is True, tb
    stmts = ceo.get("/api/gl/financial-statements").json()
    assert stmts["balance_sheet"]["accounting_equation_balanced"] is True, stmts
    assert stmts["trial_balance_reconciled"] is True, stmts
    recon = ceo.get("/api/gl/reconciliation-report").json()
    assert recon["ok"] is True and recon["total_discrepancies"] == 0, recon

    # Bank reconciliation
    r_br = ceo.post(
        "/api/gl/reconciliations",
        json={"payment_account_id": usd_bank["id"], "statement_date": today_iso, "statement_closing_balance": 20000.0, "lines": []},
        headers=HDR,
    )
    assert r_br.status_code == 200, r_br.text

    # Period close on past period + verify posting into closed period rejected
    r_cl = ceo.post("/api/gl/periods/2025-01/close", json={"note": "Closed audited FY2025-01"}, headers=HDR)
    assert r_cl.status_code == 200, r_cl.text
    r_bad_je = ceo.post(
        "/api/gl/journal",
        json={
            "entry_date": "2025-01-15", "currency": "USD", "description": "Late entry",
            "lines": [{"account_code": "1010", "debit": 100, "credit": 0}, {"account_code": "4010", "debit": 0, "credit": 100}],
        },
        headers=HDR,
    )
    assert r_bad_je.status_code in (400, 409)

    # 7. Full Dashboard, Finance, Alerts, CSV Exports after real data
    dash = ceo.get("/api/dashboard-data?display=USD").json()
    assert len(dash["deals"]) >= 1 and len(dash["trips"]) >= 1 and len(dash["trucks"]) >= 1
    assert dash["kpis"]["collected_total"]["USD"] >= 25000.0

    fin = ceo.get("/api/finance?display=USD").json()
    assert len(fin["cashflow"]) >= 1
    assert any(r["deal_id"] == deal_id and r["overdue"] is True for r in fin["receivables"])

    al = ceo.get("/api/alerts").json()["alerts"]
    assert any(a["type"] == "ذمم" for a in al), f"Expected overdue receivable alert on PG, got {al}"
    assert any(a["type"] == "رقابة" for a in al), f"Expected JSONB margin override alert on PG, got {al}"

    for rep in ("deals", "trips", "payments", "audit"):
        r_csv = ceo.get(f"/api/export/{rep}.csv")
        assert r_csv.status_code == 200, f"CSV {rep} failed: {r_csv.text}"
        assert "text/csv" in r_csv.headers.get("content-type", "")
        assert len(r_csv.text.splitlines()) >= 2

    # 8. IAM User Lifecycle & Immediate Session Revocation
    uname = f"op_{uuid.uuid4().hex[:6]}"
    r_nu = ceo.post("/api/users", json={"username": uname, "password": "NewOpUser#2026!", "role": "broker"}, headers=HDR)
    assert r_nu.status_code == 200, r_nu.text
    uid = r_nu.json()["id"]

    u_cli = TestClient(m.app, base_url="https://testserver")
    _login(u_cli, uname, "NewOpUser#2026!")
    assert u_cli.get("/api/auth/me").status_code == 200

    # Role change immediately revokes active session!
    assert ceo.post(f"/api/users/{uid}/role", json={"role": "accountant"}, headers=HDR).status_code == 200
    assert u_cli.get("/api/auth/me").status_code == 401

    # Re-login with new role, then deactivate -> immediate revocation & login block!
    _login(u_cli, uname, "NewOpUser#2026!")
    assert u_cli.get("/api/auth/me").json()["role"] == "accountant"
    assert ceo.post(f"/api/users/{uid}/toggle", headers=HDR).status_code == 200
    assert u_cli.get("/api/auth/me").status_code == 401
    assert u_cli.post("/api/auth/login", json={"username": uname, "password": "NewOpUser#2026!"}, headers=HDR).status_code == 401

    # 9. Audit chain + checkpoint + metrics
    av = ceo.get("/api/audit/verify").json()
    assert av["ok"] is True, av
    assert ceo.post("/api/audit/checkpoint", headers=HDR).status_code == 200
    assert ceo.get("/api/metrics").status_code == 200

    # 10. Simulated Restart Persistence (cold reload of app against same PG DB)
    m2 = _reload_app_for_pg(monkeypatch, target_pg_url)
    ceo2 = TestClient(m2.app, base_url="https://testserver")
    _login(ceo2, "ceo", "CeoRealWorld#2026!")
    dash2 = ceo2.get("/api/dashboard-data?display=USD").json()
    assert any(d["id"] == deal_id for d in dash2["deals"])
    tb2 = ceo2.get("/api/gl/trial-balance").json()
    assert tb2["all_balanced"] is True
    assert ceo2.get("/api/audit/verify").json()["ok"] is True


@pytest.mark.skipif(not PG_URL, reason="ARKANOS_TEST_POSTGRES_URL not configured")
def test_rw_02_graceful_db_outage_503_and_recovery(monkeypatch):
    """Verify unreachable PostgreSQL returns clean JSON 503 (never 500 traceback) and recovers."""
    with _isolated_pg_db(PG_URL) as iso_url:
        m = _reload_app_for_pg(monkeypatch, iso_url)
        cli = TestClient(m.app, base_url="https://testserver")
        _login(cli, "ceo", "CeoRealWorld#2026!")
        assert cli.get("/api/health/ready").status_code == 200

        # Point to closed localhost port (fast fail with connect_timeout=1)
        dead_url = "postgresql://arkanos:arkanos@127.0.0.1:1/arkanos_down?connect_timeout=1"
        close_postgres_pools()
        monkeypatch.setenv("DATABASE_URL", dead_url)
        monkeypatch.setenv("ARKANOS_DATABASE_URL", dead_url)

        assert cli.get("/api/health/live").status_code == 200
        assert cli.get("/api/health/ready").status_code == 503
        assert cli.get("/api/health").status_code == 503

        r_api = cli.get("/api/dashboard-data")
        assert r_api.status_code == 503, f"Expected clean 503 during DB outage, got {r_api.status_code}: {r_api.text}"
        body = r_api.json()
        assert body.get("error_code") == "DATABASE_UNAVAILABLE"
        assert "X-Correlation-ID" in r_api.headers

        # Recover back to live PG
        close_postgres_pools()
        monkeypatch.setenv("DATABASE_URL", iso_url)
        monkeypatch.setenv("ARKANOS_DATABASE_URL", iso_url)
        assert cli.get("/api/health/ready").status_code == 200
        assert cli.get("/api/dashboard-data").status_code == 200


def test_rw_03_ui_completeness_contract(monkeypatch, tmp_path):
    """Verify embedded enterprise HTML renders all 12 views and operational controls."""
    db_file = str(tmp_path / "ui_contract.db")
    monkeypatch.setenv("ARKANOS_ENV", "development")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("ARKANOS_DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    monkeypatch.setenv("ARKANOS_DB", db_file)

    import arkanos_energy_os_v5_0 as app_mod
    importlib.reload(app_mod)
    app_mod.init_db()
    cli = TestClient(app_mod.app)
    html = cli.get("/").text
    # Removed topbar badges must not exist
    assert 'id="sse_badge"' not in html
    assert 'id="top_user_chip"' not in html
    assert "إعادة الاتصال..." not in html
    for token in (
        "view_overview", "view_deals", "view_suppliers", "view_payments",
        "view_accounts", "view_receivables", "view_gl", "view_fx",
        "view_trips", "view_fleet", "view_intelligence", "view_security",
        "gl_stmts", "tb_gl_is", "tb_gl_bs",
        "pnl_acct_transfer", "executeAccountTransfer",
        "changeUserRole", "resolveAnomaly", "readonly_freeze_banner",
        "/api/gl/financial-statements", "/api/accounts/transfer",
        "lang_toggle_btn", "login_lang_btn", "toggleLang", "applyI18n",
        "ensureI18nLoaded", "app_tpl", '[dir="ltr"]',
    ):
        assert token in html, f"Missing UI operational element: {token}"

    # Verify lazy-loaded immutable English dictionary asset & favicon 204
    assert cli.get("/favicon.ico").status_code == 204
    r_i18n = cli.get(app_mod.I18N_ASSET_PATH)
    assert r_i18n.status_code == 200
    assert "immutable" in r_i18n.headers.get("cache-control", "")
    assert "Executive Dashboard" in r_i18n.text
    assert "General Ledger & Double-Entry Accounting" in r_i18n.text

    # Verify English printable documents (?lang=en -> dir="ltr")
    _login(cli, "ceo", app_mod._seed_password("ARKANOS_CEO_PASS", "ceo"))
    r_d = cli.post(
        "/api/deals",
        json={
            "deal_type": "B2B_VESSEL", "client_name": "Atlas Fuel Co", "product": "EN590",
            "volume": 50000, "unit_price": 700, "commission_or_margin": 12, "currency": "USD",
            "delivery_location": "Port Sudan", "payment_method": "LC", "docs_stage": "FCO_SENT",
        },
        headers=HDR,
    )
    assert r_d.status_code == 200
    did = r_d.json()["id"]
    fco_en = cli.get(f"/api/docs/fco/{did}?lang=en")
    assert fco_en.status_code == 200 and 'lang="en" dir="ltr"' in fco_en.text and "Full Corporate Offer" in fco_en.text
    stmt_en = cli.get("/api/docs/statement?client=Atlas+Fuel+Co&lang=en")
    assert stmt_en.status_code == 200 and 'lang="en" dir="ltr"' in stmt_en.text and "Customer Account Statement" in stmt_en.text
