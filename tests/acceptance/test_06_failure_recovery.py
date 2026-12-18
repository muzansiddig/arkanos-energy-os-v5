"""
TEST SCENARIO 06 — UNEXPECTED SYSTEM INTERRUPTION & RECOVERY (ACC-06)
Proves atomic rollback, crash recovery, and full Disaster Recovery:
1. Pre-commit mid-transaction crash (injected exception writing outbox BEFORE COMMIT) -> 0 orphan rows
2. Crashed worker leaving expired PROCESSING idempotency lease -> safe takeover & uncertain commit resolution
3. LIVE PostgreSQL 16 Disaster Recovery drill: seed real payments + GL -> encrypted pg_dump with SHA-256 ->
   DESTROY database -> recreate & pg_restore -> verify 100% data parity, GL balance, AND execute new posting!
"""

from __future__ import annotations

import sqlite3
import subprocess
from decimal import Decimal

import pytest

import accounting_gl as gl
import backup_manager as bm
import db_layer
from tests.acceptance.conftest import (
    PG_ACCEPT_URL,
    PG_LIVE,
    fresh_app,
    independent_pg_gl_summary,
    independent_sql_account_balance,
    independent_sql_trial_balance,
    login_client,
    pg_reset_transactional_tables,
)


def test_acc_06_mid_tx_crash_audit_failure_and_expired_lease_recovery(tmp_path, monkeypatch):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")

    d_id = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "CrashClient", "product": "Diesel",
        "volume": 10000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]

    # Seed one valid baseline payment ($1,000)
    assert ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 1000.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": d_id, "counterparty": "Baseline",
    }).status_code == 200

    # 1. Inject failure during financial_outbox persistence (AFTER payment + GL + audit INSERTs!)
    def _boom_outbox(*args, **kwargs):
        raise RuntimeError("Simulated crash writing financial_outbox before COMMIT")

    monkeypatch.setattr(m, "enqueue_financial_outbox", _boom_outbox)
    # Use a client with raise_server_exceptions=False so TestClient returns the sanitized 500 JSON response
    from fastapi.testclient import TestClient
    c500 = TestClient(m.app, raise_server_exceptions=False)
    c500.headers.update({"X-Requested-With": "arkanos"})
    assert c500.post("/api/auth/login", json={"username": "ceo", "password": "CeoPass12345"}).status_code == 200
    res_fail = c500.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 750.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": d_id, "counterparty": "CrashedTx",
    }, headers={"Idempotency-Key": "acc06-crash-key"})
    assert res_fail.status_code == 500
    monkeypatch.undo()

    # Verify ZERO partial artifacts committed: still 1 payment, 1 GL entry, $1,000 balance, valid audit chain!
    cn = sqlite3.connect(db_path)
    assert cn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 1
    assert cn.execute("SELECT COUNT(*) FROM gl_journal_entries").fetchone()[0] == 1
    assert cn.execute("SELECT COUNT(*) FROM payments WHERE counterparty='CrashedTx'").fetchone()[0] == 0
    cn.close()
    assert independent_sql_account_balance(db_path, 1)["confirmed"] == Decimal("1000.00")
    assert independent_sql_trial_balance(db_path)["is_balanced"] is True
    assert ceo.get("/api/audit/verify").json()["ok"] is True

    # 2. Simulate crashed worker leaving an EXPIRED PROCESSING lease in idempotency_keys
    with m.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        gl.reserve_idempotency_key(
            conn, user_id=1, actor_role="holding_ceo", endpoint="POST:/api/payments",
            operation_type="CREATE_PAYMENT", resource_scope="account:1",
            idempotency_key="acc06-stuck-worker", payload={"amount": 500},
            lease_seconds=0,
        )
        conn.execute(
            "UPDATE idempotency_keys SET lease_expires_at_utc='2020-01-01T00:00:00Z' WHERE idempotency_key='acc06-stuck-worker'"
        )

    # Safe recovery retry checks uncertain_commit_lookup first (returns None -> uncommitted), then takes over expired lease!
    lookup_called = {"flag": False}

    def _lookup_uncommitted(conn, k):
        lookup_called["flag"] = True
        return None

    with m.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state, replay, _ = gl.reserve_idempotency_key(
            conn, user_id=1, actor_role="holding_ceo", endpoint="POST:/api/payments",
            operation_type="CREATE_PAYMENT", resource_scope="account:1",
            idempotency_key="acc06-stuck-worker", payload={"amount": 500},
            uncertain_commit_lookup=_lookup_uncommitted,
        )
        assert lookup_called["flag"] is True
        assert state == "ACQUIRED" and replay is None
        gl.complete_idempotency_key(
            conn, idempotency_key="acc06-stuck-worker", status_code=200,
            response_body={"recovered": True}, result_resource_id=99,
        )


@pytest.mark.skipif(not PG_LIVE, reason="Live PostgreSQL 16 acceptance DB not running")
def test_acc_06_pg16_full_encrypted_backup_destroy_restore_and_post_recovery(tmp_path):
    """
    Real PostgreSQL 16 DR drill inside isolated Docker container:
      1. Seed real financial payment + GL entry in arkanos_accept
      2. Take pg_dump (-Fc) -> encrypt with Fernet + SHA-256 manifest
      3. DROP and RECREATE database (simulated total DB loss)
      4. Decrypt + SHA-256 verify + pg_restore
      5. Independently verify 100% data parity, GL balance, AND execute a NEW payment post!
    """
    import psycopg
    from cryptography.fernet import Fernet
    pg_reset_transactional_tables()

    # 1. Seed pre-disaster financial state ($3,200.00 USD)
    with db_layer.transaction("", PG_ACCEPT_URL) as conn:
        cur = conn.execute(
            """
            INSERT INTO payments
            (voucher_no, direction, category, amount, amount_minor, currency, method,
             account_id, counterparty, status, created_by, created_at)
            VALUES ('RV-DR-001', 'IN', 'DEAL_RECEIPT', 3200.00, 320000, 'USD', 'CASH',
                    1, 'Pre-Disaster Client', 'CONFIRMED', 'ceo', '2026-12-18 11:00')
            RETURNING id
            """
        )
        row = cur.fetchone()
        pid = int(row["id"] if isinstance(row, dict) else row[0])
        gl.post_payment_to_gl(
            conn, payment_id=pid, voucher_no="RV-DR-001", direction="IN", category="DEAL_RECEIPT",
            amount_minor=320000, currency="USD", account_type="CASH",
            entry_date="2026-12-18", actor="ceo",
        )
        conn.execute(
            "INSERT INTO audit_logs (actor, action, entity, entity_id, details_json, created_at) VALUES ('ceo', 'CREATE_PAYMENT', 'payment', ?, '{}', '2026-12-18 11:00:00')",
            (str(pid),),
        )

    # 2. Take native pg_dump -Fc -> encrypt via Fernet + SHA-256
    import os
    import shutil
    from urllib.parse import urlparse, urlunparse

    parsed = urlparse(PG_ACCEPT_URL)
    target_db = (parsed.path or "/arkanos_accept").lstrip("/")
    admin_url = urlunparse(parsed._replace(path="/postgres"))
    pg_env = os.environ.copy()
    if parsed.password:
        pg_env["PGPASSWORD"] = parsed.password

    key = bm.generate_backup_key()
    raw_dump = tmp_path / "arkanos_accept_dr.dump"
    if shutil.which("pg_dump") and shutil.which("pg_restore"):
        dump_proc = subprocess.run(
            [
                "pg_dump",
                "-h", parsed.hostname or "127.0.0.1",
                "-p", str(parsed.port or 5432),
                "-U", parsed.username or "postgres",
                "-d", target_db,
                "-Fc",
            ],
            env=pg_env, capture_output=True, check=True,
        )
    else:
        container = os.getenv("ARKANOS_PG_DOCKER_CONTAINER", "arkanos-pg16-accept")
        dump_proc = subprocess.run(
            ["docker", "exec", container, "pg_dump", "-U", parsed.username or "arkanos_accept", "-d", target_db, "-Fc"],
            capture_output=True, check=True,
        )
    raw_dump.write_bytes(dump_proc.stdout)
    assert raw_dump.stat().st_size > 1000

    enc_path = tmp_path / "arkanos_accept_dr.dump.enc"
    enc_path.write_bytes(Fernet(key.encode("utf-8")).encrypt(raw_dump.read_bytes()))
    sha_expected = bm.sha256_file(str(enc_path))

    # Close any pooled PG connections before dropping database
    db_layer.reset_pg_pool()

    # 3. DESTROY database completely (terminate connections, DROP DATABASE, CREATE DATABASE)
    with psycopg.connect(admin_url, autocommit=True) as admin_cn:
        admin_cn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (target_db,),
        )
        admin_cn.execute(f'DROP DATABASE "{target_db}"')
        admin_cn.execute(f'CREATE DATABASE "{target_db}"')

    # 4. Verify SHA-256, decrypt, and pg_restore into clean DB
    assert bm.sha256_file(str(enc_path)) == sha_expected
    dec_bytes = Fernet(key.encode("utf-8")).decrypt(enc_path.read_bytes())
    if shutil.which("pg_dump") and shutil.which("pg_restore"):
        rest_proc = subprocess.run(
            [
                "pg_restore",
                "-h", parsed.hostname or "127.0.0.1",
                "-p", str(parsed.port or 5432),
                "-U", parsed.username or "postgres",
                "-d", target_db,
                "--no-owner", "--no-privileges",
            ],
            input=dec_bytes, env=pg_env, capture_output=True, check=True,
        )
    else:
        container = os.getenv("ARKANOS_PG_DOCKER_CONTAINER", "arkanos-pg16-accept")
        rest_proc = subprocess.run(
            ["docker", "exec", "-i", container, "pg_restore", "-U", parsed.username or "arkanos_accept",
             "-d", target_db, "--no-owner", "--no-privileges"],
            input=dec_bytes, capture_output=True, check=True,
        )
    assert rest_proc.returncode == 0

    # 5. Independently verify pre-disaster record & GL survived 100% AND post a NEW post-recovery transaction!
    with psycopg.connect(PG_ACCEPT_URL) as cn:
        row = cn.execute("SELECT voucher_no, amount_minor, status FROM payments WHERE voucher_no='RV-DR-001'").fetchone()
        assert row == ("RV-DR-001", 320000, "CONFIRMED")

    with db_layer.transaction("", PG_ACCEPT_URL) as conn:
        cur2 = conn.execute(
            """
            INSERT INTO payments
            (voucher_no, direction, category, amount, amount_minor, currency, method,
             account_id, counterparty, status, created_by, created_at)
            VALUES ('RV-DR-002', 'IN', 'DEAL_RECEIPT', 800.00, 80000, 'USD', 'CASH',
                    1, 'Post-Recovery Client', 'CONFIRMED', 'ceo', '2026-12-18 11:30')
            RETURNING id
            """
        )
        r2 = cur2.fetchone()
        pid2 = int(r2["id"] if isinstance(r2, dict) else r2[0])
        gl.post_payment_to_gl(
            conn, payment_id=pid2, voucher_no="RV-DR-002", direction="IN", category="DEAL_RECEIPT",
            amount_minor=80000, currency="USD", account_type="CASH",
            entry_date="2026-12-18", actor="ceo",
        )
        conn.execute(
            "INSERT INTO audit_logs (actor, action, entity, entity_id, details_json, created_at) VALUES ('ceo', 'CREATE_PAYMENT', 'payment', ?, '{}', '2026-12-18 11:30:00')",
            (str(pid2),),
        )
        recon = gl.reconcile_payments_to_gl(conn)
        assert recon["ok"] is True and recon["total_discrepancies"] == 0, recon

    summary = independent_pg_gl_summary()
    assert summary["entries"] == 2
    assert summary["dr_minor"] == summary["cr_minor"] == 400000  # 3200 + 800
    assert summary["unbalanced_entries"] == 0
