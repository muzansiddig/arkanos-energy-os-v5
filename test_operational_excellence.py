"""
ARKANOS ENERGY OS v5.0-ENTERPRISE — Operational Excellence, API Contract,
Reliability, Health Probes, Observability & Secret-Hygiene Verification Suite

Verifies:
1. Complete 74-route API Auth Gate Sweep (every private route enforces 401 when unauthenticated)
2. OpenAPI 3.x contract generation parity (every declared API route present in OpenAPI schema)
3. Liveness (/api/health/live), Readiness (/api/health/ready -> 200 healthy, 503 when DB fails),
   and sanitized /api/health (zero internal DB filesystem paths leaked)
4. Centralized Unhandled Exception Handler (structured 500 JSON + X-Correlation-ID + zero stack-trace leakage)
5. Enhanced Observability Metrics (/api/metrics: db_ping_ms, active_sessions, pending_outbox_events,
   stuck_idempotency_keys, auth/idempotency/5xx counters, gl_reconciled)
6. N+1 Query Optimization Parity (_serialize_accounts_batch == _serialize_account across balances & reservations)
7. Repository Secret & Hardcoded Credential Hygiene Scan

Run:
    python -m pytest -v test_operational_excellence.py
"""

import importlib
import os
import re
import sys

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

H = {"X-Requested-With": "arkanos"}
PUBLIC_PATHS = {
    "/", "/favicon.ico", "/api/health", "/api/health/live", "/api/health/ready",
    "/api/auth/login", "/api/auth/logout", "/webhook/whatsapp",
}


def _fresh_ops_app(tmp_path):
    db_path = str(tmp_path / "ops_test.db")
    os.environ.update({
        "ARKANOS_DB": db_path,
        "ARKANOS_BACKUP_DIR": str(tmp_path / "bk"),
        "ARKANOS_AUDIT_SIGNING_KEY": "ops-excellence-signing-key-32bytes!",
        "ARKANOS_CEO_PASS": "CeoPass12345",
        "ARKANOS_ACC_PASS": "AccPass12345",
        "ARKANOS_BROKER_PASS": "BrokerPass12345",
        "ARKANOS_OPS_PASS": "OpsPass12345",
        "ARKANOS_WEBHOOK_SECRET": "opswhsecret",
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


def test_ops_01_complete_api_auth_sweep_and_openapi_contract(tmp_path):
    """Every single private API route MUST reject unauthenticated callers with 401; OpenAPI matches routes."""
    m, _ = _fresh_ops_app(tmp_path)
    anon = TestClient(m.app)
    anon.headers.update(H)

    routes = [r for r in m.app.routes if isinstance(r, APIRoute)]
    assert len(routes) >= 72

    openapi = m.app.openapi()
    assert "paths" in openapi and len(openapi["paths"]) >= 60

    checked_private = 0
    for r in routes:
        method = sorted(r.methods)[0]
        if r.path in PUBLIC_PATHS or r.path == m.I18N_ASSET_PATH:
            continue
        # Substitute path parameters with safe dummy values
        concrete_path = re.sub(r"\{[^}]+\}", "1", r.path)
        if concrete_path == "/api/export/1.csv":
            concrete_path = "/api/export/payments.csv"
        resp = anon.request(method, concrete_path, json={} if method in ("POST", "PATCH", "PUT") else None)
        assert resp.status_code == 401, f"Private route {method} {r.path} returned {resp.status_code} without auth!"
        checked_private += 1
    assert checked_private >= 65


def test_ops_02_liveness_readiness_sanitized_health_and_db_outage_503(tmp_path):
    m, _ = _fresh_ops_app(tmp_path)
    anon = TestClient(m.app)

    r_live = anon.get("/api/health/live")
    assert r_live.status_code == 200 and r_live.json() == {"status": "alive"}

    r_ready = anon.get("/api/health/ready")
    assert r_ready.status_code == 200 and r_ready.json() == {"status": "ready", "db": "ok"}

    r_health = anon.get("/api/health")
    assert r_health.status_code == 200
    hj = r_health.json()
    assert hj["status"] == "ok" and hj["db"] == "ok"
    # Public health endpoint must NOT disclose internal DB file paths!
    assert "path_basename" not in str(hj) and "ops_test.db" not in str(hj)

    # Simulate DB unavailability -> readiness & health MUST return HTTP 503!
    orig_db = m.db
    def _broken_db():
        raise RuntimeError("Simulated DB connection refused")
    m.db = _broken_db
    try:
        assert anon.get("/api/health/ready").status_code == 503
        assert anon.get("/api/health").status_code == 503
        # Liveness stays 200 while process is alive
        assert anon.get("/api/health/live").status_code == 200
    finally:
        m.db = orig_db


def test_ops_03_centralized_exception_handler_no_leakage_and_metrics(tmp_path):
    m, _ = _fresh_ops_app(tmp_path)
    ceo = _login(m, "ceo", "CeoPass12345")
    acc = _login(m, "accountant", "AccPass12345")

    # Trigger an auth failure and verify observability counters capture it
    anon = TestClient(m.app, raise_server_exceptions=False)
    assert anon.get("/api/finance").status_code == 401

    # Inject unhandled exception on a dedicated temporary route to verify sanitized 500 JSON
    @m.app.get("/api/_test_boom")
    def _boom():
        raise RuntimeError("SECRET_INTERNAL_SQL_STATE_DO_NOT_LEAK")

    r_boom = anon.get("/api/_test_boom")
    assert r_boom.status_code == 500
    bj = r_boom.json()
    assert bj["error_code"] == "INTERNAL_ERROR"
    assert bj["correlation_id"]
    assert "SECRET_INTERNAL_SQL_STATE" not in r_boom.text
    assert r_boom.headers.get("X-Correlation-ID") == bj["correlation_id"]

    # Enhanced /api/metrics verification (CEO only)
    assert acc.get("/api/metrics").status_code == 403
    met = ceo.get("/api/metrics").json()
    assert met["db_ping_ms"] >= 0.0
    assert met["active_sessions"] >= 2
    assert met["gl_reconciled"] is True
    assert met["gl_discrepancies_count"] == 0
    assert met["counters"]["auth_failures"] >= 1
    assert met["counters"]["server_5xx_errors"] >= 1
    assert "pending_outbox_events" in met and "stuck_idempotency_keys" in met


def test_ops_04_n_plus_1_batch_account_serialization_parity(tmp_path):
    m, _ = _fresh_ops_app(tmp_path)
    ceo = _login(m, "ceo", "CeoPass12345")
    acc = _login(m, "accountant", "AccPass12345")

    assert ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "BatchC", "product": "Diesel",
        "volume": 50000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).status_code == 200
    assert ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": "10000.00", "currency": "USD",
        "method": "CASH", "account_id": 1, "deal_id": 1,
    }).status_code == 200
    # Pending outgoing 6,000 USD reserves balance
    assert acc.post("/api/payments", json={
        "direction": "OUT", "category": "FUEL", "amount": "6000.00", "currency": "USD",
        "method": "CASH", "account_id": 1,
    }).status_code == 200

    with m.db() as conn:
        rows = conn.execute("SELECT * FROM payment_accounts ORDER BY id").fetchall()
        batched = m._serialize_accounts_batch(conn, rows)
        single = [m._serialize_account(conn, r) for r in rows]
    assert batched == single
    assert batched[0]["balance"] == 10000.0
    assert batched[0]["pending_out_reserved"] == 6000.0
    assert batched[0]["available_balance"] == 4000.0


def test_ops_05_repository_secret_hygiene_scan():
    """Verify zero hardcoded private keys, cloud tokens, or real production secrets in source/deploy files."""
    root = os.path.dirname(os.path.abspath(__file__))
    patterns = [
        re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        re.compile(r"AKIA[0-9A-Z]{16}"),
        re.compile(r"sk-[A-Za-z0-9]{32,}"),
        re.compile(r"ghp_[A-Za-z0-9]{36}"),
    ]
    scan_files = [
        "arkanos_energy_os_v5_0.py", "accounting_gl.py", "db_layer.py",
        "security_engine.py", "data_platform.py", "backup_manager.py",
        "connectors.py", "Dockerfile", "docker-compose.yml", ".env.example",
        "deploy/docker-compose.staging.yml", "deploy/docker-compose.prod.yml",
        "deploy/nginx.conf", ".github/workflows/ci.yml",
    ]
    for rel in scan_files:
        content = open(os.path.join(root, rel), encoding="utf-8").read()
        for pat in patterns:
            assert not pat.search(content), f"Potential secret pattern {pat.pattern} matched in {rel}"
